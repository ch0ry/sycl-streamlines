#!/usr/bin/env python3
"""
amd_roofline.py

Builds a roofline analysis from AMD Omniperf/rocprof-compute output, laid out as:

    workloads/<value>-<steps|seeds>-<iteration>/MI210/pmc_perf.csv
    workloads/<value>-<steps|seeds>-<iteration>/MI210/roofline.csv

Unlike the nvprof pipeline, this data is already correctly labeled (no
messed-up "-steps-" naming to decode) and pmc_perf.csv is a single raw
per-dispatch trace containing everything needed (VALU/MFMA instruction
counts, L2<->Fabric request counts, and start/end timestamps) - there's no
separate metrics/profile split.

For each (steps, seeds) tuple (3 repeats - one per series):
  1. Reads pmc_perf.csv, finds the dominant kernel (the one invoked most -
     this drops one-time setup/init kernels).
  2. Computes, per dispatch, using AMD's documented VALU/MFMA FLOP-counting
     convention and L2<->Fabric byte-counting convention:
        Scalar FLOPs = 64 * (ADD + MUL + TRANS + 2*FMA)   [per precision]
        MFMA FLOPs   = 256 * MFMA_MOPS  (32/64-bit) or 1024 * MFMA_MOPS (16-bit)
        Load (bytes) = 32*RDREQ_32B + 64*(RDREQ_sum - RDREQ_32B)
        Store (bytes)= 64*WRREQ_64B + 32*(WRREQ_sum - WRREQ_64B)
     summed across every dispatch of the dominant kernel, across all 3
     repeats.
  3. Duration = sum of (End_Timestamp - Start_Timestamp) across those
     dispatches (timestamps are nanoseconds).
  4. AI = Total FLOPs / Total Bytes; Achieved = Total FLOPs / Total Duration.
  5. Reads roofline.csv (any one repeat's copy - it measures the GPU itself,
     not the workload) for empirically-measured ceilings (HBM bandwidth,
     FP32/FP64 peak FLOP/s) instead of using textbook peak specs.

Usage:
    python amd_roofline.py [workloads directory]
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

FOLDER_PATTERN = re.compile(r"^(?P<value>\d+)-(?P<type>steps|seeds)-(?P<iter>\d+)$")


def decode_tuple(value: int, sweep_type: str):
    """Folder names already state which variable was swept - no math needed."""
    if sweep_type == "steps":
        return value, 10000
    else:
        return 1000, value


def load_csv_dicts(filepath):
    with open(filepath, "r", newline="") as f:
        return list(csv.DictReader(f))


def gfloat(row, col):
    v = row.get(col, "")
    if v is None or v == "":
        return 0.0
    return float(v)


def pick_main_kernel(rows):
    """
    Return the Kernel_Name invoked the most times, excluding any invoked
    only once (one-time setup/init kernels, e.g. buffer construction).
    """
    counts = defaultdict(int)
    for row in rows:
        counts[row["Kernel_Name"]] += 1
    candidates = {k: v for k, v in counts.items() if v > 1}
    if not candidates:
        candidates = counts
    if not candidates:
        return None
    return max(candidates, key=candidates.get)


def row_flops_bytes_duration(row):
    """Compute (flops, bytes, duration_ns) for a single dispatch row."""

    def scalar(precision):
        return 64.0 * (
            gfloat(row, f"SQ_INSTS_VALU_ADD_{precision}")
            + gfloat(row, f"SQ_INSTS_VALU_MUL_{precision}")
            + gfloat(row, f"SQ_INSTS_VALU_TRANS_{precision}")
            + 2.0 * gfloat(row, f"SQ_INSTS_VALU_FMA_{precision}")
        )

    scalar_flops = scalar("F16") + scalar("F32") + scalar("F64")
    mfma_flops = (
        256.0 * gfloat(row, "SQ_INSTS_VALU_MFMA_MOPS_F32")
        + 256.0 * gfloat(row, "SQ_INSTS_VALU_MFMA_MOPS_F64")
        + 1024.0 * gfloat(row, "SQ_INSTS_VALU_MFMA_MOPS_F16")
        + 1024.0 * gfloat(row, "SQ_INSTS_VALU_MFMA_MOPS_BF16")
    )
    flops = scalar_flops + mfma_flops

    rdreq_32b = gfloat(row, "TCC_EA_RDREQ_32B_sum")
    rdreq_total = gfloat(row, "TCC_EA_RDREQ_sum")
    wrreq_64b = gfloat(row, "TCC_EA_WRREQ_64B_sum")
    wrreq_total = gfloat(row, "TCC_EA_WRREQ_sum")

    load_bytes = 32.0 * rdreq_32b + 64.0 * max(rdreq_total - rdreq_32b, 0.0)
    store_bytes = 64.0 * wrreq_64b + 32.0 * max(wrreq_total - wrreq_64b, 0.0)
    total_bytes = load_bytes + store_bytes

    duration_ns = gfloat(row, "End_Timestamp") - gfloat(row, "Start_Timestamp")

    return flops, total_bytes, duration_ns


def analyze_pmc_file(filepath):
    """Return (flops, bytes, duration_ns, kernel_name) aggregated over the dominant kernel's dispatches."""
    rows = load_csv_dicts(filepath)
    kernel = pick_main_kernel(rows)
    if kernel is None:
        return None

    total_flops = total_bytes = total_duration_ns = 0.0
    for row in rows:
        if row["Kernel_Name"] != kernel:
            continue
        f, b, d = row_flops_bytes_duration(row)
        total_flops += f
        total_bytes += b
        total_duration_ns += d

    return total_flops, total_bytes, total_duration_ns, kernel


