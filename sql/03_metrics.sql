-- 03_metrics.sql
-- Views for the CDC EHDI 1-3-6 metrics. Definitions are taken from docs/definitions.md; section numbers below refer to it.
-- The data are SYNTHETIC, NOT REAL. Views only: no table is changed.
--
-- THE ANSWER KEY (table seeded_errors) IS NEVER USED HERE. It exists only to validate data quality rules.
--
-- IMPORTANT: THESE VIEWS DO NOT CLEAN ANYTHING.
-- They read the typed tables from 02_create_clean.sql, which still contain every seeded error. Exactly three planted
-- problems are handled on purpose (A, B and C below). Every other error flows through as if the row were correct, so
-- the results are "before cleaning" numbers. How the rest behave, so nothing is hidden:
--   * screen_before_birth    age is negative, so "age <= 30" is true: the infant counts as screened by 1 month.
--   * missing_screen_date    final screen has a result but no date, so age is unknown: counted as screened (alternative
--                            denominator) but not as screened by 1 month (definitions.md, "Age unknown": in the total,
--                            in neither band).
--   * invalid_result_code    a result other than PASS or REFER is neither "passed" nor "did not pass", so the infant is
--                            not counted as screened and, if it was the final screen, is not in the 3 month denominator.
--   * diagnosis_before_screen, future_dates   dates are used as they are. A diagnosis or enrollment dated after the
--                            extract date has an age far above 90 or 180 days (births are in 2022), so it is never in a
--                            numerator.
--
-- A. Infants are counted by DISTINCT infant_id. The duplicate_infant error puts one infant_id in `infants` twice, at two
--    hospitals; overall and by-month results count that infant once. BY-HOSPITAL results leave such infants out
--    entirely: each of the two hospitals has an equal claim, so putting the infant in one, or in both, would be a guess
--    and would count the infant twice across hospitals. Hospital births therefore add up to fewer than overall births.
-- B. Milestone windows (3 and 6 months). An infant whose window is not complete at the extract date (2023-12-31) has
--    not had the chance to reach the milestone, so counting them as "not diagnosed" or "not enrolled" would be unfair.
--    They are LEFT OUT OF THE 3 AND 6 MONTH DENOMINATORS (and so out of the numerators). The window is complete when
--    birth_date + 90 days (3 months) or + 180 days (6 months) is on or before the extract date. The number left out is
--    shown in the column excluded_window_incomplete. In the default data all births are in calendar 2022, so every
--    window is complete and nobody is left out; the rule matters for births in the last 3 or 6 months before the extract
--    date. It is NOT applied to the 1 month metric, whose denominator is all births (definitions.md section 1); in this
--    data it would change nothing either (the last 2022 birth is 30 days old long before the extract date).
-- C. Small numbers. Any rate whose denominator is under 10 (including 0, where the rate is NULL) is marked
--    small_number = 'small number'. Hospital level EI by 6 months is the main case.
--
-- Rates are percentages (0 to 100), not rounded.
-- Ages are in days, as (event date - birth_date), so the day of birth is day 0. Whether CDC counts the day of birth as
-- day 0 or day 1 is TO VERIFY (definitions.md, open point 2). Cutoffs: 30, 90 and 180 days or less (section "Age rules").
--
-- Definitions used (definitions.md):
--   1 month   numerator   final screen is PASS or REFER and age at that screen <= 30 days.
--             denominator births = all distinct infants (main measure); screened = infants with a final PASS or REFER
--             (alternative measure). Both are returned side by side.
--   3 months  numerator   diagnosed (hearing loss OR typical hearing; any row in diagnoses) at age <= 90 days.
--             denominator infants whose final screen is REFER ("Total Not Pass"), window complete.
--             definitions.md gives one denominator here. CDC's "sent straight to diagnostic evaluation" infants are part
--             of "Total Not Pass" but do not exist in the synthetic data. The 2020 "among the diagnosed" variant is not used.
--   6 months  numerator   enrolled in EI at age <= 180 days.
--             denominator infants confirmed with hearing loss (hearing_loss_flag = 1), including those diagnosed after
--             6 months, window complete. One denominator; the 2020 "among the enrolled" variant is not used.

-- --------------------------------------------------------------------------------------------------------------------
-- Parameters in one place. extract_date must equal EXTRACT_DATE in src/generate_synthetic.py (tests check this).
-- --------------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW metric_params AS
SELECT DATE '2023-12-31' AS extract_date,
       30  AS max_age_days_1m,
       90  AS max_age_days_3m,
       180 AS max_age_days_6m;

