#!/usr/bin/env python3
"""
split_summary_csv.py

Finds all .csv files in a directory and, for each file:
    1. Removes any line starting with "==" (e.g. nvprof header/footer noise).
    2. Splits the remaining content into separate tables wherever a blank
       line occurs.
    3. Writes each table out to its own CSV file, inside a "processedFiles"
       subfolder of the searched directory, named:
    <original_name>_table1.csv, <original_name>_table2.csv, etc.

Usage:
    python split_summary_csv.py [directory]

If no directory is given, the current working directory is searched.
"""

import argparse
import glob
import os


def find_csv_files(directory: str):
    """Return all .csv files in `directory` (non-recursive)."""
    return glob.glob(os.path.join(directory, "*.csv"))


def split_into_tables(lines):
    """
    Given a list of raw lines (with newline characters), drop lines that
    start with '==' and split the remainder into tables on blank lines.
    Returns a list of tables, where each table is a list of lines.
    """
    # Remove lines that start with "==" (ignoring leading whitespace)
    cleaned = [line for line in lines if not line.lstrip().startswith("==")]

    tables = []
    current_table = []
    for line in cleaned:
        if line.strip() == "":
            if current_table:
                tables.append(current_table)
                current_table = []
        else:
            current_table.append(line)

    if current_table:
        tables.append(current_table)

    return tables


def process_file(filepath: str, out_dir: str):
    """Process a single file, writing out one CSV per detected table into out_dir."""
    with open(filepath, "r", newline="") as f:
        lines = f.readlines()

    tables = split_into_tables(lines)

    base_name = os.path.splitext(os.path.basename(filepath))[0]

    written_files = []
    for i, table in enumerate(tables, start=1):
        out_name = f"{base_name}_table{i}.csv"
        out_path = os.path.join(out_dir, out_name)
        with open(out_path, "w", newline="") as f:
            f.writelines(table)
        written_files.append(out_path)

    return written_files


def main():
    parser = argparse.ArgumentParser(
        description="Split any .csv file(s) into separate tables on blank lines."
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Directory to search for CSV files (default: current directory)",
    )
    args = parser.parse_args()

    csv_files = find_csv_files(args.directory)

    if not csv_files:
        print(f"No .csv files found in '{args.directory}'.")
        return

    out_dir = os.path.join(args.directory, "processedFiles")
    os.makedirs(out_dir, exist_ok=True)

    for filepath in csv_files:
        outputs = process_file(filepath, out_dir)
        print(f"{filepath} -> {len(outputs)} table(s):")
        for out in outputs:
            print(f"    {out}")


if __name__ == "__main__":
    main()
