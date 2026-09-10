#!/bin/bash
# Babysitter for Phase B steps 1 and 2 (2026-08-20 DESIGN release): the
# fixed-policy frontier (--include-frontier) and the robustness transfer
# matrix (--include-robustness), one invocation at seeds 1,2 against the
# existing real test cache. Same supervision pattern as the fixed
# margin_topup_babysitter.sh, with both 2026-08-19 lessons baked in from the
# start: freshness is the LATER of the last cost-ledger write and the last
# relaunch (a fresh runner cannot touch the ledger until its first wave
# collects, so ledger age alone after a kill produces a kill loop), and a
# relaunch that dies having printed a fresh REFUSED line is being turned away
# by a pre-flight gate, not wedged, so the loop stops loudly instead of
# spinning. Wedge threshold 2700s per the finals precedent. Every invocation
# is honestly ledgered via the second-unlock latch. Exits when the report
# exists.
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TAG=phase_b_steps12_real
REPORT=results/${TAG}_report.json
COSTLOG=results/${TAG}_cost_log.jsonl
FIRST_REASON="Phase B steps 1 and 2 per the 2026-08-20 DESIGN release entry (gate cleared, cap verified at 610): fixed-policy frontier (PREREGISTRATION_PHASE_B.md 3.1/A4.3, F10/F20/F30 from the pre-committed module) and robustness transfer matrix (A1.3/A3.5/A4.5, six BO creditors vs br_s1/br_d1), one invocation at seeds 1,2; blocks A to D are cache hits from the prior evaluations, net about 630 new negotiations, about 20 USD against run cap 25."
N=0
LAST_LAUNCH=$(date +%s)
while [ ! -f "$REPORT" ]; do
  now=$(date +%s)
  if [ -f "$COSTLOG" ]; then
    fresh=$(stat -f %m "$COSTLOG")
  else
    fresh=$LAST_LAUNCH
  fi
  [ "$LAST_LAUNCH" -gt "$fresh" ] && fresh=$LAST_LAUNCH
  age=$(( now - fresh ))
  alive=$(pgrep -f "run_test_evaluation.py.*${TAG}" | wc -l | tr -d ' ')
  if [ "$alive" -eq 0 ] || [ "$age" -gt 2700 ]; then
    N=$((N+1))
    if [ "$N" -eq 1 ]; then
      REASON="$FIRST_REASON"
    else
      REASON="Automated crash-resume #$((N-1)) of the same Phase B steps 1 and 2 evaluation (poller wedge or runner death); cached cells reused, no new analysis pass. Its first unlock is the preceding Phase B steps 1 and 2 line."
    fi
    echo "$(date '+%F %T') babysitter: invocation #$N (alive=$alive, age=${age}s)"
    pkill -f "run_test_evaluation.py.*${TAG}" 2>/dev/null
    sleep 3
    $PY scripts/run_test_evaluation.py --manifest results/test_eval_manifest.json \
      --real --i-understand-this-spends-money --unlock-test-set \
      --i-understand-this-is-a-second-unlock \
      --unlock-reason "$REASON" \
      --include-frontier --include-robustness --seeds 1,2 \
      --tag "$TAG" --report "$REPORT" \
      --run-cap 25 --phase-a-cap 610 >> results/${TAG}_stdout.log 2>&1 &
    LAST_LAUNCH=$(date +%s)
    sleep 120
    refused_now=$(grep -c "REFUSED" "results/${TAG}_stdout.log" 2>/dev/null || echo 0)
    alive_now=$(pgrep -f "run_test_evaluation.py.*${TAG}" | wc -l | tr -d ' ')
    if [ "$alive_now" -eq 0 ] && [ "$refused_now" -gt "${REFUSED_BASE:-0}" ]; then
      echo "$(date '+%F %T') babysitter: runner REFUSED by a pre-flight gate and exited; NOT relaunching. See results/${TAG}_stdout.log"
      exit 3
    fi
    REFUSED_BASE=$refused_now
  fi
  sleep 60
done
echo "$(date '+%F %T') babysitter: report exists, exiting after $N invocation(s)"
