#!/bin/bash
# Babysitter for Phase B step 4: the distressed NashConv creditor best-response
# run (PREREGISTRATION_PHASE_B.md 3.4 as corrected by Amendment 3; A5.2
# verdict of 2026-08-22: both conditions run). Same fixed supervision pattern
# as the cooperative arm: freshness as the later of ledger write and relaunch,
# 45-minute wedge threshold, --resume relaunches, loud stop on REFUSED. No
# test-split unlock: the search runs on training scenarios.
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TAG=nashconv_distressed_20260822_real
REPORT=results/${TAG}_report.json
COSTLOG=results/${TAG}_cost_log.jsonl
N=0
LAST_LAUNCH=$(date +%s)
while [ ! -f "$REPORT" ]; do
  now=$(date +%s)
  if [ -f "$COSTLOG" ]; then fresh=$(stat -f %m "$COSTLOG"); else fresh=$LAST_LAUNCH; fi
  [ "$LAST_LAUNCH" -gt "$fresh" ] && fresh=$LAST_LAUNCH
  age=$(( now - fresh ))
  alive=$(pgrep -f "run_nashconv_creditor_br.py.*distressed" | wc -l | tr -d ' ')
  if [ "$alive" -eq 0 ] || [ "$age" -gt 2700 ]; then
    N=$((N+1))
    if [ "$N" -eq 1 ]; then RESUME=""; else RESUME="--resume"; echo "$(date '+%F %T') babysitter: resume #$((N-1))"; fi
    echo "$(date '+%F %T') babysitter: invocation #$N (alive=$alive, age=${age}s)"
    pkill -f "run_nashconv_creditor_br.py.*distressed" 2>/dev/null
    sleep 3
    $PY scripts/run_nashconv_creditor_br.py --real --i-understand-this-spends-money \
      --debtor-type distressed --br-debtor-report results/step2_distressed_20260914_real_report.json --br-debtor-label br_d1 \
      --rng-seed 20260822 --sobol-seed 501 $RESUME \
      --run-cap 30 --phase-a-cap 610 >> results/${TAG}_stdout.log 2>&1 &
    LAST_LAUNCH=$(date +%s)
    sleep 120
    refused_now=$(grep -c "REFUSED" "results/${TAG}_stdout.log" 2>/dev/null || echo 0)
    alive_now=$(pgrep -f "run_nashconv_creditor_br.py.*distressed" | wc -l | tr -d ' ')
    if [ "$alive_now" -eq 0 ] && [ "$refused_now" -gt "${REFUSED_BASE:-0}" ]; then
      echo "$(date '+%F %T') babysitter: runner REFUSED by a pre-flight gate; NOT relaunching."
      exit 3
    fi
    REFUSED_BASE=$refused_now
  fi
  sleep 60
done
echo "$(date '+%F %T') babysitter: report exists, exiting after $N invocation(s)"
