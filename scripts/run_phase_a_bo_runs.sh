#!/bin/bash
# Phase A, Step 1 BO conditions: six sequential runs (staller x3, distressed x3).
# Confirmed by Felicia on 2026-08-03 against the costed Plan A (COMMS_LOG).
# Each run: E=30, 765 negotiations, ~24.25 USD at the measured unit cost,
# per-run cap 30 USD, global Phase A cap 500 USD (the REAL ceiling after the
# 2026-08-02 budget correction; ~437 remaining when this launches).
# Distinct rng seeds (fresh CRN schedule per replicate) AND distinct sobol
# seeds (independent optimiser trajectories), recorded here and in the log.
# Stops on the first failure; every run is resumable via --resume.
set -e
cd "$(dirname "$0")/.."
PY=.venv/bin/python

run () {
  local type="$1" rng="$2" sobol="$3"
  echo "=== $(date '+%F %T') starting: BO $type rng=$rng sobol=$sobol ==="
  $PY scripts/run_step1_condition.py --real --i-understand-this-spends-money \
    --debtor-type "$type" --rng-seed "$rng" --sobol-seed "$sobol" \
    --run-cap 30 --phase-a-cap 500
}

run staller    20260804 101
run staller    20260805 102
run staller    20260806 103
run distressed 20260814 201
run distressed 20260815 202
run distressed 20260816 203
echo "=== $(date '+%F %T') all six BO runs complete ==="
