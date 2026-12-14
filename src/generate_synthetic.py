#!/usr/bin/env python3
"""SYNTHETIC infant-level newborn hearing screening data with seeded errors.

*** EVERYTHING THIS SCRIPT WRITES IS SYNTHETIC. It is random data produced by a
*** model, not real infants, not real hospitals, and not real results. It exists
*** to demonstrate and test data-quality methods. Never report findings from it
*** as real results.

Writes (default folder data/synthetic/, which is git-ignored and fully re-creatable):
    infants.csv          infant_id, birth_date, hospital_id         (60 hospitals)
    screenings.csv       infant_id, screen_date, result, attempt_no (PASS / REFER)
    diagnoses.csv        infant_id, diagnosis_date, hearing_loss_flag
    ei_enrollment.csv    infant_id, enroll_date
    followup_status.csv  infant_id, status                          (LFU / LTD / ACTIVE / NONE)
    seeded_errors.csv    infant_id, error_type, table, description  (log of every injected error)
    README_SYNTHETIC.txt label file

Identifiers carry a SYN- prefix (SYN-0000001, SYN-H01) so synthetic rows cannot be
mistaken for real ones.

Method
------
1. Generate a CLEAN population with a fixed seed (numpy PCG64, seed 42).
2. Calibrate the share of births screened by 1 month (final screen at 30 days of age or
   less) to the national rate computed from data/processed/hsfs_state_tidy.csv, by
   adjusting only the rate of very late first screens. Target and achieved rates are
   written to docs/synthetic_data_notes.md.
3. Inject a known number of errors of six types into distinct infants and log each one.

Usage:
    python src/generate_synthetic.py                 # N = 50,000, seed 42
    python src/generate_synthetic.py --n 5000
    python src/generate_synthetic.py --n-future-dates 100
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = ROOT / "data" / "synthetic"
DEFAULT_NOTES = ROOT / "docs" / "synthetic_data_notes.md"
TIDY_CSV = ROOT / "data" / "processed" / "hsfs_state_tidy.csv"

SEED = 42
DEFAULT_N = 50_000
N_HOSPITALS = 60

BIRTH_START = np.datetime64("2022-01-01")
BIRTH_DAYS = 365                         # births spread over calendar year 2022
EXTRACT_DATE = np.datetime64("2023-12-31")  # data "as of" date; later dates are in the future
EXTRACT_OFF = int((EXTRACT_DATE - BIRTH_START).astype(int))

ONE_MONTH_DAYS = 30                      # CDC HSFS rule: 30 days or less = before 1 month

# ---- clean-data model parameters (documented in docs/synthetic_data_notes.md) ----------
P_SCREENED_MEAN = 0.97                   # about 97% of infants have a documented screen
P_SCREENED_HOSPITAL_SD = 0.012           # hospital-to-hospital spread
P_REFER_FIRST = 0.055                    # first screen result REFER
P_RESCREEN = 0.85                        # share of first-screen REFERs that get a second screen
P_REFER_SECOND = 0.22                    # second screen REFER -> about 1.85% REFER on the final screen
P_DIAGNOSED = 0.62                       # final-REFER infants with a diagnosis (if time allows)
P_HEARING_LOSS = 0.155                   # diagnosed infants with hearing loss
# Step 5 change: P_REFER_FIRST 0.07 -> 0.055, P_REFER_SECOND 0.33 -> 0.22, P_HEARING_LOSS 0.16 -> 0.155 so that
# "did not pass / screened" and "hearing loss per 1,000 screened" are within 1.5x of the real 2022 HSFS rates.
P_EI = 0.60                              # identified infants enrolled in early intervention
# first screen age (days): 0-3 days = 94% of "normal" first screens, 4-7 = 3%, 8-30 = 3%
AGE_BUCKET_P = np.array([0.55, 0.25, 0.10, 0.04, 0.03, 0.03])
# follow-up status for infants who needed follow-up but have no documented resolution
STATUS_P = {
    "refer_no_diagnosis": (["LFU", "LTD", "ACTIVE"], [0.55, 0.25, 0.20]),
    "loss_no_ei": (["LFU", "LTD", "ACTIVE"], [0.40, 0.20, 0.40]),
    "not_screened": (["NONE", "LFU", "LTD", "ACTIVE"], [0.45, 0.30, 0.15, 0.10]),
}

ERROR_TYPES = [  # injection order; the CLI flag is --n-<name with dashes>
    "duplicate_infant",
    "missing_screen_date",
    "invalid_result_code",
    "screen_before_birth",
    "diagnosis_before_screen",
    "future_dates",
]
VALID_RESULTS = ("PASS", "REFER")
INVALID_RESULTS = ["PASSED", "P", "R", "FAIL", "UNKNOWN", "0", "REFERRED", "pass"]

LABEL = (
    "SYNTHETIC DATA - NOT REAL.\n"
    "Every file in this folder was produced by src/generate_synthetic.py from a random\n"
    "number generator. The infants, hospitals, dates and results are made up. The files\n"
    "contain deliberately seeded errors (see seeded_errors.csv). They show methods only.\n"
    "Findings from this data must never be presented as real results.\n"
)

TABLE_COLUMNS = {
    "infants": ["infant_id", "birth_date", "hospital_id"],
    "screenings": ["infant_id", "screen_date", "result", "attempt_no"],
    "diagnoses": ["infant_id", "diagnosis_date", "hearing_loss_flag"],
    "ei_enrollment": ["infant_id", "enroll_date"],
    "followup_status": ["infant_id", "status"],
    "seeded_errors": ["infant_id", "error_type", "table", "description"],
}


# --------------------------------------------------------------------------- helpers
def infant_id(i: int) -> str:
    return f"SYN-{i + 1:07d}"


def hospital_id(h: int) -> str:
    return f"SYN-H{h + 1:02d}"


def day_strings(offsets: np.ndarray) -> np.ndarray:
    """Day offsets from BIRTH_START -> 'YYYY-MM-DD' strings (object array)."""
    return (BIRTH_START + offsets.astype("timedelta64[D]")).astype("datetime64[D]").astype(str).astype(object)


def one_day_string(off: int) -> str:
    return str(BIRTH_START + np.timedelta64(int(off), "D"))


def pick_labels(u: np.ndarray, labels: list[str], probs: list[float]) -> np.ndarray:
    cum = np.cumsum(probs)
    cum[-1] = 1.0
    idx = np.searchsorted(cum, u, side="right")
    return np.array(labels, dtype=object)[np.minimum(idx, len(labels) - 1)]


def load_target(year: int) -> tuple[float, dict[int, float], float]:
    """Pooled national rates from the tidy HSFS table (rows with both numbers present).

    Returns (screened-by-1-month rate for `year`, that rate for every year, screened rate for `year`).
    """
    if not TIDY_CSV.exists():
        raise SystemExit(f"{TIDY_CSV} not found. Run src/build_hsfs_tidy.py first (it is committed to git).")
    by_1m: dict[int, list[int]] = {}
    any_screen: dict[int, list[int]] = {}
    with TIDY_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["occurrent_births"] == "":
                continue
            for col, store in (("screened_by_1m", by_1m), ("screened", any_screen)):
                if row[col] != "":
                    t = store.setdefault(int(row["year"]), [0, 0])
                    t[0] += int(row[col])
                    t[1] += int(row["occurrent_births"])
    rates = {y: s / b for y, (s, b) in by_1m.items()}
    if year not in rates:
        raise SystemExit(f"no screened_by_1m rate for year {year} in {TIDY_CSV}")
    s, b = any_screen[year]
    return rates[year], rates, s / b


def load_real_rates(year: int) -> dict[str, float]:
    """Pooled real HSFS rates for `year` (rows where both numbers are present), used only to
    report how close the synthetic data is: did not pass / screened, hearing loss per 1,000 screened."""
    sums = {"dnp": [0, 0], "loss": [0, 0]}
    with TIDY_CSV.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if int(row["year"]) != year or row["screened"] == "":
                continue
            for key, col in (("dnp", "did_not_pass"), ("loss", "identified_hearing_loss")):
                if row[col] != "":
                    sums[key][0] += int(row[col])
                    sums[key][1] += int(row["screened"])
    return {"did_not_pass_per_screened": sums["dnp"][0] / sums["dnp"][1],
            "hearing_loss_per_1000_screened": 1000 * sums["loss"][0] / sums["loss"][1]}


# --------------------------------------------------------------------------- clean model
def draw_primitives(rng: np.random.Generator, n: int) -> dict[str, np.ndarray]:
    """Draw every random number once, in a fixed order, so results are reproducible and
    calibration can re-use the same draws (common random numbers)."""
    p: dict[str, np.ndarray] = {}
    hosp_w = rng.dirichlet(np.full(N_HOSPITALS, 3.0))
    p["hospital"] = rng.choice(N_HOSPITALS, size=n, p=hosp_w)
    p["hospital_screen_p"] = np.clip(
        P_SCREENED_MEAN + P_SCREENED_HOSPITAL_SD * rng.standard_normal(N_HOSPITALS), 0.90, 0.995)
    p["birth_off"] = rng.integers(0, BIRTH_DAYS, size=n)
    for name in ("u_screened", "u_age", "u_age_sub", "u_tail", "u_ref1", "u_resc", "u_ref2",
                 "u_diag", "u_loss", "u_ei", "u_status"):
        p[name] = rng.random(n)
    p["tail_age"] = np.minimum(31 + rng.exponential(25.0, size=n), 180).astype(np.int64)
    p["resc_interval"] = np.clip(3 + np.floor(rng.lognormal(np.log(12.0), 0.8, size=n)), 3, 120).astype(np.int64)
    p["diag_lag"] = np.clip(7 + np.floor(rng.lognormal(np.log(35.0), 0.8, size=n)), 7, 365).astype(np.int64)
    p["ei_lag"] = np.clip(7 + np.floor(rng.lognormal(np.log(30.0), 0.7, size=n)), 7, 240).astype(np.int64)
    return p


def screening_model(p: dict[str, np.ndarray], p_tail: float) -> dict[str, np.ndarray]:
    """Screening part of the clean model for a given rate of very late first screens."""
    screened = p["u_screened"] < p["hospital_screen_p"][p["hospital"]]
    bucket = np.searchsorted(np.cumsum(AGE_BUCKET_P), p["u_age"], side="right").clip(0, 5)
    first_age = np.where(bucket <= 3, bucket, 0)
    first_age = np.where(bucket == 4, 4 + np.floor(p["u_age_sub"] * 4), first_age)
    first_age = np.where(bucket == 5, 8 + np.floor(p["u_age_sub"] * 23), first_age).astype(np.int64)
    first_age = np.where(p["u_tail"] < p_tail, p["tail_age"], first_age)
    refer1 = p["u_ref1"] < P_REFER_FIRST
    rescreen = screened & refer1 & (p["u_resc"] < P_RESCREEN)
    refer2 = p["u_ref2"] < P_REFER_SECOND
    final_refer = screened & np.where(rescreen, refer2, refer1)
    final_age = np.where(rescreen, first_age + p["resc_interval"], first_age)
    return {
        "screened": screened, "first_age": first_age, "refer1": refer1, "rescreen": rescreen,
        "refer2": refer2, "final_refer": final_refer, "final_age": final_age,
    }


def by_one_month_rate(model: dict[str, np.ndarray]) -> float:
    return float(np.mean(model["screened"] & (model["final_age"] <= ONE_MONTH_DAYS)))


def calibrate_tail(p: dict[str, np.ndarray], target: float) -> float:
    """Find the rate of very late first screens that makes the by-1-month rate hit the target."""
    lo, hi = 0.0, 0.5   # rate falls as p_tail grows (same random draws, so it is monotone)
    if by_one_month_rate(screening_model(p, lo)) < target:
        raise SystemExit("cannot reach the target even with no very late first screens; "
                         "lower P_REFER_FIRST / rescreen delays or raise P_SCREENED_MEAN")
    if by_one_month_rate(screening_model(p, hi)) > target:
        raise SystemExit("cannot reach the target even with 50% very late first screens")
    for _ in range(60):
        mid = (lo + hi) / 2
        if by_one_month_rate(screening_model(p, mid)) > target:
            lo = mid
        else:
            hi = mid
    best = min((lo, hi), key=lambda v: abs(by_one_month_rate(screening_model(p, v)) - target))
    return best


def clean_population(n: int, rng: np.random.Generator, target: float) -> dict:
    p = draw_primitives(rng, n)
    p_tail = calibrate_tail(p, target)
    m = screening_model(p, p_tail)
    birth_off = p["birth_off"]
    screened, final_refer = m["screened"], m["final_refer"]

    final_off = birth_off + m["final_age"]
    wants_diag = final_refer & (p["u_diag"] < P_DIAGNOSED)
    diag_off = final_off + p["diag_lag"]
    diag_ok = wants_diag & (diag_off <= EXTRACT_OFF)
    diag_censored = wants_diag & ~diag_ok          # would be diagnosed after the extract date
    loss = diag_ok & (p["u_loss"] < P_HEARING_LOSS)
    wants_ei = loss & (p["u_ei"] < P_EI)
    ei_off = diag_off + p["ei_lag"]
    ei_ok = wants_ei & (ei_off <= EXTRACT_OFF)
    ei_censored = wants_ei & ~ei_ok

    status = np.full(n, "NONE", dtype=object)
    u = p["u_status"]
    labels, probs = STATUS_P["not_screened"]
    status = np.where(~screened, pick_labels(u, labels, probs), status)
    labels, probs = STATUS_P["refer_no_diagnosis"]
    m_nodiag = final_refer & ~diag_ok
    status = np.where(m_nodiag, pick_labels(u, labels, probs), status)
    status = np.where(diag_censored, "ACTIVE", status)
    labels, probs = STATUS_P["loss_no_ei"]
    m_noei = loss & ~ei_ok
    status = np.where(m_noei, pick_labels(u, labels, probs), status)
    status = np.where(ei_censored, "ACTIVE", status)
    status = np.where(ei_ok, "ACTIVE", status)

    return {
        "n": n, "p_tail": p_tail, "hospital": p["hospital"], "birth_off": birth_off,
        "screened": screened, "first_age": m["first_age"], "refer1": m["refer1"],
        "rescreen": m["rescreen"], "refer2": m["refer2"], "final_refer": final_refer,
        "final_age": m["final_age"], "resc_interval": p["resc_interval"],
        "diag_ok": diag_ok, "diag_off": diag_off, "loss": loss, "ei_ok": ei_ok, "ei_off": ei_off,
        "status": status, "diag_censored": diag_censored, "ei_censored": ei_censored,
    }


# --------------------------------------------------------------------------- tables
def build_tables(pop: dict) -> dict[str, dict[str, np.ndarray]]:
    n = pop["n"]
    ids = np.arange(n)
    birth_off = pop["birth_off"]
    t: dict[str, dict[str, np.ndarray]] = {}
    t["infants"] = {
        "idx": ids, "birth_date": day_strings(birth_off),
        "hospital_id": np.array([hospital_id(h) for h in pop["hospital"]], dtype=object),
    }
    # screenings: attempt 1 for every screened infant, attempt 2 for those rescreened
    s1 = np.flatnonzero(pop["screened"])
    s2 = np.flatnonzero(pop["rescreen"])
    idx = np.concatenate([s1, s2])
    attempt = np.concatenate([np.ones(len(s1), dtype=np.int64), np.full(len(s2), 2, dtype=np.int64)])
    off = np.concatenate([birth_off[s1] + pop["first_age"][s1],
                          birth_off[s2] + pop["first_age"][s2] + pop["resc_interval"][s2]])
    refer = np.concatenate([pop["refer1"][s1], pop["refer2"][s2]])
    order = np.lexsort((attempt, idx))
    idx, attempt, off, refer = idx[order], attempt[order], off[order], refer[order]
    t["screenings"] = {
        "idx": idx, "screen_date": day_strings(off),
        "result": np.where(refer, "REFER", "PASS").astype(object), "attempt_no": attempt,
    }
    d = np.flatnonzero(pop["diag_ok"])
    t["diagnoses"] = {
        "idx": d, "diagnosis_date": day_strings(pop["diag_off"][d]),
        "hearing_loss_flag": pop["loss"][d].astype(np.int64),
    }
    e = np.flatnonzero(pop["ei_ok"])
    t["ei_enrollment"] = {"idx": e, "enroll_date": day_strings(pop["ei_off"][e])}
    t["followup_status"] = {"idx": ids, "status": pop["status"]}
    return t


# --------------------------------------------------------------------------- error injection
def default_error_counts(n: int) -> dict[str, int]:
    return {name: max(1, round(n * 0.001)) for name in ERROR_TYPES}


def inject_errors(rng: np.random.Generator, tables: dict, pop: dict, counts: dict[str, int]):
    """Inject errors into distinct infants. Returns (log rows, extra duplicate infant rows)."""
    n = pop["n"]
    used: set[int] = set()
    log: list[tuple[str, str, str, str]] = []
    dup_rows: list[tuple[int, str, str]] = []

    scr, dia, ei = tables["screenings"], tables["diagnoses"], tables["ei_enrollment"]
    scr_rows: dict[int, list[int]] = {}
    for r, i in enumerate(scr["idx"]):
        scr_rows.setdefault(int(i), []).append(r)
    dia_row = {int(i): r for r, i in enumerate(dia["idx"])}
    ei_row = {int(i): r for r, i in enumerate(ei["idx"])}
    birth_off, final_age = pop["birth_off"], pop["final_age"]

    def choose(pool: list[int], k: int, label: str) -> list[int]:
        pool = [i for i in pool if i not in used]
        if len(pool) < k:
            raise SystemExit(f"not enough eligible infants for {label}: need {k}, have {len(pool)}")
        chosen = [int(i) for i in rng.choice(np.array(pool), size=k, replace=False)]
        used.update(chosen)
        return chosen

    screened_pool = sorted(scr_rows)
    for i in choose(list(range(n)), counts["duplicate_infant"], "duplicate_infant"):
        other = int(rng.integers(0, N_HOSPITALS - 1))
        if other >= pop["hospital"][i]:
            other += 1  # a different hospital
        dup_rows.append((i, tables["infants"]["birth_date"][i], hospital_id(other)))
        log.append((infant_id(i), "duplicate_infant", "infants",
                    f"infant appears twice with hospital {hospital_id(pop['hospital'][i])} and "
                    f"hospital {hospital_id(other)}"))

    for i in choose(screened_pool, counts["missing_screen_date"], "missing_screen_date"):
        r = scr_rows[i][int(rng.integers(0, len(scr_rows[i])))]
        was = scr["screen_date"][r]
        scr["screen_date"][r] = ""
        log.append((infant_id(i), "missing_screen_date", "screenings",
                    f"screening attempt {scr['attempt_no'][r]} (result {scr['result'][r]}) has no screen_date "
                    f"(was {was})"))

    for i in choose(screened_pool, counts["invalid_result_code"], "invalid_result_code"):
        r = scr_rows[i][int(rng.integers(0, len(scr_rows[i])))]
        was = scr["result"][r]
        bad = INVALID_RESULTS[int(rng.integers(0, len(INVALID_RESULTS)))]
        scr["result"][r] = bad
        log.append((infant_id(i), "invalid_result_code", "screenings",
                    f"attempt {scr['attempt_no'][r]} result '{bad}' is not PASS or REFER (was {was})"))

    for i in choose(screened_pool, counts["screen_before_birth"], "screen_before_birth"):
        r = scr_rows[i][0]
        k = int(rng.integers(1, 11))
        was = scr["screen_date"][r]
        scr["screen_date"][r] = one_day_string(birth_off[i] - k)
        log.append((infant_id(i), "screen_before_birth", "screenings",
                    f"screen_date {scr['screen_date'][r]} is {k} days before birth_date "
                    f"{tables['infants']['birth_date'][i]} (was {was})"))

    diag_pool = [i for i in dia_row if final_age[i] >= 1]
    for i in choose(diag_pool, counts["diagnosis_before_screen"], "diagnosis_before_screen"):
        r = dia_row[i]
        k = int(rng.integers(1, min(30, int(final_age[i])) + 1))
        final_screen = scr["screen_date"][scr_rows[i][-1]]
        was = dia["diagnosis_date"][r]
        dia["diagnosis_date"][r] = one_day_string(birth_off[i] + final_age[i] - k)
        log.append((infant_id(i), "diagnosis_before_screen", "diagnoses",
                    f"diagnosis_date {dia['diagnosis_date'][r]} is {k} days before the final screen_date "
                    f"{final_screen} (was {was})"))

    for i in choose(screened_pool, counts["future_dates"], "future_dates"):
        options = [("screenings", scr_rows[i][int(rng.integers(0, len(scr_rows[i])))])]
        if i in dia_row:
            options.append(("diagnoses", dia_row[i]))
        if i in ei_row:
            options.append(("ei_enrollment", ei_row[i]))
        table, r = options[int(rng.integers(0, len(options)))]
        future = one_day_string(EXTRACT_OFF + int(rng.integers(30, 731)))
        col = {"screenings": "screen_date", "diagnoses": "diagnosis_date", "ei_enrollment": "enroll_date"}[table]
        was = tables[table][col][r]
        tables[table][col][r] = future
        log.append((infant_id(i), "future_dates", table,
                    f"{col} {future} is after the extract date {EXTRACT_DATE} (was {was})"))
    return log, dup_rows


# --------------------------------------------------------------------------- output
def write_csv(path: Path, header: list[str], rows) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def write_tables(out_dir: Path, tables: dict, dup_rows, log) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    inf = tables["infants"]
    infant_rows = [(i, infant_id(i), inf["birth_date"][i], inf["hospital_id"][i]) for i in inf["idx"]]
    infant_rows += [(i, infant_id(i), bd, hosp) for i, bd, hosp in dup_rows]
    infant_rows.sort(key=lambda r: r[0])  # stable: a duplicate row follows the original
    write_csv(out_dir / "infants.csv", TABLE_COLUMNS["infants"], [r[1:] for r in infant_rows])
    s = tables["screenings"]
    write_csv(out_dir / "screenings.csv", TABLE_COLUMNS["screenings"],
              [(infant_id(i), d, r, int(a)) for i, d, r, a in zip(s["idx"], s["screen_date"], s["result"], s["attempt_no"])])
    d = tables["diagnoses"]
    write_csv(out_dir / "diagnoses.csv", TABLE_COLUMNS["diagnoses"],
              [(infant_id(i), x, int(f)) for i, x, f in zip(d["idx"], d["diagnosis_date"], d["hearing_loss_flag"])])
    e = tables["ei_enrollment"]
    write_csv(out_dir / "ei_enrollment.csv", TABLE_COLUMNS["ei_enrollment"],
              [(infant_id(i), x) for i, x in zip(e["idx"], e["enroll_date"])])
    f = tables["followup_status"]
    write_csv(out_dir / "followup_status.csv", TABLE_COLUMNS["followup_status"],
              [(infant_id(i), x) for i, x in zip(f["idx"], f["status"])])
    write_csv(out_dir / "seeded_errors.csv", TABLE_COLUMNS["seeded_errors"], log)
    (out_dir / "README_SYNTHETIC.txt").write_text(LABEL, encoding="utf-8", newline="\n")


def dataset_hash(out_dir: Path) -> str:
    """SHA-256 over the six CSV files (names and bytes). Same seed + same numpy = same hash."""
    h = hashlib.sha256()
    for name in sorted(TABLE_COLUMNS):
        h.update(name.encode())
        h.update((out_dir / f"{name}.csv").read_bytes())
    return h.hexdigest()


def pct(x: float, digits: int = 3) -> str:
    return f"{100 * x:.{digits}f}%"


def write_notes(path: Path, pop: dict, args, target: float, rates: dict, cdc_screened: float, counts, log,
                digest: str) -> None:
    n = pop["n"]
    logged = Counter(row[1] for row in log)
    real = load_real_rates(args.target_year)
    cdc_dnp = real["did_not_pass_per_screened"]
    cdc_loss_1000 = real["hearing_loss_per_1000_screened"]
    screened, final_refer = pop["screened"], pop["final_refer"]
    n_scr = int(screened.sum())
    achieved = float(np.mean(screened & (pop["final_age"] <= ONE_MONTH_DAYS)))
    first_age = pop["first_age"][screened]
    diag_age = (pop["diag_off"] - pop["birth_off"])[pop["diag_ok"]]
    lag = (pop["diag_off"] - (pop["birth_off"] + pop["final_age"]))[pop["diag_ok"]]
    n_refer = int(final_refer.sum())
    n_diag = int(pop["diag_ok"].sum())
    n_loss = int(pop["loss"].sum())
    n_ei = int(pop["ei_ok"].sum())
    status_counts = {k: int((pop["status"] == k).sum()) for k in ("NONE", "ACTIVE", "LFU", "LTD")}
    ctx = ", ".join(f"{y}: {pct(r, 2)}" for y, r in sorted(rates.items()))
    def q(a, qs):
        return [int(v) for v in np.percentile(a, qs)]
    text = f"""# Synthetic data notes

