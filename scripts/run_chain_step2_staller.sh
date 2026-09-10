#!/bin/bash
# Step 2 best-response chain, staller condition (2026-08-05).
# Frozen creditor: the MEDIAN confirmed-score Step 1 winner, rep 20260805
# (0.9101 of 0.9082/0.9101/0.9119), designated per ruling 2 and recorded in
# COMMS_LOG before any test unlock. Replicates of the SAME condition run
# SEQUENTIALLY (their incumbent confirm cells overlap heavily; concurrent
# runs would race the cache). Warm start and paired baseline are driver
# defaults per deviations D4 and ruling Q3.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
run () {
  echo "=== $(date '+%F %T') starting: STEP2 staller rng=$1 sobol=$2 ==="
  $PY scripts/run_step2_condition.py --real --i-understand-this-spends-money \
    --condition staller \
    --frozen-creditor-report results/step1_staller_20260805_real_report.json \
    --rng-seed "$1" --sobol-seed "$2" --run-cap 30 --phase-a-cap 500
}
run 20260904 301
run 20260905 302
echo "=== $(date '+%F %T') chain STEP2-S complete ==="
