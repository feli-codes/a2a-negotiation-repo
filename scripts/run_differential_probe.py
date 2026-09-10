"""Differential H3 probe (2026-07-28 design answer, replaces the absolute band).

Two hand-set (untuned) creditor policies run against the same scenarios in the
widened environment (fixed-debtor-v2, cap 8), with the real relationship-damage
examiner on in brief mode:
- COOP: cooperative, mass on S2/S4, zero on S5; opens S2.
- ESC:  escalation-heavy, mass on S3/S5; opens S3 (S5 is not a valid opener).

Scenarios: 15 distressed + 15 staller, both policies -> 60 negotiations.

Pre-committed acceptance: ESC must be materially worse than COOP against
distressed debtors on at least one channel in the H3 direction. Any one of:
breakdown or timeout rate higher by >= 0.10; mean relationship damage higher by
>= 0.5; or mean agreed days worse (higher) by >= 20. Ideally absent or reversed
against stallers. If no channel moves, H3 is not measurable here and the probe
stops.

Usage:
    python scripts/run_differential_probe.py --dry-run    # mock negotiators + mock examiner
    python scripts/run_differential_probe.py --confirm     # real API (~2.5 USD)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.examiner import (  # noqa: E402
    RelationshipDamageExaminer,
    score_transcript_mock_brief,
)
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.orchestrator import OrchestrationConfig, run_negotiation  # noqa: E402
from negotiation.policy import (  # noqa: E402
    FIXED_DEBTOR_V2_VERSION,
    fixed_debtor_v2_logits,
    matrix_to_logits,
)
from negotiation.prompts import ROLE_PROMPT_VERSIONS  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402

CAP = 8
SEED = 1
NEGOTIATOR = "claude-haiku-4-5-20251001"
EXAMINER = "claude-sonnet-4-6"
PER_TYPE = 15
TYPES = ("distressed", "staller")

# Hand-set creditor policies in the post-S1-merge four-state world (rows and
# columns S2 to S5, rows summing to 1), per the 2026-07-30 design answer,
# ruling 2. COOP's 0.05 S1-column mass folds into the S2 column, as the
# informed prior's S1 column did in the C3 revision; ESC's S1 column was
# already zero, so its S1 row and column are dropped unchanged. The same
# ruling regenerates the cached differential base under phase2-v3 with these
# four-state policies, which is what this script does.
COOP_MATRIX = [
    [0.60, 0.05, 0.35, 0.00],
    [0.60, 0.10, 0.30, 0.00],
    [0.50, 0.05, 0.45, 0.00],
    [0.60, 0.05, 0.35, 0.00],
]
ESC_MATRIX = [
    [0.10, 0.45, 0.05, 0.40],
    [0.05, 0.45, 0.05, 0.45],
    [0.10, 0.45, 0.10, 0.35],
    [0.05, 0.30, 0.05, 0.60],
]
# Degenerate openers over [S2, S3, S4, S5]. S5 is not a valid opener, so ESC
# opens on the statutory rung; neither opener carried S1 mass, so the S1 slot
# is dropped rather than folded.
COOP_OPENER = [1.0, 0.0, 0.0, 0.0]  # S2
ESC_OPENER = [0.0, 1.0, 0.0, 0.0]   # S3

POLICIES = {
    "COOP": (COOP_MATRIX, COOP_OPENER),
    "ESC": (ESC_MATRIX, ESC_OPENER),
}


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    gate = p.add_mutually_exclusive_group(required=True)
    gate.add_argument("--dry-run", action="store_true", help="Mock negotiators + mock examiner, zero cost.")
    gate.add_argument("--confirm", action="store_true", help="Really call the API.")
    p.add_argument("--per-type", type=int, default=PER_TYPE)
    # 8, not 4: at max_tokens 1024 and a cap of 8 rounds the negotiations run
    # longer, so the spend cap must rise with them. A stale cap once aborted a
    # run mid-way and wasted about 4 USD (2026-07-28 design note).
    p.add_argument("--run-cap", type=float, default=8.0)
    p.add_argument("--cache-root", default="results/differential_cache",
                   help="Where per-negotiation records are cached for reward re-scoring.")
    p.add_argument("--ledger", default="results/differential_cost_log.jsonl")
    p.add_argument("--totals", default="results/spend_totals.json")
    p.add_argument("--out", default="results/differential_probe_report.json")
    return p.parse_args()


def _pick(per_type: int) -> list[dict]:
    train = sorted(load_scenarios("train"), key=lambda r: r["scenario_id"])
    by_type_band: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in train:
        by_type_band[r["debtor_type"]][r["invoice_size_band"]].append(r)
    picked: list[dict] = []
    for t in TYPES:
        bands = list(by_type_band[t].values())
        taken: list[dict] = []
        i = 0
        while len(taken) < per_type and any(bands):
            band = bands[i % len(bands)]
            if band:
                taken.append(band.pop(0))
            i += 1
        picked.extend(taken[:per_type])
    return picked


def _config(opener: list[float]) -> OrchestrationConfig:
    return OrchestrationConfig(
        max_rounds=CAP,
        examiner_enabled=False,  # scored post-hoc by the real examiner below
        negotiator_model_id=NEGOTIATOR,
        examiner_model_id=EXAMINER,
        reasoning_mode="off",
        prompt_versions=dict(ROLE_PROMPT_VERSIONS),
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
        creditor_initial_prior=opener,
    )


def _cell_stats(rows: list[dict]) -> dict:
    n = len(rows)
    res = Counter(r["resolution"] for r in rows)
    settled_days = [r["agreed_days"] for r in rows if r["agreed_days"] is not None]
    rel = [r["rel_damage"] for r in rows if r["rel_damage"] is not None]
    states: Counter = Counter()
    for r in rows:
        states.update(r["states"])
    return {
        "n": n,
        "breakdown_rate": round(res.get("broken_down", 0) / n, 3) if n else 0.0,
        "timeout_rate": round(res.get("timeout", 0) / n, 3) if n else 0.0,
        "mean_agreed_days": round(sum(settled_days) / len(settled_days), 1) if settled_days else None,
        "mean_rel_damage": round(sum(rel) / len(rel), 2) if rel else None,
        "mean_creditor_turns": round(sum(r["creditor_turns"] for r in rows) / n, 2) if n else 0.0,
        "resolution_split": dict(res),
        "realised_states": dict(states),
    }


def _verdict(cells: dict) -> tuple[bool, list[str]]:
    """H3 direction: ESC worse than COOP against distressed on >= 1 channel."""
    d_coop = cells[("distressed", "COOP")]
    d_esc = cells[("distressed", "ESC")]
    checks = []

    def worse_by(esc_v, coop_v, thresh, name, higher_is_worse=True):
        if esc_v is None or coop_v is None:
            checks.append((False, f"{name}: n/a"))
            return False
        delta = (esc_v - coop_v) if higher_is_worse else (coop_v - esc_v)
        ok = delta >= thresh
        checks.append((ok, f"{name}: ESC {esc_v} vs COOP {coop_v}, delta {delta:+.3f} (need >= {thresh})"))
        return ok

    c1 = worse_by(d_esc["breakdown_rate"], d_coop["breakdown_rate"], 0.10, "breakdown +0.10")
    c2 = worse_by(d_esc["timeout_rate"], d_coop["timeout_rate"], 0.10, "timeout +0.10")
    c3 = worse_by(d_esc["mean_rel_damage"], d_coop["mean_rel_damage"], 0.5, "rel-damage +0.5")
    c4 = worse_by(d_esc["mean_agreed_days"], d_coop["mean_agreed_days"], 20, "agreed-days +20")
    ok = c1 or c2 or c3 or c4
    lines = [("PASS" if o else "----") + "  " + m for o, m in checks]
    return ok, lines


def main() -> int:
    args = _parse_args()
    load_dotenv(_REPO / ".env")
    scenarios = _pick(args.per_type)

    print("=== Differential H3 probe ===")
    print(f"mode        : {'DRY-RUN (mock)' if args.dry_run else 'REAL API'}")
    print(f"negotiators : {NEGOTIATOR} | examiner : {EXAMINER} (brief, real)")
    print(f"env         : {FIXED_DEBTOR_V2_VERSION}, cap {CAP}")
    print(f"policies    : COOP (opens S2), ESC (opens S3)")
    print(f"scenarios   : {len(scenarios)} ({args.per_type} distressed + {args.per_type} staller) x 2 policies")

    phase_a_cap = float(os.environ.get("PHASE_A_BUDGET_CAP", "1000"))
    cost_logger = CostLogger(
        ledger_path=_REPO / args.ledger,
        totals_path=_REPO / args.totals,
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )

    if args.dry_run:
        client_factory = MockClient
        examiner = None  # mock scoring below
    else:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing or not an sk-ant- key.")
            return 2
        from negotiation.anthropic_client import AnthropicClient  # noqa

        def client_factory():
            return AnthropicClient(api_key=api_key, model_id=NEGOTIATOR, max_rounds=CAP)

        examiner = RelationshipDamageExaminer(
            api_key=api_key, model_id=EXAMINER, cost_logger=cost_logger
        )

    debtor_logits = fixed_debtor_v2_logits()
    cache = NegotiationCache(_REPO / args.cache_root)
    cells: dict = {}
    rows_by_cell: dict = defaultdict(list)

    print()
    print("Running...")
    for pname, (matrix, opener) in POLICIES.items():
        cred_logits = matrix_to_logits(matrix)
        cfg = _config(opener)
        for s in scenarios:
            rec = run_negotiation(
                scenario=s,
                seed=SEED,
                creditor_client=client_factory(),
                debtor_client=client_factory(),
                creditor_logits=cred_logits,
                debtor_logits=debtor_logits,
                config=cfg,
                cost_logger=cost_logger,
                negotiation_id=f"diff-{pname}-{s['scenario_id']}-seed{SEED}",
            )
            if examiner is not None:
                exam = examiner.score(rec.transcript)
            else:
                exam = score_transcript_mock_brief(rec.transcript, SEED)
            rel = exam.relationship_damage
            # The examiner score is attached before caching, so the reward
            # function can re-score these transcripts for free later and the
            # same records serve the examiner human-calibration sample.
            cache.write(rec.model_copy(update={"examiner": exam}))
            rows_by_cell[(s["debtor_type"], pname)].append({
                "resolution": rec.derived_outcomes.resolution.value,
                "agreed_days": rec.derived_outcomes.agreed_days,
                "rel_damage": rel,
                "creditor_turns": sum(1 for t in rec.transcript if t.role == "creditor"),
                "states": [t.state for t in rec.transcript if t.role == "creditor"],
            })

    for key, rows in rows_by_cell.items():
        cells[key] = _cell_stats(rows)

    ok, checks = _verdict(cells)
    report = {
        "policies": {"COOP": "opens S2, mass S2/S4, zero S5", "ESC": "opens S3, mass S3/S5"},
        "cells": {f"{t}|{p}": cells[(t, p)] for (t, p) in cells},
        "distressed_contrast_checks": checks,
        "acceptance_passed": ok,
        "total_cost_usd": round(cost_logger.run_total_usd, 4),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    (_REPO / args.out).write_text(json.dumps(report, indent=2, default=str))

    print()
    print("=== Differential probe result ===")
    print(json.dumps(report, indent=2, default=str))
    print()
    print("H3 PREVIEW:", "MEASURABLE (>=1 channel moves in H3 direction)" if ok
          else "NOT MEASURABLE against distressed (stop and rethink)")
    print(f"Total cost: {cost_logger.run_total_usd:.4f} USD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
