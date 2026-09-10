#!/bin/bash
# Baseline sub-chain B2: see run_chain_b1.sh.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
GATE=results/step1_staller_20260806_real_report.json
until [ -f "$GATE" ]; do sleep 60; done
echo "=== $(date '+%F %T') chain B2: gate open ==="
echo "=== $(date '+%F %T') starting: CMA-ES staller rng=20260805 opt=302 (paired CRN) ==="
$PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
  --optimiser cmaes --debtor-type staller --rng-seed 20260805 --optimiser-seed 302 \
  --run-cap 30 --phase-a-cap 500
echo "=== $(date '+%F %T') starting: random staller rng=20260805 opt=402 (paired CRN) ==="
$PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
  --optimiser random --debtor-type staller --rng-seed 20260805 --optimiser-seed 402 \
  --run-cap 30 --phase-a-cap 500
echo "=== $(date '+%F %T') starting: CMA-ES staller rng=20260806 opt=303 (paired CRN) ==="
$PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
  --optimiser cmaes --debtor-type staller --rng-seed 20260806 --optimiser-seed 303 \
  --run-cap 30 --phase-a-cap 500
echo "=== $(date '+%F %T') chain B2 complete ==="
