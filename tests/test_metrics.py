"""Tests for sql/03_metrics.sql (the 1-3-6 metric views). ALL DATA HERE IS SYNTHETIC / MADE UP.

Part 1 builds a tiny database of 13 invented infants where every answer is known by hand, and asserts the numerators and
denominators the views must return. Part 2 cross-checks the views against an independent Python calculation on a small
generated data set. Part 3 checks that the answer key (seeded_errors) is never used by the metrics.

Run from the repository root:  python -m unittest discover -s tests -v   (or: python -m pytest)
"""
import contextlib
import csv
import io
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import generate_synthetic as gs  # noqa: E402
import load_db  # noqa: E402

TIDY_CSV = ROOT / "data" / "processed" / "hsfs_state_tidy.csv"
SQL_02 = (ROOT / "sql" / "02_create_clean.sql").read_text(encoding="utf-8").replace("{{HSFS_CSV}}", load_db.sql_path(TIDY_CSV))
SQL_03 = (ROOT / "sql" / "03_metrics.sql").read_text(encoding="utf-8")
EXTRACT = date(2023, 12, 31)


def iso(d):
    return d.isoformat() if d else None


def build_db(infants, screenings, diagnoses=(), ei=()):
    """In-memory database. Rows are text like the staging tables. Runs the real 02 and 03 SQL files."""
    con = duckdb.connect()
    con.execute("CREATE TABLE stg_infants (infant_id VARCHAR, birth_date VARCHAR, hospital_id VARCHAR)")
    con.execute("CREATE TABLE stg_screenings (infant_id VARCHAR, screen_date VARCHAR, result VARCHAR, attempt_no VARCHAR)")
    con.execute("CREATE TABLE stg_diagnoses (infant_id VARCHAR, diagnosis_date VARCHAR, hearing_loss_flag VARCHAR)")
    con.execute("CREATE TABLE stg_ei (infant_id VARCHAR, enroll_date VARCHAR)")
    con.execute("CREATE TABLE stg_followup (infant_id VARCHAR, status VARCHAR)")
    for table, rows in (("stg_infants", infants), ("stg_screenings", screenings), ("stg_diagnoses", diagnoses), ("stg_ei", ei)):
        for r in rows:
            con.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(r))})", [None if v is None else str(v) for v in r])
    con.execute(SQL_02)
    con.execute(SQL_03)
    return con


# ---------------------------------------------------------------------------------------------------------------
# Part 1: the hand-built database. b = birth date; "day n" = b + n days.
#
# id   hospital  born        story
# I01  H1        2022-03-01  one screen on day 30, PASS                       -> screened by 1 month (exactly at the cutoff)
# I02  H1        2022-03-01  one screen on day 31, PASS                       -> screened, but NOT by 1 month
# I03  H1        2022-03-01  day 1 REFER, then day 20 PASS                    -> final screen is the PASS: by 1 month, not "not pass"
# I04  H2        2022-03-01  no screen at all                                 -> a birth only
# I05  H2        2022-03-01  REFER day 2; diagnosed day 90, hearing loss; EI day 180  -> both cutoffs exactly met
# I06  H2        2022-03-01  REFER day 3; diagnosed day 91, hearing loss; EI day 181  -> both cutoffs missed by one day
# I07  H2        2022-03-01  REFER day 5; never diagnosed                     -> in the 3 month denominator only
# I08  H3        2022-03-01  REFER day 4; diagnosed day 30, NO hearing loss   -> counts as diagnosed (typical hearing counts)
# I09  H3        2022-03-01  REFER day 6; diagnosed day 60, hearing loss; no EI
# I10  H3        2023-12-01  REFER day 2; diagnosed day 20, hearing loss; EI day 25. Born 30 days before the extract date:
#                            neither the 3 nor the 6 month window is complete -> left out of both denominators
# I11  H3        2023-08-15  REFER day 3; diagnosed day 40, hearing loss; no EI. 3 month window complete, 6 month not
# I12  H3        2023-10-02  REFER day 4; diagnosed day 10, no hearing loss. Exactly 90 days old on the extract date: the
#                            3 month window is complete (boundary is inclusive)
# I13  H1+H2     2022-03-01  duplicate infant (two hospitals); screen day 10 PASS
# ---------------------------------------------------------------------------------------------------------------
B = date(2022, 3, 1)


