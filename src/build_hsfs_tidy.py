#!/usr/bin/env python3
"""Build one tidy table (jurisdiction x year) from the raw CDC EHDI HSFS HTML tables.

Reads  : data/raw/hsfs_<year>/*.html   (CDC HSFS summary pages, saved unchanged)
Writes : data/processed/hsfs_state_tidy.csv   one row per jurisdiction per year
         data/processed/gaps.csv              every blank cell and the reason

Rules
-----
* Values are copied from the source tables. Nothing is estimated, imputed or derived.
  A count that the source does not give (missing row, "n/a", empty cell) stays blank.
* Each output column is read from one named source page (see FIELDS) so that every
  value can be traced to a single table. Columns are located by their header text,
  not by position, because the table layouts differ between 2020, 2021 and 2022.
* Standard library only (no pandas / lxml).

Usage: python src/build_hsfs_tidy.py
"""
from __future__ import annotations

import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "processed"
TIDY_CSV = OUT_DIR / "hsfs_state_tidy.csv"
GAPS_CSV = OUT_DIR / "gaps.csv"

YEARS = (2020, 2021, 2022)

# Tidy column -> (page prefix, regex on the normalised leaf header, which must match exactly one leaf).
# Page prefixes are the CDC page numbers (file names start with them in every year).
FIELDS: dict[str, tuple[str, str]] = {
    "occurrent_births": ("02", r"^births reported to ehdi program"),
    "screened": ("02", r"^total screened$"),
    "screened_by_1m": ("04", r"^total screened before 1 month of age"),
    # Total Not Pass on the diagnostic pages = did not pass the final screen
    # + infants referred straight to diagnostic evaluation (CDC's diagnosis denominator).
    "did_not_pass": ("06", r"^total not pass$"),
    "diagnosed": ("07", r"^total diagnosed(?! before)"),
    "diagnosed_by_3m": ("07", r"^total diagnosed before 3 months of age"),
    # "Permanent Hearing Loss" (2020, 2021) was renamed "Deaf or Hard of Hearing (D/HH)" (2022).
    "identified_hearing_loss": ("06", r"^(permanent hearing loss|deaf or hard of hearing)( \(d/hh\))?$"),
    "enrolled_ei": ("10", r"^total enrolled in ei(?! before)"),
    "enrolled_ei_by_6m": ("10", r"^total enrolled in ei before 6 months"),
    # LFU/LTD = contacted but unresponsive + unable to contact + unknown, reported at 3 stages.
    "lfu_ltd_screening": ("02", r"^(overall )?number lfu/ltd"),
    "lfu_ltd_diagnosis": ("06", r"^(overall )?number lfu/ltd"),
    "lfu_ltd_ei": ("09", r"^(overall )?number lfu/ltd"),
}

TIDY_COLUMNS = ["jurisdiction", "year", *FIELDS, "source_file"]
GAP_COLUMNS = ["jurisdiction", "year", "column", "reason"]

NUMBER_RE = re.compile(r"^-?\d[\d,]*$")


# --------------------------------------------------------------------------- HTML parsing
class _TableParser(HTMLParser):
    """Collect every <table> as a list of rows; a row is a list of (tag, text, colspan)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[tuple[str, str, int]]]] = []
        self._depth = 0
        self._row: list[tuple[str, str, int]] | None = None
        self._cell: list[str] | None = None
        self._tag = ""
        self._span = 1

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.tables.append([])
        elif self._depth == 1 and tag == "tr":
            self._row = []
        elif self._depth == 1 and tag in ("td", "th") and self._row is not None:
            self._cell, self._tag = [], tag
            span = dict(attrs).get("colspan") or "1"
            self._span = int(span) if span.isdigit() else 1
        elif self._cell is not None and tag in ("br", "p"):
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag == "table":
            self._depth -= 1
        elif self._depth == 1 and tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append((self._tag, _clean(" ".join(self._cell)), self._span))
            self._cell = None
        elif self._depth == 1 and tag == "tr" and self._row is not None:
            if self._row:
                self.tables[-1].append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_tables(path: Path) -> list[list[list[tuple[str, str, int]]]]:
    """Return every top-level table of an HTML file (rows of (tag, text, colspan))."""
    parser = _TableParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser.tables


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _norm_header(text: str) -> str:
    """Lower-case, drop footnote symbols, keep letters/digits/basic punctuation."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9 /()&\-,.]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_jurisdiction(name: str) -> str:
    """Remove footnote marks such as 'New Hampshire α' or 'American Samoa Ω'."""
    name = re.sub(r"[^\x20-\x7e]|[*]", "", name)
    return _clean(name)


