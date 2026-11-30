#!/usr/bin/env python3
"""
roofline_analysis.py

Builds a roofline plot from the averaged CSVs produced by
average_test_tuples.py. For every (steps, seeds) test tuple that has both
a metrics table and a profile table, it:

  1. Picks the "main" kernel for that tuple (the one with the most
     Invocations - i.e. the per-step hot kernel, not a one-time setup
     kernel).
  2. Computes:
        Total FLOPs   = flop_count_sp (Avg) + flop_count_dp (Avg)
        Total Bytes   = dram_read_bytes (Avg) + dram_write_bytes (Avg)
        Arithmetic Intensity (AI) = Total FLOPs / Total Bytes   [FLOP/Byte]
        Achieved Perf = Total FLOPs / Duration                  [GFLOP/s]
     using that kernel's Duration (Avg, in microseconds -> seconds) from
     the matching profile table.
  3. Plots all tuples as points on a log-log roofline chart against the
     GPU's theoretical peak single- and double-precision compute ceilings
     and its peak memory-bandwidth ceiling.

GPU peak specs are hardcoded for the device seen in your data (GeForce
GTX Titan X / Maxwell GM200): 6144 GFLOP/s SP, 192 GFLOP/s DP (1/32 of SP),
336.5 GB/s memory bandwidth. Edit GPU_SPECS below if you profile on a
different card.

Usage:
    python roofline_analysis.py [averagedResults directory]
"""

import argparse
import csv
import glob
import os
import re
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# ---- GPU peak specs (edit if profiling a different card) ----
GPU_SPECS = {
    "peak_sp_gflops": 6144.0,  # 3072 cores * 2 FLOP/cycle * 1.0 GHz base clock
    "peak_dp_gflops": 192.0,  # 1/32 of SP on Maxwell GM200
    "peak_bw_gbps": 336.5,  # GB/s, 384-bit bus @ 7 Gbps effective
}

FILENAME_PATTERN = re.compile(
    r"^(?P<type>metrics|profile)_table(?P<table>\d+)_steps(?P<steps>\d+)_seeds(?P<seeds>\d+)\.csv$"
)


def load_csv_dicts(filepath):
    with open(filepath, "r", newline="") as f:
        return list(csv.DictReader(f))


# Kernel-selection rules: the per-step kernel of interest mentions both of
# these (case-insensitive substring match)...
KERNEL_INCLUDE_KEYWORDS = ["for_each", "integrator_rk4"]
# ...but so do other one-time setup kernels (e.g. the seed-generator kernel
# and a one-time uninitialized_fill kernel), so anything matching an exclude
# keyword is dropped first.
KERNEL_EXCLUDE_KEYWORDS = ["seed_generator"]


def pick_main_kernel(metrics_rows):
    """
    Group metrics rows by Kernel and pick the one representing the real
    per-step hot kernel.

    Primary rule (works for CUDA/Thrust-style demangled names): filter to
    kernels whose name contains all of KERNEL_INCLUDE_KEYWORDS and none of
    KERNEL_EXCLUDE_KEYWORDS (case-insensitive), then take the one with the
    highest total Invocations.

    Fallback (for backends like SYCL/AdaptiveCpp whose kernel names are
    anonymous mangled lambdas with no semantic keywords to match on): drop
    any kernel invoked only once (treated as one-time setup/init - e.g.
    buffer construction, RNG seeding), then take whichever remains with the
    highest invocation count.
    """
    invocations_by_kernel = defaultdict(float)
    filtered_invocations_by_kernel = defaultdict(float)
    for row in metrics_rows:
        name = row["Kernel"]
        lname = name.lower()
        invocations_by_kernel[name] = max(
            invocations_by_kernel[name], float(row["Invocations"] or 0)
        )
        if not all(kw.lower() in lname for kw in KERNEL_INCLUDE_KEYWORDS):
            continue
        if any(kw.lower() in lname for kw in KERNEL_EXCLUDE_KEYWORDS):
            continue
        filtered_invocations_by_kernel[name] = max(
            filtered_invocations_by_kernel[name], float(row["Invocations"] or 0)
        )

    if filtered_invocations_by_kernel:
        return max(
            filtered_invocations_by_kernel, key=filtered_invocations_by_kernel.get
        )

    if not invocations_by_kernel:
        return None

    # Fallback: exclude one-time (Invocations == 1) kernels, then take the
    # remaining kernel with the most invocations. If everything was invoked
    # only once, fall back further to the overall max.
    candidates = {k: v for k, v in invocations_by_kernel.items() if v > 1}
    if not candidates:
        candidates = invocations_by_kernel
    return max(candidates, key=candidates.get)


