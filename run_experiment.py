#!/usr/bin/env python3
"""Lessons experiment: does an agent that keeps lessons across tasks pass in fewer attempts?

Tasks run one after another in a fixed, recorded order. On each task, the chosen
scenarios are compared, each getting up to K attempts (stopping at the first pass):

    A  baseline        nothing passed in
    S  static advice   a fixed, generic best-practice file (control for "any advice")
    P  prebuilt bank   a frozen bank built beforehand from other tasks' lessons
    B  lessons         lessons learned from all previous tasks (/context/lessons.md)
    C  B + same-task   B, plus lessons from this task's earlier attempts
    D  C + state       C, plus the previous attempt's container files (/context/previous)

S, P and B all deliver their file at the same path with the same pointer text, so they
differ only in what the file says.

After every attempt a read-only "extractor" agent reads the attempt's evidence
(trajectory, result, changed files) and writes 1-3 general lessons. When a task is
finished, the bank-source scenario's lessons on it are consolidated into at most 3
entries, each tagged with a root-cause label. An entry whose label is already in the
bank raises that entry's support count; the bank is never rewritten. Task n+1 sees
the bank built from tasks 1..n.

Each attempt is one `run_trial.py` invocation (one trial, no passk block), so this
script controls exactly what every attempt receives. Everything is recorded in
<output-dir>/state.json and the run can be stopped and resumed.

Usage (run with the Python that has harbor installed, on the Waypoint host):

    python run_experiment.py --tasks tasks_candidates.txt --calibrate-only   # scenario A on all
    python run_experiment.py --tasks tasks_candidates.txt --select 20        # write tasks_selected.txt
    python run_experiment.py --tasks tasks_selected.txt                      # B, C, D (A is reused)
    python run_experiment.py --tasks tasks_selected.txt --dry-run            # write configs only
    python run_experiment.py --tasks tasks_selected.txt --experiment-name bank \
        --build-bank-from ~/runs/lessons-ab                                   # frozen bank for P

Arguments after `--` are passed to every run_trial.py call unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_TRIAL = HERE / "run_trial.py"
EXTRACTOR_PROMPT = HERE / "prompts" / "lesson_extractor.md"
CONSOLIDATOR_PROMPT = HERE / "prompts" / "lesson_consolidator.md"
STATIC_GUIDANCE = HERE / "prompts" / "static_guidance.md"

SCENARIOS = ("A", "S", "P", "B", "C", "D")
LESSON_FILE_SCENARIOS = ("S", "P", "B", "C", "D")  # get a file at LESSONS_DEST
SCENARIO_NAMES = {
    "A": "baseline",
    "S": "static generic advice",
    "P": "prebuilt frozen bank",
    "B": "cross-task lessons",
    "C": "cross-task + same-task lessons",
    "D": "cross-task + same-task lessons + previous state",
}
LESSONS_DEST = "/context/lessons.md"
PREVIOUS_DEST = "/context/previous"
CONTEXT_DIR = "context"  # PREVIOUS_DEST's first component; excluded from the passed-on upper

LESSONS_POINTER = (
    f"A file of lessons learned from earlier work is at {LESSONS_DEST}. "
    "Read it before you start and apply what is relevant."
)
SAME_TASK_PREFIX = "Analyzer output:"
SAME_TASK_INTRO = (
    "You have attempted this exact task before. Lessons drawn from those attempts "
    "(also appended to the lessons file):"
)
PREVIOUS_POINTER = (
    f"Files from your previous attempt at this task are in {PREVIOUS_DEST}. "
    "Treat them as a starting point to check, not as a finished solution."
)

# Paths left out when the previous attempt's upper directory is passed on, besides
# the nested /context copy. Build output and caches are large and not "state".
UPPER_EXCLUDES = ["node_modules", ".cache", ".npm", "__pycache__", ".venv", "venv"]

BANK_HEADER = "# Lessons learned from earlier tasks\n\n"
BANK_MAX_PER_TASK = 3  # consolidated entries a single task may add or reinforce

# Trajectory trimming for the extractor: long messages and tool outputs are cut.
TRIM_MESSAGE = 3000
TRIM_TOOL = 800

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


# --------------------------------------------------------------------------- #
# Arguments and state
# --------------------------------------------------------------------------- #


def parse_args() -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tasks", required=True, help="task list, one per line ('#' lines skipped)")
    parser.add_argument("--experiment-name", default="lessons-exp")
    parser.add_argument("--output-dir", help="default: ~/runs/<experiment-name>")
    parser.add_argument("--k", type=int, default=20, help="attempts per task and scenario (Pass@k cap)")
    parser.add_argument("--model", default="anthropic/claude-opus-5-5")
    parser.add_argument("--agent", default="claude-code")
    parser.add_argument("--dataset", default="terminal-bench/terminal-bench@4.0.0")
    parser.add_argument("--scenarios", default="A,B,C,D", help="comma separated subset of A,S,P,B,C,D")
    parser.add_argument("--extractor-agent", default="claude-code", choices=("claude-code", "codex"))
    parser.add_argument("--extractor-model", help="default: --model")
    parser.add_argument("--extractor-endpoint-url")
    parser.add_argument("--no-extract", action="store_true", help="skip lesson extraction")
    parser.add_argument("--bank-source", default="C", choices=SCENARIOS, help="scenario whose attempts feed the cross-task lessons bank (default C; use B when C is not run)")
    parser.add_argument("--static-lessons", default=str(STATIC_GUIDANCE), help="scenario S: the fixed advice file")
    parser.add_argument("--prebuilt-bank", help="scenario P: the frozen bank (default: <output-dir>/prebuilt_bank.md)")
    parser.add_argument("--no-consolidate", action="store_true", help="append raw attempt lessons to the bank instead of consolidated, labelled entries")
    parser.add_argument("--keep-checkpoints", action="store_true", help="do not remove an attempt's Waypoint session after lesson extraction (always kept when D runs)")
    parser.add_argument("--build-bank-from", metavar="RUN_DIR", help="build <output-dir>/prebuilt_bank.md from RUN_DIR's lessons on every task NOT in --tasks, then exit")
    parser.add_argument("--build-bank-scenario", default="A", choices=SCENARIOS, help="whose lessons in RUN_DIR feed the prebuilt bank")
    parser.add_argument("--budget", type=float, default=300.0, help="stop when trial cost (USD) exceeds this")
    parser.add_argument("--min-free-gb", type=float, default=10.0)
    parser.add_argument("--state-dir", default="/var/tmp/waypoint-harbor", help="run_trial.py --state-dir")
    parser.add_argument("--seed", type=int, default=0, help="task order and per-task scenario order")
    parser.add_argument("--no-shuffle", action="store_true", help="keep the task file's order")
    parser.add_argument("--no-stop-on-success", action="store_true", help="always run all k attempts")
    parser.add_argument("--retry-failed", action="store_true", help="rerun attempts that ended in an error")
    parser.add_argument("--calibrate-only", action="store_true", help="run scenario A only")
    parser.add_argument("--select", type=int, metavar="N", help="after calibration: write the first N mid-level tasks to tasks_selected.txt and exit")
    parser.add_argument("--select-min-attempt", type=int, default=2, help="selection keeps tasks the baseline first passed at this attempt or later (default 2: not passed first try)")
    parser.add_argument("--dry-run", action="store_true", help="write every config, run nothing")
    parser.add_argument("--python", default=sys.executable, help="interpreter for run_trial.py")
    argv = sys.argv[1:]
    extra: list[str] = []
    if "--" in argv:
        split = argv.index("--")
        argv, extra = argv[:split], argv[split + 1 :]
    args = parser.parse_args(argv)
    args.scenarios = [s.strip().upper() for s in args.scenarios.split(",") if s.strip()]
    bad = [s for s in args.scenarios if s not in SCENARIOS]
    if bad:
        parser.error(f"unknown scenario(s): {', '.join(bad)}")
    if args.calibrate_only:
        args.scenarios = ["A"]
    if args.k < 1:
        parser.error("--k must be at least 1")
    args.extractor_model = args.extractor_model or args.model
    args.output_dir = Path(args.output_dir or Path.home() / "runs" / args.experiment_name).expanduser()
    args.prebuilt_bank = str(Path(args.prebuilt_bank).expanduser() if args.prebuilt_bank else args.output_dir / "prebuilt_bank.md")
    if "D" in args.scenarios:
        args.keep_checkpoints = True  # D copies the previous attempt's files out of its checkpoint
    return args, extra


def read_tasks(path: Path) -> list[str]:
    tasks = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line not in tasks:
            tasks.append(line)
    if not tasks:
        sys.exit(f"no tasks in {path}")
    return tasks


class State:
    """state.json: experiment settings, task order, and one record per attempt."""

    def __init__(self, out_dir: Path, args: argparse.Namespace):
        self.path = out_dir / "state.json"
        if self.path.exists():
            self.data = json.loads(self.path.read_text())
        else:
            self.data = {
                "experiment": args.experiment_name,
                "created_at": utc_now(),
                "settings": {
                    "k": args.k, "model": args.model, "agent": args.agent,
                    "dataset": args.dataset, "seed": args.seed,
                    "extractor_agent": args.extractor_agent,
                    "extractor_model": args.extractor_model,
                    "stop_on_success": not args.no_stop_on_success,
                    "bank_source": args.bank_source,
                },  # fmt: skip
                "task_order": [],
                "scenario_order": {},
                "attempts": {},
                "bank_updates": [],
            }
        settings = self.data["settings"]
        if settings["k"] != args.k:
            log(f"note: k changes from {settings['k']} to {args.k}; earlier attempts are kept and extended")
            settings["k"] = args.k
        if settings.get("bank_source", "C") != args.bank_source:
            sys.exit(
                f"{self.path} feeds the bank from scenario {settings.get('bank_source', 'C')}; "
                f"this run asks for {args.bank_source}. The bank cannot change source mid-experiment."
            )
        if settings.setdefault("consolidate", not args.no_consolidate) != (not args.no_consolidate):
            sys.exit(f"{self.path} was created with consolidate={settings['consolidate']}; the bank format cannot change mid-experiment.")
        for key in ("model", "agent", "dataset"):
            if settings[key] != getattr(args, key):
                sys.exit(
                    f"{self.path} was created with {key}={settings[key]!r}; this run asks for "
                    f"{getattr(args, key)!r}. Use another --experiment-name."
                )

    def save(self) -> None:
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2) + "\n")
        tmp.replace(self.path)

    @staticmethod
    def key(task: str, scenario: str, attempt: int) -> str:
        return f"{task}|{scenario}|{attempt}"

    def get(self, task: str, scenario: str, attempt: int) -> dict | None:
        return self.data["attempts"].get(self.key(task, scenario, attempt))

    def put(self, record: dict) -> None:
        self.data["attempts"][self.key(record["task"], record["scenario"], record["attempt"])] = record
        self.save()

    def attempts_of(self, task: str, scenario: str) -> list[dict]:
        out = [
            r for r in self.data["attempts"].values()
            if r["task"] == task and r["scenario"] == scenario
        ]
        return sorted(out, key=lambda r: r["attempt"])

    def spent(self) -> float:
        total = 0.0
        for r in self.data["attempts"].values():
            total += r.get("cost_usd") or 0.0
            total += (r.get("lessons") or {}).get("cost_usd") or 0.0
        for u in self.data["bank_updates"]:
            total += u.get("cost_usd") or 0.0
        return total

    def task_index(self, task: str) -> int:
        return self.data["task_order"].index(task)


def fix_task_order(state: State, tasks: list[str], args: argparse.Namespace) -> list[str]:
    """Append new tasks to the recorded order (shuffled with the seed) and return the
    order restricted to this run's task list."""
    known = state.data["task_order"]
    new = [t for t in tasks if t not in known]
    if new and not args.no_shuffle:
        random.Random(f"{args.seed}:{len(known)}").shuffle(new)
    if new:
        known.extend(new)
        state.save()
    return [t for t in known if t in tasks]


