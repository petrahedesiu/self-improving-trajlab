#!/usr/bin/env python3
"""Figures for the lessons experiment, from the tables analyze_results.py wrote.

    python plot_results.py [results_dir]     # default: ./results

Reads pooled_summary.md, pooled_tasks.csv and <run>/attempts.csv; writes PNGs to
<results_dir>/figures.
"""
import csv
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

SCENARIOS = ["A", "S", "P", "B", "C"]
NAMES = {
    "A": "A  baseline",
    "S": "S  static advice",
    "P": "P  prebuilt bank",
    "B": "B  online bank",
    "C": "C  bank + same-task",
}
RUNS = {"rep1": "ASP", "rep2": "ASP", "fwd": "BC", "rev": "BC"}

SURFACE, INK, INK2, MUTED = "#fcfcfb", "#0b0b0b", "#52514e", "#898781"
GRID, AXIS = "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, GRAY = "#2a78d6", "#eb6834", "#b4b2aa"
SEQ = LinearSegmentedColormap.from_list("seq", ["#cde2fb", "#6da7ec", "#256abf", "#0d366b"])

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 10,
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "text.color": INK, "axes.labelcolor": INK2, "xtick.color": MUTED, "ytick.color": INK2,
    "axes.edgecolor": AXIS, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.titlepad": 26,
})


def subtitle(ax, text):
    ax.text(0, 1.0, text, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=9, color=INK2, linespacing=1.3)


