# ehdi-hearing-screening-dashboard

> Uses only public, aggregate CDC data. No employer or student-level data.

## Question

Public data dashboard measuring newborn hearing screening and follow-up against the CDC EHDI 1-3-6 benchmarks.

## Data

## Method

## Results

## Validation

## Limitations

## Data cleaning notes

`src/build_hsfs_tidy.py` reads the saved CDC HSFS pages in `data/raw/` and writes `data/processed/hsfs_state_tidy.csv` (one row per jurisdiction per year, 2020 to 2022, 167 rows) and `data/processed/gaps.csv` (every blank cell with the reason).

**Assumptions**

- Values are copied as printed. Nothing is estimated, imputed or recomputed. A cell the source does not give stays blank.
- Each column comes from one named CDC table, found by its header text because the layouts differ by year. The "Totals" rows are not rows in the output. Footnote marks on names (for example "New Hampshire α") are removed.
- `did_not_pass` is "Total Not Pass" from the diagnostics pages (06 and 07). It includes infants sent straight to diagnostic evaluation (2022: 65,128), so it is larger than the "not pass" count on the screening page (2022: 62,508). It is CDC's denominator for the 3-month measure.
- `identified_hearing_loss` is "Permanent Hearing Loss" in 2020 and 2021 and "Deaf or Hard of Hearing (D/HH)" in 2022. I treat them as the same measure (not confirmed; see `docs/definitions.md`).
- `lfu_ltd_screening`, `lfu_ltd_diagnosis` and `lfu_ltd_ei` are CDC's LFU/LTD counts (contacted but unresponsive + unable to contact + unknown) at the three stages. They have different denominators and must not be added together.
- `source_file` lists every raw page a row's values came from, separated by semicolons.

**Known gaps**

- Jurisdictions differ by year. Alabama appears only in 2020, Mississippi only in 2022, American Samoa not in 2021, Micronesia and the Virgin Islands only in 2020 and 2021. A jurisdiction that is not in a CDC table has no row for that year.
- Some jurisdictions are in the screening tables but not the diagnosis and early-intervention tables: Virgin Islands (2020); Guam, Micronesia, Palau and Virgin Islands (2021); Palau (2022). Their diagnosis and EI columns are blank. This accounts for 48 of the 49 rows in `gaps.csv`.
- South Carolina 2020 `screened_by_1m` is blank because the source shows "n/a". Its pass-before-1-month (48,880) and not-pass-before-1-month (869) counts are printed, but I did not add them up.
- CDC flags New Hampshire (2021, 2022) as having data migration problems that may make its data inaccurate. The values are kept as reported.
- Known inconsistencies inside CDC's 2020 tables. They exceed the national-total tolerance, so they are listed in `KNOWN_ISSUES` in `tests/test_hsfs_tidy.py`, each pinned to its exact difference:
  - Maine 2020: "Total Screened Before 1 Month" is 10,939, but its pass (10,434) and not-pass (307) components add to 10,741, a difference of 198. CDC's national total (3,423,979) is built from the components. The sum of the printed per-jurisdiction totals is 3,374,428, which is 49,551 lower. That equals South Carolina's missing 49,749 (48,880 + 869) minus Maine's 198 excess.
  - Delaware 2020: "Enrolled in EI before 6 Months (Part C and Non-Part C)" is 0, but its Part C before 6 months is 3. CDC's national total (2,810) counts the 3; the printed per-jurisdiction column sums to 2,807, which is 0.107% below, just over the 0.1% tolerance.
  - The national-total tolerance is 0.1% and was not loosened. 2021 and 2022 match CDC's national totals within it. A known issue stops passing if its difference changes or falls inside the tolerance, so the entry has to be revisited.

Run: `python src/build_hsfs_tidy.py`, then `python -m unittest discover -s tests -v`.

## Synthetic data

