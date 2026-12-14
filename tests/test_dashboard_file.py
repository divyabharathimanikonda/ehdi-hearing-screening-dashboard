"""Tests for src/build_dashboard_file.py and data/processed/hsfs_dashboard_ready.csv.

REAL public CDC HSFS aggregate data (not synthetic). Run from the repository root:

    python -m unittest discover -s tests -v        (or: python -m pytest)
"""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import build_dashboard_file as bdf  # noqa: E402

RATE_COLUMNS = list(bdf.RATES)


def read(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class DashboardFileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tidy = read(bdf.TIDY_CSV)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out_path = Path(cls.tmp.name) / "hsfs_dashboard_ready.csv"
        bdf.build(bdf.TIDY_CSV, cls.out_path)          # fresh build in a temp folder
        cls.rows = read(cls.out_path)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def row(self, jurisdiction, year):
        matches = [r for r in self.rows if r["jurisdiction"] == jurisdiction and r["year"] == str(year)]
        self.assertEqual(len(matches), 1, f"{jurisdiction} {year}")
        return matches[0]

    # ----- structure -----------------------------------------------------------------------------------
    def test_columns_and_order(self):
        with self.out_path.open(encoding="utf-8") as fh:
            header = fh.readline().strip().split(",")
        self.assertEqual(header[:2], ["jurisdiction", "year"])
        self.assertEqual(header[-3:], ["pct_screened_by_1m", "pct_diagnosed_by_3m", "pct_enrolled_ei_by_6m"])
        self.assertEqual(len(header), 2 + 12 + 3)

    def test_one_row_per_jurisdiction_and_year_same_as_tidy(self):
        keys = [(r["jurisdiction"], r["year"]) for r in self.rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys, [(r["jurisdiction"], r["year"]) for r in self.tidy])
        self.assertEqual(len(self.rows), 167)

    def test_count_columns_are_copied_unchanged(self):
        for tidy_row, out_row in zip(self.tidy, self.rows):
            for column in bdf.COUNT_COLUMNS:
                self.assertEqual(out_row[column], tidy_row[column], (tidy_row["jurisdiction"], tidy_row["year"], column))

    def test_committed_file_is_up_to_date(self):
        # the file in git must be exactly what the script produces from the tidy table
        self.assertEqual(bdf.OUT_CSV.read_bytes(), self.out_path.read_bytes())

    # ----- rates ---------------------------------------------------------------------------------------
    def test_every_rate_is_between_0_and_100(self):
        checked = 0
        for r in self.rows:
            for column in RATE_COLUMNS:
                if r[column] != "":
                    checked += 1
                    self.assertTrue(0 <= float(r[column]) <= 100, (r["jurisdiction"], r["year"], column, r[column]))
        self.assertGreater(checked, 400)   # 167 rows x 3 rates, minus the blanks

    def test_rate_is_blank_exactly_when_it_cannot_be_computed(self):
        for out_row, tidy_row in zip(self.rows, self.tidy):
            for rate, (num, den) in bdf.RATES.items():
                computable = tidy_row[num] != "" and tidy_row[den] != "" and int(tidy_row[den]) != 0
                self.assertEqual(out_row[rate] != "", computable, (tidy_row["jurisdiction"], tidy_row["year"], rate))

    def test_rates_use_the_numerators_and_denominators_in_definitions_md(self):
        self.assertEqual(bdf.RATES, {
            "pct_screened_by_1m": ("screened_by_1m", "occurrent_births"),
            "pct_diagnosed_by_3m": ("diagnosed_by_3m", "did_not_pass"),
            "pct_enrolled_ei_by_6m": ("enrolled_ei_by_6m", "identified_hearing_loss"),
        })
        for out_row, tidy_row in zip(self.rows, self.tidy):
            for rate, (num, den) in bdf.RATES.items():
                if out_row[rate] != "":
                    self.assertAlmostEqual(float(out_row[rate]), 100 * int(tidy_row[num]) / int(tidy_row[den]), delta=0.005 + 1e-9)

    def test_blank_stays_blank_and_zero_denominator_is_not_a_zero_rate(self):
        self.assertEqual(bdf.percent("", "100"), "")        # numerator blank
        self.assertEqual(bdf.percent("5", ""), "")          # denominator blank
        self.assertEqual(bdf.percent("0", "0"), "")         # denominator zero
        self.assertEqual(bdf.percent("0", "7"), "0.00")     # a real 0%
        self.assertEqual(bdf.percent("7", "7"), "100.00")

    # ----- three rows checked by hand ------------------------------------------------------------------
    # Raw counts are the values printed in the CDC tables (as in hsfs_state_tidy.csv); the percentages were worked out by hand.
    def test_hand_check_1_california_2022_ordinary_row(self):
        # births 413,726; screened by 1 month 403,279  ->  403,279 / 413,726 = 0.97475  -> 97.47
        # did not pass 2,878; diagnosed by 3 months 1,060 -> 1,060 / 2,878   = 0.36831  -> 36.83
        # D/HH 923; enrolled in EI by 6 months 616        ->   616 / 923     = 0.66739  -> 66.74
        r = self.row("California", 2022)
        self.assertEqual((r["occurrent_births"], r["screened_by_1m"]), ("413726", "403279"))
        self.assertEqual((r["did_not_pass"], r["diagnosed_by_3m"]), ("2878", "1060"))
        self.assertEqual((r["identified_hearing_loss"], r["enrolled_ei_by_6m"]), ("923", "616"))
        self.assertEqual((r["pct_screened_by_1m"], r["pct_diagnosed_by_3m"], r["pct_enrolled_ei_by_6m"]),
                         ("97.47", "36.83", "66.74"))

    def test_hand_check_2_american_samoa_2020_zero_denominator(self):
        # births 733; screened by 1 month 712 -> 712 / 733: 733 x 0.97 = 711.01, the remaining 0.99 / 733 = 0.00135
        #   so 0.97135 -> 97.14
        # did not pass 7; diagnosed by 3 months 0 -> 0 / 7 = 0 -> 0.00 (a real zero, kept)
        # hearing loss 0; enrolled by 6 months 0  -> 0 / 0: no rate, left blank (not 0%)
        r = self.row("American Samoa", 2020)
        self.assertEqual((r["occurrent_births"], r["screened_by_1m"]), ("733", "712"))
        self.assertEqual((r["did_not_pass"], r["diagnosed_by_3m"]), ("7", "0"))
        self.assertEqual((r["identified_hearing_loss"], r["enrolled_ei_by_6m"]), ("0", "0"))
        self.assertEqual(r["pct_screened_by_1m"], "97.14")
        self.assertEqual(r["pct_diagnosed_by_3m"], "0.00")
        self.assertEqual(r["pct_enrolled_ei_by_6m"], "")

    def test_hand_check_3_palau_2022_blank_denominators(self):
        # births 157; screened by 1 month 139 -> 139 / 157 = 0.88535 -> 88.54
        # Palau is not in CDC's diagnosis or early intervention tables for 2022: those counts are blank, so no rates
        r = self.row("Palau", 2022)
        self.assertEqual((r["occurrent_births"], r["screened_by_1m"]), ("157", "139"))
        self.assertEqual((r["did_not_pass"], r["diagnosed_by_3m"], r["identified_hearing_loss"], r["enrolled_ei_by_6m"]),
                         ("", "", "", ""))
        self.assertEqual(r["pct_screened_by_1m"], "88.54")
        self.assertEqual(r["pct_diagnosed_by_3m"], "")
        self.assertEqual(r["pct_enrolled_ei_by_6m"], "")

    def test_south_carolina_2020_blank_numerator_gives_blank_rate(self):
        # CDC shows "n/a" for SC 2020 screened before 1 month, so the rate is blank, not estimated
        r = self.row("South Carolina", 2020)
        self.assertEqual(r["screened_by_1m"], "")
        self.assertEqual(r["pct_screened_by_1m"], "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
