#!/usr/bin/env python3
"""Summarise a lessons experiment from its state.json.

    python analyze_results.py ~/runs/lessons-exp [--plot]

Writes attempts.csv and summary.md next to state.json (and curves.png with
--plot, if matplotlib is installed) and prints the summary. Needs only the
standard library; scipy improves the paired test if present.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

SCENARIOS = ("A", "B", "C", "D")
NAMES = {"A": "baseline", "B": "lessons", "C": "lessons+same-task", "D": "lessons+same-task+state"}


def load(out_dir: Path) -> dict:
    path = out_dir / "state.json"
    if not path.exists():
        sys.exit(f"no state.json in {out_dir}")
    return json.loads(path.read_text())


def passed(r: dict) -> bool:
    return r.get("reward") is not None and float(r["reward"]) >= 1.0


def per_task_scenario(state: dict) -> dict[tuple[str, str], dict]:
    """One row per (task, scenario): attempts to first pass, cost, steps."""
    k = state["settings"]["k"]
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in state["attempts"].values():
        groups[(r["task"], r["scenario"])].append(r)
    rows = {}
    for (task, scenario), attempts in groups.items():
        attempts.sort(key=lambda r: r["attempt"])
        first_pass = next((r["attempt"] for r in attempts if passed(r)), None)
        complete = first_pass is not None or len([r for r in attempts if r.get("reward") is not None]) >= k
        steps = [((r.get("lessons") or {}).get("trajectory_counts") or {}).get("agent_steps") for r in attempts]
        rows[(task, scenario)] = {
            "task": task,
            "task_index": state["task_order"].index(task) + 1,
            "scenario": scenario,
            "attempts_run": len(attempts),
            "complete": complete,
            "first_pass_attempt": first_pass,
            "attempts_to_pass": first_pass if first_pass else k + 1,  # k+1 = never
            "pass_at_1": int(bool(attempts) and passed(attempts[0])),
            "pass_at_k": int(first_pass is not None),
            "best_reward": max((float(r["reward"]) for r in attempts if r.get("reward") is not None), default=None),
            "cost_usd": round(sum(r.get("cost_usd") or 0 for r in attempts), 3),
            "extractor_cost_usd": round(sum((r.get("lessons") or {}).get("cost_usd") or 0 for r in attempts), 3),
            "agent_steps_total": sum(s for s in steps if s is not None) if any(s is not None for s in steps) else None,
            "errors": sum(1 for r in attempts if r.get("error")),
            "key_leaks": sum(1 for r in attempts if r.get("api_key_found_in")),
        }
    return rows


def sign_test(diffs: list[float]) -> tuple[int, int, float | None]:
    """Two-sided sign test on paired differences (ties dropped). Returns (neg, pos, p)."""
    neg = sum(1 for d in diffs if d < 0)
    pos = sum(1 for d in diffs if d > 0)
    n = neg + pos
    if n == 0:
        return neg, pos, None
    try:
        from scipy.stats import binomtest  # type: ignore

        return neg, pos, binomtest(min(neg, pos), n, 0.5, alternative="two-sided").pvalue
    except ImportError:
        tail = sum(math.comb(n, i) for i in range(0, min(neg, pos) + 1)) / 2**n
        return neg, pos, min(1.0, 2 * tail)


def running_mean(values: list[float]) -> list[float]:
    out, total = [], 0.0
    for i, v in enumerate(values, 1):
        total += v
        out.append(total / i)
    return out


def summarise(state: dict, rows: dict) -> str:
    k = state["settings"]["k"]
    tasks = [t for t in state["task_order"] if any((t, s) in rows for s in SCENARIOS)]
    lines = [f"# Lessons experiment: {state['experiment']}", ""]
    lines.append(f"Model {state['settings']['model']}, agent {state['settings']['agent']}, k={k}, "
                 f"{len(tasks)} task(s) with results.")
    lines.append("")

    # Overall table per scenario.
    lines += ["## Per scenario (tasks with a complete result)", "",
              "| scenario | tasks | pass@1 | pass@k | mean attempts-to-pass (k+1 = never) | mean cost/task | mean agent steps/task |",
              "|---|---|---|---|---|---|---|"]
    for s in SCENARIOS:
        rs = [rows[(t, s)] for t in tasks if (t, s) in rows and rows[(t, s)]["complete"]]
        if not rs:
            continue
        steps = [r["agent_steps_total"] for r in rs if r["agent_steps_total"] is not None]
        mean_steps = f"{statistics.mean(steps):.0f}" if steps else "n/a"
        lines.append(
            f"| {s} {NAMES[s]} | {len(rs)} | {statistics.mean(r['pass_at_1'] for r in rs):.2f} | "
            f"{statistics.mean(r['pass_at_k'] for r in rs):.2f} | "
            f"{statistics.mean(r['attempts_to_pass'] for r in rs):.2f} | "
            f"${statistics.mean(r['cost_usd'] for r in rs):.2f} | {mean_steps} |"
        )
    lines.append("")

    # First half vs second half of the task sequence: the learning signal.
    half = len(tasks) // 2
    if half >= 2:
        lines += [f"## Early vs late tasks (first {half} vs last {len(tasks) - half})", "",
                  "| scenario | attempts-to-pass early | late | pass@1 early | late |", "|---|---|---|---|---|"]
        for s in SCENARIOS:
            early = [rows[(t, s)] for t in tasks[:half] if (t, s) in rows and rows[(t, s)]["complete"]]
            late = [rows[(t, s)] for t in tasks[half:] if (t, s) in rows and rows[(t, s)]["complete"]]
            if early and late:
                lines.append(
                    f"| {s} | {statistics.mean(r['attempts_to_pass'] for r in early):.2f} | "
                    f"{statistics.mean(r['attempts_to_pass'] for r in late):.2f} | "
                    f"{statistics.mean(r['pass_at_1'] for r in early):.2f} | "
                    f"{statistics.mean(r['pass_at_1'] for r in late):.2f} |"
                )
        lines.append("")

    # Paired against A.
    lines += ["## Paired against the baseline (attempts-to-pass, scenario minus A)", "",
              "| scenario | pairs | better than A | worse than A | mean difference | sign test p |", "|---|---|---|---|---|---|"]
    for s in ("B", "C", "D"):
        diffs = [
            rows[(t, s)]["attempts_to_pass"] - rows[(t, "A")]["attempts_to_pass"]
            for t in tasks
            if (t, s) in rows and (t, "A") in rows and rows[(t, s)]["complete"] and rows[(t, "A")]["complete"]
        ]
        if diffs:
            neg, pos, p = sign_test(diffs)
            lines.append(f"| {s} | {len(diffs)} | {neg} | {pos} | {statistics.mean(diffs):+.2f} | "
                         f"{'n/a' if p is None else f'{p:.3f}'} |")
    lines.append("")

    # Per task.
    lines += ["## Per task (attempts to first pass; '-' = never within k)", "",
              "| # | task | " + " | ".join(SCENARIOS) + " |", "|---|---|" + "---|" * len(SCENARIOS)]
    for t in tasks:
        cells = []
        for s in SCENARIOS:
            r = rows.get((t, s))
            if r is None:
                cells.append("")
            elif r["first_pass_attempt"]:
                cells.append(str(r["first_pass_attempt"]))
            else:
                cells.append("-" if r["complete"] else f"?({r['attempts_run']})")
        lines.append(f"| {state['task_order'].index(t) + 1} | {t} | " + " | ".join(cells) + " |")
    lines.append("")

    # Bank growth and hygiene.
    updates = state.get("bank_updates", [])
    if updates:
        lines += ["## Lessons bank", "", "| after task | bank bullets |", "|---|---|"]
        for u in updates:
            lines.append(f"| {u['task_index'] + 1} | {u['bank_lines']} |")
        lines.append("")
    leaks = sum(r["key_leaks"] for r in rows.values())
    errors = sum(r["errors"] for r in rows.values())
    total = sum(r["cost_usd"] + r["extractor_cost_usd"] for r in rows.values())
    lines.append(f"Total spend ${total:.2f} (trials + extractor). Attempts with errors: {errors}. "
                 f"Attempts where the API key was found in output: {leaks}.")
    return "\n".join(lines) + "\n"


def plot(state: dict, rows: dict, out: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; no plot")
        return
    tasks = state["task_order"]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for s in SCENARIOS:
        xs, ys = [], []
        for t in tasks:
            r = rows.get((t, s))
            if r and r["complete"]:
                xs.append(r["task_index"])
                ys.append(r["attempts_to_pass"])
        if ys:
            ax.plot(xs, running_mean(ys), marker="o", label=f"{s} {NAMES[s]}")
    ax.set_xlabel("task index (learning order)")
    ax.set_ylabel(f"running mean attempts to pass (k+1 = never)")
    ax.set_title("Does the agent pass in fewer attempts as it sees more tasks?")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "curves.png", dpi=150)
    print(f"plot written to {out / 'curves.png'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output_dir", type=Path, help="the experiment's output directory (holds state.json)")
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    state = load(args.output_dir)
    rows = per_task_scenario(state)
    if not rows:
        sys.exit("no attempts recorded yet")
    with (args.output_dir / "attempts.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(next(iter(rows.values())).keys()))
        writer.writeheader()
        for r in sorted(rows.values(), key=lambda r: (r["task_index"], r["scenario"])):
            writer.writerow(r)
    summary = summarise(state, rows)
    (args.output_dir / "summary.md").write_text(summary)
    print(summary)
    if args.plot:
        plot(state, rows, args.output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