> **SYNTHETIC DATA. NOT REAL.** Everything described here was generated by `src/generate_synthetic.py`
> from a random number generator. It shows methods only. Findings from it must never be presented as
> real results. Regenerate with `python src/generate_synthetic.py`. The files are in `data/synthetic/`
> (git-ignored).

Numbers below are for **N = {n:,} infants, seed {args.seed}** (numpy {np.__version__}), the clean population before errors are injected.
Dataset hash (SHA-256 of the six CSV files): `{digest}`. The hash is stable for a given numpy version.

## Calibration: screened by 1 month

Definition used: an infant counts as screened by 1 month when the **final** screen is at **30 days of age or
less** (CDC HSFS rule, see `docs/definitions.md`), over **all births** (the CDC measure "Percent Screened Before 1
Month of Age among Births").

| | Rate |
|---|---|
| Target: pooled national rate, {args.target_year}, from `data/processed/hsfs_state_tidy.csv` (sum of `screened_by_1m` / sum of `occurrent_births`) | **{pct(target, 4)}** |
| Achieved in the synthetic clean data | **{pct(achieved, 4)}** ({int((screened & (pop['final_age'] <= ONE_MONTH_DAYS)).sum()):,} of {n:,}) |
| Difference (achieved minus target) | {100 * (achieved - target):+.4f} percentage points |

Other years in the tidy table for context: {ctx}.
Only this rate is calibrated. It was matched by tuning one parameter, the share of infants whose first screen is
very late (31 to 180 days): **{pct(pop['p_tail'], 3)}**. All other parameters below are set by hand.

## Other properties of the clean data (not calibrated; chosen to look plausible)

| Property | Target / setting | Achieved |
|---|---|---|
| Infants with a documented screen | about 97% (hospital rates vary, SD 1.2 points) | {pct(n_scr / n, 2)} |
| First screen at 0 to 3 days of age (among screened) | most | {pct(float(np.mean(first_age <= 3)), 1)} (median {int(np.median(first_age))} d, 95th percentile {q(first_age, [95])[0]} d, max {int(first_age.max())} d) |
| First-screen REFER | {pct(P_REFER_FIRST, 1)} | {pct(float(np.mean(pop['refer1'][screened])), 2)} |
| REFER babies who had a second screen | {pct(P_RESCREEN, 0)} | {pct(float(np.mean(pop['rescreen'][pop['refer1'] & screened])), 1)} |
| REFER on the **final** screen (among screened) | about 1.85% (real {args.target_year} HSFS did not pass / screened: {pct(cdc_dnp, 2)}) | {pct(n_refer / n_scr, 2)} |
| Final-REFER infants with a diagnosis | {pct(P_DIAGNOSED, 0)}, minus those not yet diagnosed at the extract date | {pct(n_diag / n_refer, 1)} |
| Diagnosis lag after the final screen (days; 10th, 50th, 90th percentile) | weeks to months | {q(lag, [10, 50, 90])} |
| Age at diagnosis (days; 10th, 50th, 90th percentile) | | {q(diag_age, [10, 50, 90])} |
| Hearing loss among diagnosed | {pct(P_HEARING_LOSS, 1)} | {pct(n_loss / n_diag, 1)} ({n_loss:,} infants) |
| Identified hearing loss per 1,000 screened | real {args.target_year} HSFS: {cdc_loss_1000:.3f} | {1000 * n_loss / n_scr:.3f} ({n_loss:,} infants) |
| Identified infants enrolled in early intervention | {pct(P_EI, 0)}, minus those not yet enrolled at the extract date | {pct(n_ei / n_loss, 1)} ({n_ei:,} infants) |
| Follow-up status | | NONE {status_counts['NONE']:,}, ACTIVE {status_counts['ACTIVE']:,}, LFU {status_counts['LFU']:,}, LTD {status_counts['LTD']:,} |

The screened share differs from CDC's on purpose (pooled {args.target_year} HSFS screened rate: {pct(cdc_screened, 1)}; this
generator aims for about 97%). None of these other properties was fitted to CDC data.

