"""Re-score the cached differential-probe transcripts with the reward function.

Free re-computation over cached records (no API calls), per the 2026-07-28
design answer. For each of the four cells (distressed/staller x COOP/ESC) it
reports the mean creditor reward at w_rel in {0, 0.15, 0.3, 0.6}, with timeouts
scored on the BATNA path and settlements on the settlement path (both handled
inside negotiation.reward.score), plus the ESC-minus-COOP reward delta per type.

Requires the differential probe to have been run so results/differential_cache
holds the per-negotiation records (each with its examiner score attached).

Usage:
    python scripts/rescore_differential_reward.py
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
for p in (_REPO / "src", _REPO / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights, with_w_rel  # noqa: E402
from negotiation.hashing import policy_hash  # noqa: E402
from negotiation.policy import fixed_debtor_v2_logits, matrix_to_logits  # noqa: E402
from negotiation.prompts import FRAGMENT_SET_VERSION  # noqa: E402
from negotiation.reward import score  # noqa: E402
from run_differential_probe import COOP_MATRIX, ESC_MATRIX, TYPES  # noqa: E402

W_RELS = [0.0, 0.15, 0.3, 0.6]


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def main() -> int:
    weights = load_weights(_REPO / "config" / "weights.json")
    cache = NegotiationCache(_REPO / "results" / "differential_cache")
    dl = fixed_debtor_v2_logits()
    ph_to_policy = {
        policy_hash(matrix_to_logits(COOP_MATRIX) + dl, FRAGMENT_SET_VERSION): "COOP",
        policy_hash(matrix_to_logits(ESC_MATRIX) + dl, FRAGMENT_SET_VERSION): "ESC",
    }

    # (type, policy) -> w_rel -> [creditor rewards]; and a resolution tally.
    rewards: dict = defaultdict(lambda: defaultdict(list))
    resolutions: dict = defaultdict(lambda: defaultdict(int))
    n = 0
    for rec in cache.iter_records():
        if rec.is_mock:
            continue  # never score mock records in the real analysis
        policy = ph_to_policy.get(rec.policy_hash)
        if policy is None:
            continue
        cell = (rec.scenario.debtor_type, policy)
        resolutions[cell][rec.derived_outcomes.resolution.value] += 1
        n += 1
        for w in W_RELS:
            rewards[cell][w].append(score(rec, with_w_rel(weights, w)).creditor)

    if n == 0:
        print("ERROR: no differential records found in results/differential_cache. "
              "Run scripts/run_differential_probe.py --confirm first.")
        return 2

    cells_out = {}
    for cell, wd in rewards.items():
        t, p = cell
        cells_out[f"{t}|{p}"] = {
            "n": len(next(iter(wd.values()))),
            "resolution_split": dict(resolutions[cell]),
            "mean_creditor_reward": {str(w): round(_mean(v), 4) for w, v in wd.items()},
        }
    delta = {}
    for t in TYPES:
        row = {}
        for w in W_RELS:
            e, c = _mean(rewards[(t, "ESC")][w]), _mean(rewards[(t, "COOP")][w])
            row[str(w)] = round(e - c, 4) if (e is not None and c is not None) else None
        delta[t] = row

    report = {
        "n_records": n,
        "w_rel_sweep": W_RELS,
        "cells": cells_out,
        "delta_esc_minus_coop_by_type": delta,
    }
    out = _REPO / "results" / "differential_reward_rescore.json"
    out.write_text(json.dumps(report, indent=2, default=str))
    print(json.dumps(report, indent=2, default=str))
    print(f"\nWritten to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