-- --------------------------------------------------------------------------------------------------------------------
-- infant_base: one row per DISTINCT infant_id (rule A).
--   n_infant_rows > 1 marks the duplicate infants; hospital_id is NULL for them, so they cannot enter hospital results.
--   The duplicates carry the same birth_date in this data; n_birth_dates would show 2 if they did not.
-- --------------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW infant_base AS
SELECT infant_id,
       min(birth_date)                AS birth_date,
       count(*)                       AS n_infant_rows,
       count(DISTINCT birth_date)     AS n_birth_dates,
       CASE WHEN count(*) = 1 THEN min(hospital_id) END AS hospital_id
FROM infants
GROUP BY infant_id;

-- --------------------------------------------------------------------------------------------------------------------
-- final_screen: the most recent screening per infant ("the last or most recent hearing screening an infant received",
-- definitions.md section 1). "Most recent" is the highest attempt_no, because attempts are numbered in order, while
-- screen_date can be blank (missing_screen_date) or wrong (future_dates, screen_before_birth).
-- --------------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW final_screen AS
SELECT infant_id, screen_date, result, attempt_no
FROM (
    SELECT s.*,
           ROW_NUMBER() OVER (PARTITION BY s.infant_id ORDER BY s.attempt_no DESC) AS rn
    FROM screenings AS s
)
WHERE rn = 1;

-- --------------------------------------------------------------------------------------------------------------------
-- infant_flags: one row per distinct infant with every yes/no fact the metrics need. All flags are TRUE or FALSE,
-- never NULL. The metric views below only count these flags, so each rule is written once, here.
-- --------------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW infant_flags AS
SELECT
    b.infant_id,
    b.birth_date,
    CAST(date_trunc('month', b.birth_date) AS DATE)                          AS birth_month,
    b.n_infant_rows,
    b.hospital_id,                                                           -- NULL for duplicate infants
    f.result                                                                 AS final_result,
    f.screen_date - b.birth_date                                             AS final_screen_age_days,
    d.diagnosis_date - b.birth_date                                          AS diagnosis_age_days,
    e.enroll_date - b.birth_date                                             AS enrollment_age_days,

    -- 1 month
    COALESCE(f.result IN ('PASS', 'REFER'), FALSE)                           AS is_screened,
    COALESCE(f.result IN ('PASS', 'REFER')
             AND f.screen_date - b.birth_date <= p.max_age_days_1m, FALSE)   AS screened_by_1m,

    -- 3 months: denominator = final REFER with a complete window (rule B)
    COALESCE(f.result = 'REFER', FALSE)                                      AS is_not_pass,
    b.birth_date + p.max_age_days_3m <= p.extract_date                       AS window_3m_complete,
    COALESCE(f.result = 'REFER', FALSE)
        AND b.birth_date + p.max_age_days_3m <= p.extract_date               AS in_den_3m,
    COALESCE(f.result = 'REFER', FALSE)
        AND b.birth_date + p.max_age_days_3m <= p.extract_date
        AND d.infant_id IS NOT NULL
        AND d.diagnosis_date - b.birth_date <= p.max_age_days_3m             AS diagnosed_by_3m,

    -- 6 months: denominator = confirmed hearing loss with a complete window (rule B)
    COALESCE(d.hearing_loss_flag = 1, FALSE)                                 AS has_hearing_loss,
    b.birth_date + p.max_age_days_6m <= p.extract_date                       AS window_6m_complete,
    COALESCE(d.hearing_loss_flag = 1, FALSE)
        AND b.birth_date + p.max_age_days_6m <= p.extract_date               AS in_den_6m,
    COALESCE(d.hearing_loss_flag = 1, FALSE)
        AND b.birth_date + p.max_age_days_6m <= p.extract_date
        AND e.infant_id IS NOT NULL
        AND e.enroll_date - b.birth_date <= p.max_age_days_6m                AS enrolled_by_6m
FROM infant_base AS b
CROSS JOIN metric_params AS p
LEFT JOIN final_screen   AS f ON f.infant_id = b.infant_id
LEFT JOIN diagnoses      AS d ON d.infant_id = b.infant_id
LEFT JOIN ei_enrollment  AS e ON e.infant_id = b.infant_id;

-- ====================================================================================================================
-- OVERALL
-- ====================================================================================================================

-- Screened by 1 month. Both denominators side by side.
--   denominator / rate_pct                        among births (main measure)
--   denominator_screened / rate_screened_pct      among screened infants (alternative measure)
CREATE OR REPLACE VIEW metric_screened_1m AS
SELECT numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       denominator_screened,
       100.0 * numerator / NULLIF(denominator_screened, 0) AS rate_screened_pct,
       CASE WHEN denominator_screened < 10 THEN 'small number' END AS small_number_screened
