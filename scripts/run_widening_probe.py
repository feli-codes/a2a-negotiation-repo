"""Widening acceptance probe (2026-07-28 DESIGN ANSWER).

Runs ~30 real Haiku negotiations under the widened bargaining problem
(fixed-debtor-v2, tuned creditor opener over the four active states, round
cap 8) and checks the outcome against DESIGN's pre-committed acceptance band
BEFORE any Step 1 tuning:

    breakdown rate in [0.10, 0.40]   (H3 needs outcome variance, not chaos)
    mean creditor turns >= 4         (the policy makes >= 3 real state choices)

Reports breakdown rate overall and by debtor type, mean creditor turns, mean
total messages, the settled/broken/timeout/protocol split, and the realised
opening-state distribution.

Usage:
    python scripts/run_widening_probe.py --dry-run     # mock, zero cost
    python scripts/run_widening_probe.py --confirm      # real API (~1 USD)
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
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.orchestrator import OrchestrationConfig, run_negotiation  # noqa: E402
from negotiation.policy import (  # noqa: E402
    CREDITOR_INITIAL_PRIOR,
    FIXED_DEBTOR_V2_VERSION,
    default_creditor_prior_logits,
    fixed_debtor_v2_logits,
)
from negotiation.prompts import ROLE_PROMPT_VERSIONS  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402

TYPES = ("cooperative", "staller", "distressed")
PER_TYPE = 10
CAP = 8
SEED = 1
MODEL = "claude-haiku-4-5-20251001"


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    gate = p.add_mutually_exclusive_group(required=True)
    gate.add_argument("--dry-run", action="store_true", help="Mock, zero cost.")
    gate.add_argument("--confirm", action="store_true", help="Really call the Anthropic API.")
    p.add_argument("--per-type", type=int, default=PER_TYPE, help="Scenarios per debtor type.")
    p.add_argument("--run-cap", type=float, default=3.0, help="Per-run spend cap (USD).")
    p.add_argument("--cache-root", default="results/cache", help="Cache directory.")
    p.add_argument("--ledger", default="results/widening_cost_log.jsonl", help="Cost ledger path.")
    p.add_argument("--totals", default="results/spend_totals.json", help="Phase A totals path.")
    p.add_argument("--out", default="results/widening_probe_report.json", help="Report JSON path.")
    return p.parse_args()


def _pick_scenarios(per_type: int) -> list[dict]:
    """First `per_type` scenarios of each debtor type from the sorted train
    split, walking bands round-robin so the mix is not all one invoice size.
    """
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
            if all(not b for b in bands):
                break
        picked.extend(taken[:per_type])
    return picked


def _widening_config() -> OrchestrationConfig:
    return OrchestrationConfig(
        max_rounds=CAP,
        examiner_enabled=False,
        negotiator_model_id=MODEL,
        examiner_model_id=MODEL,
        reasoning_mode="off",
        prompt_versions=dict(ROLE_PROMPT_VERSIONS),
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
        creditor_initial_prior=CREDITOR_INITIAL_PRIOR,
    )


def _summarise(records: list) -> dict:
    n = len(records)
    by_type_res: dict[str, Counter] = defaultdict(Counter)
    res_counts: Counter = Counter()
    openers: Counter = Counter()
    creditor_turns: list[int] = []
    total_msgs: list[int] = []
    for r in records:
        res = r.derived_outcomes.resolution.value
        t = r.scenario.debtor_type
        res_counts[res] += 1
        by_type_res[t][res] += 1
        openers[r.transcript[0].state] += 1
        creditor_turns.append(sum(1 for turn in r.transcript if turn.role == "creditor"))
        total_msgs.append(len(r.transcript))

    def breakdown_rate(counter: Counter, total: int) -> float:
        return (counter.get("broken_down", 0) / total) if total else 0.0

    per_type = {}
    for t in TYPES:
        c = by_type_res[t]
        tot = sum(c.values())
        per_type[t] = {
            "n": tot,
            "breakdown_rate": round(breakdown_rate(c, tot), 3),
            "split": dict(c),
        }
    mean_ct = (sum(creditor_turns) / n) if n else 0.0
    return {
        "n_negotiations": n,
        "breakdown_rate_overall": round(breakdown_rate(res_counts, n), 3),
        "breakdown_rate_by_type": {t: per_type[t]["breakdown_rate"] for t in TYPES},
        "resolution_split": dict(res_counts),
        "per_type": per_type,
        "mean_creditor_turns": round(mean_ct, 2),
        "mean_total_messages": round((sum(total_msgs) / n) if n else 0.0, 2),
        "realised_opening_states": dict(openers),
    }


def _verdict(summary: dict) -> tuple[bool, list[str]]:
    br = summary["breakdown_rate_overall"]
    mct = summary["mean_creditor_turns"]
    checks = [
        (br >= 0.10, f"breakdown rate {br:.3f} >= 0.10"),
        (br <= 0.40, f"breakdown rate {br:.3f} <= 0.40"),
        (mct >= 4.0, f"mean creditor turns {mct:.2f} >= 4"),
    ]
    ok = all(c[0] for c in checks)
    return ok, [("PASS" if c[0] else "FAIL") + "  " + c[1] for c in checks]


def main() -> int:
    args = _parse_args()
    load_dotenv(_REPO / ".env")
    scenarios = _pick_scenarios(args.per_type)
    cfg = _widening_config()

    print("=== Widening acceptance probe ===")
    print(f"mode           : {'DRY-RUN (mock)' if args.dry_run else 'REAL API'}")
    print(f"debtor policy  : {cfg.debtor_policy_version}")
    print(f"round cap      : {cfg.max_rounds}")
    print(f"opener prior   : {CREDITOR_INITIAL_PRIOR} (over S2..S5)")
    print(f"scenarios      : {len(scenarios)} ({args.per_type} per type)")
    print(f"seed           : {SEED}")

    phase_a_cap = float(os.environ.get("PHASE_A_BUDGET_CAP", "1000"))
    cost_logger = CostLogger(
        ledger_path=_REPO / args.ledger,
        totals_path=_REPO / args.totals,
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )
    cache = NegotiationCache(_REPO / args.cache_root)

    if args.dry_run:
        client_factory = MockClient
    else:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing or not an sk-ant- key.")
            return 2
        from negotiation.anthropic_client import AnthropicClient  # noqa

        def client_factory():
            return AnthropicClient(api_key=api_key, model_id=MODEL, max_rounds=CAP)

    creditor_logits = default_creditor_prior_logits()
    debtor_logits = fixed_debtor_v2_logits()

    print()
    print("Running...")
    records = []
    for s in scenarios:
        rec = run_negotiation(
            scenario=s,
            seed=SEED,
            creditor_client=client_factory(),
            debtor_client=client_factory(),
            creditor_logits=creditor_logits,
            debtor_logits=debtor_logits,
            config=cfg,
            cost_logger=cost_logger,
            negotiation_id=f"widening-{s['scenario_id']}-seed{SEED}",
        )
        if cache is not None:
            cache.write(rec)
        records.append(rec)

    summary = _summarise(records)
    ok, checks = _verdict(summary)
    summary["acceptance_checks"] = checks
    summary["acceptance_passed"] = ok
    summary["total_cost_usd"] = round(cost_logger.run_total_usd, 4)
    summary["timestamp"] = datetime.now(timezone.utc).isoformat()

    (_REPO / args.out).write_text(json.dumps(summary, indent=2, default=str))

    print()
    print("=== Widening probe result ===")
    print(json.dumps(summary, indent=2, default=str))
    print()
    print("ACCEPTANCE BAND:", "INSIDE (pass)" if ok else "OUTSIDE (do not start Step 1)")
    print(f"Total cost: {cost_logger.run_total_usd:.4f} USD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