def day(birth, n):
    return birth + timedelta(days=n)


B10, B11, B12 = date(2023, 12, 1), date(2023, 8, 15), date(2023, 10, 2)
INFANTS = [
    ("I01", B, "H1"), ("I02", B, "H1"), ("I03", B, "H1"), ("I04", B, "H2"), ("I05", B, "H2"), ("I06", B, "H2"),
    ("I07", B, "H2"), ("I08", B, "H3"), ("I09", B, "H3"), ("I10", B10, "H3"), ("I11", B11, "H3"), ("I12", B12, "H3"),
    ("I13", B, "H1"), ("I13", B, "H2"),
]
SCREENINGS = [
    ("I01", day(B, 30), "PASS", 1),
    ("I02", day(B, 31), "PASS", 1),
    ("I03", day(B, 1), "REFER", 1), ("I03", day(B, 20), "PASS", 2),
    ("I05", day(B, 2), "REFER", 1),
    ("I06", day(B, 3), "REFER", 1),
    ("I07", day(B, 5), "REFER", 1),
    ("I08", day(B, 4), "REFER", 1),
    ("I09", day(B, 6), "REFER", 1),
    ("I10", day(B10, 2), "REFER", 1),
    ("I11", day(B11, 3), "REFER", 1),
    ("I12", day(B12, 4), "REFER", 1),
    ("I13", day(B, 10), "PASS", 1),
]
DIAGNOSES = [
    ("I05", day(B, 90), 1), ("I06", day(B, 91), 1), ("I08", day(B, 30), 0), ("I09", day(B, 60), 1),
    ("I10", day(B10, 20), 1), ("I11", day(B11, 40), 1), ("I12", day(B12, 10), 0),
]
EI = [("I05", day(B, 180)), ("I06", day(B, 181)), ("I10", day(B10, 25))]


class HandBuiltDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # the story in the table above depends on these dates
        assert (EXTRACT - B12).days == 90 and (EXTRACT - B10).days == 30
        assert (EXTRACT - B11).days > 90 and (EXTRACT - B11).days < 180
        assert (EXTRACT - B).days > 180
        cls.con = build_db(INFANTS, SCREENINGS, DIAGNOSES, EI)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def one(self, sql):
        return self.con.execute(sql).fetchone()

    def by(self, view, key):
        """{first column value: {column: value}} for a by-hospital or by-month view (`key` names that first column)."""
        cols =[c[0] for c in self.con.execute(f"SELECT * FROM {view} LIMIT 0").description]
        rows = self.con.execute(f"SELECT * FROM {view}").fetchall()
        return {r[0]: dict(zip(cols, r)) for r in rows}

    # ----- helper views --------------------------------------------------------------------------------------
    def test_final_screen_is_the_most_recent_one(self):
        rows = dict((r[0], r[1:]) for r in self.con.execute("SELECT infant_id, result, attempt_no FROM final_screen").fetchall())
        self.assertEqual(rows["I03"], ("PASS", 2))      # the REFER on attempt 1 is not the final screen
        self.assertEqual(rows["I01"], ("PASS", 1))
        self.assertNotIn("I04", rows)                    # no screen at all
        self.assertEqual(len(rows), 12)                  # 13 infants, one without a screen
        self.assertEqual(self.one("SELECT count(*) - count(DISTINCT infant_id) FROM final_screen")[0], 0)

    def test_one_row_per_distinct_infant(self):
        self.assertEqual(self.one("SELECT count(*) FROM infants")[0], 14)       # I13 is in infants twice
        self.assertEqual(self.one("SELECT count(*), count(DISTINCT infant_id) FROM infant_flags"), (13, 13))
        self.assertEqual(self.one("SELECT n_infant_rows, hospital_id FROM infant_base WHERE infant_id = 'I13'"), (2, None))

    def test_extract_date_matches_the_generator(self):
        self.assertEqual(self.one("SELECT extract_date FROM metric_params")[0], EXTRACT)
        self.assertEqual(str(gs.EXTRACT_DATE), EXTRACT.isoformat())

    # ----- overall -------------------------------------------------------------------------------------------
    def test_overall_screened_by_1_month(self):
        row = self.one("SELECT numerator, denominator, denominator_screened, small_number, small_number_screened "
                       "FROM metric_screened_1m")
        # numerator: I01 (day 30), I03 (final day 20), I05 to I09, I10, I11, I12, I13 = 11. Not: I02 (day 31), I04 (no screen)
        # denominator (births) 13 distinct infants; denominator_screened 12 (everyone but I04)
        self.assertEqual(row, (11, 13, 12, None, None))
        rate = self.one("SELECT rate_pct, rate_screened_pct FROM metric_screened_1m")
        self.assertAlmostEqual(rate[0], 100 * 11 / 13)
        self.assertAlmostEqual(rate[1], 100 * 11 / 12)

    def test_day_30_counts_and_day_31_does_not(self):
        flags = dict(self.con.execute("SELECT infant_id, screened_by_1m FROM infant_flags").fetchall())
        self.assertTrue(flags["I01"])
        self.assertFalse(flags["I02"])
        self.assertFalse(flags["I04"])

    def test_overall_diagnosed_by_3_months(self):
        # denominator: final REFER with a complete window = I05, I06, I07, I08, I09, I11, I12 (7). I10 is left out (window),
        #   I03 is left out (its final screen is a PASS).
        # numerator: I05 (day 90), I08 (day 30, typical hearing counts), I09, I11, I12 = 5. Not: I06 (day 91), I07 (never)
        row = self.one("SELECT numerator, denominator, small_number, excluded_window_incomplete FROM metric_diagnosed_3m")
        self.assertEqual(row, (5, 7, "small number", 1))

    def test_diagnosis_exactly_at_the_cutoff(self):
        flags = dict(self.con.execute("SELECT infant_id, diagnosed_by_3m FROM infant_flags").fetchall())
        self.assertTrue(flags["I05"])       # day 90
        self.assertFalse(flags["I06"])      # day 91
        self.assertFalse(flags["I07"])      # never diagnosed

    def test_window_boundary_is_inclusive(self):
        flags = dict(self.con.execute("SELECT infant_id, window_3m_complete FROM infant_flags").fetchall())
        self.assertTrue(flags["I12"])       # exactly 90 days old on the extract date
        self.assertFalse(flags["I10"])      # 30 days old
        self.assertTrue(flags["I11"])

    def test_overall_enrolled_by_6_months(self):
        # denominator: hearing loss with a complete 6 month window = I05, I06, I09 (3). Left out: I10 and I11 (window).
        #   I08 and I12 have no hearing loss.
        # numerator: I05 (day 180). Not: I06 (day 181), I09 (never enrolled)
        row = self.one("SELECT numerator, denominator, small_number, excluded_window_incomplete FROM metric_ei_6m")
        self.assertEqual(row, (1, 3, "small number", 2))

    def test_incomplete_window_infant_is_in_no_denominator_or_numerator(self):
        row = self.one("SELECT in_den_3m, diagnosed_by_3m, in_den_6m, enrolled_by_6m, screened_by_1m "
                       "FROM infant_flags WHERE infant_id = 'I10'")
        # I10 has a diagnosis by day 20 and EI by day 25 but is not counted for the 3 or 6 month metrics; it IS counted
        # for the 1 month metric, which has no window rule
        self.assertEqual(row, (False, False, False, False, True))

    # ----- by hospital ---------------------------------------------------------------------------------------
    def test_by_hospital_leaves_out_the_duplicate_infant(self):
        s1 = self.by("metric_screened_1m_by_hospital", "hospital_id")
        self.assertEqual(set(s1), {"H1", "H2", "H3"})
        self.assertEqual(sum(v["denominator"] for v in s1.values()), 12)   # 13 overall minus I13
        self.assertEqual(self.one("SELECT denominator FROM metric_screened_1m")[0], 13)

    def test_by_hospital_screened_by_1_month(self):
        s1 = self.by("metric_screened_1m_by_hospital", "hospital_id")
        self.assertEqual((s1["H1"]["numerator"], s1["H1"]["denominator"], s1["H1"]["denominator_screened"]), (2, 3, 3))
        self.assertEqual((s1["H2"]["numerator"], s1["H2"]["denominator"], s1["H2"]["denominator_screened"]), (3, 4, 3))
        self.assertEqual((s1["H3"]["numerator"], s1["H3"]["denominator"], s1["H3"]["denominator_screened"]), (5, 5, 5))
        for h in s1.values():
            self.assertEqual(h["small_number"], "small number")           # all denominators are under 10

    def test_by_hospital_diagnosed_by_3_months(self):
        s3 = self.by("metric_diagnosed_3m_by_hospital", "hospital_id")
        self.assertEqual((s3["H1"]["numerator"], s3["H1"]["denominator"]), (0, 0))
        self.assertIsNone(s3["H1"]["rate_pct"])                           # 0 / 0 is NULL, not an error
        self.assertEqual(s3["H1"]["small_number"], "small number")
        self.assertEqual((s3["H2"]["numerator"], s3["H2"]["denominator"]), (1, 3))
        self.assertEqual((s3["H3"]["numerator"], s3["H3"]["denominator"], s3["H3"]["excluded_window_incomplete"]), (4, 4, 1))

    def test_by_hospital_enrolled_by_6_months(self):
        s6 = self.by("metric_ei_6m_by_hospital", "hospital_id")
        self.assertEqual((s6["H1"]["numerator"], s6["H1"]["denominator"]), (0, 0))
        self.assertEqual((s6["H2"]["numerator"], s6["H2"]["denominator"]), (1, 2))
        self.assertEqual((s6["H3"]["numerator"], s6["H3"]["denominator"], s6["H3"]["excluded_window_incomplete"]), (0, 1, 2))
        for h in s6.values():
            self.assertEqual(h["small_number"], "small number")

    # ----- by month ------------------------------------------------------------------------------------------
    def test_by_month_includes_the_duplicate_infant_once(self):
        m1 = self.by("metric_screened_1m_by_month", "birth_month")
        self.assertEqual(set(m1), {date(2022, 3, 1), date(2023, 8, 1), date(2023, 10, 1), date(2023, 12, 1)})
        march = m1[date(2022, 3, 1)]
        # March 2022: I01 to I09 and I13 = 10 infants; numerator 8 (all but I02, I04); screened 9 (all but I04)
        self.assertEqual((march["numerator"], march["denominator"], march["denominator_screened"]), (8, 10, 9))
        self.assertEqual(sum(v["denominator"] for v in m1.values()), 13)
        self.assertEqual(sum(v["numerator"] for v in m1.values()), 11)

    def test_small_number_flag_boundary_is_under_10(self):
        march = self.by("metric_screened_1m_by_month", "birth_month")[date(2022, 3, 1)]
        self.assertIsNone(march["small_number"])                          # denominator 10 is not "under 10"
        self.assertEqual(march["small_number_screened"], "small number")  # denominator 9 is

    def test_by_month_diagnosed_and_enrolled(self):
        m3 = self.by("metric_diagnosed_3m_by_month", "birth_month")
        self.assertEqual((m3[date(2022, 3, 1)]["numerator"], m3[date(2022, 3, 1)]["denominator"]), (3, 5))
        self.assertEqual((m3[date(2023, 8, 1)]["numerator"], m3[date(2023, 8, 1)]["denominator"]), (1, 1))
        self.assertEqual((m3[date(2023, 10, 1)]["numerator"], m3[date(2023, 10, 1)]["denominator"]), (1, 1))
        dec3 = m3[date(2023, 12, 1)]
        self.assertEqual((dec3["numerator"], dec3["denominator"], dec3["excluded_window_incomplete"]), (0, 0, 1))
        m6 = self.by("metric_ei_6m_by_month", "birth_month")
        self.assertEqual((m6[date(2022, 3, 1)]["numerator"], m6[date(2022, 3, 1)]["denominator"]), (1, 3))
        self.assertEqual(sum(v["excluded_window_incomplete"] for v in m6.values()), 2)
        # month totals add up to the overall results
        self.assertEqual(sum(v["denominator"] for v in m3.values()), 7)
        self.assertEqual(sum(v["numerator"] for v in m3.values()), 5)
        self.assertEqual(sum(v["denominator"] for v in m6.values()), 3)