def scenario_order(state: State, task: str, args: argparse.Namespace) -> list[str]:
    """Scenarios run in a per-task random order (recorded) so no scenario is always
    first or last relative to API conditions."""
    order = state.data["scenario_order"].get(task)
    missing = [s for s in SCENARIOS if s not in (order or [])]
    if order is None:
        order = list(SCENARIOS)
        random.Random(f"{args.seed}:{task}").shuffle(order)
        missing = SCENARIOS
    elif missing:  # state written before these scenarios existed
        random.Random(f"{args.seed}:{task}:{len(order)}").shuffle(missing)
        order = order + missing
    if missing:
        state.data["scenario_order"][task] = order
        state.save()
    return [s for s in order if s in args.scenarios]


# --------------------------------------------------------------------------- #
# Lessons
# --------------------------------------------------------------------------- #


class Lessons:
    """The cross-task bank, per-task snapshots of it, and same-task lessons."""

    def __init__(self, out_dir: Path):
        self.dir = out_dir / "lessons"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.static_source: str | None = None  # set by main() for scenarios S and P
        self.prebuilt_source: str | None = None
        self.bank = out_dir / "lessons_bank.md"
        self.bank_json = out_dir / "lessons_bank.json"  # the consolidated bank's entries
        if not self.bank.exists():
            self.bank.write_text(BANK_HEADER)

    def fixed_file(self, kind: str, source: str) -> Path:
        """A frozen copy of scenario S's or P's file, taken the first time it is used,
        so editing the source later cannot change the condition mid-experiment."""
        copy = self.dir / f"{kind}.fixed.md"
        src = Path(source).expanduser()
        if not copy.exists():
            if not src.is_file():
                sys.exit(f"scenario file not found: {src}")
            shutil.copy(src, copy)
        elif src.is_file() and src.read_text() != copy.read_text():
            log(f"note: {src} differs from the frozen copy {copy}; the frozen copy is used")
        return copy

    def snapshot_for(self, task: str) -> Path:
        """The bank as it stood when this task started. Frozen so scenarios of the
        same task see the same bank regardless of their order."""
        snap = self.dir / f"{task}.bank-snapshot.md"
        if not snap.exists():
            shutil.copy(self.bank, snap)
        return snap

    def same_task_file(self, task: str, scenario: str) -> Path:
        return self.dir / f"{task}.{scenario}.same-task.md"

    def same_task_text(self, task: str, scenario: str) -> str:
        path = self.same_task_file(task, scenario)
        return path.read_text() if path.exists() else ""

    def add_same_task(self, task: str, scenario: str, attempt: int, reward, text: str) -> None:
        with self.same_task_file(task, scenario).open("a") as f:
            f.write(f"### Attempt {attempt} (reward {reward})\n{text.strip()}\n\n")

    def log_file(self, task: str, scenario: str) -> Path:
        return self.dir / f"{task}.{scenario}.log.md"

    def add_log(self, task: str, scenario: str, attempt: int, reward, text: str) -> None:
        """Every attempt's lessons, for all scenarios. Source of the bank fold for the
        bank-source scenario; audit material for the others. Agents never read it."""
        with self.log_file(task, scenario).open("a") as f:
            f.write(f"### Attempt {attempt} (reward {reward})\n{text.strip()}\n\n")

    def combined_file(self, task: str, scenario: str, attempt: int) -> Path:
        """Bank snapshot plus this scenario's same-task lessons: the agent's lessons.md."""
        path = self.dir / f"{task}.{scenario}.attempt{attempt}.lessons.md"
        if scenario == "S":
            text = self.fixed_file("static", self.static_source).read_text()
        elif scenario == "P":
            text = self.fixed_file("prebuilt", self.prebuilt_source).read_text()
        else:
            text = self.snapshot_for(task).read_text()
        same = self.same_task_text(task, scenario) if scenario in ("C", "D") else ""
        if same:
            text += "\n# Lessons from earlier attempts at the current task\n\n" + same
        path.write_text(text)
        return path

    def fold_into_bank(self, task: str, task_index: int, scenario: str, state: State, args: argparse.Namespace) -> None:
        """Add the bank-source scenario's lessons on this task to the bank."""
        if any(u["task"] == task for u in state.data["bank_updates"]):
            return
        path = self.log_file(task, scenario)
        text = path.read_text() if path.exists() else ""
        update = {"task": task, "task_index": task_index, "from_scenario": scenario, "cost_usd": None}
        if text.strip() and args.no_consolidate:
            with self.bank.open("a") as f:
                f.write(f"## Task {task_index + 1}\n\n")
                # Headers say "Attempt n"; keep them, they carry the reward.
                f.write(text.strip() + "\n\n")
        elif text.strip():
            entries = json.loads(self.bank_json.read_text()) if self.bank_json.exists() else []
            task_passed = any(passed(r) for r in state.attempts_of(task, scenario))
            done = consolidate(task, text, entries, args, self.dir / f"{task}.{scenario}.consolidate")
            added, reinforced = merge_into_bank(entries, done["items"], task, task_index, task_passed)
            self.bank_json.write_text(json.dumps(entries, indent=2) + "\n")
            self.bank.write_text(render_bank(entries))
            update.update(cost_usd=done["cost_usd"], added=added, reinforced=reinforced,
                          consolidate_error=done["error"], dropped=done["dropped"])  # fmt: skip
        update["at"] = utc_now()
        update["bank_lines"] = sum(1 for l in self.bank.read_text().splitlines() if l.startswith("- "))
        update["bank_bytes"] = len(self.bank.read_text().encode())
        state.data["bank_updates"].append(update)
        state.save()


