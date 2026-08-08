"""
Extract one person's shift schedule from a SISQUAL-generated nurse
schedule PDF (multi-person shift grid, Portuguese headers).

Works by reading word positions (x/y coordinates) instead of relying on
pdfplumber's automatic table-grid detection, which drops/merges columns
on this report because shift cells wrap onto two lines (code + location,
e.g. "M" / "UCIPED") with uneven spacing.

Install:
    python -m pip install pdfplumber

Usage:
    python extract_shifts.py "C:\\path\\to\\schedule.pdf" "Isabel Rodrigues"
    python extract_shifts.py "C:\\path\\to\\schedule.pdf" "Isabel Rodrigues" --out shifts.csv
"""

import argparse
import csv
import json
import re
import sys
from datetime import date

import pdfplumber

PT_MONTHS = {
    "janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5,
    "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
    "novembro": 11, "dezembro": 12,
}

WEEKDAY_ABBR = {"seg", "ter", "qua", "qui", "sex", "sáb", "sab", "dom"}
KNOWN_LOCATIONS = ["UCIPED", "ENFCC", "UCICCT", "FUP", "Aud"]

HEADER_RE = re.compile(
    r"(\d{1,2}) de (\w+) de (\d{4})\s*-\s*(\d{1,2}) de (\w+) de (\d{4})"
)
ID_RE = re.compile(r"^\d{4,6}$")


def parse_period(full_text: str):
    m = HEADER_RE.search(full_text)
    if not m:
        raise ValueError("Could not find the date-range header line in the PDF text.")
    d1, mon1, y1, d2, mon2, y2 = m.groups()
    start = date(int(y1), PT_MONTHS[mon1.lower()], int(d1))
    end = date(int(y2), PT_MONTHS[mon2.lower()], int(d2))
    return start, end


def find_day_columns(words):
    """
    Locate the header row(s): a weekday-abbreviation word directly above a
    day-number word, both sharing roughly the same x-center. Returns a list
    of dicts: {day, x0, x1, center} sorted by x-position.
    """
    weekday_words = [w for w in words if w["text"].strip(".").lower() in WEEKDAY_ABBR]
    number_words = [w for w in words if re.fullmatch(r"\d{1,2}", w["text"])]

    columns = []
    for wd in weekday_words:
        wd_center = (wd["x0"] + wd["x1"]) / 2
        # the matching day number sits a few points below, same x-center
        candidates = [
            n for n in number_words
            if wd["top"] < n["top"] <= wd["top"] + 15
            and abs((n["x0"] + n["x1"]) / 2 - wd_center) < 6
        ]
        if not candidates:
            continue
        num = min(candidates, key=lambda n: n["top"])
        columns.append({
            "day": int(num["text"]),
            "x0": wd["x0"],
            "x1": wd["x1"],
            "center": wd_center,
            "top": wd["top"],
        })

    columns.sort(key=lambda c: c["x0"])
    return columns


def resolve_dates(day_numbers, period_start):
    dates = []
    current_month = period_start.month
    current_year = period_start.year
    prev_day = None
    for day_num in day_numbers:
        if prev_day is not None and day_num < prev_day:
            current_month += 1
            if current_month > 12:
                current_month = 1
                current_year += 1
        dates.append(date(current_year, current_month, day_num))
        prev_day = day_num
    return dates


def nearest_column(word, columns, max_dist):
    word_center = (word["x0"] + word["x1"]) / 2
    col = min(columns, key=lambda c: abs(c["center"] - word_center))
    if abs(col["center"] - word_center) > max_dist:
        return None
    return col


def column_max_dist(columns):
    centers = sorted(c["center"] for c in columns)
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    return (min(gaps) / 2) if gaps else 10.0


def columns_spanned(word, columns, margin=2.0):
    lo, hi = word["x0"] - margin, word["x1"] + margin
    spanned = [c for c in columns if lo <= c["center"] <= hi]
    return sorted(spanned, key=lambda c: c["x0"])


