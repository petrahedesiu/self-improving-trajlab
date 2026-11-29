#!/usr/bin/env python3
"""Summarise one or more lessons-experiment runs from their state.json files.

    python analyze_results.py ~/runs/lessons-exp [--plot]
    python analyze_results.py ~/runs/rep1 ~/runs/rep2 ~/runs/fwd ~/runs/rev --out ~/runs/pooled [--plot]

Every run directory gets its own attempts.csv and summary.md. The pooled analysis
(pooled_summary.md and pooled_tasks.csv in --out, default: the first directory)
treats the task as the unit: a task's value under a scenario is the mean over the
runs that have it, and scenarios are compared by per-task paired differences with a
task-clustered bootstrap interval and an exact sign-flip test. Needs only the
standard library; scipy improves the sign test if present.
"""

from __future__ import annotations

import argparse
import csv
import json
import itertools
import math
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path

SCENARIOS = ("A", "S", "P", "B", "C", "D")
NAMES = {"A": "baseline", "S": "static advice", "P": "prebuilt bank", "B": "lessons",
         "C": "lessons+same-task", "D": "lessons+same-task+state"}  # fmt: skip
# (scenario, compared against): what each difference isolates.
PAIRS = (
    ("S", "A"),  # any generic advice
    ("P", "A"), ("P", "S"),  # frozen bank; beyond generic advice
    ("B", "A"), ("B", "S"),  # online bank; beyond generic advice
    ("C", "B"),  # same-task lessons on top of the bank
    ("D", "C"),  # previous attempt's files
)  # fmt: skip
METRICS = (
    ("pass_at_1", "first-attempt pass rate"),
    ("attempts_to_pass", "attempts to pass (k+1 = never)"),
    ("retry_pass", "pass on a retry, given attempt 1 failed"),
)
BOOTSTRAP_SAMPLES = 10000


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
            # Defined only when the first attempt failed: did a later one pass?
            "retry_pass": None if (not attempts or passed(attempts[0])) else int(first_pass is not None),
            "lessons_bytes": round(statistics.mean((r.get("given") or {}).get("lessons_bytes") or 0 for r in attempts)),
            "read_lessons": sum(1 for r in attempts if r.get("read_lessons")),
            "read_lessons_known": sum(1 for r in attempts if r.get("read_lessons") is not None),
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
    for s in ("S", "P", "B", "C", "D"):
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


# --------------------------------------------------------------------------- #
# Pooled analysis over runs: the task is the unit
# --------------------------------------------------------------------------- #


def pool(runs: list[tuple[str, dict, dict]]) -> dict[tuple[str, str], dict]:
    """(task, scenario) -> each metric averaged over the runs with a complete result."""
    collected: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for _, _, rows in runs:
        for key, row in rows.items():
            if row["complete"]:
                collected[key].append(row)
    pooled = {}
    for (task, scenario), rs in collected.items():
        out = {"task": task, "scenario": scenario, "runs": len(rs)}
        for metric, _ in METRICS:
            values = [r[metric] for r in rs if r[metric] is not None]
            out[metric] = statistics.mean(values) if values else None
        pooled[(task, scenario)] = out
    return pooled


def bootstrap_ci(diffs: list[float], seed: int = 0) -> tuple[float, float] | None:
    """Percentile 95% interval for the mean, resampling tasks. Each diff is already one
    task's average over its runs, so a task's runs stay together."""
    if len(diffs) < 3:
        return None
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(BOOTSTRAP_SAMPLES))
    return means[int(0.025 * BOOTSTRAP_SAMPLES)], means[int(0.975 * BOOTSTRAP_SAMPLES) - 1]


def sign_flip_p(diffs: list[float], seed: int = 0) -> float | None:
    """Two-sided paired permutation test: under no effect each task's difference is as
    likely to have either sign. Exact up to 16 non-zero pairs, sampled beyond that."""
    nonzero = [d for d in diffs if d != 0]
    if not nonzero:
        return None
    observed = abs(sum(nonzero))
    if len(nonzero) <= 16:
        flips = itertools.product((1, -1), repeat=len(nonzero))
        total = 2 ** len(nonzero)
    else:
        rng = random.Random(seed)
        total = 20000
        flips = ([rng.choice((1, -1)) for _ in nonzero] for _ in range(total))
    hits = sum(1 for signs in flips if abs(sum(s * d for s, d in zip(signs, nonzero))) >= observed - 1e-12)
    return hits / total