> **SYNTHETIC DATA. NOT REAL.** `src/generate_synthetic.py` makes up infant-level records with a random number
> generator (numpy, seed 42). The infants, hospitals, dates and results are invented. They are **not** real people,
> **not** real hospitals and **not** CDC data. Everything it produces is labelled synthetic (`SYN-` identifiers, a
> `README_SYNTHETIC.txt` in the output folder).

- **Purpose: methods only.** It exists to build and test data-quality checks (date order, duplicates, invalid codes, missing
  dates) on data where the true errors are known. Six kinds of error are injected into a known number of infants and logged in
  `seeded_errors.csv`.
- **Findings from it must never be presented as real results.** No rate, count, trend or comparison computed from this data
  says anything about real newborn hearing screening. Three figures were set to sit near the CDC 2022 national rates on purpose
  (share screened by 1 month, did not pass / screened, hearing loss per 1,000 screened), so they carry no information.
- **Reproducible and not stored in git.** `data/synthetic/` is git-ignored. Regenerate everything with
  `python src/generate_synthetic.py` (needs numpy; `--n 50000` by default). Method, target and achieved rates, and every
  simplification are in [`docs/synthetic_data_notes.md`](docs/synthetic_data_notes.md). Tests: `tests/test_synthetic.py`.

## Database

`python src/load_db.py` builds `data/ehdi.duckdb` (git-ignored): five `stg_` staging tables (the synthetic CSVs exactly as
they are), five clean typed tables and `hsfs_state` (real CDC aggregates). Errors are **not** fixed yet. Diagram, keys and
the keys left out (and why): [`docs/schema.md`](docs/schema.md). SQL: `sql/01_create_staging.sql`, `sql/02_create_clean.sql`.

## Metrics

`sql/03_metrics.sql` defines views for the three CDC 1-3-6 measures (screened by 1 month, diagnosed by 3 months, enrolled in
early intervention by 6 months), overall, by hospital and by birth month, following [`docs/definitions.md`](docs/definitions.md).
They run on the **uncleaned** synthetic data, so the numbers include the planted errors. Results:
[`docs/metrics_results.md`](docs/metrics_results.md) (**SYNTHETIC, not real**). The table `seeded_errors` is an answer key for
validating data quality rules and is never used by the views ([`docs/schema.md`](docs/schema.md)).

## How to run

From a fresh clone. Needs Python 3.12 (3.10 or newer should work) and git. Commands are for PowerShell; on macOS or Linux
use `python3` and activate with `source .venv/bin/activate`.

```powershell
git clone https://github.com/divyabharathimanikonda/ehdi-hearing-screening-dashboard
cd ehdi-hearing-screening-dashboard

python -m venv .venv                  # optional but recommended
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

python src/generate_synthetic.py      # SYNTHETIC data -> data/synthetic/ (and docs/synthetic_data_notes.md)
python src/load_db.py                 # -> data/ehdi.duckdb (tables and metric views), prints every table's row count
python src/make_metrics_report.py     # -> docs/metrics_results.md (SYNTHETIC results), regenerated from the views
python -m unittest discover -s tests -v   # or: python -m pytest
```

What is and is not in git:

- **In git:** the raw CDC pages (`data/raw/`), the tidy table (`data/processed/hsfs_state_tidy.csv`, `gaps.csv`) and all code.
  So the three commands above are enough to reproduce everything; nothing needs downloading.
- **Not in git (re-created by the commands above):** `data/synthetic/` and `data/ehdi.duckdb`.
- **Optional:** `python src/build_hsfs_tidy.py` rebuilds the tidy table from `data/raw/` (standard library only). The
  committed copy is already current. To fetch the raw CDC pages again, see `DATA_SOURCES.md`.

The database tests build their own small synthetic data in temporary folders, so they run without the first two steps, but
they need the committed `data/processed/hsfs_state_tidy.csv`. The full-size outputs are deterministic for a fixed numpy version (seed 42).