def md_table(text, heading):
    """Rows (lists of cells) of the first table after a line starting with `heading`."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip("|").split("|")])
        elif rows:
            break
    return rows[2:]  # drop header and separator


def money(cell):
    return float(cell.replace("$", ""))


def fig_attempts(tasks, per_scenario, out):
    """Per-task attempts to pass under each scenario, with the scenario mean."""
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    for y, s in enumerate(SCENARIOS):
        values = sorted(tasks[s].values())
        seen = {}
        for v in values:  # stack ties vertically so every task stays visible
            n = seen.get(v, 0)
            seen[v] = n + 1
            ax.plot(v, y + 0.13 * (n - (values.count(v) - 1) / 2), "o", ms=7, color=GRAY,
                    mec=SURFACE, mew=1.2, zorder=2)
        mean = float(per_scenario[s][3])
        ax.plot([mean, mean], [y - 0.32, y + 0.32], color=BLUE, lw=3, solid_capstyle="round", zorder=3)
        ax.text(5.35, y, f"{mean:.2f}", va="center", ha="left", color=INK, fontweight="bold")
    ax.text(5.35, -0.75, "mean", va="center", ha="left", color=MUTED, fontsize=9)
    ax.set_yticks(range(len(SCENARIOS)), [NAMES[s] for s in SCENARIOS])
    ax.invert_yaxis()
    ax.set_ylim(len(SCENARIOS) - 0.5, -0.5)
    ax.set_xlim(0.7, 5.3)
    ax.set_xticks([1, 2, 3, 4, 5], ["1", "2", "3", "4", "never"])
    ax.set_xlabel("attempts to first pass (lower is better)")
    ax.xaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.spines["left"].set_visible(False)
    ax.set_title("No lessons condition needed fewer attempts than the baseline")
    subtitle(ax, "Grey dot = one task (mean of its two runs); blue bar = mean over the 5 tasks")
    fig.savefig(out / "attempts_by_scenario.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_paired(paired, out):
    """Paired differences in attempts to pass, with bootstrap 95% intervals."""
    rows = [r for r in paired if r[1].startswith("attempts to pass")]
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    ax.axvline(0, color=AXIS, lw=1.2, zorder=1)
    for y, r in enumerate(rows):
        mean = float(r[3])
        lo, hi = (float(v) for v in re.findall(r"[-+]\d+\.\d+", r[4]))
        ax.plot([lo, hi], [y, y], color=BLUE, lw=2, solid_capstyle="round", zorder=2)
        ax.plot(mean, y, "o", ms=8, color=BLUE, mec=SURFACE, mew=1.5, zorder=3)
        ax.text(2.75, y, f"{mean:+.2f}   p = {r[6]}", va="center", ha="left", color=INK2, fontsize=9)
    labels = [r[0].replace(" - ", " − ") for r in rows]
    ax.set_yticks(range(len(rows)), labels)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    ax.set_xlim(-2.6, 2.6)
    ax.set_xlabel("difference in attempts to first pass\n(below 0: first condition better; above 0: second condition better)")
    ax.xaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.spines["left"].set_visible(False)
    ax.set_title("Every paired difference is within noise", pad=40)
    subtitle(ax, "Per-task difference, first condition minus second; line = bootstrap 95% interval over 5 tasks;\n"
                 "p from an exact sign-flip test")
    fig.savefig(out / "paired_differences.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_grid(per_run, task_order, out):
    """Task by scenario grid: attempts to pass in each of the two runs."""
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    for row, task in enumerate(task_order):
        for col, s in enumerate(SCENARIOS):
            cells = per_run.get((task, s), [])
            known = [v for v in cells if v is not None]
            mean = sum(known) / len(known) if known else None
            shade = SEQ((mean - 1) / 4) if mean is not None else GRID
            ax.add_patch(plt.Rectangle((col + 0.03, row + 0.05), 0.94, 0.9, color=shade, lw=0))
            text = "   ".join("?" if v is None else "–" if v == 5 else str(int(v)) for v in cells)
            dark = mean is not None and mean >= 2.6
            ax.text(col + 0.5, row + 0.5, text, ha="center", va="center", fontsize=11,
                    color="#ffffff" if dark else INK, fontweight="bold")
    ax.set_xlim(0, len(SCENARIOS))
    ax.set_ylim(len(task_order), 0)
    ax.set_xticks([c + 0.5 for c in range(len(SCENARIOS))], [NAMES[s].replace("  ", "\n", 1) for s in SCENARIOS])
    ax.set_yticks([r + 0.5 for r in range(len(task_order))], task_order)
    ax.xaxis.tick_top()
    ax.tick_params(length=0, colors=INK2)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.suptitle("The same task often gave different results in its two runs", x=0.02, y=1.12,
                 ha="left", fontsize=12, fontweight="bold")
    fig.text(0.02, 1.02, "Attempt of the first pass in run 1 and run 2 (– = never in 4, ? = run lost to an "
             "infrastructure error); darker = more attempts", ha="left", fontsize=9, color=INK2)
    fig.savefig(out / "per_task_grid.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_position(curve_b, curve_c, out):
    """B and C minus baseline by position in the chain."""
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    ax.axhline(0, color=AXIS, lw=1.2, zorder=1)
    for rows, color, name, dy in ((curve_b, BLUE, "B − A", 0.12), (curve_c, ORANGE, "C − A", -0.14)):
        xs = [int(r[0]) for r in rows]
        ys = [float(r[2]) for r in rows]
        ax.plot(xs, ys, color=color, lw=2, marker="o", ms=8, mec=SURFACE, mew=1.5, zorder=3)
        ax.text(xs[-1] + 0.12, ys[-1] + dy, name, color=INK, va="center", fontweight="bold")
        ax.plot([], [], color=color, lw=2, marker="o", ms=6, label=name)
    ax.set_xticks([1, 2, 3, 4, 5])
    ax.set_xlim(0.7, 5.75)
    ax.set_ylim(-1.1, 2.1)
    ax.set_xlabel("position of the task in the chain (bank grows left to right)")
    ax.set_ylabel("attempts to pass, minus baseline")
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    ax.legend(frameon=False, loc="upper right", fontsize=9)
    ax.set_title("No learning curve: later tasks were not helped more")
    subtitle(ax, "Mean over the forward and reverse chains; below 0 = fewer attempts than the baseline")
    fig.savefig(out / "position_curve.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_rate_cost(per_scenario, out):
    """First-attempt pass rate and cost per solved task, side by side (separate axes)."""
    fig, axes = plt.subplots(1, 2, figsize=(7.6, 3.2), sharey=True)
    labels = [NAMES[s] for s in SCENARIOS]
    panels = (
        ("First-attempt pass rate", [float(per_scenario[s][2]) for s in SCENARIOS], "{:.2f}", 0.75),
        ("Cost per solved task (USD)", [money(per_scenario[s][6]) for s in SCENARIOS], "${:.2f}", 7.4),
    )
    for ax, (title, values, fmt, xmax) in zip(axes, panels):
        colors = [GRAY if s == "A" else BLUE for s in SCENARIOS]
        ax.barh(range(len(values)), values, height=0.55, color=colors, zorder=2)
        for y, v in enumerate(values):
            ax.text(v + xmax * 0.02, y, fmt.format(v), va="center", ha="left", color=INK, fontsize=9)
        ax.set_xlim(0, xmax)
        ax.set_yticks(range(len(labels)), labels)
        ax.set_ylim(len(labels) - 0.5, -0.5)
        ax.xaxis.grid(True, color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
        ax.set_title(title, pad=8, fontsize=10.5)
    fig.suptitle("Baseline (grey) passed first try most often; C was cheapest per solved task",
                 x=0.02, y=1.08, ha="left", fontsize=12, fontweight="bold")
    fig.text(0.02, 0.985, "5 tasks, two runs per condition; cost includes lesson extraction and consolidation",
             ha="left", fontsize=9, color=INK2)
    fig.tight_layout()
    fig.savefig(out / "pass_rate_and_cost.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def main():
    results = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
    out = results / "figures"
    out.mkdir(exist_ok=True)
    summary = (results / "pooled_summary.md").read_text()

    per_scenario = {r[0].split()[0]: r for r in md_table(summary, "## Per scenario")}
    paired = md_table(summary, "## Paired differences")
    curve_b = md_table(summary, "## B minus baseline")
    curve_c = md_table(summary, "## C minus baseline")

    tasks = {s: {} for s in SCENARIOS}
    with open(results / "pooled_tasks.csv") as f:
        for row in csv.DictReader(f):
            tasks[row["scenario"]][row["task"]] = float(row["attempts_to_pass"])

    per_run, task_order = {}, []
    for run in RUNS:
        with open(results / run / "attempts.csv") as f:
            for row in csv.DictReader(f):
                if run == "rep1" and row["task"] not in task_order:
                    task_order.append(row["task"])
                value = float(row["attempts_to_pass"]) if row["complete"] == "True" else None
                per_run.setdefault((row["task"], row["scenario"]), []).append(value)

    fig_attempts(tasks, per_scenario, out)
    fig_paired(paired, out)
    fig_grid(per_run, task_order, out)
    fig_position(curve_b, curve_c, out)
    fig_rate_cost(per_scenario, out)
    print("figures written to", out)


if __name__ == "__main__":
    main()
