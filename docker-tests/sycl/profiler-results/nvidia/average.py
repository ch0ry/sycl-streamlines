#!/usr/bin/env python3
"""
average_test_tuples.py

Takes the per-table CSV files produced by split_summary_csv.py (named like
    metrics1000-steps-1_table1.csv
    profile-3000-steps-23_table1.csv
    summary-3000-steps-23_table2.csv
and figures out, from the (messed-up) "-steps-<iteration>" numbering, what
the real test tuple (steps, seeds) was for each file:

    - 60 total iterations = 3 series of 20.
    - series = ((iteration - 1) // 20) + 1
    - rel    = ((iteration - 1) % 20) + 1   (1..20, position within series)
    - rel 1..10  -> a STEPS test:  steps = rel * 1000,        seeds = 10000
    - rel 11..20 -> a SEEDS test:  seeds = (rel - 10) * 10000, steps = 1000

Files belonging to the same (test_type, table_number, steps, seeds) are the
3 repeats (one per series) of the same test tuple. This script groups them,
averages the numeric "measurement" columns row-for-row (matched by the
non-numeric "identity" columns, e.g. Name / Kernel / Metric Name), and
writes one averaged CSV per tuple into an `averagedResults/` folder.

Time columns (recognized via nvprof's units row: s / ms / us / ns) are
normalized to microseconds before averaging, since nvprof picks time units
per-table dynamically and raw values are not directly comparable across
files otherwise.

Usage:
    python average_test_tuples.py [directory]

`directory` should contain the *_table*.csv files (default: current
directory, so point it at your processedFiles/ folder).
"""

import argparse
import csv
import glob
import os
import re
from collections import defaultdict

FILENAME_PATTERN = re.compile(
    r"^(?P<type>metrics|profile|summary)-?(?P<value>\d+)-steps-(?P<iter>\d+)_table(?P<table>\d+)\.csv$"
)

# Columns that are numeric but carry no averageable meaning (per-invocation
# timestamps / unique IDs). Dropped entirely from the output.
DROP_COLUMNS = {"Start", "Correlation_ID"}

# Time-unit multipliers to convert to microseconds.
TIME_UNIT_TO_US = {"s": 1_000_000.0, "ms": 1_000.0, "us": 1.0, "ns": 0.001}


def decode_iteration(iteration: int, iter_offset: int):
    """
    Return (series, steps, seeds, kind) for a given raw iteration number.
    `iter_offset` is the smallest raw iteration number seen across the
    whole file set (0 for backends that number iterations from 0, 1 for
    backends that number from 1) - subtracting it normalizes any numbering
    scheme onto the same 1-based, 20-per-series formula.
    """
    normalized = iteration - iter_offset + 1
    series = (normalized - 1) // 20 + 1
    rel = (normalized - 1) % 20 + 1
    if rel <= 10:
        steps = rel * 1000
        seeds = 10000
        kind = "steps"
    else:
        j = rel - 10
        seeds = j * 10000
        steps = 1000
        kind = "seeds"
    return series, steps, seeds, kind


def parse_filename(filename: str, iter_offset: int):
    """Extract (test_type, table_num, steps, seeds, kind, series) from a table filename."""
    m = FILENAME_PATTERN.match(filename)
    if not m:
        return None
    test_type = m.group("type")
    table_num = int(m.group("table"))
    iteration = int(m.group("iter"))
    series, steps, seeds, kind = decode_iteration(iteration, iter_offset)
    return {
        "test_type": test_type,
        "table_num": table_num,
        "steps": steps,
        "seeds": seeds,
        "kind": kind,
        "series": series,
        "value_in_name": int(m.group("value")),
    }


def read_table(filepath: str):
    """
    Read a table CSV. Returns (header, data_rows) where data_rows is a list
    of row lists. Drops an nvprof "units" row if present (a row with no
    digit characters at all, e.g. ",%,ms,,ms,ms,ms,").
    """
    with open(filepath, "r", newline="") as f:
        rows = list(csv.reader(f))

    if not rows:
        return [], []

    header = rows[0]
    rest = rows[1:]

    units_row = None
    if rest and not any(ch.isdigit() for ch in "".join(rest[0])):
        units_row = rest[0]
        rest = rest[1:]

    return header, units_row, rest


def is_numeric(value: str) -> bool:
    if value is None or value == "":
        return False
    try:
        float(value)
        return True
    except ValueError:
        return False


