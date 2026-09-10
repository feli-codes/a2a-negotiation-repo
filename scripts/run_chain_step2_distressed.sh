#!/bin/bash
# Step 2 best-response chain, distressed condition (2026-08-07).
# Frozen creditor: MEDIAN winner rep 20260815 (0.8885 of 0.9141/0.8885/0.8883),
# designated per ruling 2 before any test unlock. Sequential within the
# condition (incumbent confirm cells overlap across replicates).
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
run () {
  echo "=== $(date '+%F %T') starting: STEP2 distressed rng=$1 sobol=$2 ==="
  $PY scripts/run_step2_condition.py --real --i-understand-this-spends-money \
    --condition distressed \
    --frozen-creditor-report results/step1_distressed_20260815_real_report.json \
    --rng-seed "$1" --sobol-seed "$2" --run-cap 30 --phase-a-cap 500
}
run 20260914 401
run 20260915 402
echo "=== $(date '+%F %T') chain STEP2-D complete ==="