## Seeded errors

Errors are injected into **distinct infants** after the clean data is built. Every one is logged in
`data/synthetic/seeded_errors.csv` (`infant_id, error_type, table, description`).

| error_type | Requested | Logged | What was changed |
|---|---|---|---|
| duplicate_infant | {counts['duplicate_infant']} | {logged['duplicate_infant']} | the infant gets a second row in `infants` at a different hospital |
| missing_screen_date | {counts['missing_screen_date']} | {logged['missing_screen_date']} | one `screenings` row (with a result) has a blank `screen_date` |
| invalid_result_code | {counts['invalid_result_code']} | {logged['invalid_result_code']} | one `screenings` result is not PASS or REFER (for example `P`, `PASSED`, `0`) |
| screen_before_birth | {counts['screen_before_birth']} | {logged['screen_before_birth']} | first `screen_date` moved 1 to 10 days before `birth_date` |
| diagnosis_before_screen | {counts['diagnosis_before_screen']} | {logged['diagnosis_before_screen']} | `diagnosis_date` moved 1 to 30 days before the final screen (never before birth) |
| future_dates | {counts['future_dates']} | {logged['future_dates']} | one date moved 30 to 730 days after the extract date ({EXTRACT_DATE}) |

Total infants with a seeded error: {len(log):,} ({pct(len(log) / n, 2)} of N).
The error counts default to 0.1% of N per type and can be set with `--n-<error-type>` options.

