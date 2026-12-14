#!/usr/bin/env python3
"""Build the DuckDB file data/ehdi.duckdb (git-ignored; re-creatable).

Runs, in order:
    sql/01_create_staging.sql   stg_infants, stg_screenings, stg_diagnoses, stg_ei, stg_followup
                                (the SYNTHETIC CSVs exactly as they are: no keys, no cleaning)
                                and seeded_errors (the ANSWER KEY: only for validating data quality rules, never used
                                inside rules, cleaning or metrics)
    sql/02_create_clean.sql     infants, screenings, diagnoses, ei_enrollment, followup_status (typed, keys where the
                                data allows) and hsfs_state (real CDC aggregates from data/processed)
    sql/03_metrics.sql          views for the 1-3-6 metrics (no tables, no data changed)

The infant-level tables are SYNTHETIC DATA, NOT REAL, and still contain the seeded errors: nothing here fixes them.

Usage:
    python src/generate_synthetic.py      # once, creates data/synthetic/
    python src/load_db.py                 # builds data/ehdi.duckdb and prints every table's row count
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
DEFAULT_DB = ROOT / "data" / "ehdi.duckdb"
DEFAULT_SYN_DIR = ROOT / "data" / "synthetic"
DEFAULT_TIDY_CSV = ROOT / "data" / "processed" / "hsfs_state_tidy.csv"

SQL_FILES = ["01_create_staging.sql", "02_create_clean.sql", "03_metrics.sql"]
STAGING_TABLES = ["stg_infants", "stg_screenings", "stg_diagnoses", "stg_ei", "stg_followup"]
ANSWER_KEY_TABLES = ["seeded_errors"]  # validation only; never read by rules, cleaning or metrics
CLEAN_TABLES = ["infants", "screenings", "diagnoses", "ei_enrollment", "followup_status", "hsfs_state"]
ALL_TABLES = STAGING_TABLES + ANSWER_KEY_TABLES + CLEAN_TABLES
ANSWER_KEY_CSV = "seeded_errors.csv"
# staging table -> the CSV it is loaded from
STAGING_CSV = {
    "stg_infants": "infants.csv",
    "stg_screenings": "screenings.csv",
    "stg_diagnoses": "diagnoses.csv",
    "stg_ei": "ei_enrollment.csv",
    "stg_followup": "followup_status.csv",
}


def sql_path(path: Path) -> str:
    """A path as DuckDB wants it inside a SQL string: forward slashes, quotes doubled."""
    return Path(path).resolve().as_posix().replace("'", "''")


def build(db_path: Path = DEFAULT_DB, syn_dir: Path = DEFAULT_SYN_DIR, tidy_csv: Path = DEFAULT_TIDY_CSV) -> dict[str, int]:
    """Create the database from scratch and return {table: row count}."""
    db_path, syn_dir, tidy_csv = Path(db_path), Path(syn_dir), Path(tidy_csv)
    for csv_name in [*STAGING_CSV.values(), ANSWER_KEY_CSV]:
        if not (syn_dir / csv_name).exists():
            raise SystemExit(f"{syn_dir / csv_name} not found. Run: python src/generate_synthetic.py")
    if not tidy_csv.exists():
        raise SystemExit(f"{tidy_csv} not found. Run: python src/build_hsfs_tidy.py")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    for leftover in (db_path, Path(str(db_path) + ".wal")):
        if leftover.exists():
            leftover.unlink()  # always rebuild from scratch so the file is a pure function of the inputs

    con = duckdb.connect(str(db_path))
    try:
        for name in SQL_FILES:
            text = (SQL_DIR / name).read_text(encoding="utf-8")
            text = text.replace("{{SYN_DIR}}", sql_path(syn_dir)).replace("{{HSFS_CSV}}", sql_path(tidy_csv))
            con.execute(text)
        counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ALL_TABLES}
    finally:
        con.close()
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build data/ehdi.duckdb from the synthetic CSVs and the tidy HSFS table.")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB, help="DuckDB file to create (default data/ehdi.duckdb)")
    ap.add_argument("--synthetic-dir", type=Path, default=DEFAULT_SYN_DIR, help="folder with the synthetic CSVs")
    ap.add_argument("--tidy-csv", type=Path, default=DEFAULT_TIDY_CSV, help="data/processed/hsfs_state_tidy.csv")
    args = ap.parse_args(argv)
    counts = build(args.db, args.synthetic_dir, args.tidy_csv)
    print(f"Built {args.db}  (infant-level tables are SYNTHETIC, not real; seeded errors are still in them)")
    width = max(len(t) for t in ALL_TABLES)
    for group, tables in (("staging", STAGING_TABLES), ("answer key (validation only)", ANSWER_KEY_TABLES),
                          ("clean", CLEAN_TABLES)):
        print(f"-- {group}")
        for t in tables:
            print(f"  {t:<{width}}  {counts[t]:>8,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