# --------------------------------------------------------------------------- #
# The consolidated bank
# --------------------------------------------------------------------------- #
# Entries are {"label", "text", "tasks": [{"task", "task_index", "passed"}]}. A task
# adds at most BANK_MAX_PER_TASK entries; an entry whose label already exists only
# gains support. Existing entries are never reworded or removed, because rewriting a
# whole memory file with an LLM is known to collapse it.


def norm_label(label: str) -> str:
    return " ".join(label.lower().replace("_", " ").replace("-", " ").split())


def parse_entries(text: str) -> list[tuple[str, str]]:
    """Lines of the form "- [label] lesson" -> [(label, lesson)]."""
    items = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("- [") and "]" in line:
            label, _, body = line[3:].partition("]")
            if label.strip() and body.strip():
                items.append((" ".join(label.split()), body.strip()))
    return items


def first_bullets(text: str, limit: int) -> list[str]:
    return [l.strip()[2:].strip() for l in text.splitlines() if l.strip().startswith("- ")][:limit]


def render_bank(entries: list[dict]) -> str:
    """The bank as the agent reads it: one bullet per entry, with its evidence."""
    lines = [BANK_HEADER.strip(), ""]
    for e in entries:
        n = len(e["tasks"])
        n_passed = sum(1 for t in e["tasks"] if t["passed"])
        lines.append(
            f"- [{e['label']}] {e['text']} "
            f"(seen on {n} earlier task{'s' if n != 1 else ''}; {n_passed} of them passed in the end)"
        )
    return "\n".join(lines) + "\n"


