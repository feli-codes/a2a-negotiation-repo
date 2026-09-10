#!/bin/bash
# Babysitter for the final evaluation (2026-08-13): the post-flap socket wedge
# has hit the finals poller repeatedly (batches ended server-side, collector
# hung, ledger silent). This loop detects 25 minutes of ledger silence while
# no report exists, kills the wedged runner, and re-invokes it with the
# second-unlock flag and an automated-resume reason. Every resume is honestly
# ledgered; cached cells are reused so each resume costs at most one
# uncollected wave. Exits when the report exists.
cd "$(dirname "$0")/.."
PY=.venv/bin/python
N=0
while [ ! -f results/test_eval_real_report.json ]; do
  L=results/test_eval_real_cost_log.jsonl
  if [ -f "$L" ]; then
    age=$(( $(date +%s) - $(stat -f %m "$L") ))
  else
    age=0
  fi
  alive=$(pgrep -f "run_test_evaluation.py" | wc -l | tr -d ' ')
  if [ "$alive" -eq 0 ] || [ "$age" -gt 1500 ]; then
    N=$((N+1))
    echo "$(date '+%F %T') babysitter: resume #$N (alive=$alive, ledger_age=${age}s)"
    pkill -f "run_test_evaluation.py" 2>/dev/null
    sleep 3
    $PY scripts/run_test_evaluation.py --manifest results/test_eval_manifest.json \
      --real --i-understand-this-spends-money --unlock-test-set \
      --i-understand-this-is-a-second-unlock \
      --unlock-reason "Automated crash-resume #$N of the same final evaluation (poller wedge); cached cells reused. Original unlock 2026-08-12T16:37:40Z." \
      --run-cap 45 --phase-a-cap 500 >> results/test_eval_real_stdout_resumes.log 2>&1 &
    sleep 120
  fi
  sleep 60
done
echo "$(date '+%F %T') babysitter: report exists, exiting after $N resume(s)"