# --------------------------------------------------------------------------- page model
class Page:
    """One CDC HSFS jurisdiction table."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.rel = f"{path.parent.name}/{path.name}"
        parser = _TableParser()
        parser.feed(path.read_text(encoding="utf-8"))
        table = max(parser.tables, key=len)  # the data table is the longest one on the page
        header_rows = [r for r in table if all(tag == "th" for tag, _, _ in r)]
        self.leaf = self._leaf_headers(header_rows)
        self.rows: dict[str, list[str]] = {}
        self.totals: list[str] = []
        for row in table:
            if row in header_rows or len(row) < 3:
                continue
            cells = [text for _, text, _ in row]
            name = clean_jurisdiction(cells[0])
            if name.lower() in ("total", "totals"):
                self.totals = cells
            elif name:
                if name in self.rows:
                    raise ValueError(f"{self.rel}: duplicate jurisdiction row {name!r}")
                self.rows[name] = cells
        if len(self.rows) < 30:
            raise ValueError(f"{self.rel}: only {len(self.rows)} jurisdiction rows parsed")

    @staticmethod
    def _leaf_headers(header_rows) -> list[str]:
        """Flatten one- or two-row headers into one label per data column.

        Row 1 cells with colspan 1 are leaf columns. A spanning cell is replaced by the
        next cells of row 2 (the last spanning cell takes every remaining row-2 cell,
        because CDC's colspan values are not always exact).
        """
        first = header_rows[0]
        second = [text for _, text, _ in header_rows[1]] if len(header_rows) > 1 else []
        leaf: list[str] = []
        pos = 0
        for i, (_, text, span) in enumerate(first):
            if span <= 1:
                leaf.append(_norm_header(text))
            else:
                take = len(second) - pos if i == len(first) - 1 else span
                leaf.extend(_norm_header(t) for t in second[pos:pos + take])
                pos += take
        return leaf

    def find_column(self, pattern: str) -> int | None:
        hits = [i for i, h in enumerate(self.leaf) if re.search(pattern, h)]
        if len(hits) > 1:
            raise ValueError(f"{self.rel}: header pattern {pattern!r} matches several columns: "
                             f"{[self.leaf[i] for i in hits]}")
        return hits[0] if hits else None

    def cell(self, jurisdiction: str, col: int) -> str | None:
        row = self.rows.get(jurisdiction)
        if row is None:
            return None
        if col >= len(row):
            raise ValueError(f"{self.rel}: row {jurisdiction!r} has {len(row)} cells, need column {col}")
        return row[col]


def load_pages(year: int) -> dict[str, Page]:
    """Load the CDC pages used by FIELDS for one year, keyed by page prefix."""
    year_dir = RAW_DIR / f"hsfs_{year}"
    pages: dict[str, Page] = {}
    for prefix in sorted({p for p, _ in FIELDS.values()}):
        matches = sorted(year_dir.glob(f"{prefix}-*.html"))
        if len(matches) != 1:
            raise FileNotFoundError(f"{year_dir}: expected one {prefix}-*.html file, found {len(matches)}")
        pages[prefix] = Page(matches[0])
    return pages


# --------------------------------------------------------------------------- value handling
def to_int(text: str) -> int | None:
    return int(text.replace(",", "")) if NUMBER_RE.match(text) else None


def national_total(pages: dict[str, Page], column: str) -> int | None:
    """National total for a tidy column, read from the 'Totals' row of its source page."""
    prefix, pattern = FIELDS[column]
    page = pages[prefix]
    col = page.find_column(pattern)
    if col is None or col >= len(page.totals):
        return None
    return to_int(page.totals[col])


def build_year(year: int):
    pages = load_pages(year)
    columns = {c: pages[p].find_column(pat) for c, (p, pat) in FIELDS.items()}
    names = sorted({n for page in pages.values() for n in page.rows})
    tidy, gaps = [], []
    for name in names:
        row: dict[str, object] = {"jurisdiction": name, "year": year}
        used: list[str] = []
        for column, (prefix, _) in FIELDS.items():
            page, col = pages[prefix], columns[column]
            if col is None:
                row[column] = ""
                gaps.append((name, year, column, f"column not present in {page.rel}"))
                continue
            if name not in page.rows:
                row[column] = ""
                gaps.append((name, year, column, f"jurisdiction not listed in {page.rel}"))
                continue
            if page.rel not in used:
                used.append(page.rel)
            text = page.cell(name, col)
            value = to_int(text)
            if value is None:
                row[column] = ""
                shown = "empty cell" if text == "" else f"source cell reads '{text}'"
                gaps.append((name, year, column, f"{shown} in {page.rel}, column '{page.leaf[col]}'"))
            else:
                row[column] = value
        row["source_file"] = ";".join(used)
        tidy.append(row)
    return tidy, gaps


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tidy: list[dict] = []
    gaps: list[tuple] = []
    for year in YEARS:
        year_rows, year_gaps = build_year(year)
        tidy += year_rows
        gaps += year_gaps
        print(f"{year}: {len(year_rows)} jurisdictions, {len(year_gaps)} blank cells")
    tidy.sort(key=lambda r: (r["year"], r["jurisdiction"]))
    gaps.sort(key=lambda g: (g[1], g[0], g[2]))
    with TIDY_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=TIDY_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(tidy)
    with GAPS_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(GAP_COLUMNS)
        writer.writerows(gaps)
    print(f"wrote {TIDY_CSV.relative_to(ROOT)} ({len(tidy)} rows)")
    print(f"wrote {GAPS_CSV.relative_to(ROOT)} ({len(gaps)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
