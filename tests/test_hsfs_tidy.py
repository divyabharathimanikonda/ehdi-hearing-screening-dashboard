"""Checks on data/processed/hsfs_state_tidy.csv.

Run from the repository root, after `python src/build_hsfs_tidy.py`:

    python -m unittest discover -s tests -v

(pytest also works if installed.)

National totals: CDC prints a "Totals" row under every jurisdiction table and a
national summary page (page 01, "Summary of National CDC EHDI Data") for each year.
Both are inside data/raw/hsfs_<year>/. The tests compare the sum over jurisdictions
with each of them.

TOLERANCE is the allowed relative difference between our sum and the national total.
It was fixed at 0.1% before the tests were first run and must not be raised to make a
test pass. Counts are integers, so any gap larger than 0.1% means rows are missing,
double counted, or CDC's own total does not equal the sum of its rows.
"""
import csv
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import build_hsfs_tidy as build  # noqa: E402

TOLERANCE = 0.001  # 0.1% of the national total

COUNT_COLUMNS = [c for c in build.FIELDS]

# National summary page (01-data-summary.html): label regex -> tidy column.
# The count is the "n = ..." in the value cell, except births, which is the value itself.
SUMMARY_LABELS = {
    "occurrent_births": r"^total occurrent births",
    "screened": r"^percent screened( \(among births\))?$",
    "screened_by_1m": r"^percent screened before 1 month of age",
    "diagnosed": r"^percent diagnosed$",
    "diagnosed_by_3m": r"^percent diagnosed \(.*before 3 months of age",
    "identified_hearing_loss": r"^percent (with permanent hearing loss|confirmed deaf or hard of hearing)",
    "enrolled_ei": r"^percent enrolled in ei \(part c & non-part c\)",
    "enrolled_ei_by_6m": r"^percent enrolled in ei before 6 months of age",
    "lfu_ltd_diagnosis": r"^(overall )?percent loss to follow-up.*for diagnosis",
    "lfu_ltd_ei": r"^(overall )?percent loss to follow-up.*for ei",
}
# did_not_pass is not compared with page 01: the summary reports 62,508 not passing the screen,
# while this column follows CDC's diagnosis denominator (62,508 + 2,620 sent straight to diagnosis).
# lfu_ltd_screening is not on page 01 (it gives all no-documented-screening cases, not LFU/LTD only).


# Known mismatches caused by CDC's own 2020 tables (see README, "Data cleaning notes").
# Each is pinned to the exact difference (ours minus CDC national total). The test still
# fails if the difference changes, or if it drops inside TOLERANCE (then remove the entry).
# The tolerance itself is unchanged.
KNOWN_ISSUES = {
    (2020, "screened_by_1m"): (
        -49551,
        "CDC's total is built from the pass and not-pass components. South Carolina's printed total is "
        "'n/a' (components 48,880 + 869 = 49,749) and Maine's printed total (10,939) is 198 higher than "
        "its components (10,434 + 307). -49,749 + 198 = -49,551.",
    ),
    (2020, "enrolled_ei_by_6m"): (
        -3,
        "Delaware prints 0 in 'Total Enrolled in EI before 6 Months (Part C and Non-Part C)' but 3 in its "
        "Part C before 6 months column. CDC's national total (2,810) counts the 3.",
    ),
}


def load_tidy():
    path = build.TIDY_CSV
    if not path.exists():
        raise unittest.SkipTest(f"{path} not found; run python src/build_hsfs_tidy.py first")
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def summary_values(year):
    """Parse the national summary page into {tidy column: count}."""
    files = sorted((build.RAW_DIR / f"hsfs_{year}").glob("01-*.html"))
    assert len(files) == 1, f"expected one 01-*.html for {year}"
    out = {}
    for table in build.parse_tables(files[0]):
        for row in table:
            if len(row) != 2:
                continue
            label = re.sub(r"\s+", " ", row[0][1].lower()).strip()
            value = row[1][1]
            for column, pattern in SUMMARY_LABELS.items():
                if re.search(pattern, label):
                    if column == "occurrent_births":
                        out[column] = int(value.replace(",", ""))
                    else:
                        m = re.search(r"\(n\s*=\s*([\d,]+)\)", value)
                        if m:
                            out[column] = int(m.group(1).replace(",", ""))
    return out


class TidyTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_tidy()

    def test_columns_and_years(self):
        self.assertEqual(list(self.rows[0].keys()), build.TIDY_COLUMNS)
        self.assertEqual({int(r["year"]) for r in self.rows}, set(build.YEARS))

    def test_no_duplicate_jurisdiction_year(self):
        keys = [(r["jurisdiction"], r["year"]) for r in self.rows]
        dupes = sorted({k for k in keys if keys.count(k) > 1})
        self.assertEqual(dupes, [], f"duplicate jurisdiction-year rows: {dupes}")

    def test_no_totals_row_leaked_into_table(self):
        names = {r["jurisdiction"].lower() for r in self.rows}
        self.assertFalse(names & {"total", "totals", ""})

    def test_no_negative_counts(self):
        bad = []
        for r in self.rows:
            for col in COUNT_COLUMNS:
                if r[col] != "":
                    value = int(r[col])  # raises if a non-integer slipped in
                    if value < 0:
                        bad.append((r["jurisdiction"], r["year"], col, value))
        self.assertEqual(bad, [])

    def test_screened_by_1m_le_screened_le_births(self):
        bad = []
        for r in self.rows:
            births, screened, by_1m = (r[c] for c in ("occurrent_births", "screened", "screened_by_1m"))
            if screened != "" and births != "" and int(screened) > int(births):
                bad.append((r["jurisdiction"], r["year"], f"screened {screened} > births {births}"))
            if by_1m != "" and screened != "" and int(by_1m) > int(screened):
                bad.append((r["jurisdiction"], r["year"], f"screened_by_1m {by_1m} > screened {screened}"))
        self.assertEqual(bad, [], "ordering violations in the source data")


class NationalTotalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = load_tidy()

    def column_sum(self, year, column):
        values = [int(r[column]) for r in self.rows if int(r["year"]) == year and r[column] != ""]
        return sum(values), len(values)

    def assert_close(self, ours, expected, what, key=None):
        if key in KNOWN_ISSUES:
            known_diff, why = KNOWN_ISSUES[key]
            self.assertEqual(
                ours - expected, known_diff,
                f"KNOWN ISSUE {key} changed: difference is now {ours - expected:+,}, expected {known_diff:+,}. {why}")
            self.assertGreater(
                abs(known_diff), expected * TOLERANCE,
                f"KNOWN ISSUE {key} is now inside the tolerance; remove it from KNOWN_ISSUES")
            return
        allowed = expected * TOLERANCE
        self.assertLessEqual(
            abs(ours - expected), allowed,
            f"{what}: sum over jurisdictions {ours:,} vs national total {expected:,} "
            f"(difference {ours - expected:+,}; allowed +/-{allowed:,.0f} = {TOLERANCE:.1%})")

    def test_sum_matches_totals_row_of_source_table(self):
        for year in build.YEARS:
            pages = build.load_pages(year)
            for column in COUNT_COLUMNS:
                with self.subTest(year=year, column=column):
                    expected = build.national_total(pages, column)
                    self.assertIsNotNone(expected, "no Totals row value found in the source table")
                    ours, _ = self.column_sum(year, column)
                    self.assert_close(ours, expected, f"{year} {column} vs Totals row", (year, column))

    def test_sum_matches_national_summary_page(self):
        for year in build.YEARS:
            summary = summary_values(year)
            for column in SUMMARY_LABELS:
                with self.subTest(year=year, column=column):
                    self.assertIn(column, summary, "value not found on the national summary page")
                    ours, _ = self.column_sum(year, column)
                    self.assert_close(ours, summary[column], f"{year} {column} vs summary page 01", (year, column))


if __name__ == "__main__":
    unittest.main(verbosity=2)