def classify_columns(header, units_row, data_rows):
    """
    Decide which columns are "identity" (used to match rows across repeats)
    vs "measurement" (numeric, to be averaged). Columns in DROP_COLUMNS are
    excluded entirely. A column is a measurement if every non-empty value in
    it, across all data_rows, parses as a number.
    """
    keep_idx = [i for i, name in enumerate(header) if name not in DROP_COLUMNS]

    numeric_flags = []
    for i in keep_idx:
        values = [row[i] for row in data_rows if i < len(row)]
        non_empty = [v for v in values if v != ""]
        numeric_flags.append(bool(non_empty) and all(is_numeric(v) for v in non_empty))

    identity_idx = [keep_idx[k] for k, is_num in enumerate(numeric_flags) if not is_num]
    measurement_idx = [keep_idx[k] for k, is_num in enumerate(numeric_flags) if is_num]

    # Figure out a time-unit multiplier per measurement column, from the units row.
    multipliers = {}
    if units_row:
        for i in measurement_idx:
            unit = units_row[i].strip() if i < len(units_row) else ""
            if unit in TIME_UNIT_TO_US:
                multipliers[i] = TIME_UNIT_TO_US[unit]

    return identity_idx, measurement_idx, multipliers


def average_group(files_in_group):
    """
    Given a list of table CSV filepaths (the repeats of one test tuple),
    return (out_header, out_rows) with measurement columns averaged across
    all matching rows (matched on identity columns) across all files.
    """
    all_header = None
    identity_idx = measurement_idx = None
    sums = defaultdict(lambda: defaultdict(float))
    counts = defaultdict(lambda: defaultdict(int))
    identity_values_by_key = {}

    for filepath in files_in_group:
        header, units_row, data_rows = read_table(filepath)
        if not header:
            continue

        if all_header is None:
            all_header = header
            identity_idx, measurement_idx, _ = classify_columns(
                header, units_row, data_rows
            )

        # Recompute per-file multipliers (each file may have picked a different unit).
        _, _, multipliers = classify_columns(header, units_row, data_rows)

        for row in data_rows:
            if len(row) < len(header):
                row = row + [""] * (len(header) - len(row))
            key = tuple(row[i] for i in identity_idx)
            identity_values_by_key[key] = key
            for i in measurement_idx:
                val = row[i]
                if val == "":
                    continue
                num = float(val)
                if i in multipliers:
                    num *= multipliers[i]
                sums[key][i] += num
                counts[key][i] += 1

    if all_header is None:
        return None, None

    out_header = [all_header[i] for i in identity_idx] + [
        all_header[i] for i in measurement_idx
    ]

    out_rows = []
    for key, id_vals in identity_values_by_key.items():
        row_out = list(id_vals)
        for i in measurement_idx:
            c = counts[key][i]
            avg = sums[key][i] / c if c else ""
            row_out.append(avg)
        out_rows.append(row_out)

    return out_header, out_rows


def main():
    parser = argparse.ArgumentParser(
        description="Average repeated test-tuple table CSVs produced by split_summary_csv.py"
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Directory containing the *_table*.csv files (default: current directory)",
    )
    args = parser.parse_args()

    all_files = glob.glob(os.path.join(args.directory, "*.csv"))

    # Auto-detect whether iterations are numbered from 0 or from 1 (varies by
    # backend/tool), so the same 3x20-series decoding works for both.
    raw_iterations = []
    for filepath in all_files:
        m = FILENAME_PATTERN.match(os.path.basename(filepath))
        if m:
            raw_iterations.append(int(m.group("iter")))
    iter_offset = min(raw_iterations) if raw_iterations else 1
    print(f"Detected iteration numbering starting at {iter_offset}.")

    groups = defaultdict(list)
    unmatched = []
    for filepath in all_files:
        info = parse_filename(os.path.basename(filepath), iter_offset)
        if info is None:
            unmatched.append(filepath)
            continue
        key = (info["test_type"], info["table_num"], info["steps"], info["seeds"])
        groups[key].append(filepath)

    if unmatched:
        print(
            f"Skipped {len(unmatched)} file(s) that didn't match the expected naming pattern."
        )

    if not groups:
        print(f"No matching table files found in '{args.directory}'.")
        return

    out_dir = os.path.join(args.directory, "averagedResults")
    os.makedirs(out_dir, exist_ok=True)

    for (test_type, table_num, steps, seeds), files_in_group in sorted(groups.items()):
        out_header, out_rows = average_group(files_in_group)
        if out_header is None:
            continue

        out_name = f"{test_type}_table{table_num}_steps{steps}_seeds{seeds}.csv"
        out_path = os.path.join(out_dir, out_name)
        with open(out_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(out_header)
            writer.writerows(out_rows)

        print(
            f"{out_name}  <-  {len(files_in_group)} file(s): "
            f"{[os.path.basename(f) for f in files_in_group]}"
        )


if __name__ == "__main__":
    main()
