#!/bin/bash
# Baseline sub-chain B1 (2026-08-04 speed-up): gated on staller BO replicate 3.
# Runs sharing a CRN seed stay ORDERED (the follower reuses the leader's
# prior-point cells from cache; concurrent same-seed runs would race and
# double-pay). Cross-seed runs parallelise freely.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python
GATE=results/step1_staller_20260806_real_report.json
until [ -f "$GATE" ]; do sleep 60; done
echo "=== $(date '+%F %T') chain B1: gate open ==="
echo "=== $(date '+%F %T') starting: CMA-ES staller rng=20260804 opt=301 (paired CRN) ==="
$PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
  --optimiser cmaes --debtor-type staller --rng-seed 20260804 --optimiser-seed 301 \
  --run-cap 30 --phase-a-cap 500
echo "=== $(date '+%F %T') starting: random staller rng=20260804 opt=401 (paired CRN) ==="
$PY scripts/run_baseline_condition.py --real --i-understand-this-spends-money \
  --optimiser random --debtor-type staller --rng-seed 20260804 --optimiser-seed 401 \
  --run-cap 30 --phase-a-cap 500
echo "=== $(date '+%F %T') chain B1 complete ==="