def metric_value(metrics_rows, kernel, metric_name):
    for row in metrics_rows:
        if row["Kernel"] == kernel and row["Metric Name"] == metric_name:
            return float(row["Avg"])
    return 0.0


def duration_for_kernel(profile_rows, kernel):
    for row in profile_rows:
        if row.get("Name") == kernel and row.get("Duration"):
            return float(
                row["Duration"]
            )  # microseconds (already normalized by average_test_tuples.py)
    return None


def collect_points(directory, specs):
    """Scan directory for matching metrics/profile table pairs and compute one roofline point per tuple."""
    files_by_key = defaultdict(dict)
    for filepath in glob.glob(os.path.join(directory, "*.csv")):
        m = FILENAME_PATTERN.match(os.path.basename(filepath))
        if not m:
            continue
        key = (int(m.group("table")), int(m.group("steps")), int(m.group("seeds")))
        files_by_key[key][m.group("type")] = filepath

    points = []
    for (table_num, steps, seeds), files in sorted(files_by_key.items()):
        if "metrics" not in files or "profile" not in files:
            continue  # need both to compute a roofline point

        metrics_rows = load_csv_dicts(files["metrics"])
        profile_rows = load_csv_dicts(files["profile"])

        kernel = pick_main_kernel(metrics_rows)
        if kernel is None:
            continue

        flops = metric_value(metrics_rows, kernel, "flop_count_sp") + metric_value(
            metrics_rows, kernel, "flop_count_dp"
        )
        total_bytes = metric_value(
            metrics_rows, kernel, "dram_read_bytes"
        ) + metric_value(metrics_rows, kernel, "dram_write_bytes")
        duration_us = duration_for_kernel(profile_rows, kernel)

        if not total_bytes or not duration_us:
            continue

        duration_s = duration_us / 1_000_000.0
        ai = flops / total_bytes
        gflops = (flops / duration_s) / 1e9

        # Classify against whichever ceiling applies to this kernel's precision mix.
        # (This kernel is pure SP in your data - dp flops are 0 - so the SP ridge applies.)
        dp_flops = metric_value(metrics_rows, kernel, "flop_count_dp")
        peak_for_kernel = (
            specs["peak_dp_gflops"]
            if dp_flops > 0 and flops == dp_flops
            else specs["peak_sp_gflops"]
        )
        ridge = peak_for_kernel / specs["peak_bw_gbps"]
        bound = "Memory-bound" if ai < ridge else "Compute-bound"

        points.append(
            {
                "table": table_num,
                "steps": steps,
                "seeds": seeds,
                "kernel": kernel,
                "ai": ai,
                "gflops": gflops,
                "bound": bound,
            }
        )

    return points


def classify_sweep(steps, seeds):
    """Label a tuple by which variable was actually swept (see average_test_tuples.py's decoding)."""
    if steps == 1000 and seeds == 10000:
        return "baseline"
    if seeds == 10000:
        return "steps sweep"
    if steps == 1000:
        return "seeds sweep"
    return "other"