def paired_diffs(pooled: dict, metric: str, scenario: str, base: str) -> list[tuple[str, float]]:
    out = []
    for (task, s), row in pooled.items():
        other = pooled.get((task, base))
        if s == scenario and other and row[metric] is not None and other[metric] is not None:
            out.append((task, row[metric] - other[metric]))
    return sorted(out)


def scenario_costs(runs: list[tuple[str, dict, dict]]) -> dict[str, dict]:
    """Per scenario over all runs: every dollar (agent, extractor, bank consolidation)
    and how many task results it bought."""
    costs: dict[str, dict] = defaultdict(lambda: {"usd": 0.0, "results": 0, "solved": 0, "read": 0, "read_known": 0, "bytes": []})
    for _, state, rows in runs:
        for (_, s), row in rows.items():
            c = costs[s]
            c["usd"] += row["cost_usd"] + row["extractor_cost_usd"]
            c["read"] += row["read_lessons"]
            c["read_known"] += row["read_lessons_known"]
            if row["complete"]:
                c["results"] += 1
                c["solved"] += row["pass_at_k"]
                c["bytes"].append(row["lessons_bytes"])
        for update in state.get("bank_updates", []):
            costs[update["from_scenario"]]["usd"] += update.get("cost_usd") or 0.0
    return costs


def position_curve(runs: list[tuple[str, dict, dict]], pooled: dict, scenario: str) -> list[tuple[int, int, float]]:
    """(position in the chain, runs, mean of scenario minus pooled baseline attempts-to-pass).
    Averaging over chains with different task orders separates position from the task."""
    by_position: dict[int, list[float]] = defaultdict(list)
    for _, _, rows in runs:
        for (task, s), row in rows.items():
            base = pooled.get((task, "A"))
            if s == scenario and row["complete"] and base and base["attempts_to_pass"] is not None:
                by_position[row["task_index"]].append(row["attempts_to_pass"] - base["attempts_to_pass"])
    return [(pos, len(v), statistics.mean(v)) for pos, v in sorted(by_position.items())]


def fmt(value: float | None, spec: str = ".2f") -> str:
    return "n/a" if value is None else format(value, spec)


def pooled_summary(runs: list[tuple[str, dict, dict]], pooled: dict) -> str:
    lines = ["# Pooled analysis (task = unit)", ""]
    lines += ["| run | k | model | scenarios | tasks |", "|---|---|---|---|---|"]
    for name, state, rows in runs:
        present = [s for s in SCENARIOS if any(key[1] == s for key in rows)]
        lines.append(f"| {name} | {state['settings']['k']} | {state['settings']['model']} | "
                     f"{','.join(present)} | {len({key[0] for key in rows})} |")
    lines.append("")
    if len({state["settings"]["k"] for _, state, _ in runs}) > 1:
        lines += ["WARNING: the runs use different k, so attempts-to-pass is not on one scale.", ""]

    costs = scenario_costs(runs)
    lines += ["## Per scenario", "",
              "| scenario | tasks | pass@1 | attempts to pass | retry pass | total cost | cost per solved | read the file | file size |",
              "|---|---|---|---|---|---|---|---|---|"]
    for s in SCENARIOS:
        rs = [row for (_, sc), row in pooled.items() if sc == s]
        if not rs:
            continue
        c = costs[s]
        retry = [r["retry_pass"] for r in rs if r["retry_pass"] is not None]
        per_solved = f"${c['usd'] / c['solved']:.2f}" if c["solved"] else "n/a"
        read = f"{c['read']}/{c['read_known']}" if c["read_known"] else "n/a"
        size = f"{statistics.mean(c['bytes']):.0f} B" if c["bytes"] and any(c["bytes"]) else "-"
        lines.append(
            f"| {s} {NAMES[s]} | {len(rs)} | {statistics.mean(r['pass_at_1'] for r in rs):.2f} | "
            f"{statistics.mean(r['attempts_to_pass'] for r in rs):.2f} | "
            f"{fmt(statistics.mean(retry) if retry else None)} (n={len(retry)}) | "
            f"${c['usd']:.2f} | {per_solved} | {read} | {size} |"
        )
    lines += ["", "Cost counts the agent, the lesson extractor and bank consolidation. "
              "'Read the file' counts attempts with a tool call that names the lessons file.", ""]

    lines += ["## Paired differences (per task, first scenario minus second)", "",
              "| comparison | metric | tasks | mean difference | 95% interval | higher / lower | sign-flip p |",
              "|---|---|---|---|---|---|---|"]
    any_pair = False
    for scenario, base in PAIRS:
        for metric, label in METRICS:
            diffs = [d for _, d in paired_diffs(pooled, metric, scenario, base)]
            if not diffs:
                continue
            any_pair = True
            ci = bootstrap_ci(diffs)
            interval = f"{ci[0]:+.2f} to {ci[1]:+.2f}" if ci else "n/a (under 3 tasks)"
            lines.append(
                f"| {scenario} - {base} | {label} | {len(diffs)} | {statistics.mean(diffs):+.2f} | {interval} | "
                f"{sum(1 for d in diffs if d > 0)} / {sum(1 for d in diffs if d < 0)} | {fmt(sign_flip_p(diffs), '.3f')} |"
            )
    if not any_pair:
        lines.append("| (no task has two scenarios yet) | | | | | | |")
    lines += ["", "Intervals are bootstrap percentiles over tasks. For pass rates a positive difference is "
              "better; for attempts to pass a negative one is.", ""]

    for scenario in ("B", "C"):
        curve = position_curve(runs, pooled, scenario)
        if curve:
            lines += [f"## {scenario} minus baseline by position in the chain (attempts to pass)", "",
                      "| position | chains | mean difference |", "|---|---|---|"]
            lines += [f"| {pos} | {n} | {mean:+.2f} |" for pos, n, mean in curve]
            lines.append("")
    return "\n".join(lines) + "\n"


