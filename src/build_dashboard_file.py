#!/usr/bin/env python3
"""Build data/processed/hsfs_dashboard_ready.csv for a Tableau Public dashboard.

REAL public CDC EHDI HSFS aggregate data (not synthetic). Reads data/processed/hsfs_state_tidy.csv and writes one row per
jurisdiction and year with the count columns plus three rate columns (percentages, 0 to 100, two decimals):

    pct_screened_by_1m     = screened_by_1m    / occurrent_births          x 100   (docs/definitions.md section 1, main measure)
    pct_diagnosed_by_3m    = diagnosed_by_3m   / did_not_pass              x 100   (section 2)
    pct_enrolled_ei_by_6m  = enrolled_ei_by_6m / identified_hearing_loss   x 100   (section 3)

A rate is left BLANK when its numerator or its denominator is blank (the source did not provide it), or when its denominator
is zero. Nothing is estimated, filled in or clipped. The tidy file is only read, never changed. The tidy file's
`source_file` column is not carried over (it is a long text list, not a count); the tidy file still has it.

Usage:  python src/build_dashboard_file.py
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIDY_CSV = ROOT / "data" / "processed" / "hsfs_state_tidy.csv"
OUT_CSV = ROOT / "data" / "processed" / "hsfs_dashboard_ready.csv"

KEY_COLUMNS = ["jurisdiction", "year"]
COUNT_COLUMNS = [
    "occurrent_births", "screened", "screened_by_1m", "did_not_pass", "diagnosed", "diagnosed_by_3m",
    "identified_hearing_loss", "enrolled_ei", "enrolled_ei_by_6m", "lfu_ltd_screening", "lfu_ltd_diagnosis", "lfu_ltd_ei",
]
# rate column -> (numerator column, denominator column), exactly as in docs/definitions.md
RATES = {
    "pct_screened_by_1m": ("screened_by_1m", "occurrent_births"),
    "pct_diagnosed_by_3m": ("diagnosed_by_3m", "did_not_pass"),
    "pct_enrolled_ei_by_6m": ("enrolled_ei_by_6m", "identified_hearing_loss"),
}
OUT_COLUMNS = KEY_COLUMNS + COUNT_COLUMNS + list(RATES)


def percent(numerator: str, denominator: str) -> str:
    """100 * numerator / denominator as text with two decimals, or '' when it cannot be computed.

    Blank numerator or blank denominator: the source gave no value, so no rate. Zero denominator: no rate (not 0%).
    """
    if numerator.strip() == "" or denominator.strip() == "":
        return ""
    den = int(denominator)
    if den == 0:
        return ""
    return f"{100 * int(numerator) / den:.2f}"


def build(tidy_csv: Path = TIDY_CSV, out_csv: Path = OUT_CSV) -> int:
    """Write the dashboard file; return the number of rows written."""
    with Path(tidy_csv).open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in KEY_COLUMNS + COUNT_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise SystemExit(f"{tidy_csv} is missing columns: {missing}")
        rows = list(reader)
    out_rows = []
    for row in rows:
        out = {c: row[c] for c in KEY_COLUMNS + COUNT_COLUMNS}
        for rate, (num, den) in RATES.items():
            out[rate] = percent(row[num], row[den])
        out_rows.append(out)
    Path(out_csv).parent.mkdir(parents=True, exist_ok=True)
    with Path(out_csv).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUT_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(out_rows)
    return len(out_rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the Tableau-ready HSFS file with rate columns.")
    ap.add_argument("--tidy", type=Path, default=TIDY_CSV)
    ap.add_argument("--out", type=Path, default=OUT_CSV)
    args = ap.parse_args(argv)
    n = build(args.tidy, args.out)
    print(f"wrote {n} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