def load_roofline_ceilings(filepath):
    rows = load_csv_dicts(filepath)
    if not rows:
        return None
    row = rows[0]
    return {
        "hbm_bw_gbps": gfloat(row, "HBMBw"),
        "l2_bw_gbps": gfloat(row, "L2Bw"),
        "peak_fp32_gflops": gfloat(row, "FP32Flops"),
        "peak_fp64_gflops": gfloat(row, "FP64Flops"),
    }


def collect_points(base_dir):
    """Group all (value, type) folders into (steps, seeds) tuples with up to 3 repeats each."""
    folders = []
    for path in glob.glob(os.path.join(base_dir, "*")):
        name = os.path.basename(path)
        m = FOLDER_PATTERN.match(name)
        if m and os.path.isdir(path):
            folders.append((m.group("value"), m.group("type"), path))

    groups = defaultdict(list)
    for value, sweep_type, path in folders:
        steps, seeds = decode_tuple(int(value), sweep_type)
        groups[(steps, seeds)].append(path)

    points = []
    ceilings = None
    for (steps, seeds), paths in sorted(groups.items()):
        total_flops = total_bytes = total_duration_ns = 0.0
        kernel_name = None
        n_repeats = 0

        for path in paths:
            pmc_path = os.path.join(path, "MI210", "pmc_perf.csv")
            if not os.path.exists(pmc_path):
                continue
            result = analyze_pmc_file(pmc_path)
            if result is None:
                continue
            f, b, d, kernel_name = result
            total_flops += f
            total_bytes += b
            total_duration_ns += d
            n_repeats += 1

            if ceilings is None:
                roof_path = os.path.join(path, "MI210", "roofline.csv")
                if os.path.exists(roof_path):
                    ceilings = load_roofline_ceilings(roof_path)

        if not total_bytes or not total_duration_ns:
            continue

        ai = total_flops / total_bytes
        gflops = (total_flops / (total_duration_ns * 1e-9)) / 1e9

        points.append(
            {
                "steps": steps,
                "seeds": seeds,
                "kernel": kernel_name,
                "ai": ai,
                "gflops": gflops,
                "n_repeats": n_repeats,
            }
        )

    return points, ceilings


def classify_sweep(steps, seeds):
    if steps == 1000 and seeds == 10000:
        return "baseline"
    if seeds == 10000:
        return "steps sweep"
    if steps == 1000:
        return "seeds sweep"
    return "other"


def plot_roofline(points, ceilings, out_path):
    peak_sp = ceilings["peak_fp32_gflops"]
    peak_dp = ceilings["peak_fp64_gflops"]
    bw = ceilings["hbm_bw_gbps"]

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
        label=f"FP32 peak ({peak_sp:.0f} GFLOP/s, empirical)",
        zorder=2,
    )
    ax.plot(
        x,
        dp_roof,
        color="#c05621",
        linewidth=2,
        linestyle="--",
        label=f"FP64 peak ({peak_dp:.0f} GFLOP/s, empirical)",
        zorder=2,
    )

    marker_by_sweep = {
        "steps sweep": "o",
        "seeds sweep": "s",
        "baseline": "*",
        "other": "^",
    }
    for p in points:
        sweep = classify_sweep(p["steps"], p["seeds"])
        marker = marker_by_sweep.get(sweep, "^")
        bound = "Memory-bound" if p["ai"] < ridge_sp else "Compute-bound"
        color = "#c53030" if bound == "Memory-bound" else "#2f855a"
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
        p["bound"] = bound

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Arithmetic Intensity (FLOP/Byte)")
    ax.set_ylabel("Performance (GFLOP/s)")
    ax.set_title("Roofline Analysis — AMD Instinct MI210 (empirical ceilings)")
    ax.grid(True, which="both", linestyle=":", linewidth=0.5)

    from matplotlib.lines import Line2D

    ceiling_handles, _ = ax.get_legend_handles_labels()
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
        for b, c in [("Memory-bound", "#c53030"), ("Compute-bound", "#2f855a")]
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
        description="Build a roofline analysis from AMD Omniperf pmc_perf.csv data."
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default="workloads",
        help="Directory containing the <value>-<steps|seeds>-<iter> folders (default: workloads)",
    )
    parser.add_argument("--out", default="amd_roofline.png", help="Output PNG path")
    args = parser.parse_args()

    points, ceilings = collect_points(args.directory)
    if not points:
        print(f"No matching workload folders found in '{args.directory}'.")
        return
    if ceilings is None:
        print(
            "Warning: no roofline.csv found - cannot plot without empirical ceilings."
        )
        return

    out_path = os.path.join(args.directory, args.out)
    plot_roofline(points, ceilings, out_path)

    summary_path = os.path.join(args.directory, "amd_roofline_summary.csv")
    with open(summary_path, "w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "steps",
                "seeds",
                "kernel",
                "ai",
                "gflops",
                "bound",
                "n_repeats",
            ],
        )
        writer.writeheader()
        writer.writerows(points)
    print(f"Saved summary table to {summary_path}")

    for p in points:
        print(
            f"steps={p['steps']}, seeds={p['seeds']}: AI={p['ai']:.4f} FLOP/Byte, "
            f"{p['gflops']:.2f} GFLOP/s, {p['bound']} ({p['n_repeats']} repeat(s))"
        )


if __name__ == "__main__":
    main()