def merge_into_bank(
    entries: list[dict], items: list[tuple[str, str]], task: str, task_index: int, task_passed: bool
) -> tuple[int, int]:
    """Apply one task's consolidated items. Returns (entries added, entries reinforced)."""
    by_label = {norm_label(e["label"]): e for e in entries}
    support = {"task": task, "task_index": task_index, "passed": task_passed}
    added = reinforced = 0
    for label, body in items[:BANK_MAX_PER_TASK]:
        entry = by_label.get(norm_label(label))
        if entry is None:
            entry = {"label": label, "text": body, "tasks": [support]}
            entries.append(entry)
            by_label[norm_label(label)] = entry
            added += 1
        elif all(t["task"] != task for t in entry["tasks"]):
            entry["tasks"].append(support)
            reinforced += 1
    return added, reinforced


def consolidate(task: str, text: str, entries: list[dict], args: argparse.Namespace, work_dir: Path) -> dict:
    """Ask the consolidator to turn one task's attempt lessons into labelled entries.

    Falls back to the first bullets under placeholder labels if the call fails, so a
    task's lessons are never lost to an API error.
    """
    import run_trial  # noqa: WPS433  (needs harbor importable; only on the host)

    result: dict = {"items": [], "cost_usd": None, "error": None, "dropped": []}
    evidence = work_dir / "evidence"
    if evidence.exists():
        shutil.rmtree(evidence)
    evidence.mkdir(parents=True)
    (evidence / "task_lessons.md").write_text(text)
    (evidence / "bank.md").write_text(
        "\n".join(f"- [{e['label']}] {e['text']}" for e in entries) + "\n" if entries else "(the bank is empty)\n"
    )
    name, api_key = run_trial.env_fallback_key(args.extractor_agent, args.extractor_endpoint_url)
    if not api_key:
        result["error"] = f"{name} is not set; cannot run the consolidator"
    else:
        spec = {
            "agent": args.extractor_agent, "model": args.extractor_model,
            "endpoint_url": args.extractor_endpoint_url, "prompt": CONSOLIDATOR_PROMPT.read_text(),
        }  # fmt: skip
        analysis = run_trial.run_analyzer(spec, api_key, str(evidence), work_dir / "consolidator")
        result["cost_usd"] = analysis.get("cost_usd")
        if analysis.get("error") or not analysis.get("output"):
            result["error"] = analysis.get("error") or "consolidator gave no output"
        else:
            kept, result["dropped"] = generality_filter(analysis["output"], task)
            result["items"] = parse_entries(kept)[:BANK_MAX_PER_TASK]
            if not result["items"]:
                result["error"] = "consolidator output had no '- [label] lesson' lines"
    if not result["items"]:
        kept, _ = generality_filter(text, task)
        result["items"] = [
            (f"unlabelled {number}", body)
            for number, body in enumerate(first_bullets(kept, BANK_MAX_PER_TASK), len(entries) + 1)
        ]
        log(f"  consolidation failed ({result['error']}); kept {len(result['items'])} raw lesson(s)")
    return result


