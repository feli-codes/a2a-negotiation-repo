#!/bin/bash
# Parallel chain S (2026-08-04, Felicia's speed-up request): waits for the
# in-flight run 2 (old cost-logger code, sole writer) to finish, then runs
# the remaining staller work sequentially WITHIN the chain: BO replicate 3,
# then the baselines on the PAIRED CRN seeds (PREREGISTRATION 2.8: identical
# common random numbers across optimiser arms; COMMS_LOG 2026-08-03 note).
# Safe to run concurrently with chain D: the cost logger does locked on-disk
# increments and the caches/ledgers are tag- or type-scoped.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
GATE=results/step1_staller_20260805_real_report.json
until [ -f "$GATE" ]; do sleep 60; done
echo "=== $(date '+%F %T') chain S: gate open (run 2 report present) ==="

echo "=== $(date '+%F %T') starting: BO staller rng=20260806 sobol=103 ==="
$PY scripts/run_step1_condition.py --real --i-understand-this-spends-money \
  --debtor-type staller --rng-seed 20260806 --sobol-seed 103 \
  --run-cap 30 --phase-a-cap 500

for pair in "20260804 301" "20260805 302" "20260806 303"; do
  set -- $pair
  echo "=== $(date '+%F %T') starting: CMA-ES staller rng=$1 opt=$2 (paired CRN) ==="
  $PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
    --optimiser cmaes --debtor-type staller --rng-seed "$1" --optimiser-seed "$2" \
    --run-cap 30 --phase-a-cap 500
done

for pair in "20260804 401" "20260805 402"; do
  set -- $pair
  echo "=== $(date '+%F %T') starting: random staller rng=$1 opt=$2 (paired CRN) ==="
  $PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
    --optimiser random --debtor-type staller --rng-seed "$1" --optimiser-seed "$2" \
    --run-cap 30 --phase-a-cap 500
done
echo "=== $(date '+%F %T') chain S complete ==="
