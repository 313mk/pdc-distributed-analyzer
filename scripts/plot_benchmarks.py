#!/usr/bin/env python3
"""Phase 5 benchmark charts from results/benchmarks/summary.csv.

Reads the summary written by run_benchmarks.py, takes per-config medians and
emits report-ready charts to results/benchmarks/charts/:

  e1_speedup.png        thread scaling + ideal line + fitted Amdahl curve
  e1_efficiency.png     parallel efficiency per thread count
  e1_stage_profile.png  fetch vs analyze time per page (the serial-stage evidence)
  e2_workers.png        throughput vs worker count + linear ideal
  e3_batch.png          throughput per batch size

Usage: python scripts/plot_benchmarks.py
"""

import csv
import math
import os
import statistics

import matplotlib
import matplotlib.pyplot as plt
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUMMARY = os.path.join(ROOT, "results", "benchmarks", "summary.csv")
CHART_DIR = os.path.join(ROOT, "results", "benchmarks", "charts")

# ─── style (charts skill: low-saturation, no top/right spines, faint grid) ───
C_ACCENT = "#0077BB"   # colorblind-safe blue
C_SECOND = "#009988"   # colorblind-safe teal
C_ORANGE = "#EE7733"
G900, G700, G500, G400, G300, G200 = ("#111827", "#374151", "#6B7280",
                                      "#9CA3AF", "#D1D5DB", "#E5E7EB")

plt.rcParams.update({
    "font.sans-serif": ["DejaVu Sans"],
    "axes.unicode_minus": False,
    "figure.facecolor": "#FFFFFF",
    "axes.facecolor": "#FFFFFF",
    "axes.edgecolor": G200,
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": False,
    "xtick.major.size": 0,
    "ytick.major.size": 0,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "axes.labelsize": 11,
    "axes.titlesize": 15,
    "axes.titleweight": "bold",
    "axes.titlepad": 14,
    "legend.frameon": False,
    "legend.fontsize": 10,
    "figure.dpi": 200,
    "savefig.dpi": 200,
    "savefig.bbox": "tight",
    "savefig.facecolor": "#FFFFFF",
    "savefig.pad_inches": 0.3,
})