def build_bank(args: argparse.Namespace, eval_tasks: list[str]) -> int:
    """Scenario P's bank: consolidate another run's lessons on every task that is not
    an evaluation task. The evaluation tasks' own lessons never enter it."""
    src = Path(args.build_bank_from).expanduser()
    src_state = json.loads((src / "state.json").read_text())
    scenario = args.build_bank_scenario
    entries: list[dict] = []
    report, cost = [], 0.0
    for index, task in enumerate(src_state["task_order"]):
        log_path = src / "lessons" / f"{task}.{scenario}.log.md"
        if task in eval_tasks or not log_path.exists() or not log_path.read_text().strip():
            continue
        attempts = [r for r in src_state["attempts"].values() if r["task"] == task and r["scenario"] == scenario]
        task_passed = any(passed(r) for r in attempts)
        done = consolidate(task, log_path.read_text(), entries, args, args.output_dir / "prebuilt" / task)
        added, reinforced = merge_into_bank(entries, done["items"], task, index, task_passed)
        cost += done["cost_usd"] or 0.0
        report.append({"task": task, "passed": task_passed, "added": added, "reinforced": reinforced,
                       "cost_usd": done["cost_usd"], "error": done["error"], "dropped": done["dropped"]})  # fmt: skip
        log(f"  {task}: +{added} new, {reinforced} reinforced" + (f"  ({done['error']})" if done["error"] else ""))
    if not entries:
        sys.exit(f"no lessons found in {src} for scenario {scenario} outside the evaluation tasks")
    (args.output_dir / "prebuilt_bank.json").write_text(
        json.dumps({"built_from": str(src), "scenario": scenario, "excluded_tasks": eval_tasks,
                    "cost_usd": cost, "tasks": report, "entries": entries}, indent=2) + "\n"
    )  # fmt: skip
    out = args.output_dir / "prebuilt_bank.md"
    out.write_text(render_bank(entries))
    log(f"prebuilt bank: {len(entries)} entries from {len(report)} task(s), ${cost:.2f} -> {out}")
    return 0


def generality_filter(text: str, task: str) -> tuple[str, list[str]]:
    """Drop bullets that name the task. Returns (kept text, dropped bullets)."""
    base = task.lower()
    needles = {base, base.replace("-", " "), base.replace("-", "_"), base.replace("-", "")}
    kept, dropped = [], []
    for line in text.splitlines():
        if line.lstrip().startswith("- ") and any(n in line.lower() for n in needles):
            dropped.append(line)
        else:
            kept.append(line)
    return "\n".join(kept).strip(), dropped


# Changed files larger than this are not copied into the extractor's evidence.
EVIDENCE_MAX_FILE_BYTES = 2 * 1024 * 1024


def trim_trajectory(src: Path, dst: Path) -> dict:
    """Write a trimmed copy of an ATIF trajectory and return simple step counts."""
    data = json.loads(src.read_text())
    steps = data.get("steps") or []
    counts = {"steps": len(steps), "agent_steps": 0, "tool_calls": 0}

    def cut(value, limit):
        if isinstance(value, str) and len(value) > limit:
            return value[:limit] + f"... [{len(value) - limit} more chars cut]"
        return value

    trimmed = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        source = step.get("source")
        if source == "agent":
            counts["agent_steps"] += 1
        out = {"step_id": step.get("step_id"), "source": source, "message": cut(step.get("message"), TRIM_MESSAGE)}
        calls = step.get("tool_calls") or []
        counts["tool_calls"] += len(calls)
        if calls:
            out["tool_calls"] = [
                {"function_name": c.get("function_name"), "arguments": cut(json.dumps(c.get("arguments")), TRIM_TOOL)}
                for c in calls if isinstance(c, dict)
            ]
        obs = step.get("observation")
        if isinstance(obs, dict) and obs.get("results"):
            out["observation"] = [cut(json.dumps(r), TRIM_TOOL) for r in obs["results"]]
        elif obs is not None:
            out["observation"] = cut(json.dumps(obs), TRIM_TOOL)
        trimmed.append(out)
    dst.write_text(json.dumps({"trimmed_from": str(src), "steps": trimmed}, indent=1))
    return counts


