#!/usr/bin/env bash
# Lessons experiment, scenarios A and B first, on Sonnet 5.5. Run on the Waypoint host.
#
#   ./run_lessons_ab.sh smoke       # one task, k=2, Haiku: checks the pipeline (~$5)
#   ./run_lessons_ab.sh calibrate   # A on 25 candidates, k=4 (~$175)
#   ./run_lessons_ab.sh select      # pick 15 tasks -> tasks_selected.txt (free)
#   ./run_lessons_ab.sh run         # A extended + B on the 15 tasks, k=6 (~$135)
#   ./run_lessons_ab.sh c           # later, if credits remain: scenario C (~$130)
#   ./run_lessons_ab.sh results     # tables and plot
#
# Every stage is resumable: rerun the same stage after Ctrl-C or a budget stop.
# Run long stages inside tmux so a dropped SSH session does not kill them.

set -euo pipefail

# ---- keys -------------------------------------------------------------------
# Put them in a .env file next to this script (not committed), one per line:
#   ANTHROPIC_API_KEY=sk-ant-...
# Only needed if you switch the agent or extractor to Codex / OpenRouter:
#   OPENAI_API_KEY=...
#   OPENROUTER_API_KEY=...
HERE=$(cd "$(dirname "$0")" && pwd)
if [ -f "$HERE/.env" ]; then set -a; . "$HERE/.env"; set +a; fi
# -----------------------------------------------------------------------------

PY=${PY:-$HOME/hb/bin/python}            # the Python that has harbor installed
MODEL=${MODEL:-anthropic/claude-sonnet-5-5}
EXPERIMENT=${EXPERIMENT:-lessons-ab}
CANDIDATES=${CANDIDATES:-25}
TASKS=${TASKS:-15}
cd "$HERE"

[ -n "${ANTHROPIC_API_KEY:-}" ] || { echo "set ANTHROPIC_API_KEY in $HERE/.env (or export it) first"; exit 1; }
[ -x "$PY" ] || { echo "no Python at $PY; set PY=/path/to/venv/bin/python"; exit 1; }

common=(--bank-source B --model "$MODEL" --extractor-model "$MODEL" --experiment-name "$EXPERIMENT")

stage=${1:-}
case "$stage" in
  smoke)
    printf 'music-harmony\n' > tasks_smoke.txt
    "$PY" run_trial.py --check
    "$PY" run_experiment.py --tasks tasks_smoke.txt --k 2 --scenarios A,B --bank-source B \
      --model anthropic/claude-haiku-5-5 --extractor-model anthropic/claude-haiku-5-5 \
      --experiment-name smoke --budget 10
    echo "check ~/runs/smoke: state.json, attempts/*/lessons/extractor-1/analysis.md, lessons_bank.md"
    ;;
  calibrate)
    grep -vE '^\s*(#|$)' tasks_candidates.txt | head -n "$CANDIDATES" > tasks_pool.txt
    "$PY" run_experiment.py --tasks tasks_pool.txt --calibrate-only --k 4 "${common[@]}" --budget 160
    ;;
  select)
    "$PY" run_experiment.py --tasks tasks_pool.txt --select "$TASKS" --k 4 "${common[@]}"
    cat tasks_selected.txt
    ;;
  run)
    "$PY" run_experiment.py --tasks tasks_selected.txt --k 6 --scenarios A,B "${common[@]}" --budget 150
    ;;
  c)
    "$PY" run_experiment.py --tasks tasks_selected.txt --k 6 --scenarios C "${common[@]}" --budget 130
    ;;
  results)
    "$PY" analyze_results.py "$HOME/runs/$EXPERIMENT" --plot
    ;;
  *)
    sed -n '2,12p' "$0"; exit 1;;
esac