def clean_axis(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.yaxis.grid(True, alpha=0.08, color=G300)
    ax.set_axisbelow(True)


def save(fig, name):
    path = os.path.join(CHART_DIR, name)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    print(f"[plot] {path} ({os.path.getsize(path) // 1024} KB)")


def load_rows():
    if not os.path.exists(SUMMARY):
        sys_exit()
    rows = []
    with open(SUMMARY) as fh:
        for row in csv.DictReader(fh):
            rows.append({
                "exp": row["experiment"], "config": row["config"],
                "workers": int(row["workers"]), "threads": int(row["threads"]),
                "batch": int(row["batch"]) if row["batch"] else 0,
                "wall": float(row["wall_ms"]), "pps": float(row["throughput_pps"]),
                "fetch": float(row["avg_fetch_ms"]), "analyze": float(row["avg_analyze_ms"]),
            })
    return rows


def sys_exit():
    print(f"no summary found at {SUMMARY} - run scripts/run_benchmarks.py first")
    raise SystemExit(1)


def median_by(rows, key_field):
    """groups rows by key_field, returns {key: median throughput pps} (+ wall for e1)"""
    groups = {}
    for row in rows:
        groups.setdefault(row[key_field], []).append(row)
    pps = {k: statistics.median(r["pps"] for r in g) for k, g in groups.items()}
    wall = {k: statistics.median(r["wall"] for r in g) for k, g in groups.items()}
    return pps, wall


def amdahl_fit(threads, speedups):
    """least-squares serial fraction f for speedup(N) = 1 / (f + (1-f)/N)"""
    best_f, best_err = 0.5, float("inf")
    f = 0.005
    while f < 1.0:
        err = sum((s - 1.0 / (f + (1.0 - f) / n)) ** 2 for n, s in zip(threads, speedups))
        if err < best_err:
            best_err, best_f = err, f
        f += 0.005
    return best_f


def e1_charts(rows):
    e1 = [r for r in rows if r["exp"] == "E1_thread_scaling"]
    if not e1:
        return
    threads_list = sorted({r["threads"] for r in e1})
    pps, wall = median_by(e1, "threads")
    base_wall = wall[threads_list[0]]
    speedups = [base_wall / wall[t] for t in threads_list]
    effs = [s / t * 100.0 for t, s in zip(threads_list, speedups)]
    f = amdahl_fit(threads_list, speedups)

    # ── speedup + ideal + amdahl ──
    fig, ax = plt.subplots(figsize=(9, 5.6), constrained_layout=True)
    ideal = [float(t) for t in threads_list]
    amdahl = [1.0 / (f + (1.0 - f) / t) for t in threads_list]
    ax.plot(threads_list, ideal, color=G400, lw=1.5, ls="--", label="ideal (linear)")
    ax.plot(threads_list, amdahl, color=C_SECOND, lw=1.5, ls="--",
            label=f"Amdahl fit (serial fraction f = {f:.2f})")
    ax.plot(threads_list, speedups, color=C_ACCENT, lw=2.5, marker="o", ms=6,
            markerfacecolor="white", markeredgewidth=2, markeredgecolor=C_ACCENT,
            label="measured (median of reps)")
    for t, s in zip(threads_list, speedups):
        ax.annotate(f"{s:.2f}x", (t, s), textcoords="offset points", xytext=(0, 9),
                    ha="center", fontsize=10, color=G700, fontweight="bold")
    ax.set_xticks(threads_list)
    ax.set_ylim(0, max(max(ideal), max(speedups)) * 1.2)
    ax.set_xlabel("consumer threads (one worker)")
    ax.set_ylabel("speedup vs 1 thread")
    ax.set_title(f"Thread scaling: analyze parallelizes, the single fetcher caps "
                 f"speedup near {speedups[-1]:.2f}x", loc="left")
    ax.legend(loc="upper left", bbox_to_anchor=(0.02, 0.98))
    clean_axis(ax)
    save(fig, "e1_speedup.png")

    # ── efficiency bars ──
    fig, ax = plt.subplots(figsize=(9, 5.2), constrained_layout=True)
    colors = [G200] * len(threads_list)
    colors[effs.index(max(effs))] = C_ACCENT
    bars = ax.bar([str(t) for t in threads_list], effs, color=colors, width=0.55,
                  zorder=3, edgecolor="white")
    for bar, v in zip(bars, effs):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(effs) * 0.02,
                f"{v:.0f}%", ha="center", va="bottom", fontsize=10,
                color=G900 if v == max(effs) else G500,
                fontweight="bold" if v == max(effs) else "normal")
    ax.set_ylim(0, max(effs) * 1.18)
    ax.set_xlabel("consumer threads (one worker)")
    ax.set_ylabel("parallel efficiency (%)")
    ax.set_title(f"Efficiency drops as threads pile onto one fetch thread "
                 f"(best: {max(effs):.0f}% at {threads_list[effs.index(max(effs))]} threads)",
                 loc="left")
    clean_axis(ax)
    save(fig, "e1_efficiency.png")

    # ── stage profile ──
    fetch = [statistics.median(r["fetch"] for r in e1 if r["threads"] == t)
             for t in threads_list]
    analyze = [statistics.median(r["analyze"] for r in e1 if r["threads"] == t)
               for t in threads_list]
    fig, ax = plt.subplots(figsize=(9, 5.2), constrained_layout=True)
    x = np.arange(len(threads_list))
    w = 0.35
    ax.bar(x - w / 2, fetch, w, color=C_ACCENT, label="fetch (single producer thread)",
           zorder=3, edgecolor="white")
    ax.bar(x + w / 2, analyze, w, color=G400, label="analyze (thread pool)",
           zorder=3, edgecolor="white")
    for xi, v in zip(x - w / 2, fetch):
        ax.text(xi, v + max(fetch + analyze) * 0.02, f"{v:.2f}", ha="center", va="bottom",
                fontsize=9, color=G700)
    for xi, v in zip(x + w / 2, analyze):
        ax.text(xi, v + max(fetch + analyze) * 0.02, f"{v:.2f}", ha="center", va="bottom",
                fontsize=9, color=G500)
    ax.set_xticks(x)
    ax.set_xticklabels([str(t) for t in threads_list])
    ax.set_ylim(0, max(fetch + analyze) * 1.2)
    ax.set_xlabel("consumer threads (one worker)")
    ax.set_ylabel("avg ms per page")
    ax.set_title("Stage profile: fetch time stays flat while analyze spreads across threads",
                 loc="left")
    ax.legend(loc="upper left", bbox_to_anchor=(0.02, 0.98))
    clean_axis(ax)
    save(fig, "e1_stage_profile.png")
    return f


