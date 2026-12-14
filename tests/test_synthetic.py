"""Tests for src/generate_synthetic.py. ALL DATA HERE IS SYNTHETIC (random, not real).

Run from the repository root:

    python -m unittest discover -s tests -v

Needs numpy. The tests write to temporary folders only (never to data/synthetic or docs/).
"""
import contextlib
import csv
import io
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import generate_synthetic as gs  # noqa: E402

EXTRACT = date.fromisoformat(str(gs.EXTRACT_DATE))
N_SMALL = 5000


def generate(out_dir, n=N_SMALL, seed=42, **counts):
    """Run the generator into out_dir (no notes file) and return the output folder as a Path."""
    argv = ["--n", str(n), "--seed", str(seed), "--out-dir", str(out_dir), "--notes-path", "none"]
    for name, value in counts.items():
        argv += [f"--n-{name.replace('_', '-')}", str(value)]
    with contextlib.redirect_stdout(io.StringIO()):
        gs.main(argv)
    return Path(out_dir)


def read_tables(folder):
    out = {}
    for name in gs.TABLE_COLUMNS:
        with (folder / f"{name}.csv").open(newline="", encoding="utf-8") as fh:
            out[name] = list(csv.DictReader(fh))
    return out


def d(text):
    return date.fromisoformat(text) if text else None


def detect_errors(t):
    """Find each error type from the data alone, without using seeded_errors.csv."""
    birth = {}
    hospitals = defaultdict(list)
    for r in t["infants"]:
        birth.setdefault(r["infant_id"], d(r["birth_date"]))
        hospitals[r["infant_id"]].append(r["hospital_id"])
    found = defaultdict(set)
    found["duplicate_infant"] = {i for i, h in hospitals.items() if len(h) > 1}
    valid_screen_dates = defaultdict(list)
    for r in t["screenings"]:
        i, sd = r["infant_id"], d(r["screen_date"])
        if sd is None:
            found["missing_screen_date"].add(i)
        else:
            if sd < birth[i]:
                found["screen_before_birth"].add(i)
            elif sd <= EXTRACT:
                valid_screen_dates[i].append(sd)
            if sd > EXTRACT:
                found["future_dates"].add(i)
        if r["result"] not in gs.VALID_RESULTS:
            found["invalid_result_code"].add(i)
    for r in t["diagnoses"]:
        dd = d(r["diagnosis_date"])
        if dd > EXTRACT:
            found["future_dates"].add(r["infant_id"])
        elif valid_screen_dates[r["infant_id"]] and dd < max(valid_screen_dates[r["infant_id"]]):
            found["diagnosis_before_screen"].add(r["infant_id"])
    for r in t["ei_enrollment"]:
        if d(r["enroll_date"]) > EXTRACT:
            found["future_dates"].add(r["infant_id"])
    return found


def order_violations(t, skip):
    """Date-order and code problems among infants that are not in `skip`."""
    birth = {r["infant_id"]: d(r["birth_date"]) for r in t["infants"]}
    problems = []
    screens = defaultdict(list)
    for r in t["screenings"]:
        screens[r["infant_id"]].append(r)
    diag = {r["infant_id"]: d(r["diagnosis_date"]) for r in t["diagnoses"]}
    for i, rows in screens.items():
        if i in skip:
            continue
        previous = None
        for r in sorted(rows, key=lambda x: int(x["attempt_no"])):
            sd = d(r["screen_date"])
            if sd is None:
                problems.append((i, "blank screen_date"))
                continue
            if sd < birth[i]:
                problems.append((i, "screen before birth"))
            if sd > EXTRACT:
                problems.append((i, "screen after extract date"))
            if previous is not None and sd <= previous:
                problems.append((i, "second screen not after first"))
            if r["result"] not in gs.VALID_RESULTS:
                problems.append((i, "invalid result"))
            previous = sd
        if i in diag and previous is not None and diag[i] < previous:
            problems.append((i, "diagnosis before final screen"))
    for i, dd in diag.items():
        if i in skip:
            continue
        if dd < birth[i]:
            problems.append((i, "diagnosis before birth"))
        if dd > EXTRACT:
            problems.append((i, "diagnosis after extract date"))
    for r in t["ei_enrollment"]:
        i = r["infant_id"]
        if i in skip:
            continue
        ed = d(r["enroll_date"])
        if i not in diag:
            problems.append((i, "enrolled without a diagnosis"))
        elif ed < diag[i]:
            problems.append((i, "enrollment before diagnosis"))
        if ed > EXTRACT:
            problems.append((i, "enrollment after extract date"))
    for i, b in birth.items():
        if i not in skip and b > EXTRACT:
            problems.append((i, "birth after extract date"))
    return problems