def plot_position(runs: list[tuple[str, dict, dict]], pooled: dict, out: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; no plot")
        return
    fig, ax = plt.subplots(figsize=(8, 4.5))
    drawn = False
    for scenario in ("B", "C"):
        curve = position_curve(runs, pooled, scenario)
        if curve:
            ax.plot([c[0] for c in curve], [c[2] for c in curve], marker="o", label=f"{scenario} {NAMES[scenario]}")
            drawn = True
    if not drawn:
        plt.close(fig)
        return
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xlabel("position in the chain (tasks seen so far + 1)")
    ax.set_ylabel("attempts to pass, minus baseline")
    ax.set_title("Lessons minus baseline by chain position (below 0 = fewer attempts)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out / "position_curve.png", dpi=150)
    print(f"plot written to {out / 'position_curve.png'}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("output_dirs", type=Path, nargs="+", help="experiment output directories (each holds state.json)")
    parser.add_argument("--out", type=Path, help="where the pooled files go (default: the first directory)")
    parser.add_argument("--plot", action="store_true")
    args = parser.parse_args()
    runs = []
    for out_dir in args.output_dirs:
        state = load(out_dir)
        rows = per_task_scenario(state)
        if not rows:
            print(f"{out_dir}: no attempts recorded yet; skipped")
            continue
        with (out_dir / "attempts.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(next(iter(rows.values())).keys()))
            writer.writeheader()
            for r in sorted(rows.values(), key=lambda r: (r["task_index"], r["scenario"])):
                writer.writerow(r)
        summary = summarise(state, rows)
        (out_dir / "summary.md").write_text(summary)
        if len(args.output_dirs) == 1:
            print(summary)
        if args.plot:
            plot(state, rows, out_dir)
        runs.append((out_dir.name, state, rows))
    if not runs:
        sys.exit("no attempts recorded yet")
    out = args.out or args.output_dirs[0]
    out.mkdir(parents=True, exist_ok=True)
    pooled = pool(runs)
    with (out / "pooled_tasks.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(next(iter(pooled.values())).keys()))
        writer.writeheader()
        for row in sorted(pooled.values(), key=lambda r: (r["task"], r["scenario"])):
            writer.writerow(row)
    text = pooled_summary(runs, pooled)
    (out / "pooled_summary.md").write_text(text)
    print(text)
    if args.plot:
        plot_position(runs, pooled, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
