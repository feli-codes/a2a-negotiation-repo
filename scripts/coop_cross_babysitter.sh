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
TAG=phase_b_coop_cross_real
REPORT=results/${TAG}_report.json
COSTLOG=results/${TAG}_cost_log.jsonl
FIRST_REASON="Phase B section 3.3 cross-evaluation per the 2026-08-22 DESIGN sequence: the two cooperative-tuned winners (rng 20260821, 20260822) on all three conditions test scenarios at S=2, 200 negotiations about 6.34 USD; feeds the A5.2 determination. The default blocks A to D also run and are pure cache hits at S=2 (zero new spend); Phase B blocks F and R are not requested. The only new cells are the cooperative_cross block."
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
      --include-coop-cross --coop-cross-report results/step1_cooperative_20260821_real_report.json --coop-cross-report results/step1_cooperative_20260822_real_report.json --seeds 1,2 \
      --tag "$TAG" --report "$REPORT" \
      --run-cap 10 --phase-a-cap 610 >> results/${TAG}_stdout.log 2>&1 &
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