def find_name_rows(words, person_name):
    """Find every occurrence of the person's name; returns list of (top, bottom)."""
    parts = person_name.split()
    if not parts:
        return []
    first = parts[0].lower()
    hits = []
    for w in words:
        if w["text"].lower().rstrip(",") == first:
            # verify the rest of the name follows on the same line
            same_line = [
                ww for ww in words
                if abs(ww["top"] - w["top"]) < 1 and ww["x0"] >= w["x0"]
            ]
            same_line.sort(key=lambda ww: ww["x0"])
            candidate_text = " ".join(ww["text"] for ww in same_line[: len(parts)])
            if candidate_text.lower().rstrip(",") == person_name.lower():
                hits.append(w["top"])
    return hits


def extract_row_cells(words, row_top, columns, code_window=(-5, 1.5), loc_window=(3, 8)):
    """
    Given the top y-coordinate of a person's name line, gather that row's
    shift codes and, if present, a second line directly below holding
    location labels (e.g. UCIPED). Cells with a location wrap to two lines
    and top-align (code sits ~4-5pt above the name line); plain single-line
    cells (e.g. "DS") vertically center instead (code sits ~level with the
    name). Both cases are covered by `code_window`.
    """
    left_edge = min(c["x0"] for c in columns) - 12
    right_edge = max(c["x1"] for c in columns) + 12
    max_dist = column_max_dist(columns)

    code_line = [
        w for w in words
        if row_top + code_window[0] <= w["top"] <= row_top + code_window[1]
        and left_edge <= w["x0"] <= right_edge
    ]
    loc_line = [
        w for w in words
        if row_top + loc_window[0] <= w["top"] <= row_top + loc_window[1]
        and left_edge <= w["x0"] <= right_edge
    ]

    codes_by_day = {}
    for w in code_line:
        text = w["text"].strip()
        if not text or ID_RE.match(text):
            continue
        col = nearest_column(w, columns, max_dist)
        if col is None:
            continue
        codes_by_day[col["day"]] = text

    locations_by_day = {}
    for w in loc_line:
        text = w["text"].strip()
        if not text:
            continue
        spanned = columns_spanned(w, columns)
        if len(spanned) == 1:
            locations_by_day[spanned[0]["day"]] = text
        elif len(spanned) > 1:
            for token in KNOWN_LOCATIONS:
                if len(text) == len(token) * len(spanned) and text == token * len(spanned):
                    for c in spanned:
                        locations_by_day[c["day"]] = token
                    break
            # otherwise: ambiguous merged label, skip rather than guess wrong

    return codes_by_day, locations_by_day


def extract_person_schedule(pdf_path: str, person_name: str, debug: bool = False):
    entries = {}

    with pdfplumber.open(pdf_path) as pdf:
        full_text = "\n".join(p.extract_text() or "" for p in pdf.pages)
        period_start, _period_end = parse_period(full_text)

        for page_num, page in enumerate(pdf.pages, start=1):
            words = page.extract_words()
            columns = find_day_columns(words)
            if not columns:
                continue

            name_row_tops = find_name_rows(words, person_name)
            if not name_row_tops:
                continue

            day_numbers = [c["day"] for c in columns]
            dates = resolve_dates(day_numbers, period_start)
            day_to_date = dict(zip(day_numbers, dates))

            for row_top in name_row_tops:
                codes_by_day, locations_by_day = extract_row_cells(words, row_top, columns)
                if debug:
                    print(f"[debug] page {page_num} row@{row_top}: {codes_by_day}", file=sys.stderr)
                for day, code in codes_by_day.items():
                    d = day_to_date[day]
                    entries[d] = {
                        "date": d.isoformat(),
                        "code": code,
                        "location": locations_by_day.get(day),
                    }

    return [entries[d] for d in sorted(entries)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_path")
    parser.add_argument("person_name")
    parser.add_argument("--out", help="Write results to this CSV file (in addition to printing JSON).")
    parser.add_argument("--debug", action="store_true", help="Print per-row matches to stderr.")
    args = parser.parse_args()

    shifts = extract_person_schedule(args.pdf_path, args.person_name, debug=args.debug)

    if not shifts:
        print(f"No rows found for '{args.person_name}'. Try --debug to see what was parsed.", file=sys.stderr)
        sys.exit(1)

    print(json.dumps(shifts, ensure_ascii=False, indent=2))

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["date", "code", "location"])
            writer.writeheader()
            writer.writerows(shifts)
        print(f"\nWrote {len(shifts)} shifts to {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
