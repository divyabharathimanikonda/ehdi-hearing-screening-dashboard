-- 01_create_staging.sql
-- STAGING tables: the SYNTHETIC CSVs from src/generate_synthetic.py, loaded exactly as they are.
-- SYNTHETIC DATA, NOT REAL. Seeded errors are kept on purpose.
--
-- Rules for this layer:
--   * every column is VARCHAR (dates and numbers stay as text, so a bad value cannot fail the load or be changed);
--   * no primary keys, no foreign keys, no CHECKs, no NOT NULL (so duplicate infant_id rows survive);
--   * no cleaning at all. A blank CSV field becomes NULL (DuckDB's default for an empty field); nothing else is changed.
--
-- {{SYN_DIR}} is replaced by src/load_db.py with the folder that holds the CSVs (default data/synthetic).

DROP TABLE IF EXISTS stg_infants;
DROP TABLE IF EXISTS stg_screenings;
DROP TABLE IF EXISTS stg_diagnoses;
DROP TABLE IF EXISTS stg_ei;
DROP TABLE IF EXISTS stg_followup;

CREATE TABLE stg_infants (
    infant_id   VARCHAR,
    birth_date  VARCHAR,
    hospital_id VARCHAR
);
INSERT INTO stg_infants
SELECT infant_id, birth_date, hospital_id
FROM read_csv('{{SYN_DIR}}/infants.csv', header = true, all_varchar = true);

CREATE TABLE stg_screenings (
    infant_id   VARCHAR,
    screen_date VARCHAR,
    result      VARCHAR,
    attempt_no  VARCHAR
);
INSERT INTO stg_screenings
SELECT infant_id, screen_date, result, attempt_no
FROM read_csv('{{SYN_DIR}}/screenings.csv', header = true, all_varchar = true);

CREATE TABLE stg_diagnoses (
    infant_id         VARCHAR,
    diagnosis_date    VARCHAR,
    hearing_loss_flag VARCHAR
);
INSERT INTO stg_diagnoses
SELECT infant_id, diagnosis_date, hearing_loss_flag
FROM read_csv('{{SYN_DIR}}/diagnoses.csv', header = true, all_varchar = true);

CREATE TABLE stg_ei (
    infant_id   VARCHAR,
    enroll_date VARCHAR
);
INSERT INTO stg_ei
SELECT infant_id, enroll_date
FROM read_csv('{{SYN_DIR}}/ei_enrollment.csv', header = true, all_varchar = true);

CREATE TABLE stg_followup (
    infant_id VARCHAR,
    status    VARCHAR
);
INSERT INTO stg_followup
SELECT infant_id, status
FROM read_csv('{{SYN_DIR}}/followup_status.csv', header = true, all_varchar = true);
