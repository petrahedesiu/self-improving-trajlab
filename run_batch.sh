#!/usr/bin/env bash
# Run Terminal-Bench tasks one after another through run_trial.py.
#
#   ./run_batch.sh tasks.txt [model] [budget_usd]
#
# tasks.txt: one task name per line (e.g. roy-polymorph-cn); '#' lines are skipped.
# Safe to stop (Ctrl-C) and rerun with the same BATCH name: finished tasks are skipped.
#   BATCH=mybatch ./run_batch.sh tasks.txt
# Stops by itself when the budget is spent or disk gets low.

set -u
TASKS=${1:?usage: ./run_batch.sh tasks.txt [model] [budget_usd]}
MODEL=${2:-anthropic/claude-opus-5-5}
BUDGET=${3:-20}
MIN_FREE_GB=${MIN_FREE_GB:-10}
PY=${PY:-$HOME/hb/bin/python}
HERE=$(cd "$(dirname "$0")" && pwd)
BATCH=${BATCH:-batch-$(date +%Y%m%d-%H%M)}
OUT=$HOME/runs/$BATCH

: "${ANTHROPIC_API_KEY:?export ANTHROPIC_API_KEY first}"
command -v jq >/dev/null || { echo "install jq: sudo apt install -y jq"; exit 1; }
mkdir -p "$OUT/configs"
DONE=$OUT/done.txt; touch "$DONE"
SUMMARY=$OUT/summary.tsv
[ -f "$SUMMARY" ] || printf "task\treward\tcost_usd\tduration_s\texception\terror\n" > "$SUMMARY"

spent() { cat "$OUT"/*/results.json 2>/dev/null | jq -s '[.[].trials[]?.cost_usd // 0] | add // 0'; }
free_gb() { df -BG --output=avail /var/tmp | tail -1 | tr -dc 0-9; }

total=$(grep -cvE '^\s*(#|$)' "$TASKS")
n=0
while read -r task; do
  [[ -z "$task" || "$task" == \#* ]] && continue
  n=$((n + 1))
  grep -qxF "$task" "$DONE" && { echo "[$n/$total] skip $task (done)"; continue; }

  s=$(spent)
  if awk "BEGIN{exit !($s >= $BUDGET)}"; then
    echo "Budget reached: \$$s of \$$BUDGET. Stopping."; break
  fi
  if [ "$(free_gb)" -lt "$MIN_FREE_GB" ]; then
    echo "Less than ${MIN_FREE_GB} GB free on /var/tmp. Stopping."; break
  fi

  echo "[$n/$total] $task  (spent so far: \$$s)"
  cfg=$OUT/configs/$task.json
  jq -n --arg t "$task" --arg m "$MODEL" '{trials: [{task: $t, model: $m}]}' > "$cfg"

  "$PY" "$HERE/run_trial.py" "$cfg" --run-name "$BATCH-$task" --output-dir "$OUT/$task" \
    > "$OUT/$task.log" 2>&1

  res=$OUT/$task/results.json
  if [ -f "$res" ]; then
    jq -r '.trials[0] | [.task, .reward, .cost_usd, .duration_sec, .exception, .error] | map(. // "") | @tsv' \
      "$res" >> "$SUMMARY"
    tail -1 "$SUMMARY" | cut -f1-4
  else
    printf "%s\t\t\t\t\tno results.json (see %s.log)\n" "$task" "$OUT/$task" >> "$SUMMARY"
    echo "  no results.json, see $OUT/$task.log"
  fi
  echo "$task" >> "$DONE"
done < "$TASKS"

echo "Done. Summary: $SUMMARY   Total spent: \$$(spent)"
