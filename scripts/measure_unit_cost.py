"""Step A measurement (2026-07-28 compute-constrained protocol).

Runs about 20 negotiations under the current environment (fixed-debtor-v2,
round cap 8, tuned opener, informed-prior creditor policy) with R1 prompt
caching active, so the optimiser search budget can be sized from a measured
number rather than a forecast one.

Reports: cache-hit rate, cost per negotiation raw and batch-adjusted, mean
creditor turns, mean input and output tokens per turn, plus a recomputed
forecast for the resized Step 1 tuning programme.

Usage:
    python scripts/measure_unit_cost.py --dry-run   # mock, zero cost
    python scripts/measure_unit_cost.py --confirm    # real API (~1.6 USD)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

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

CAP = 8
SEED = 1
MODEL = "claude-haiku-4-5-20251001"
BATCH_FACTOR = 0.5  # immediate API is 2x Batch (per the milestone-3 pilot)


def _pick(n_per_type: int) -> list[dict]:
    train = sorted(load_scenarios("train"), key=lambda r: r["scenario_id"])
    out = []
    for t in ("staller", "distressed"):
        out.extend([r for r in train if r["debtor_type"] == t][:n_per_type])
    return out


def _config() -> OrchestrationConfig:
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


def _forecast(unit_batch: float) -> dict:
    """Resized Step 1 tuning forecast at the measured batch-adjusted unit cost,
    using the Step C recommended sizing (E=40, N=5, screen 12x2, confirm 25x3x3).
    """
    E, N = 40, 5
    screen = 12 * 2 * E          # 960 negotiations per run
    confirm = 25 * 3 * 3          # 225 negotiations per run
    per_run = screen + confirm    # 1185
    runs_step1 = 2 * N + 1 * N + 1 * N  # BO(2 types) + CMA-ES(1) + random(1) = 20
    negs_step1 = runs_step1 * per_run
    return {
        "E": E, "N": N, "per_run_negotiations": per_run,
        "step1_runs": runs_step1, "step1_negotiations": negs_step1,
        "step1_cost_batch_usd": round(negs_step1 * unit_batch, 1),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--confirm", action="store_true")
    p.add_argument("--n-per-type", type=int, default=10)
    p.add_argument("--run-cap", type=float, default=3.0)
    p.add_argument("--ledger", default="results/unit_cost_ledger.jsonl")
    p.add_argument("--totals", default="results/spend_totals.json")
    p.add_argument("--out", default="results/unit_cost_report.json")
    args = p.parse_args()
    load_dotenv(_REPO / ".env")

    scenarios = _pick(args.n_per_type)
    ledger_path = _REPO / args.ledger
    ledger_path.unlink(missing_ok=True)  # fresh ledger for a clean measurement

    cost_logger = CostLogger(
        ledger_path=ledger_path,
        totals_path=_REPO / args.totals,
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=float(os.environ.get("PHASE_A_BUDGET_CAP", "1000")),
    )

    if args.dry_run:
        client_factory = MockClient
    else:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing.")
            return 2
        from negotiation.anthropic_client import AnthropicClient  # noqa

        def client_factory():
            return AnthropicClient(api_key=api_key, model_id=MODEL, max_rounds=CAP)

    cfg = _config()
    cl, dl = default_creditor_prior_logits(), fixed_debtor_v2_logits()

    print(f"=== Unit-cost measurement ({'mock' if args.dry_run else 'REAL'}) ===")
    print(f"env: {FIXED_DEBTOR_V2_VERSION}, cap {CAP}, R1 caching ON | {len(scenarios)} negotiations")
    creditor_turns = 0
    for s in scenarios:
        rec = run_negotiation(
            scenario=s, seed=SEED,
            creditor_client=client_factory(), debtor_client=client_factory(),
            creditor_logits=cl, debtor_logits=dl, config=cfg,
            cost_logger=cost_logger,
            negotiation_id=f"unitcost-{s['scenario_id']}",
        )
        creditor_turns += sum(1 for t in rec.transcript if t.role == "creditor")

    rows = [json.loads(l) for l in ledger_path.read_text().splitlines() if l.strip()]
    n_calls = len(rows)
    fresh_in = sum(r["input_tokens"] for r in rows)
    cache_read = sum(r["cached_input_tokens"] for r in rows)
    cache_write = sum(r.get("cache_write_tokens", 0) for r in rows)
    output = sum(r["output_tokens"] for r in rows)
    total_cost = cost_logger.run_total_usd
    n_neg = len(scenarios)

    # The cache-hit rate is the fraction of input tokens served from cache.
    total_input_all = fresh_in + cache_read + cache_write
    cache_hit_rate = (cache_read / total_input_all) if total_input_all else 0.0
    raw_unit = total_cost / n_neg
    batch_unit = raw_unit * BATCH_FACTOR

    report = {
        "n_negotiations": n_neg,
        "n_calls": n_calls,
        "cache_hit_rate": round(cache_hit_rate, 4),
        "tokens": {
            "fresh_input": fresh_in,
            "cache_read": cache_read,
            "cache_write": cache_write,
            "output": output,
            "mean_input_per_call": round(total_input_all / n_calls, 1) if n_calls else 0,
            "mean_output_per_call": round(output / n_calls, 1) if n_calls else 0,
        },
        "mean_creditor_turns": round(creditor_turns / n_neg, 2),
        "total_cost_usd": round(total_cost, 4),
        "cost_per_negotiation_raw_usd": round(raw_unit, 4),
        "cost_per_negotiation_batch_usd": round(batch_unit, 4),
        "forecast_step1": _forecast(batch_unit),
    }
    (_REPO / args.out).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
