-- 02_create_clean.sql
-- CLEAN TYPED tables built from the staging tables, plus hsfs_state (real CDC aggregates).
-- The five infant-level tables are SYNTHETIC DATA, NOT REAL.
--
-- THIS STEP DOES NOT FIX ANY ERRORS. Rows are copied from staging with a type cast only, so every seeded error is
-- still here (same row counts as staging). CAST (not TRY_CAST) is used on purpose: a value that cannot be typed
-- would stop the build instead of silently turning into NULL.
--
-- Keys that were deliberately LEFT OUT because the data breaks them (to be added once errors are fixed):
--   infants           PRIMARY KEY (infant_id)        duplicate_infant: the same infant_id appears at two hospitals
--   screenings        FOREIGN KEY (infant_id) -> infants   no unique key on infants to point at
--   screenings        NOT NULL screen_date           missing_screen_date: screen_date is blank on some rows
--   screenings        CHECK result IN ('PASS','REFER')     invalid_result_code: codes such as 'P' and 'PASSED' exist
--   diagnoses         FOREIGN KEY (infant_id) -> infants   same reason
--   followup_status   FOREIGN KEY (infant_id) -> infants   same reason
--   (no date-order CHECKs: screen_before_birth, diagnosis_before_screen and future_dates break them, and they
--    compare columns of different tables, which SQL constraints cannot do anyway)
-- Keys that ARE kept hold on the current data: the primary keys below and ei_enrollment -> diagnoses.
--
-- {{HSFS_CSV}} is replaced by src/load_db.py with the path of data/processed/hsfs_state_tidy.csv.

DROP TABLE IF EXISTS ei_enrollment;   -- drop children before parents (foreign key)
DROP TABLE IF EXISTS diagnoses;
DROP TABLE IF EXISTS screenings;
DROP TABLE IF EXISTS followup_status;
DROP TABLE IF EXISTS infants;
DROP TABLE IF EXISTS hsfs_state;

-- infants: one row per infant per hospital. NO primary key (duplicates exist).
CREATE TABLE infants (
    infant_id   VARCHAR NOT NULL,
    birth_date  DATE    NOT NULL,
    hospital_id VARCHAR NOT NULL
);
INSERT INTO infants
SELECT infant_id, CAST(birth_date AS DATE), hospital_id
FROM stg_infants;

-- screenings: one row per screening attempt. screen_date stays nullable (blank dates exist).
CREATE TABLE screenings (
    infant_id   VARCHAR NOT NULL,
    screen_date DATE,
    result      VARCHAR NOT NULL,
    attempt_no  INTEGER NOT NULL CHECK (attempt_no >= 1),
    PRIMARY KEY (infant_id, attempt_no)
);
INSERT INTO screenings
SELECT infant_id, CAST(screen_date AS DATE), result, CAST(attempt_no AS INTEGER)
FROM stg_screenings;

-- diagnoses: at most one diagnosis per infant.
CREATE TABLE diagnoses (
    infant_id         VARCHAR NOT NULL PRIMARY KEY,
    diagnosis_date    DATE    NOT NULL,
    hearing_loss_flag INTEGER NOT NULL CHECK (hearing_loss_flag IN (0, 1))
);
INSERT INTO diagnoses
SELECT infant_id, CAST(diagnosis_date AS DATE), CAST(hearing_loss_flag AS INTEGER)
FROM stg_diagnoses;

-- ei_enrollment: at most one enrollment per infant; an enrolled infant must have a diagnosis.
CREATE TABLE ei_enrollment (
    infant_id   VARCHAR NOT NULL PRIMARY KEY,
    enroll_date DATE    NOT NULL,
    FOREIGN KEY (infant_id) REFERENCES diagnoses (infant_id)
);
INSERT INTO ei_enrollment
SELECT infant_id, CAST(enroll_date AS DATE)
FROM stg_ei;

-- followup_status: one row per infant.
CREATE TABLE followup_status (
    infant_id VARCHAR NOT NULL PRIMARY KEY,
    status    VARCHAR NOT NULL CHECK (status IN ('LFU', 'LTD', 'ACTIVE', 'NONE'))
);
INSERT INTO followup_status
SELECT infant_id, status
FROM stg_followup;

-- hsfs_state: REAL public CDC HSFS aggregates, one row per jurisdiction per year (from build_hsfs_tidy.py).
-- Blank cells stay NULL: the source did not provide the value, and nothing is estimated.
CREATE TABLE hsfs_state (
    jurisdiction            VARCHAR NOT NULL,
    year                    INTEGER NOT NULL,
    occurrent_births        BIGINT,
    screened                BIGINT,
    screened_by_1m          BIGINT,
    did_not_pass            BIGINT,
    diagnosed               BIGINT,
    diagnosed_by_3m         BIGINT,
    identified_hearing_loss BIGINT,
    enrolled_ei             BIGINT,
    enrolled_ei_by_6m       BIGINT,
    lfu_ltd_screening       BIGINT,
    lfu_ltd_diagnosis       BIGINT,
    lfu_ltd_ei              BIGINT,
    source_file             VARCHAR,
    PRIMARY KEY (jurisdiction, year)
);
INSERT INTO hsfs_state
SELECT jurisdiction,
       CAST(year AS INTEGER),
       CAST(occurrent_births AS BIGINT),
       CAST(screened AS BIGINT),
       CAST(screened_by_1m AS BIGINT),
       CAST(did_not_pass AS BIGINT),
       CAST(diagnosed AS BIGINT),
       CAST(diagnosed_by_3m AS BIGINT),
       CAST(identified_hearing_loss AS BIGINT),
       CAST(enrolled_ei AS BIGINT),
       CAST(enrolled_ei_by_6m AS BIGINT),
       CAST(lfu_ltd_screening AS BIGINT),
       CAST(lfu_ltd_diagnosis AS BIGINT),
       CAST(lfu_ltd_ei AS BIGINT),
       source_file
FROM read_csv('{{HSFS_CSV}}', header = true, all_varchar = true);