## Simplifications (all arbitrary; this is a demo, not a model of real care)

- Births are uniform over calendar 2022. The extract date is {EXTRACT_DATE}. A follow-up step that would happen after it
  is dropped (not yet diagnosed or not yet enrolled), so late-year births have less follow-up.
- At most two screens per infant. Only infants whose final screen is REFER can be diagnosed.
- `followup_status`, one row per infant: NONE = nothing outstanding (passed, or diagnosed without hearing loss);
  ACTIVE = care in progress or not yet resolvable at the extract date; LFU = needed follow-up and was lost to
  follow-up; LTD = needed follow-up and the outcome was lost to documentation. LFU and LTD are assigned at random in fixed
  proportions to infants with no documented resolution. Unscreened infants are split NONE/LFU/LTD/ACTIVE at random.
- Identifiers are prefixed `SYN-` so synthetic rows cannot be mistaken for real ones.
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- main
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Generate SYNTHETIC infant-level hearing screening data with seeded errors.")
    ap.add_argument("--n", type=int, default=DEFAULT_N, help=f"number of infants (default {DEFAULT_N})")
    ap.add_argument("--seed", type=int, default=SEED, help=f"random seed (default {SEED})")
    ap.add_argument("--target-year", type=int, default=2022, help="HSFS year whose national rate is the target (default 2022)")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="output folder (default data/synthetic)")
    ap.add_argument("--notes-path", default=str(DEFAULT_NOTES),
                    help="where to write the notes (default docs/synthetic_data_notes.md); 'none' to skip")
    for name in ERROR_TYPES:
        ap.add_argument(f"--n-{name.replace('_', '-')}", type=int, default=None,
                        help=f"infants with {name} errors (default 0.1%% of N, at least 1)")
    args = ap.parse_args(argv)
    if args.n < 1000:
        ap.error("--n must be at least 1000")
    defaults = default_error_counts(args.n)
    args.counts = {}
    for name in ERROR_TYPES:
        value = getattr(args, f"n_{name}")
        args.counts[name] = defaults[name] if value is None else value
        if args.counts[name] < 0:
            ap.error(f"--n-{name.replace('_', '-')} must be >= 0")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    target, rates, cdc_screened = load_target(args.target_year)
    rng = np.random.default_rng(args.seed)
    pop = clean_population(args.n, rng, target)   # `pop` stays the clean population (errors only touch `tables`)
    tables = build_tables(pop)
    log, dup_rows = inject_errors(rng, tables, pop, args.counts)
    write_tables(args.out_dir, tables, dup_rows, log)
    digest = dataset_hash(args.out_dir)
    achieved = float(np.mean(pop["screened"] & (pop["final_age"] <= ONE_MONTH_DAYS)))
    print("SYNTHETIC DATA - not real. Written to", args.out_dir)
    print(f"N = {args.n:,}  seed = {args.seed}")
    print(f"screened by 1 month: target {100 * target:.4f}%  achieved {100 * achieved:.4f}%")
    print("seeded errors:", {k: v for k, v in args.counts.items()})
    print("sha256:", digest)
    if args.notes_path.lower() != "none":
        write_notes(Path(args.notes_path), pop, args, target, rates, cdc_screened, args.counts, log, digest)
        print("notes:", args.notes_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
