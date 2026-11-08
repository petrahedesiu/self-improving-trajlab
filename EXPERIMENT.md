# Lessons experiment: does an agent that keeps lessons across tasks pass in fewer attempts?

Tasks run one after another in a fixed, recorded order. On each task, four agents get
up to k attempts each (stopping at the first pass):

| Scenario | Gets |
|---|---|
| A baseline | nothing |
| B | `/context/lessons.md`: lessons from all previous tasks |
| C | B, plus lessons from this task's own earlier attempts |
| D | C, plus the previous attempt's container files at `/context/previous` (as Pass@k does) |

After every attempt a read-only extractor agent (`prompts/lesson_extractor.md`) reads the
attempt's trajectory, result and changed files, and writes 1 to 3 general lessons. Bullets
that name the task are dropped and the extractor is asked once more. Scenario C's
lessons are appended to `lessons_bank.md` once the task is finished, so task n+1 sees
lessons from tasks 1..n. There is no train/test split; the result is the learning curve of
attempts-to-pass against task index, per scenario.

## Files

- `run_experiment.py`: orchestrator. One `run_trial.py` call per attempt; state in `state.json`; resumable.
- `analyze_results.py`: tables (`summary.md`, `attempts.csv`) and the learning-curve plot.
- `prompts/lesson_extractor.md`: the extractor prompt.
- `tasks_candidates.txt`: 43 Terminal-Bench 4.0 tasks with expert estimates of 1.5 to 6 hours and no GPU (metadata in `tb4_tasks_meta.tsv`).
- `tasks_selected.txt`: written by the selection step; the 20 tasks actually used, in learning order.

## Running (on the Waypoint host, with the harbor Python)

```bash
set -a; source .env; set +a   # .env holds ANTHROPIC_API_KEY=sk-ant-...
PY=~/hb/bin/python

# 0. Host check and a dry run that only writes configs
$PY run_trial.py --check
$PY run_experiment.py --tasks tasks_candidates.txt --dry-run --output-dir /tmp/dry

# 1. Calibration: baseline (A) on every candidate with a small k. These attempts are
#    kept and extended to the full k later, so nothing is wasted.
$PY run_experiment.py --tasks tasks_candidates.txt --calibrate-only --k 5 --budget 150

# 2. Keep the first 20 tasks that A did not pass on the first try (and did not find hopeless)
$PY run_experiment.py --tasks tasks_candidates.txt --select 20 --k 5

# 3. Full run at Pass@20: A is extended from attempt 6 onward where it has not passed, then B, C, D
$PY run_experiment.py --tasks tasks_selected.txt --k 20 --budget 600

# 4. Results
$PY analyze_results.py ~/runs/lessons-exp --plot
```

Useful flags: `--experiment-name` (output under `~/runs/<name>`), `--model`, `--agent`,
`--extractor-model`, `--no-extract`, `--no-stop-on-success`, `--retry-failed`, `--seed`,
`--no-shuffle`. Anything after `--` goes to every `run_trial.py` call.

The run stops by itself when the budget or a free-disk floor is hit, and rerunning the same
command resumes where it stopped.

## Smoke test before spending real money

```bash
printf 'music-harmony\n' > one.txt
$PY run_experiment.py --tasks one.txt --k 2 --experiment-name smoke --model anthropic/claude-haiku-5-5 --extractor-model anthropic/claude-haiku-5-5
```

Then check in `~/runs/smoke`: `state.json` has 4 scenarios × up to 2 attempts, each attempt
directory has `lessons/evidence/trajectory.json` and `lessons/extractor-1/analysis.md`,
`lessons_bank.md` gained a "## Task 1" section only after scenario C finished, and every
attempt's `api_key_found_in` is empty. Stop it with Ctrl-C mid-way and rerun to confirm
finished attempts are skipped.