def e2_chart(rows):
    e2 = [r for r in rows if r["exp"] == "E2_worker_scaling"]
    if not e2:
        return
    workers_list = sorted({r["workers"] for r in e2})
    pps, _ = median_by(e2, "workers")
    vals = [pps[w] for w in workers_list]
    ideal = [vals[0] * w for w in workers_list]

    fig, ax = plt.subplots(figsize=(9, 5.6), constrained_layout=True)
    ax.plot(workers_list, ideal, color=G400, lw=1.5, ls="--",
            label="linear ideal (from 1-worker baseline)")
    ax.plot(workers_list, vals, color=C_ACCENT, lw=2.5, marker="o", ms=6,
            markerfacecolor="white", markeredgewidth=2, markeredgecolor=C_ACCENT,
            label="measured (median of reps)")
    for w, v in zip(workers_list, vals):
        ax.annotate(f"{v:.0f} pps", (w, v), textcoords="offset points", xytext=(0, 9),
                    ha="center", fontsize=10, color=G700, fontweight="bold")
    ax.set_xticks(workers_list)
    ax.set_ylim(0, max(max(ideal), max(vals)) * 1.2)
    ax.set_xlabel("worker nodes (4 threads each)")
    ax.set_ylabel("cluster throughput (pages/s)")
    speedup = vals[-1] / vals[0]
    ax.set_title(f"Worker scaling: {workers_list[-1]} nodes give {speedup:.2f}x the "
                 f"throughput of one", loc="left")
    ax.legend(loc="upper left", bbox_to_anchor=(0.02, 0.98))
    clean_axis(ax)
    save(fig, "e2_workers.png")


def e3_chart(rows):
    e3 = [r for r in rows if r["exp"] == "E3_batch_sweep"]
    if not e3:
        return
    batches = sorted({r["batch"] for r in e3})
    pps, _ = median_by(e3, "batch")
    vals = [pps[b] for b in batches]
    fig, ax = plt.subplots(figsize=(9, 5.2), constrained_layout=True)
    colors = [G200] * len(batches)
    colors[vals.index(max(vals))] = C_ACCENT
    bars = ax.bar([str(b) for b in batches], vals, color=colors, width=0.55,
                  zorder=3, edgecolor="white")
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(vals) * 0.02,
                f"{v:.0f}", ha="center", va="bottom", fontsize=10,
                color=G900 if v == max(vals) else G500,
                fontweight="bold" if v == max(vals) else "normal")
    ax.set_ylim(0, max(vals) * 1.18)
    ax.set_xlabel("batch size (urls per ASSIGN)")
    ax.set_ylabel("cluster throughput (pages/s)")
    ax.set_title(f"Batch-size sweep: batch {batches[vals.index(max(vals))]} balances "
                 f"scheduling overhead vs reassignment granularity", loc="left")
    clean_axis(ax)
    save(fig, "e3_batch.png")


def main():
    os.makedirs(CHART_DIR, exist_ok=True)
    rows = load_rows()
    f = e1_charts(rows)
    e2_chart(rows)
    e3_chart(rows)
    if f is not None:
        print(f"[plot] fitted Amdahl serial fraction: f = {f:.3f}")
    print("[plot] charts -> " + CHART_DIR)


if __name__ == "__main__":
    main()