def plot_roofline(points, specs, out_path):
    peak_sp = specs["peak_sp_gflops"]
    peak_dp = specs["peak_dp_gflops"]
    bw = specs["peak_bw_gbps"]

    ridge_sp = peak_sp / bw
    ridge_dp = peak_dp / bw

    ai_min = min([p["ai"] for p in points] + [ridge_dp]) / 4
    ai_max = max([p["ai"] for p in points] + [ridge_sp]) * 4
    x = np.logspace(np.log10(ai_min), np.log10(ai_max), 200)

    mem_bound = bw * x
    sp_roof = np.minimum(mem_bound, peak_sp)
    dp_roof = np.minimum(mem_bound, peak_dp)

    fig, ax = plt.subplots(figsize=(9, 7))
    ax.plot(
        x,
        sp_roof,
        color="#2b6cb0",
        linewidth=2,
        label=f"SP peak ({peak_sp:.0f} GFLOP/s)",
        zorder=2,
    )
    ax.plot(
        x,
        dp_roof,
        color="#c05621",
        linewidth=2,
        linestyle="--",
        label=f"DP peak ({peak_dp:.0f} GFLOP/s)",
        zorder=2,
    )

    # Split points by which variable was swept, and by compute/memory bound,
    # so shape encodes the sweep and color encodes the bound classification -
    # far easier to scan than a text label on every point.
    marker_by_sweep = {
        "steps sweep": "o",
        "seeds sweep": "s",
        "baseline": "*",
        "other": "^",
    }
    color_by_bound = {"Memory-bound": "#c53030", "Compute-bound": "#2f855a"}

    seen_legend = set()
    for p in points:
        sweep = classify_sweep(p["steps"], p["seeds"])
        marker = marker_by_sweep.get(sweep, "^")
        color = color_by_bound.get(p["bound"], "#4a5568")
        size = 220 if sweep == "baseline" else 90
        ax.scatter(
            p["ai"],
            p["gflops"],
            s=size,
            marker=marker,
            color=color,
            edgecolor="white",
            linewidth=0.6,
            alpha=0.85,
            zorder=5,
        )

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Arithmetic Intensity (FLOP/Byte)")
    ax.set_ylabel("Performance (GFLOP/s)")
    ax.set_title("Roofline Analysis — GeForce GTX Titan X")
    ax.grid(True, which="both", linestyle=":", linewidth=0.5)

    # Two-part legend: roofline ceilings (line style) + sweep markers (shape) +
    # bound classification (color), built manually so it stays compact.
    from matplotlib.lines import Line2D

    ceiling_handles, ceiling_labels = ax.get_legend_handles_labels()
    shape_handles = [
        Line2D(
            [0],
            [0],
            marker=m,
            color="w",
            markerfacecolor="#718096",
            markersize=10,
            label=s,
        )
        for s, m in marker_by_sweep.items()
        if any(classify_sweep(p["steps"], p["seeds"]) == s for p in points)
    ]
    color_handles = [
        Line2D(
            [0], [0], marker="o", color="w", markerfacecolor=c, markersize=10, label=b
        )
        for b, c in color_by_bound.items()
        if any(p["bound"] == b for p in points)
    ]
    ax.legend(
        handles=ceiling_handles + shape_handles + color_handles,
        loc="upper left",
        bbox_to_anchor=(1.02, 1.0),
        fontsize=9,
        frameon=False,
    )

    fig.tight_layout()
    fig.savefig(out_path, dpi=150, bbox_inches="tight")
    print(f"Saved roofline plot to {out_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Build a roofline analysis from averaged test-tuple CSVs."
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=".",
        help="Directory containing the averaged metrics_table*/profile_table*.csv files "
        "(default: current directory, e.g. processedFiles/averagedResults)",
    )
    parser.add_argument("--out", default="roofline.png", help="Output PNG path")
    args = parser.parse_args()

    points = collect_points(args.directory, GPU_SPECS)
    if not points:
        print(f"No matching metrics/profile table pairs found in '{args.directory}'.")
        return

    out_path = os.path.join(args.directory, args.out)
    plot_roofline(points, GPU_SPECS, out_path)

    summary_path = os.path.join(args.directory, "roofline_summary.csv")
    with open(summary_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["table", "steps", "seeds", "kernel", "ai", "gflops", "bound"]
        )
        writer.writeheader()
        writer.writerows(points)
    print(f"Saved summary table to {summary_path}")


if __name__ == "__main__":
    main()
