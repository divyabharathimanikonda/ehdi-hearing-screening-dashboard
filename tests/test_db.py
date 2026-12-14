"""Tests for src/load_db.py (staging and clean tables in DuckDB).

The infant-level data is SYNTHETIC (random, not real). The tests generate a small synthetic data set and build the
database in temporary folders, so they never touch data/ehdi.duckdb or data/synthetic/.

Run from the repository root:  python -m unittest discover -s tests -v   (or: python -m pytest)
"""
import contextlib
import csv
import io
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import generate_synthetic as gs  # noqa: E402
import load_db  # noqa: E402

N = 5000
N_PER_ERROR = 7
TIDY_CSV = ROOT / "data" / "processed" / "hsfs_state_tidy.csv"


def csv_rows(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class DbTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.syn = tmp / "synthetic"
        args = ["--n", str(N), "--out-dir", str(cls.syn), "--notes-path", "none"]
        for name in gs.ERROR_TYPES:
            args += [f"--n-{name.replace('_', '-')}", str(N_PER_ERROR)]
        with contextlib.redirect_stdout(io.StringIO()):
            gs.main(args)
        cls.db_path = tmp / "ehdi.duckdb"
        cls.counts = load_db.build(cls.db_path, cls.syn, TIDY_CSV)
        cls.con = duckdb.connect(str(cls.db_path), read_only=True)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def q(self, sql):
        return self.con.execute(sql).fetchall()


class RowCountTests(DbTestCase):
    def test_staging_row_counts_equal_csv_row_counts(self):
        for table, csv_name in load_db.STAGING_CSV.items():
            with self.subTest(table=table):
                expected = len(csv_rows(self.syn / csv_name))
                self.assertGreater(expected, 0)
                self.assertEqual(self.counts[table], expected)
                self.assertEqual(self.q(f"SELECT count(*) FROM {table}")[0][0], expected)

    def test_hsfs_state_row_count_equals_tidy_csv(self):
        expected = len(csv_rows(TIDY_CSV))
        self.assertEqual(expected, 167)
        self.assertEqual(self.q("SELECT count(*) FROM hsfs_state")[0][0], expected)

    def test_seeded_errors_row_count_equals_csv_and_requested_errors(self):
        expected = len(csv_rows(self.syn / load_db.ANSWER_KEY_CSV))
        self.assertEqual(expected, N_PER_ERROR * len(gs.ERROR_TYPES))
        self.assertEqual(self.counts["seeded_errors"], expected)
        self.assertEqual(self.q('SELECT "table" FROM seeded_errors LIMIT 1') != [], True)  # the CSV's column name is kept

    def test_seeded_errors_table_carries_the_answer_key_warning(self):
        comment = self.q("SELECT comment FROM duckdb_tables() WHERE table_name = 'seeded_errors'")[0][0]
        self.assertIn("ANSWER KEY", comment)
        self.assertIn("Never use inside rules", comment)

    def test_clean_tables_have_the_same_row_counts_as_staging(self):
        # this step copies and types rows; it must not drop, add or merge any
        pairs = {"infants": "stg_infants", "screenings": "stg_screenings", "diagnoses": "stg_diagnoses",
                 "ei_enrollment": "stg_ei", "followup_status": "stg_followup"}
        for clean, staging in pairs.items():
            with self.subTest(table=clean):
                self.assertEqual(self.counts[clean], self.counts[staging])

    def test_every_table_is_reported(self):
        self.assertEqual(set(self.counts), set(load_db.ALL_TABLES))


class StagingIsUntouchedTests(DbTestCase):
    def test_staging_has_no_constraints(self):
        for table in load_db.STAGING_TABLES:
            with self.subTest(table=table):
                n = self.q(f"SELECT count(*) FROM duckdb_constraints() WHERE table_name = '{table}'")[0][0]
                self.assertEqual(n, 0)

    def test_staging_columns_are_all_text(self):
        rows = self.q("SELECT table_name, data_type FROM information_schema.columns WHERE table_name LIKE 'stg\\_%' ESCAPE '\\'")
        self.assertGreater(len(rows), 0)
        self.assertEqual({t for _, t in rows}, {"VARCHAR"})

    def test_duplicate_infant_rows_survive(self):
        dup = self.q("SELECT count(*) FROM (SELECT infant_id FROM stg_infants GROUP BY infant_id HAVING count(*) > 1)")[0][0]
        self.assertEqual(dup, N_PER_ERROR)
        self.assertEqual(self.q("SELECT count(*) FROM stg_infants")[0][0], N + N_PER_ERROR)

    def test_blank_dates_and_invalid_codes_survive(self):
        self.assertEqual(self.q("SELECT count(*) FROM stg_screenings WHERE screen_date IS NULL")[0][0], N_PER_ERROR)
        bad = self.q("SELECT count(*) FROM stg_screenings WHERE result NOT IN ('PASS','REFER')")[0][0]
        self.assertEqual(bad, N_PER_ERROR)

    def test_staging_equals_csv_contents(self):
        # same values, not just same counts
        for table, csv_name in load_db.STAGING_CSV.items():
            with self.subTest(table=table):
                rows = csv_rows(self.syn / csv_name)
                cols = list(rows[0].keys())
                from_csv = Counter(tuple(r[c] or None for c in cols) for r in rows)
                from_db = Counter(self.q(f"SELECT {', '.join(cols)} FROM {table}"))
                self.assertEqual(from_db, from_csv)


class CleanTablesTests(DbTestCase):
    def test_types(self):
        expected = {
            ("infants", "birth_date"): "DATE", ("screenings", "screen_date"): "DATE",
            ("screenings", "attempt_no"): "INTEGER", ("diagnoses", "diagnosis_date"): "DATE",
            ("diagnoses", "hearing_loss_flag"): "INTEGER", ("ei_enrollment", "enroll_date"): "DATE",
            ("hsfs_state", "year"): "INTEGER", ("hsfs_state", "screened_by_1m"): "BIGINT",
        }
        for (table, column), kind in expected.items():
            with self.subTest(table=table, column=column):
                got = self.q(f"SELECT data_type FROM information_schema.columns "
                             f"WHERE table_name='{table}' AND column_name='{column}'")
                self.assertEqual(got, [(kind,)])

    def test_keys_that_exist(self):
        pk = dict(self.q("SELECT table_name, constraint_column_names FROM duckdb_constraints() "
                         "WHERE constraint_type = 'PRIMARY KEY'"))
        self.assertEqual(pk["screenings"], ["infant_id", "attempt_no"])
        self.assertEqual(pk["diagnoses"], ["infant_id"])
        self.assertEqual(pk["ei_enrollment"], ["infant_id"])
        self.assertEqual(pk["followup_status"], ["infant_id"])
        self.assertEqual(pk["hsfs_state"], ["jurisdiction", "year"])
        fks = self.q("SELECT table_name, constraint_column_names FROM duckdb_constraints() "
                     "WHERE constraint_type = 'FOREIGN KEY'")
        self.assertEqual(fks, [("ei_enrollment", ["infant_id"])])

    def test_keys_left_out_because_the_data_breaks_them(self):
        constraints = self.q("SELECT table_name, constraint_type FROM duckdb_constraints()")
        # infants has no primary key (duplicate_infant), and nothing references infants
        self.assertNotIn(("infants", "PRIMARY KEY"), constraints)
        self.assertNotIn(("infants", "UNIQUE"), constraints)
        for table in ("screenings", "diagnoses", "followup_status"):
            self.assertNotIn((table, "FOREIGN KEY"), constraints)
        # no CHECK on result codes (invalid_result_code) and screen_date stays nullable (missing_screen_date)
        checks = " ".join(r[0] for r in self.q("SELECT constraint_text FROM duckdb_constraints() "
                                                "WHERE constraint_type = 'CHECK'"))
        self.assertNotIn("PASS", checks)
        nullable = self.q("SELECT is_nullable FROM information_schema.columns "
                          "WHERE table_name='screenings' AND column_name='screen_date'")
        self.assertEqual(nullable, [("YES",)])

    def test_no_errors_were_fixed(self):
        self.assertEqual(self.q("SELECT count(*) FROM (SELECT infant_id FROM infants GROUP BY infant_id "
                                "HAVING count(*) > 1)")[0][0], N_PER_ERROR)
        self.assertEqual(self.q("SELECT count(*) FROM screenings WHERE screen_date IS NULL")[0][0], N_PER_ERROR)
        self.assertEqual(self.q("SELECT count(*) FROM screenings WHERE result NOT IN ('PASS','REFER')")[0][0], N_PER_ERROR)
        self.assertEqual(self.q("SELECT count(*) FROM screenings s JOIN (SELECT DISTINCT infant_id, birth_date FROM infants) i "
                                "USING (infant_id) WHERE s.screen_date < i.birth_date")[0][0], N_PER_ERROR)
        self.assertGreaterEqual(self.q("SELECT count(*) FROM screenings WHERE screen_date > DATE '2023-12-31'")[0][0], 1)

    def test_clean_values_equal_staging_values(self):
        same = self.q("SELECT count(*) FROM stg_screenings s JOIN screenings c "
                      "ON s.infant_id = c.infant_id AND CAST(s.attempt_no AS INTEGER) = c.attempt_no "
                      "WHERE s.result = c.result AND s.screen_date IS NOT DISTINCT FROM CAST(c.screen_date AS VARCHAR)")[0][0]
        self.assertEqual(same, self.counts["stg_screenings"])

    def test_hsfs_state_blanks_stay_null(self):
        # South Carolina 2020 screened_by_1m is blank in the source ("n/a") and must not be filled in
        row = self.q("SELECT screened_by_1m FROM hsfs_state WHERE jurisdiction = 'South Carolina' AND year = 2020")
        self.assertEqual(row, [(None,)])
        self.assertEqual(self.q("SELECT sum(occurrent_births) FROM hsfs_state WHERE year = 2022")[0][0],
                         sum(int(r["occurrent_births"]) for r in csv_rows(TIDY_CSV) if r["year"] == "2022" and r["occurrent_births"]))


class BuildBehaviourTests(unittest.TestCase):
    def test_missing_synthetic_data_gives_a_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as ctx:
                load_db.build(Path(tmp) / "x.duckdb", Path(tmp) / "nothing_here", TIDY_CSV)
            self.assertIn("generate_synthetic", str(ctx.exception))

    def test_rebuilding_replaces_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            syn = Path(tmp) / "syn"
            with contextlib.redirect_stdout(io.StringIO()):
                gs.main(["--n", "1000", "--out-dir", str(syn), "--notes-path", "none"])
            db = Path(tmp) / "a.duckdb"
            first = load_db.build(db, syn, TIDY_CSV)
            second = load_db.build(db, syn, TIDY_CSV)
            self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main(verbosity=2)