FROM (
    SELECT count(DISTINCT infant_id) FILTER (WHERE screened_by_1m) AS numerator,
           count(DISTINCT infant_id)                               AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_screened)    AS denominator_screened
    FROM infant_flags
);

-- Diagnosed by 3 months among infants who did not pass.
CREATE OR REPLACE VIEW metric_diagnosed_3m AS
SELECT numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT count(DISTINCT infant_id) FILTER (WHERE diagnosed_by_3m)                   AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_3m)                         AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_not_pass AND NOT window_3m_complete) AS excluded_window_incomplete
    FROM infant_flags
);

-- Enrolled in EI by 6 months among infants confirmed with hearing loss.
CREATE OR REPLACE VIEW metric_ei_6m AS
SELECT numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT count(DISTINCT infant_id) FILTER (WHERE enrolled_by_6m)                            AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_6m)                                 AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE has_hearing_loss AND NOT window_6m_complete) AS excluded_window_incomplete
    FROM infant_flags
);

-- ====================================================================================================================
-- BY HOSPITAL. Duplicate infants (two hospitals) are left out (rule A): WHERE n_infant_rows = 1.
-- ====================================================================================================================

CREATE OR REPLACE VIEW metric_screened_1m_by_hospital AS
SELECT hospital_id,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       denominator_screened,
       100.0 * numerator / NULLIF(denominator_screened, 0) AS rate_screened_pct,
       CASE WHEN denominator_screened < 10 THEN 'small number' END AS small_number_screened
FROM (
    SELECT hospital_id,
           count(DISTINCT infant_id) FILTER (WHERE screened_by_1m) AS numerator,
           count(DISTINCT infant_id)                               AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_screened)    AS denominator_screened
    FROM infant_flags
    WHERE n_infant_rows = 1
    GROUP BY hospital_id
);

CREATE OR REPLACE VIEW metric_diagnosed_3m_by_hospital AS
SELECT hospital_id,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT hospital_id,
           count(DISTINCT infant_id) FILTER (WHERE diagnosed_by_3m)                   AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_3m)                         AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_not_pass AND NOT window_3m_complete) AS excluded_window_incomplete
    FROM infant_flags
    WHERE n_infant_rows = 1
    GROUP BY hospital_id
);

CREATE OR REPLACE VIEW metric_ei_6m_by_hospital AS
SELECT hospital_id,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT hospital_id,
           count(DISTINCT infant_id) FILTER (WHERE enrolled_by_6m)                            AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_6m)                                 AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE has_hearing_loss AND NOT window_6m_complete) AS excluded_window_incomplete
    FROM infant_flags
    WHERE n_infant_rows = 1
    GROUP BY hospital_id
);

-- ====================================================================================================================
-- BY BIRTH MONTH (first day of the month, a DATE). Duplicate infants are included once (they have one birth date).
-- ====================================================================================================================

CREATE OR REPLACE VIEW metric_screened_1m_by_month AS
SELECT birth_month,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       denominator_screened,
       100.0 * numerator / NULLIF(denominator_screened, 0) AS rate_screened_pct,
       CASE WHEN denominator_screened < 10 THEN 'small number' END AS small_number_screened
FROM (
    SELECT birth_month,
           count(DISTINCT infant_id) FILTER (WHERE screened_by_1m) AS numerator,
           count(DISTINCT infant_id)                               AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_screened)    AS denominator_screened
    FROM infant_flags
    GROUP BY birth_month
);

CREATE OR REPLACE VIEW metric_diagnosed_3m_by_month AS
SELECT birth_month,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT birth_month,
           count(DISTINCT infant_id) FILTER (WHERE diagnosed_by_3m)                   AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_3m)                         AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE is_not_pass AND NOT window_3m_complete) AS excluded_window_incomplete
    FROM infant_flags
    GROUP BY birth_month
);

CREATE OR REPLACE VIEW metric_ei_6m_by_month AS
SELECT birth_month,
       numerator,
       denominator,
       100.0 * numerator / NULLIF(denominator, 0)          AS rate_pct,
       CASE WHEN denominator < 10 THEN 'small number' END  AS small_number,
       excluded_window_incomplete
FROM (
    SELECT birth_month,
           count(DISTINCT infant_id) FILTER (WHERE enrolled_by_6m)                            AS numerator,
           count(DISTINCT infant_id) FILTER (WHERE in_den_6m)                                 AS denominator,
           count(DISTINCT infant_id) FILTER (WHERE has_hearing_loss AND NOT window_6m_complete) AS excluded_window_incomplete
    FROM infant_flags
    GROUP BY birth_month
);