class ReproducibilityTests(unittest.TestCase):
    def test_default_seed_is_42(self):
        self.assertEqual(gs.SEED, 42)
        self.assertEqual(gs.parse_args([]).seed, 42)
        self.assertEqual(gs.parse_args([]).n, 50_000)

    def test_same_seed_gives_identical_output(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            generate(a)
            generate(b)
            self.assertEqual(gs.dataset_hash(Path(a)), gs.dataset_hash(Path(b)))
            for name in gs.TABLE_COLUMNS:
                self.assertEqual((Path(a) / f"{name}.csv").read_bytes(), (Path(b) / f"{name}.csv").read_bytes(), name)

    def test_different_seed_gives_different_output(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            generate(a, seed=42)
            generate(b, seed=43)
            self.assertNotEqual(gs.dataset_hash(Path(a)), gs.dataset_hash(Path(b)))


class SeededErrorTests(unittest.TestCase):
    REQUESTED = {"duplicate_infant": 3, "missing_screen_date": 4, "invalid_result_code": 5,
                 "screen_before_birth": 6, "diagnosis_before_screen": 7, "future_dates": 8}

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tables = read_tables(generate(cls.tmp.name, **cls.REQUESTED))
        cls.log = cls.tables["seeded_errors"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_logged_counts_match_requested_counts(self):
        counts = Counter(r["error_type"] for r in self.log)
        self.assertEqual(dict(counts), self.REQUESTED)
        self.assertEqual(len(self.log), sum(self.REQUESTED.values()))

    def test_each_error_is_on_a_distinct_infant(self):
        ids = [r["infant_id"] for r in self.log]
        self.assertEqual(len(ids), len(set(ids)))

    def test_log_columns_and_tables(self):
        self.assertEqual(list(self.log[0].keys()), ["infant_id", "error_type", "table", "description"])
        for r in self.log:
            self.assertIn(r["table"], {"infants", "screenings", "diagnoses", "ei_enrollment"})
            self.assertTrue(r["description"])

    def test_errors_in_the_data_are_exactly_the_logged_ones(self):
        found = detect_errors(self.tables)
        for error_type in self.REQUESTED:
            with self.subTest(error_type=error_type):
                logged = {r["infant_id"] for r in self.log if r["error_type"] == error_type}
                self.assertEqual(found[error_type], logged)

    def test_zero_requested_means_zero_injected(self):
        with tempfile.TemporaryDirectory() as tmp:
            zero = {name: 0 for name in gs.ERROR_TYPES}
            t = read_tables(generate(tmp, **zero))
            self.assertEqual(t["seeded_errors"], [])
            self.assertEqual(len(t["infants"]), N_SMALL)


class CleanDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.folder = generate(cls.tmp.name)  # default error counts (0.1% of N per type)
        cls.tables = read_tables(cls.folder)
        cls.logged = {r["infant_id"] for r in cls.tables["seeded_errors"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_clean_rows_have_no_date_order_violations(self):
        problems = order_violations(self.tables, skip=self.logged)
        self.assertEqual(problems, [], f"{len(problems)} violations in clean rows, first: {problems[:5]}")

    def test_the_checker_does_catch_seeded_errors(self):
        # guards against a checker that finds nothing: with nothing skipped it must find the errors
        self.assertGreater(len(order_violations(self.tables, skip=set())), 0)

    def test_clean_infants_appear_once(self):
        counts = Counter(r["infant_id"] for r in self.tables["infants"])
        extra = {i for i, c in counts.items() if c > 1}
        self.assertEqual(extra - self.logged, set())

    def test_table_shapes(self):
        t = self.tables
        self.assertEqual(len({r["hospital_id"] for r in t["infants"]}), gs.N_HOSPITALS)
        self.assertEqual(len(t["followup_status"]), N_SMALL)
        self.assertEqual({r["status"] for r in t["followup_status"]}, {"NONE", "ACTIVE", "LFU", "LTD"})
        for name, columns in gs.TABLE_COLUMNS.items():
            self.assertEqual(list(t[name][0].keys()) if t[name] else columns, columns, name)

    def test_everything_is_labelled_synthetic(self):
        for name in ("infants", "screenings", "diagnoses", "ei_enrollment", "followup_status"):
            for r in self.tables[name][:50]:
                self.assertTrue(r["infant_id"].startswith("SYN-"))
        self.assertTrue(all(r["hospital_id"].startswith("SYN-H") for r in self.tables["infants"]))
        label = (self.folder / "README_SYNTHETIC.txt").read_text(encoding="utf-8")
        self.assertIn("SYNTHETIC DATA - NOT REAL", label)

    def test_data_folder_is_git_ignored(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("data/synthetic/", [ln.strip() for ln in lines])


class CalibrationTests(unittest.TestCase):
    def test_screened_by_1_month_is_close_to_the_national_rate(self):
        target, _, _ = gs.load_target(2022)
        n = 20_000
        pop = gs.clean_population(n, np.random.default_rng(42), target)
        achieved = float(np.mean(pop["screened"] & (pop["final_age"] <= gs.ONE_MONTH_DAYS)))
        self.assertAlmostEqual(achieved, target, delta=0.001)  # within 0.1 percentage point

    def test_clean_population_properties(self):
        target, _, _ = gs.load_target(2022)
        pop = gs.clean_population(20_000, np.random.default_rng(42), target)
        screened = pop["screened"]
        self.assertAlmostEqual(float(screened.mean()), 0.97, delta=0.01)
        # within 1.5x of the real pooled 2022 HSFS "did not pass / screened" (about 1.84%)
        refer_share = float(pop["final_refer"][screened].mean())
        self.assertAlmostEqual(refer_share, 0.0185, delta=0.005)
        # hearing loss per 1,000 screened within 1.5x of the real pooled 2022 rate (about 1.77)
        per_1000 = 1000 * float(pop["loss"].sum()) / float(screened.sum())
        self.assertLess(per_1000 / 1.768, 1.5)
        self.assertGreater(per_1000 / 1.768, 1 / 1.5)
        self.assertGreater(float(np.mean(pop["first_age"][screened] <= 3)), 0.85)  # most within 0-3 days
        self.assertGreater(int(pop["first_age"][screened].max()), 30)               # long tail exists


if __name__ == "__main__":
    unittest.main(verbosity=2)