class OtherErrorBehaviourTests(unittest.TestCase):
    """The metrics do not clean anything. These pin down what a few planted errors do, as written in 03_metrics.sql."""

    @classmethod
    def setUpClass(cls):
        b = date(2022, 5, 1)
        infants = [("E1", b, "H1"), ("E2", b, "H1"), ("E3", b, "H1"), ("E4", b, "H1")]
        screenings = [
            ("E1", day(b, 3), "P", 1),             # invalid result code on the final screen
            ("E2", None, "PASS", 1),               # blank screen_date
            ("E3", day(b, -4), "PASS", 1),         # screen before birth
            ("E4", day(b, 2), "REFER", 1),
        ]
        diagnoses = [("E4", date(2024, 6, 1), 1)]  # diagnosis after the extract date
        ei = [("E4", date(2024, 7, 1))]            # enrollment after the extract date
        cls.con = build_db(infants, screenings, diagnoses, ei)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()

    def flags(self, infant):
        return self.con.execute("SELECT is_screened, screened_by_1m, is_not_pass, in_den_3m, diagnosed_by_3m, in_den_6m, "
                                "enrolled_by_6m FROM infant_flags WHERE infant_id = ?", [infant]).fetchone()

    def test_invalid_result_code_is_not_screened(self):
        self.assertEqual(self.flags("E1")[:2], (False, False))

    def test_blank_screen_date_is_screened_but_age_unknown(self):
        self.assertEqual(self.flags("E2")[:2], (True, False))

    def test_screen_before_birth_still_counts_as_by_1_month(self):
        self.assertEqual(self.flags("E3")[:2], (True, True))

    def test_dates_after_the_extract_date_never_reach_a_numerator(self):
        self.assertEqual(self.flags("E4")[2:], (True, True, False, True, False))
        row = self.con.execute("SELECT numerator, denominator FROM metric_screened_1m").fetchone()
        # numerator 2 = E3 (negative age counts) and E4. Not E1 (invalid code: not screened) and not E2 (age unknown)
        self.assertEqual(row, (2, 4))


