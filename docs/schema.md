# Database schema (`data/ehdi.duckdb`)

> The five infant-level tables (and their `stg_` copies) hold **SYNTHETIC data, not real**. They still contain the
> seeded errors: this step loads and types the data but fixes nothing. `hsfs_state` is real, public, aggregate CDC data.

Built by `python src/load_db.py` from `sql/01_create_staging.sql` and `sql/02_create_clean.sql`. The file is git-ignored
and re-created from scratch each time.

## Flow: staging, then clean

```mermaid
flowchart LR
    subgraph CSV["data/synthetic/*.csv (SYNTHETIC)"]
        c1[infants.csv]
        c2[screenings.csv]
        c3[diagnoses.csv]
        c4[ei_enrollment.csv]
        c5[followup_status.csv]
    end
    subgraph STG["Staging: all text, no keys, no cleaning"]
        s1[stg_infants]
        s2[stg_screenings]
        s3[stg_diagnoses]
        s4[stg_ei]
        s5[stg_followup]
    end
    subgraph CLEAN["Clean: typed, keys where the data allows"]
        t1[infants]
        t2[screenings]
        t3[diagnoses]
        t4[ei_enrollment]
        t5[followup_status]
    end
    c1 --> s1 --> t1
    c2 --> s2 --> t2
    c3 --> s3 --> t3
    c4 --> s4 --> t4
    c5 --> s5 --> t5
    H["data/processed/hsfs_state_tidy.csv (REAL CDC aggregates)"] --> T6[hsfs_state]
```

Step 01 (`sql/01_create_staging.sql`) builds the left two columns. Step 02 (`sql/02_create_clean.sql`) builds the right-hand
column and `hsfs_state`. Clean tables have the same row counts as their staging tables: types are cast, no row is dropped,
merged or corrected.

## Clean tables and keys

```mermaid
erDiagram
    infants {
        VARCHAR infant_id "NOT NULL, NOT unique (duplicates)"
        DATE birth_date
        VARCHAR hospital_id
    }
    screenings {
        VARCHAR infant_id PK
        INTEGER attempt_no PK
        DATE screen_date "nullable (blank dates)"
        VARCHAR result "not checked (invalid codes)"
    }
    diagnoses {
        VARCHAR infant_id PK
        DATE diagnosis_date
        INTEGER hearing_loss_flag "0 or 1"
    }
    ei_enrollment {
        VARCHAR infant_id PK, FK
        DATE enroll_date
    }
    followup_status {
        VARCHAR infant_id PK
        VARCHAR status "LFU, LTD, ACTIVE, NONE"
    }
    hsfs_state {
        VARCHAR jurisdiction PK
        INTEGER year PK
        BIGINT counts "13 count columns, NULL = not in source"
    }
    diagnoses ||--o| ei_enrollment : "enrolled infant must be diagnosed"
```

`infants`, `screenings`, `diagnoses` and `followup_status` share `infant_id` by value, but no foreign key joins them (see below).
`hsfs_state` is not related to the infant-level tables.

## Keys that are in

| Table | Key | Why it holds |
|---|---|---|
| `screenings` | PRIMARY KEY (`infant_id`, `attempt_no`) | one row per screening attempt; no seeded error repeats an attempt |
| `diagnoses` | PRIMARY KEY (`infant_id`) | at most one diagnosis per infant |
| `ei_enrollment` | PRIMARY KEY (`infant_id`) | at most one enrollment per infant |
| `ei_enrollment` | FOREIGN KEY (`infant_id`) to `diagnoses` | every enrolled infant has a diagnosis in the generated data |
| `followup_status` | PRIMARY KEY (`infant_id`) | one status row per infant |
| `hsfs_state` | PRIMARY KEY (`jurisdiction`, `year`) | one row per jurisdiction per year (tested in `test_hsfs_tidy.py`) |
| several | NOT NULL and CHECK on `attempt_no >= 1`, `hearing_loss_flag IN (0,1)`, `status IN (LFU, LTD, ACTIVE, NONE)` | definitional, and no seeded error breaks them |

## Keys left out, and why

| Left out | Reason (seeded error that breaks it) |
|---|---|
| PRIMARY KEY (`infants.infant_id`) | **duplicate_infant**: the same `infant_id` appears twice, at two hospitals (50,050 rows, 50,000 distinct ids) |
| FOREIGN KEY `screenings.infant_id` to `infants` | needs a unique key on `infants`, which cannot exist yet |
| FOREIGN KEY `diagnoses.infant_id` to `infants` | same |
| FOREIGN KEY `followup_status.infant_id` to `infants` | same |
| NOT NULL on `screenings.screen_date` | **missing_screen_date**: some screening rows have a result but no date |
| CHECK `screenings.result IN ('PASS','REFER')` | **invalid_result_code**: codes such as `P`, `PASSED` and `0` exist |
| date-order rules (screen after birth, diagnosis after final screen, no date after the extract date) | **screen_before_birth**, **diagnosis_before_screen**, **future_dates**; they compare columns of different tables, which SQL constraints cannot do |

These are added in a later step, after the errors have been found and fixed.

## Staging tables

`stg_infants`, `stg_screenings`, `stg_diagnoses`, `stg_ei` and `stg_followup` have the same columns as their CSV, every
column `VARCHAR`, and no constraints of any kind. A blank CSV field is loaded as `NULL`; nothing else is changed.

## Row counts (N = 50,000, seed 42, 50 seeded errors of each type)

| Staging | Rows | Clean | Rows |
|---|---|---|---|
| `stg_infants` | 50,050 | `infants` | 50,050 |
| `stg_screenings` | 50,719 | `screenings` | 50,719 |
| `stg_diagnoses` | 541 | `diagnoses` | 541 |
| `stg_ei` | 56 | `ei_enrollment` | 56 |
| `stg_followup` | 50,000 | `followup_status` | 50,000 |
| | | `hsfs_state` | 167 |
