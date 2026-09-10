#!/bin/bash
# Parallel chain D (2026-08-04): waits for run 2, then the three distressed
# BO replicates sequentially. See run_chain_staller.sh for the concurrency
# rationale.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
GATE=results/step1_staller_20260805_real_report.json
until [ -f "$GATE" ]; do sleep 60; done
echo "=== $(date '+%F %T') chain D: gate open (run 2 report present) ==="

for pair in "20260814 201" "20260815 202" "20260816 203"; do
  set -- $pair
  echo "=== $(date '+%F %T') starting: BO distressed rng=$1 sobol=$2 ==="
  $PY scripts/run_step1_condition.py --real --i-understand-this-spends-money \
    --debtor-type distressed --rng-seed "$1" --sobol-seed "$2" \
    --run-cap 30 --phase-a-cap 500
done
echo "=== $(date '+%F %T') chain D complete ==="