# ---------------------------------------------------------------------------------------------------------------
# Part 2: independent check on generated data (the same rules written again in plain Python)
# ---------------------------------------------------------------------------------------------------------------
def read(path):
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def d(text):
    return date.fromisoformat(text) if text else None


def python_overall(folder):
    infants, screenings = read(folder / "infants.csv"), read(folder / "screenings.csv")
    diagnoses = {r["infant_id"]: r for r in read(folder / "diagnoses.csv")}
    ei = {r["infant_id"]: r for r in read(folder / "ei_enrollment.csv")}
    birth, rows_per = {}, {}
    for r in infants:
        birth[r["infant_id"]] = d(r["birth_date"])
        rows_per[r["infant_id"]] = rows_per.get(r["infant_id"], 0) + 1
    final = {}
    for r in screenings:
        if r["infant_id"] not in final or int(r["attempt_no"]) > int(final[r["infant_id"]]["attempt_no"]):
            final[r["infant_id"]] = r
    out = {"births": len(birth), "screened": 0, "by1m": 0, "den3": 0, "num3": 0, "den6": 0, "num6": 0}
    for i, b in birth.items():
        f = final.get(i)
        if f and f["result"] in ("PASS", "REFER"):
            out["screened"] += 1
            if d(f["screen_date"]) is not None and (d(f["screen_date"]) - b).days <= 30:
                out["by1m"] += 1
        if f and f["result"] == "REFER" and b + timedelta(days=90) <= EXTRACT:
            out["den3"] += 1
            if i in diagnoses and (d(diagnoses[i]["diagnosis_date"]) - b).days <= 90:
                out["num3"] += 1
        if i in diagnoses and diagnoses[i]["hearing_loss_flag"] == "1" and b + timedelta(days=180) <= EXTRACT:
            out["den6"] += 1
            if i in ei and (d(ei[i]["enroll_date"]) - b).days <= 180:
                out["num6"] += 1
    out["single_hospital_infants"] = sum(1 for i in birth if rows_per[i] == 1)
    return out


class GeneratedDataCrossCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.syn = Path(cls.tmp.name) / "syn"
        with contextlib.redirect_stdout(io.StringIO()):
            gs.main(["--n", "8000", "--out-dir", str(cls.syn), "--notes-path", "none"])
        cls.db = Path(cls.tmp.name) / "ehdi.duckdb"
        load_db.build(cls.db, cls.syn, TIDY_CSV)
        cls.con = duckdb.connect(str(cls.db), read_only=True)
        cls.expected = python_overall(cls.syn)

    @classmethod
    def tearDownClass(cls):
        cls.con.close()
        cls.tmp.cleanup()

    def test_overall_views_match_independent_python(self):
        e = self.expected
        self.assertEqual(self.con.execute("SELECT numerator, denominator, denominator_screened FROM metric_screened_1m").fetchone(),
                         (e["by1m"], e["births"], e["screened"]))
        self.assertEqual(self.con.execute("SELECT numerator, denominator FROM metric_diagnosed_3m").fetchone(), (e["num3"], e["den3"]))
        self.assertEqual(self.con.execute("SELECT numerator, denominator FROM metric_ei_6m").fetchone(), (e["num6"], e["den6"]))

    def test_births_are_distinct_infants_not_rows(self):
        self.assertEqual(self.expected["births"], 8000)
        self.assertEqual(self.con.execute("SELECT count(*) FROM infants").fetchone()[0], 8000 + gs.default_error_counts(8000)["duplicate_infant"])

    def test_hospital_and_month_views_add_up(self):
        e = self.expected
        self.assertEqual(self.con.execute("SELECT sum(denominator), sum(numerator) FROM metric_screened_1m_by_hospital").fetchone()[0],
                         e["single_hospital_infants"])
        self.assertEqual(self.con.execute("SELECT sum(denominator), sum(numerator) FROM metric_screened_1m_by_month").fetchone(),
                         (e["births"], e["by1m"]))
        self.assertEqual(self.con.execute("SELECT sum(denominator), sum(numerator) FROM metric_diagnosed_3m_by_month").fetchone(),
                         (e["den3"], e["num3"]))
        self.assertEqual(self.con.execute("SELECT sum(denominator), sum(numerator) FROM metric_ei_6m_by_month").fetchone(),
                         (e["den6"], e["num6"]))
        hospital_births = self.con.execute("SELECT count(*) FROM metric_screened_1m_by_hospital").fetchone()[0]
        self.assertEqual(hospital_births, gs.N_HOSPITALS)

    def test_duplicate_infants_have_one_birth_date(self):
        self.assertEqual(self.con.execute("SELECT max(n_birth_dates) FROM infant_base").fetchone()[0], 1)

    def test_all_2022_births_have_complete_windows(self):
        # births are all in 2022 and the extract date is 2023-12-31, so the window rule leaves nobody out here
        self.assertEqual(self.con.execute("SELECT excluded_window_incomplete FROM metric_diagnosed_3m").fetchone()[0], 0)
        self.assertEqual(self.con.execute("SELECT excluded_window_incomplete FROM metric_ei_6m").fetchone()[0], 0)


# ---------------------------------------------------------------------------------------------------------------
# Part 3: the answer key is never used by the metrics
# ---------------------------------------------------------------------------------------------------------------
class AnswerKeyIsNotUsedTests(unittest.TestCase):
    def test_metrics_sql_does_not_read_seeded_errors(self):
        code = "\n".join(line.split("--")[0] for line in SQL_03.splitlines())   # ignore comments
        self.assertNotIn("seeded_errors", code)

    def test_no_view_in_the_database_mentions_seeded_errors(self):
        con = build_db([("A", date(2022, 1, 1), "H1")], [("A", date(2022, 1, 2), "PASS", 1)])
        try:
            sqls = [r[0] for r in con.execute("SELECT sql FROM duckdb_views() WHERE NOT internal").fetchall()]
            self.assertGreaterEqual(len(sqls), 13)    # metric_params, infant_base, final_screen, infant_flags and 9 metrics
            for sql in sqls:
                self.assertNotIn("seeded_errors", sql)
        finally:
            con.close()

    def test_metrics_results_do_not_change_when_the_answer_key_is_emptied(self):
        # run the generated-data metrics once with the key present and once with it deleted: identical
        with tempfile.TemporaryDirectory() as tmp:
            syn = Path(tmp) / "syn"
            with contextlib.redirect_stdout(io.StringIO()):
                gs.main(["--n", "2000", "--out-dir", str(syn), "--notes-path", "none"])
            db = Path(tmp) / "x.duckdb"
            load_db.build(db, syn, TIDY_CSV)
            con = duckdb.connect(str(db))
            try:
                q = "SELECT * FROM metric_screened_1m, metric_diagnosed_3m, metric_ei_6m"
                before = con.execute(q).fetchall()
                self.assertGreater(con.execute("SELECT count(*) FROM seeded_errors").fetchone()[0], 0)
                con.execute("DELETE FROM seeded_errors")
                self.assertEqual(con.execute(q).fetchall(), before)
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
