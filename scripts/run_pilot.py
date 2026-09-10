"""Milestone 3 pilot CLI.

Runs the 20-negotiation two-case real-API pilot with an explicit
confirmation gate before any real spend. Loads the API key from .env.

Usage:
    # dry run against the mock (zero cost)
    python -m scripts.run_pilot --dry-run

    # real run (requires --confirm)
    python -m scripts.run_pilot --confirm

Optional flags:
    --run-id NAME       label the ledger entries (default: pilot-<utc-stamp>)
    --run-cap FLOAT     override RUN_SPEND_CAP from .env (USD)
    --seeds a,b,c       override seed list (default: 1,2,3,4,5)
    --scenarios id,id   pin scenario_ids (default: deterministic picker)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Allow "python scripts/run_pilot.py" as well as "python -m scripts.run_pilot".
_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.pilot import (  # noqa: E402
    build_pilot_config,
    default_pilot_scenarios,
    excerpt_for_review,
    run_pilot,
)
from negotiation.splits import load_scenarios  # noqa: E402


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    gate = p.add_mutually_exclusive_group(required=True)
    gate.add_argument("--dry-run", action="store_true", help="Run against the mock at zero cost.")
    gate.add_argument("--confirm", action="store_true", help="Really call the Anthropic API.")

    p.add_argument("--run-id", default=None, help="Label for ledger entries.")
    p.add_argument("--run-cap", type=float, default=None, help="Override RUN_SPEND_CAP (USD).")
    p.add_argument("--seeds", default="1,2,3,4,5", help="Comma-separated seed list.")
    p.add_argument("--scenarios", default=None, help="Pin scenario_ids (comma-separated).")
    p.add_argument("--cache-root", default="results/cache", help="Cache directory.")
    p.add_argument("--ledger", default="results/cost_log.jsonl", help="Cost ledger path.")
    p.add_argument("--totals", default="results/spend_totals.json", help="Phase A totals path.")
    p.add_argument(
        "--transcript-out",
        default=None,
        help="Path to write the review transcript excerpt (default: stdout only).",
    )
    return p.parse_args()


def _resolve_scenarios(spec: str | None) -> list[dict]:
    if spec is None:
        return default_pilot_scenarios()
    wanted = [x.strip() for x in spec.split(",") if x.strip()]
    train = load_scenarios("train")
    by_id = {r["scenario_id"]: r for r in train}
    missing = [w for w in wanted if w not in by_id]
    if missing:
        sys.exit(f"ERROR: scenario_ids not found in train split: {missing}")
    return [by_id[w] for w in wanted]


def main() -> int:
    args = _parse_args()
    load_dotenv(_REPO / ".env")

    scenarios = _resolve_scenarios(args.scenarios)
    seeds = tuple(int(s) for s in args.seeds.split(","))
    run_id = args.run_id or f"pilot-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"

    run_cap = args.run_cap
    if run_cap is None:
        run_cap_env = os.environ.get("RUN_SPEND_CAP")
        run_cap = float(run_cap_env) if run_cap_env else 50.0
    phase_a_cap_env = os.environ.get("PHASE_A_BUDGET_CAP")
    phase_a_cap = float(phase_a_cap_env) if phase_a_cap_env else 1000.0

    cfg = build_pilot_config()

    print("=== Milestone 3 pilot plan ===")
    print(f"mode:              {'DRY-RUN (mock)' if args.dry_run else 'REAL API'}")
    print(f"model:             {cfg.negotiator_model_id}")
    print(f"reasoning_mode:    {cfg.reasoning_mode}")
    print(f"examiner_enabled:  {cfg.examiner_enabled}")
    print(f"debtor_policy:     {cfg.debtor_policy_version}")
    print(f"scenarios ({len(scenarios)}):")
    for s in scenarios:
        print(f"  - {s['scenario_id']}  type={s['debtor_type']}  size={s['invoice_size_band']}")
    print(f"seeds:             {list(seeds)}")
    print(f"total negotiations: {len(scenarios) * len(seeds)}")
    print(f"run_id:            {run_id}")
    print(f"run_cap:           {run_cap:.2f} USD")
    print(f"phase_a_cap:       {phase_a_cap:.2f} USD")

    cost_logger = CostLogger(
        ledger_path=_REPO / args.ledger,
        totals_path=_REPO / args.totals,
        run_cap_usd=run_cap,
        phase_a_cap_usd=phase_a_cap,
    )
    cache = NegotiationCache(_REPO / args.cache_root)

    if args.dry_run:
        creditor_factory = MockClient
        debtor_factory = MockClient
    else:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key or not api_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing or not an sk-ant- key. Set it in .env.")
            return 2
        from negotiation.anthropic_client import AnthropicClient  # lazy import

        def _real() -> AnthropicClient:
            return AnthropicClient(
                api_key=api_key,
                model_id=cfg.negotiator_model_id,
                max_rounds=cfg.max_rounds,
            )

        creditor_factory = _real
        debtor_factory = _real

    print()
    print("Running...")
    records, report = run_pilot(
        creditor_client_factory=creditor_factory,
        debtor_client_factory=debtor_factory,
        scenarios=scenarios,
        seeds=seeds,
        config=cfg,
        cache=cache,
        cost_logger=cost_logger,
    )

    print()
    print("=== Report ===")
    print(json.dumps(report, indent=2, default=str))

    excerpt = excerpt_for_review(records[0])
    print()
    print("=== Transcript excerpt (first negotiation) ===")
    print(excerpt)

    if args.transcript_out is not None:
        Path(args.transcript_out).write_text(excerpt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
