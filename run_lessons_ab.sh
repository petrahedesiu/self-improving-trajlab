#!/usr/bin/env bash
# Lessons experiment on Sonnet 5.5. Run on the Waypoint host.
#
#   ./run_lessons_ab.sh smoke       # one task, k=2, Haiku: checks the pipeline (~$5)
#   ./run_lessons_ab.sh calibrate   # baseline A on the candidates, k=4: screening only
#   ./run_lessons_ab.sh select      # keep tasks A passed at least once -> tasks_selected.txt (free)
#   ./run_lessons_ab.sh bank        # frozen bank for P, from the calibration lessons on all other tasks
#
#   Main experiment: four independent runs on the selected tasks, k=4.
#   ./run_lessons_ab.sh rep1        # A, S, P            (fresh baseline, replicate 1)
#   ./run_lessons_ab.sh rep2        # A, S, P            (replicate 2)
#   ./run_lessons_ab.sh fwd         # B, C chain, tasks in the selected order
#   ./run_lessons_ab.sh rev         # B, C chain, tasks in the reverse order
#
#   ./run_lessons_ab.sh results     # per-run tables, pooled paired analysis, plots
#
# Every stage is resumable: rerun the same stage after Ctrl-C or a budget stop.
# Run long stages inside tmux so a dropped SSH session does not kill them. The four
# main runs do not depend on each other, so they can run side by side in separate tmux
# windows if the host has the memory for it; check with two before starting more.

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
EXPERIMENT=${EXPERIMENT:-lessons-ab}     # the calibration run
MAIN=${MAIN:-lessons-main}               # prefix of the four main runs and the bank
CANDIDATES=${CANDIDATES:-25}
TASKS=${TASKS:-15}
K=${K:-4}
BUDGET=${BUDGET:-60}                     # per main run, USD
cd "$HERE"

[ -n "${ANTHROPIC_API_KEY:-}" ] || { echo "set ANTHROPIC_API_KEY in $HERE/.env (or export it) first"; exit 1; }
[ -x "$PY" ] || { echo "no Python at $PY; set PY=/path/to/venv/bin/python"; exit 1; }

common=(--bank-source B --model "$MODEL" --extractor-model "$MODEL")
BANK="$HOME/runs/$MAIN-bank/prebuilt_bank.md"

need_selected() { [ -f tasks_selected.txt ] || { echo "no tasks_selected.txt; run the select stage first"; exit 1; }; }

stage=${1:-}
case "$stage" in
  smoke)
    printf 'music-harmony\n' > tasks_smoke.txt
    "$PY" run_trial.py --check
    "$PY" run_experiment.py --tasks tasks_smoke.txt --k 2 --scenarios A,S,B --bank-source B \
      --model anthropic/claude-haiku-5-5 --extractor-model anthropic/claude-haiku-5-5 \
      --experiment-name smoke2 --budget 10
    echo "check ~/runs/smoke2: state.json, lessons_bank.md (labelled entries), free disk unchanged"
    ;;
  calibrate)
    grep -vE '^\s*(#|$)' tasks_candidates.txt | head -n "$CANDIDATES" > tasks_pool.txt
    "$PY" run_experiment.py --tasks tasks_pool.txt --calibrate-only --k "$K" "${common[@]}" \
      --experiment-name "$EXPERIMENT" --budget 160
    ;;
  select)
    # Keep every task the baseline passed at least once within k. Tasks it never passed
    # carry no information at this k; their lessons go into the prebuilt bank instead.
    "$PY" run_experiment.py --tasks tasks_pool.txt --select "$TASKS" --select-min-attempt 1 --k "$K" \
      "${common[@]}" --experiment-name "$EXPERIMENT"
    cat tasks_selected.txt
    ;;
  bank)
    need_selected
    "$PY" run_experiment.py --tasks tasks_selected.txt "${common[@]}" --experiment-name "$MAIN-bank" \
      --build-bank-from "$HOME/runs/$EXPERIMENT" --build-bank-scenario A
    cat "$BANK"
    ;;
  rep1|rep2)
    need_selected
    [ -f "$BANK" ] || { echo "no $BANK; run the bank stage first"; exit 1; }
    # No lesson extraction: nothing reads these runs' lessons.
    "$PY" run_experiment.py --tasks tasks_selected.txt --k "$K" --scenarios A,S,P --no-extract --no-shuffle \
      --prebuilt-bank "$BANK" "${common[@]}" --experiment-name "$MAIN-$stage" --budget "$BUDGET"
    ;;
  fwd|rev)
    need_selected
    list=tasks_selected.txt
    if [ "$stage" = rev ]; then
      grep -vE '^\s*(#|$)' tasks_selected.txt | awk '{a[NR]=$0} END{for(i=NR;i>0;i--) print a[i]}' > tasks_selected_rev.txt
      list=tasks_selected_rev.txt
    fi
    "$PY" run_experiment.py --tasks "$list" --k "$K" --scenarios B,C --no-shuffle \
      "${common[@]}" --experiment-name "$MAIN-$stage" --budget "$BUDGET"
    ;;
  results)
    dirs=()
    for run in rep1 rep2 fwd rev; do [ -f "$HOME/runs/$MAIN-$run/state.json" ] && dirs+=("$HOME/runs/$MAIN-$run"); done
    [ "${#dirs[@]}" -gt 0 ] || { echo "no main runs under ~/runs/$MAIN-*"; exit 1; }
    "$PY" analyze_results.py "${dirs[@]}" --out "$HOME/runs/$MAIN-pooled" --plot
    ;;
  *)
    sed -n '2,20p' "$0"; exit 1;;
esac
