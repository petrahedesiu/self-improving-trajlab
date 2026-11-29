# Lessons experiment: does an agent that keeps lessons pass in fewer attempts?

Each scenario gets up to k attempts per task, stopping at the first pass.

| Scenario | Agent gets | What the comparison isolates |
|---|---|---|
| A baseline | nothing | |
| S static advice | a fixed, generic best-practice file (`prompts/static_guidance.md`) | S − A: does any advice help? |
| P prebuilt bank | a frozen bank built beforehand from lessons on *other* tasks | P − S: learned lessons beyond generic advice, with a train/test split |
| B online bank | the bank of lessons from all previous tasks in this run | B − S: the same, accumulated in order |
| C | B, plus lessons from this task's own earlier attempts | C − B: retry feedback (not transfer) |
| D | C, plus the previous attempt's container files at `/context/previous` | D − C: file state. Not run in the main experiment. |

S, P and B deliver their file at `/context/lessons.md` with the same pointer sentence, so
they differ only in what the file says.

## How lessons are made

After every attempt a read-only extractor agent (`prompts/lesson_extractor.md`) reads the
trajectory, result and changed files, and writes 1 to 3 general lessons. Bullets that name
the task are dropped and the extractor is asked once more.

When a task is finished, a consolidator (`prompts/lesson_consolidator.md`) turns that task's
lessons into at most 3 bank entries, each with a root-cause label. A label that is already
in the bank adds support to the existing entry; a new label adds an entry. Entries are never
reworded or removed. The agent sees each entry with its evidence:

```
- [stopped without verifying] Run your own check before finishing. (seen on 3 earlier tasks; 1 of them passed in the end)
```

The structured bank is `lessons_bank.json`; `lessons_bank.md` is rendered from it.

## Design of the main experiment

- **Screening.** Baseline A runs on the candidate pool at k=4. Tasks A passed at least once
  are kept (also tasks it never passed but that earned a partial reward). These calibration
  attempts are used for selection only: A is run again in the main experiment, because a task
  picked for a failed first attempt would look better on any re-run.
- **Train/test split for P.** The prebuilt bank is consolidated from the calibration lessons
  on every task that was *not* selected. A selected task's own lessons never enter it.
- **Four independent runs** on the selected tasks: two replicates of A, S, P, and two B, C
  chains with the tasks in opposite orders, each chain starting from an empty bank. With one
  order, a task's position and its difficulty cannot be told apart.
- **Analysis.** The task is the unit. A task's value under a scenario is its mean over the
  runs that have it. Scenarios are compared by per-task paired differences in first-attempt
  pass rate, attempts to pass (never = k+1) and pass on a retry given a failed first attempt,
  with a bootstrap 95% interval over tasks and an exact sign-flip test. The learning curve is
  B minus baseline by position in the chain, averaged over the two orders.
- **What it can show.** With about 10 to 15 tasks, only large effects are distinguishable from
  zero. Report the difference with its interval, not a yes/no.

## Files

- `run_experiment.py`: orchestrator. One `run_trial.py` call per attempt; state in `state.json`; resumable.
- `analyze_results.py`: per-run tables and plot, and the pooled paired analysis over several runs.
- `run_lessons_ab.sh`: the stages below with their settings.
- `prompts/`: extractor, consolidator and the static advice file.
- `tasks_candidates.txt`: 43 Terminal-Bench 4.0 tasks with expert estimates of 1.5 to 6 hours and no GPU (metadata in `tb4_tasks_meta.tsv`).
- `tasks_selected.txt`: written by the select stage.

## Running (on the Waypoint host)

`.env` next to the script holds `ANTHROPIC_API_KEY=sk-ant-...`.

```bash
./run_lessons_ab.sh smoke       # one task, Haiku: checks the pipeline
./run_lessons_ab.sh calibrate   # A on the first 25 candidates, k=4 (resumes the existing run)
./run_lessons_ab.sh select      # -> tasks_selected.txt
./run_lessons_ab.sh bank        # -> ~/runs/lessons-main-bank/prebuilt_bank.md

./run_lessons_ab.sh rep1        # A, S, P
./run_lessons_ab.sh rep2        # A, S, P
./run_lessons_ab.sh fwd         # B, C chain
./run_lessons_ab.sh rev         # B, C chain, reverse order

./run_lessons_ab.sh results     # -> ~/runs/lessons-main-pooled/pooled_summary.md
```

The four main runs are independent and can run side by side in separate tmux windows. The
current host has 2 cores and 7 GB of memory, so try two at once before starting more.

Settings come from environment variables: `MODEL`, `K` (4), `TASKS` (15), `CANDIDATES` (25),
`BUDGET` (USD per main run, 60), `MAIN` (run-name prefix, `lessons-main`).

Each stage stops by itself when its budget or the free-disk floor (10 GB) is hit, and
rerunning the same stage resumes where it stopped.

### Disk

An attempt's Waypoint session (checkpoint and container layers) is removed as soon as its
lessons have been extracted, unless `--keep-checkpoints` is passed or scenario D runs. Sessions
from runs made before this change are still on the host's state disk under
`/var/tmp/waypoint-harbor/sessions`; each attempt's `cleanup_command` in its
`trial/results.json` removes one.

## Useful flags of `run_experiment.py`

`--experiment-name` (output under `~/runs/<name>`), `--scenarios`, `--bank-source`,
`--static-lessons`, `--prebuilt-bank`, `--build-bank-from`, `--no-consolidate`,
`--no-extract`, `--keep-checkpoints`, `--no-stop-on-success`, `--retry-failed`, `--seed`,
`--no-shuffle`, `--dry-run`. Anything after `--` goes to every `run_trial.py` call.

## Checks after the smoke run

In `~/runs/smoke2`: `state.json` has scenarios A, S and B with up to 2 attempts each;
`lessons_bank.md` gained `- [label] ...` entries only after scenario B finished;
`lessons/static.fixed.md` equals `prompts/static_guidance.md`; attempts with a lessons file
have `read_lessons` set; every attempt has `checkpoint_pruned: true` and free disk did not
drop; every attempt's `api_key_found_in` is empty. Stop it with Ctrl-C mid-way and rerun to
confirm finished attempts are skipped.
