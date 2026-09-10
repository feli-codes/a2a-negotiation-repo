#!/bin/bash
# Babysitter for Phase B step 3: the cooperative probe, ONE Step 1 tuning run
# (PREREGISTRATION_PHASE_B.md 3.2; 2026-08-21 DESIGN release). Launched on
# Felicia's explicit in-session go. Supervision pattern as the fixed Phase B
# steps 1 and 2 babysitter: freshness is the LATER of the last cost-ledger
# write and the last relaunch; wedge threshold 2700s; a relaunch that dies
# having printed a fresh REFUSED line stops the loop loudly. Relaunches pass
# --resume so the persisted BO state and cache are reused and no evaluation is
# ever paid twice. No test-split unlock is involved: Step 1 tunes on TRAINING
# scenarios. Exits when the report exists.
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TAG=step1_cooperative_20260821_real
REPORT=results/${TAG}_report.json
COSTLOG=results/${TAG}_cost_log.jsonl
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
  alive=$(pgrep -f "run_step1_condition.py.*cooperative" | wc -l | tr -d ' ')
  if [ "$alive" -eq 0 ] || [ "$age" -gt 2700 ]; then
    N=$((N+1))
    if [ "$N" -eq 1 ]; then
      RESUME=""
    else
      RESUME="--resume"
      echo "$(date '+%F %T') babysitter: resume #$((N-1)) (poller wedge or runner death)"
    fi
    echo "$(date '+%F %T') babysitter: invocation #$N (alive=$alive, age=${age}s)"
    pkill -f "run_step1_condition.py.*cooperative" 2>/dev/null
    sleep 3
    $PY scripts/run_step1_condition.py --real --i-understand-this-spends-money \
      --debtor-type cooperative --rng-seed 20260821 --sobol-seed 301 \
      $RESUME --run-cap 30 --phase-a-cap 610 \
      >> results/${TAG}_stdout.log 2>&1 &
    LAST_LAUNCH=$(date +%s)
    sleep 120
    refused_now=$(grep -c "REFUSED" "results/${TAG}_stdout.log" 2>/dev/null || echo 0)
    alive_now=$(pgrep -f "run_step1_condition.py.*cooperative" | wc -l | tr -d ' ')
    if [ "$alive_now" -eq 0 ] && [ "$refused_now" -gt "${REFUSED_BASE:-0}" ]; then
      echo "$(date '+%F %T') babysitter: runner REFUSED by a pre-flight gate and exited; NOT relaunching. See results/${TAG}_stdout.log"
      exit 3
    fi
    REFUSED_BASE=$refused_now
  fi
  sleep 60
done
echo "$(date '+%F %T') babysitter: report exists, exiting after $N invocation(s)"