def extract_lessons(record: dict, task_index: int, args: argparse.Namespace, out_dir: Path) -> dict:
    """Build the evidence folder and run the extractor over it. Returns the "lessons" record."""
    import run_trial  # noqa: WPS433  (needs harbor importable; only on the host)

    result: dict = {"output": None, "error": None, "dropped": [], "cost_usd": None}
    checkpoint = record.get("checkpoint_path")
    if not checkpoint:
        result["error"] = "no checkpoint to extract lessons from"
        return result
    evidence = out_dir / "evidence"
    if evidence.exists():
        shutil.rmtree(evidence)
    evidence.mkdir(parents=True)

    # Changed files, copied out of the root-owned checkpoint into user-owned files.
    # Files over EVIDENCE_MAX_FILE_BYTES are left out: the extractor cannot read
    # binaries or data dumps, and an attempt can leave gigabytes of them behind.
    # The archive is streamed from one tar to the other, never held in memory
    # (holding it got this process killed by the OOM killer on a 7.6 GB host).
    root = run_trial.root_prefix()
    big = subprocess.run(
        [*root, "find", "upper", "-type", "f", "-size", f"+{EVIDENCE_MAX_FILE_BYTES}c"],
        cwd=checkpoint, capture_output=True, text=True,
    )
    big_files = [line for line in big.stdout.splitlines() if line]
    if big_files:
        result["upper_skipped_large_files"] = len(big_files)
    excludes = [f"--exclude=upper/{CONTEXT_DIR}", "--exclude=upper/dev", *[f"--exclude={p}" for p in UPPER_EXCLUDES]]
    with tempfile.NamedTemporaryFile("w", suffix=".exclude", delete=False) as exclude_file:
        exclude_file.write("".join(f"{line}\n" for line in big_files))
    try:
        producer = subprocess.Popen(
            [*root, "tar", "-C", checkpoint, "-cf", "-", *excludes, "--no-wildcards",
             "--anchored", "-X", exclude_file.name, "upper"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        consumer = subprocess.run(
            ["tar", "-C", str(evidence), "-xf", "-"], stdin=producer.stdout, capture_output=True,
        )
        producer.stdout.close()
        _, tar_err = producer.communicate()
        if producer.returncode != 0 or consumer.returncode != 0:
            result["upper_error"] = (tar_err or consumer.stderr or b"").decode(errors="replace")[-500:]
    finally:
        os.unlink(exclude_file.name)

    trajectory = record.get("trajectory_path")
    if trajectory and Path(trajectory).is_file():
        try:
            result["trajectory_counts"] = trim_trajectory(Path(trajectory), evidence / "trajectory.json")
        except (json.JSONDecodeError, OSError) as exc:
            result["trajectory_error"] = str(exc)[:300]
            shutil.copy(trajectory, evidence / "trajectory.json")
    else:
        result["trajectory_error"] = "no trajectory.json for this attempt"
    trial_dir = record.get("trial_dir")
    if trial_dir and (Path(trial_dir) / "result.json").is_file():
        shutil.copy(Path(trial_dir) / "result.json", evidence / "result.json")
    (evidence / "verdict.txt").write_text(
        f"Task number: {task_index + 1}\nAttempt: {record['attempt']} of {args.k}\n"
        f"Reward: {record.get('reward')}\nAll rewards: {json.dumps(record.get('rewards'))}\n"
        f"Agent exception: {record.get('exception')}\n"
    )

    name, api_key = run_trial.env_fallback_key(args.extractor_agent, args.extractor_endpoint_url)
    if not api_key:
        result["error"] = f"{name} is not set; cannot run the extractor"
        return result
    spec = {
        "agent": args.extractor_agent,
        "model": args.extractor_model,
        "endpoint_url": args.extractor_endpoint_url,
        "prompt": EXTRACTOR_PROMPT.read_text(),
    }
    for round_no in (1, 2):
        analysis = run_trial.run_analyzer(spec, api_key, str(evidence), out_dir / f"extractor-{round_no}")
        result["cost_usd"] = (result["cost_usd"] or 0.0) + (analysis.get("cost_usd") or 0.0)
        if analysis.get("error") or not analysis.get("output"):
            result["error"] = analysis.get("error") or "extractor gave no output"
            return result
        kept, dropped = generality_filter(analysis["output"], record["task"])
        result["dropped"].extend(dropped)
        if kept.count("- ") >= 1 and not dropped:
            result["output"] = kept
            return result
        if round_no == 1 and dropped:
            spec["prompt"] = (
                EXTRACTOR_PROMPT.read_text()
                + "\n\nYour previous answer named the task or task-specific details. "
                "Rewrite so every lesson applies to unrelated tasks too.\n"
            )
            continue
        result["output"] = kept or None
        if not kept:
            result["error"] = "every lesson named the task; none kept"
    return result


# --------------------------------------------------------------------------- #
# One attempt
# --------------------------------------------------------------------------- #


def latest_previous_upper(state: State, task: str, scenario: str, attempt: int) -> tuple[int, str] | None:
    """The newest earlier attempt in which the agent actually ran, as (attempt, upper dir)."""
    for r in reversed(state.attempts_of(task, scenario)):
        if r["attempt"] < attempt and r.get("checkpoint_path") and r.get("agent_ran"):
            return r["attempt"], str(Path(r["checkpoint_path"]) / "upper")
    return None


def build_config(
    task: str, scenario: str, attempt: int, *, state: State, lessons: Lessons, args: argparse.Namespace
) -> tuple[dict, dict]:
    """The run_trial.py input for one attempt, and what it was given (for the record)."""
    trial: dict = {"task": task, "model": args.model}
    given = {"lessons_file": None, "lessons_bytes": 0, "same_task_lessons": False, "previous_upper_from": None}
    context_parts: list[str] = []
    files: list[dict] = []
    if scenario in LESSON_FILE_SCENARIOS:
        path = lessons.combined_file(task, scenario, attempt)
        files.append({"path": str(path), "dest": LESSONS_DEST})
        context_parts.append(LESSONS_POINTER)
        given["lessons_file"] = str(path)
        given["lessons_bytes"] = path.stat().st_size
    if scenario in ("C", "D"):
        same = lessons.same_task_text(task, scenario).strip()
        if same:
            context_parts.append(f"{SAME_TASK_PREFIX}\n{SAME_TASK_INTRO}\n{same}")
            given["same_task_lessons"] = True
    if scenario == "D":
        previous = latest_previous_upper(state, task, scenario, attempt)
        if previous is not None:
            files.append({"path": previous[1], "dest": PREVIOUS_DEST, "exclude": [CONTEXT_DIR, *UPPER_EXCLUDES]})
            context_parts.append(PREVIOUS_POINTER)
            given["previous_upper_from"] = previous[0]
    if context_parts:
        trial["context"] = "\n\n".join(context_parts)
    if files:
        trial["context_files"] = files
    config = {"dataset": args.dataset, "agent": args.agent, "trials": [trial]}
    return config, given


def run_attempt(
    task: str, scenario: str, attempt: int, *, state: State, lessons: Lessons,
    args: argparse.Namespace, extra: list[str],
) -> dict:
    task_index = state.task_index(task)
    attempt_dir = args.output_dir / "attempts" / f"{task_index + 1:03d}-{task}" / scenario / f"attempt-{attempt}"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    config, given = build_config(task, scenario, attempt, state=state, lessons=lessons, args=args)
    config_path = attempt_dir / "config.json"
    config_path.write_text(json.dumps(config, indent=2) + "\n")
    record = {
        "task": task, "task_index": task_index, "scenario": scenario, "attempt": attempt,
        "given": given, "config": str(config_path), "started_at": utc_now(), "finished_at": None,
        "reward": None, "cost_usd": None, "duration_sec": None, "error": None, "lessons": None,
    }  # fmt: skip
    if args.dry_run:
        record["dry_run"] = True
        return record

    run_name = f"{args.experiment_name}-{task}-{scenario}{attempt}"
    cmd = [
        args.python, str(RUN_TRIAL), str(config_path),
        "--run-name", run_name, "--output-dir", str(attempt_dir / "trial"),
        "--state-dir", args.state_dir, *extra,
    ]  # fmt: skip
    log(f"task {task_index + 1} {task} | scenario {scenario} | attempt {attempt}/{args.k}")
    results_path = attempt_dir / "trial" / "results.json"
    if results_path.exists() and results_path.stat().st_size == 0:
        results_path.unlink()  # left empty by a crash (for example a full disk); run it again
    if results_path.exists():
        # run_trial.py finished this attempt but the experiment died before the
        # record was saved (for example, killed during lesson extraction). Reuse
        # the trial instead of paying for it again.
        log("  reusing the finished trial found in the attempt directory")
        record["run_trial_exit_code"] = None
        record["reused_results"] = True
    else:
        with (attempt_dir / "run_trial.log").open("w") as logfile:
            proc = subprocess.run(cmd, stdout=logfile, stderr=subprocess.STDOUT, text=True)
        record["run_trial_exit_code"] = proc.returncode
    if not results_path.exists():
        record["error"] = f"run_trial.py exited {proc.returncode} without results.json (see run_trial.log)"
        record["finished_at"] = utc_now()
        return record
    trial = json.loads(results_path.read_text())["trials"][0]
    for key in (
        "reward", "rewards", "cost_usd", "openrouter_billed_usd", "duration_sec", "phase_sec",
        "checkpoint_path", "trial_dir", "trajectory_path", "agent_ran", "exception", "error",
        "restore_check_exit_code", "api_key_found_in", "n_input_tokens", "n_output_tokens",
        "cleanup_command",
    ):
        record[key] = trial.get(key)
    record["finished_at"] = utc_now()
    if given["lessons_file"]:
        record["read_lessons"] = opened_lessons_file(record.get("trajectory_path"))
    log(f"  reward {record['reward']}  cost {record['cost_usd']}  duration {record['duration_sec']}s")
    if record.get("api_key_found_in"):
        log(f"  WARNING: API key found in {record['api_key_found_in']}")

    if not args.no_extract and record.get("agent_ran"):
        log("  extracting lessons")
        record["lessons"] = extract_lessons(record, task_index, args, attempt_dir / "lessons")
        if record["lessons"].get("output"):
            lessons.add_log(task, scenario, attempt, record["reward"], record["lessons"]["output"])
            if scenario in ("C", "D"):
                lessons.add_same_task(task, scenario, attempt, record["reward"], record["lessons"]["output"])
            log("  lessons: " + record["lessons"]["output"].replace("\n", " | ")[:300])
        else:
            log(f"  no lessons: {record['lessons'].get('error')}")
    return record


def passed(record: dict) -> bool:
    return record.get("reward") is not None and float(record["reward"]) >= 1.0


def opened_lessons_file(trajectory: str | None) -> bool | None:
    """Did any tool call name the lessons file? None when there is no trajectory.
    Only tool calls count: the task prompt itself mentions the path."""
    if not trajectory or not Path(trajectory).is_file():
        return None
    try:
        steps = json.loads(Path(trajectory).read_text()).get("steps") or []
    except (json.JSONDecodeError, OSError):
        return None
    name = LESSONS_DEST.rsplit("/", 1)[-1]
    return any(
        name in json.dumps(call.get("arguments"))
        for step in steps if isinstance(step, dict)
        for call in (step.get("tool_calls") or []) if isinstance(call, dict)
    )


def prune_checkpoint(record: dict, state: State) -> None:
    """Remove the attempt's Waypoint session (its checkpoint and container layers) once
    nothing needs it any more. Sessions that are kept accumulate on the state disk."""
    command = record.get("cleanup_command")
    if not command or record.get("checkpoint_pruned"):
        return
    proc = subprocess.run(command, shell=True, capture_output=True, text=True)
    record["checkpoint_pruned"] = proc.returncode == 0
    if proc.returncode != 0:
        log(f"  WARNING: could not remove the session: {(proc.stderr or proc.stdout).strip()[-200:]}")
    state.put(record)


def free_gb(path: str) -> float:
    probe = Path(path)
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free / 1e9


# --------------------------------------------------------------------------- #
# Calibration and selection
# --------------------------------------------------------------------------- #


def select_tasks(state: State, tasks: list[str], n: int, k: int, min_attempt: int, out: Path) -> list[str]:
    """Keep tasks the baseline struggled with but did not find hopeless.

    Kept: first pass at attempt >= min_attempt, or never passed within k but some
    attempt earned a partial reward. Dropped: passed on the first try (too easy),
    or never passed with no partial reward (too hard, or broken).
    """
    chosen, report = [], []
    for task in tasks:
        attempts = state.attempts_of(task, "A")
        done = [a for a in attempts if a.get("reward") is not None]
        first_pass = next((a["attempt"] for a in done if passed(a)), None)
        if first_pass is None and len(done) < k:
            report.append((task, "incomplete", None))
            continue
        partial = any(0 < float(a["reward"]) < 1 for a in done)
        if first_pass is not None and first_pass >= min_attempt:
            verdict = f"keep: first pass at attempt {first_pass}"
        elif first_pass is not None:
            verdict = f"drop: passed at attempt {first_pass} (too easy)"
        elif partial:
            verdict = "keep: never passed, partial reward"
        else:
            verdict = "drop: never passed, no partial reward"
        report.append((task, verdict, first_pass))
        if verdict.startswith("keep") and len(chosen) < n:
            chosen.append(task)
    (out / "selection_report.tsv").write_text(
        "task\tverdict\tbaseline_first_pass\n" + "\n".join(f"{t}\t{v}\t{p}" for t, v, p in report) + "\n"
    )
    with (out / "tasks_selected.txt").open("w") as f:
        f.write(f"# {len(chosen)} tasks selected from the calibration pass (scenario A, k={k}), in learning order.\n")
        f.write("\n".join(chosen) + "\n")
    shutil.copy(out / "tasks_selected.txt", HERE / "tasks_selected.txt")
    return chosen


# --------------------------------------------------------------------------- #
# Main loop
# --------------------------------------------------------------------------- #


def main() -> int:
    args, extra = parse_args()
    if not args.dry_run and not args.select:
        try:
            import run_trial  # noqa: F401  (exits with a message if harbor is missing)
        except SystemExit as exc:
            sys.exit(f"run_trial.py cannot be imported: {exc}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if args.build_bank_from:
        return build_bank(args, read_tasks(Path(args.tasks)))
    state = State(args.output_dir, args)
    lessons = Lessons(args.output_dir)
    lessons.static_source, lessons.prebuilt_source = args.static_lessons, args.prebuilt_bank
    if "S" in args.scenarios:
        lessons.fixed_file("static", args.static_lessons)
    if "P" in args.scenarios:
        lessons.fixed_file("prebuilt", args.prebuilt_bank)
    tasks = fix_task_order(state, read_tasks(Path(args.tasks)), args)
    log(f"{len(tasks)} task(s), scenarios {','.join(args.scenarios)}, k={args.k}, output {args.output_dir}")
    if any(s in args.scenarios for s in ("B", "C", "D")) and args.bank_source not in args.scenarios and not args.calibrate_only:
        log(f"WARNING: the bank is fed by scenario {args.bank_source}, which is not in this run; "
            "it will not grow. Pass --bank-source with a scenario that runs.")

    if args.select:
        chosen = select_tasks(state, tasks, args.select, args.k, args.select_min_attempt, args.output_dir)
        log(f"selected {len(chosen)} task(s); written to tasks_selected.txt (and selection_report.tsv)")
        return 0

    stop_on_success = not args.no_stop_on_success
    for task in tasks:
        task_index = state.task_index(task)
        order = scenario_order(state, task, args)
        log(f"===== task {task_index + 1}/{len(tasks)}: {task}  scenario order {order}")
        for scenario in order:
            for attempt in range(1, args.k + 1):
                existing = state.get(task, scenario, attempt)
                if existing and not (args.retry_failed and existing.get("reward") is None):
                    if stop_on_success and passed(existing):
                        break
                    continue
                if not args.dry_run:
                    spent = state.spent()
                    if spent >= args.budget:
                        log(f"budget reached: ${spent:.2f} of ${args.budget:.2f}. Stopping.")
                        return 2
                    if free_gb(args.state_dir) < args.min_free_gb:
                        log(f"less than {args.min_free_gb} GB free under {args.state_dir}. Stopping.")
                        return 2
                record = run_attempt(
                    task, scenario, attempt, state=state, lessons=lessons, args=args, extra=extra
                )
                if args.dry_run:
                    log(f"dry run: {record['config']}  given {json.dumps(record['given'])}")
                    continue
                state.put(record)
                if not args.keep_checkpoints:
                    prune_checkpoint(record, state)
                if stop_on_success and passed(record):
                    break
            if scenario == args.bank_source and not args.dry_run:
                if not any(u["task"] == task for u in state.data["bank_updates"]):
                    lessons.fold_into_bank(task, task_index, scenario, state, args)
                    log(f"  bank updated after task {task_index + 1} ({task})")
    log(f"done. spent ${state.spent():.2f}. state: {state.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
