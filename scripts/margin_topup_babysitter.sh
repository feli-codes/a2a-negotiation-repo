#!/bin/bash
# Babysitter for the authorised margin spends (2026-08-16 DESIGN ANSWER
# rulings A and B): third test seed on every cell (S=2 to S=3) plus the
# cooperative descriptive row at S=2, run as ONE invocation per the design
# instruction. Same wedge pattern as finals_babysitter.sh: the post-flap
# socket wedge leaves batches ended server-side with the collector hung and
# the cost ledger silent. This loop launches the run, detects 25 minutes of
# ledger silence or a dead runner while no report exists, kills the wedged
# process (scoped to this run's tag) and re-invokes; cached cells are reused
# so each resume costs at most one uncollected wave. Every invocation is
# honestly ledgered via the second-unlock latch. Exits when the report exists.
cd "$(dirname "$0")/.."
PY=.venv/bin/python
TAG=test_eval_real_s3
REPORT=results/${TAG}_report.json
COSTLOG=results/${TAG}_cost_log.jsonl
FIRST_REASON="Authorised margin spends per the 2026-08-16 DESIGN ANSWER rulings A and B, executed on Felicia's 2026-08-17 instruction: third evaluation seed added uniformly to every cell of every policy (S=2 to S=3) and the cooperative descriptive row at S=2, one invocation; all cached S=2 cells reused, only the new cells paid. Original evaluation unlock 2026-08-12T16:37:40Z; its S=2 report is preserved untouched at results/test_eval_real_report.json per ruling A condition 1."
# N starts at 5: invocations 1 to 5 were made by the previous babysitter
# instance on 2026-08-19 (the first post-DNS resume plus crash-resumes #1
# to #4), so ledgered resume numbering continues rather than restarting.
N=5
# Freshness is the LATER of the last ledger write and the last relaunch.
# A fresh runner cannot touch the cost ledger until its first wave is
# collected, so measuring age from the ledger alone after a kill makes
# every relaunch look wedged and produces a kill loop (observed 2026-08-19,
# four relaunches in nine minutes). Threshold 2700s per the finals
# precedent: a healthy batch wave can exceed 25 minutes.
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
      REASON="Automated crash-resume #$((N-1)) of the same rulings A and B margin evaluation (poller wedge); cached cells reused, no new analysis pass. Its first unlock is the preceding rulings A and B line."
    fi
    echo "$(date '+%F %T') babysitter: invocation #$N (alive=$alive, ledger_age=${age}s)"
    pkill -f "run_test_evaluation.py.*${TAG}" 2>/dev/null
    sleep 3
    $PY scripts/run_test_evaluation.py --manifest results/test_eval_manifest.json \
      --real --i-understand-this-spends-money --unlock-test-set \
      --i-understand-this-is-a-second-unlock \
      --unlock-reason "$REASON" \
      --seeds 1,2,3 --seeds-cooperative 1,2 --include-cooperative-row \
      --tag "$TAG" --report "$REPORT" \
      --run-cap 50 --phase-a-cap 500 >> results/${TAG}_stdout.log 2>&1 &
    LAST_LAUNCH=$(date +%s)
    sleep 120
    # A runner that died again already AND printed a fresh REFUSED line is
    # being turned away by a pre-flight gate, not wedged: relaunching cannot
    # help and would spin forever (observed 2026-08-17 to 2026-08-19, 257
    # refusals on the gross-forecast headroom gate). Stop loudly instead.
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
