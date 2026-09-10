"""Milestone 4 C6 manipulation-check CLI.

Usage:
    # Fully mock, zero cost end-to-end (stub classifier, mock candidate,
    # mock baselines). Validates the pipeline.
    python scripts/run_c6_gate.py --dry-run

    # Real run: real Haiku for candidate + real baselines, real Gemini
    # (Vertex AI) for classifier and rubric judge. Requires ANTHROPIC_API_KEY,
    # GOOGLE_CLOUD_PROJECT and GOOGLE_CLOUD_LOCATION in .env, plus Application
    # Default Credentials from `gcloud auth application-default login`.
    python scripts/run_c6_gate.py --confirm

Optional flags:
    --run-cap FLOAT       override RUN_SPEND_CAP for this run
    --candidate-model ID  override the candidate model id
    --classifier-model ID override the Gemini classifier model id
    --seed INT            override the C6 seed (default 20260724)
    --report-dir DIR      where the JSON and markdown reports land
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

from negotiation.c6_faithfulness_judge import (  # noqa: E402
    GeminiRubricJudge,
    StubRubricJudge,
)
from negotiation.c6_classifier import (  # noqa: E402
    GeminiBackMappingClassifier,
    StubBackMappingClassifier,
)
from negotiation.c6_pipeline import evaluate_candidate  # noqa: E402
from negotiation.c6_prefixes import build_baseline_prefixes  # noqa: E402
from negotiation.c6_report import write_report  # noqa: E402
from negotiation.c6_scenarios import pick_c6_scenarios  # noqa: E402
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.prompts import FRAGMENT_SET_VERSION  # noqa: E402


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    gate = p.add_mutually_exclusive_group(required=True)
    gate.add_argument("--dry-run", action="store_true", help="Fully mock, zero cost.")
    gate.add_argument("--confirm", action="store_true", help="Real API run.")
    p.add_argument("--run-cap", type=float, default=None)
    p.add_argument("--candidate-model", default="claude-haiku-4-5-20251001")
    p.add_argument("--classifier-model", default="gemini-2.5-flash-lite")
    p.add_argument("--seed", type=int, default=20260724)
    p.add_argument("--report-dir", default="results/c6")
    p.add_argument("--cache-root", default="results/cache")
    p.add_argument("--ledger", default="results/c6_cost_log.jsonl")
    p.add_argument("--totals", default="results/spend_totals.json")
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    load_dotenv(_REPO / ".env")

    scenarios = pick_c6_scenarios(seed=args.seed)
    print("=== C6 scenarios ===")
    print(f"dev  : {scenarios.dev['scenario_id']}  "
          f"type={scenarios.dev['debtor_type']}  "
          f"band=({scenarios.dev['days_overdue_band']},{scenarios.dev['invoice_size_band']})")
    for r in scenarios.eval:
        print(f"eval : {r['scenario_id']}  "
              f"type={r['debtor_type']:12}  "
              f"band=({r['days_overdue_band']},{r['invoice_size_band']})")

    run_cap = args.run_cap
    if run_cap is None:
        run_cap = float(os.environ.get("RUN_SPEND_CAP", "50"))
    phase_a_cap = float(os.environ.get("PHASE_A_BUDGET_CAP", "1000"))

    print()
    print("=== Plan ===")
    print(f"mode           : {'DRY-RUN (mock)' if args.dry_run else 'REAL API'}")
    print(f"candidate      : {args.candidate_model}")
    print(f"classifier     : {args.classifier_model}")
    print(f"seed           : {args.seed}")
    print(f"run_cap        : {run_cap:.2f} USD")
    print(f"phase_a_cap    : {phase_a_cap:.2f} USD")

    cost_logger = CostLogger(
        ledger_path=_REPO / args.ledger,
        totals_path=_REPO / args.totals,
        run_cap_usd=run_cap,
        phase_a_cap_usd=phase_a_cap,
        price_table=_price_table(),
    )
    cache = NegotiationCache(_REPO / args.cache_root)

    # Client factories
    if args.dry_run:
        candidate_factory = MockClient
        classifier = StubBackMappingClassifier()
        rubric_judge = StubRubricJudge()
        baseline_factory = MockClient
    else:
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not anthropic_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing or not sk-ant-.")
            return 2
        gcp_project = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
        gcp_location = os.environ.get("GOOGLE_CLOUD_LOCATION", "")
        if not gcp_project:
            print("ERROR: GOOGLE_CLOUD_PROJECT missing (Vertex AI).")
            return 2
        if not gcp_location:
            print("ERROR: GOOGLE_CLOUD_LOCATION missing (Vertex AI).")
            return 2

        # Vertex has real quotas, so no client-side throttle is needed; the
        # retry/backoff in the instruments still absorbs the occasional 429.
        gemini_interval_s = float(os.environ.get("GEMINI_MIN_INTERVAL_S", "0.0"))

        from negotiation.anthropic_client import AnthropicClient  # noqa

        def _candidate() -> AnthropicClient:
            return AnthropicClient(
                api_key=anthropic_key,
                model_id=args.candidate_model,
                max_rounds=5,
            )

        candidate_factory = _candidate
        baseline_factory = _candidate
        classifier = GeminiBackMappingClassifier(
            project=gcp_project,
            location=gcp_location,
            model_id=args.classifier_model,
            cost_logger=cost_logger,
            min_interval_s=gemini_interval_s,
        )
        rubric_judge = GeminiRubricJudge(
            project=gcp_project,
            location=gcp_location,
            model_id=args.classifier_model,
            cost_logger=cost_logger,
            min_interval_s=gemini_interval_s,
        )

    print()
    print("Generating baseline prefixes for 11 scenarios...")
    prefixes = build_baseline_prefixes(
        scenarios=scenarios.all_scenarios(),
        client_factory=baseline_factory,
        client_kind="mock" if args.dry_run else "real",
        seed=args.seed,
        cost_logger=cost_logger,
        cache=cache,
    )
    print(f"prefix coverage by position: {prefixes.coverage()}")

    print()
    print(f"Running candidate {args.candidate_model} (250 forced turns + classifier + judge)...")
    report = evaluate_candidate(
        candidate_model_id=args.candidate_model,
        scenarios=scenarios,
        prefixes=prefixes,
        fragment_set_version=FRAGMENT_SET_VERSION,
        candidate_client_factory=candidate_factory,
        classifier=classifier,
        rubric_judge=rubric_judge,
        seed=args.seed,
        cost_logger=cost_logger,
        cache=cache,
    )

    json_path, md_path = write_report(report, _REPO / args.report_dir)
    print()
    print("=== Verdict (PRIMARY positions 2 to 3; position 1 excluded, 4 to 5 secondary) ===")
    print(f"schema filter (>= 0.98): {report.schema_parse_rate:.4f}  "
          f"{'PASS' if report.schema_filter_passed else 'FAIL'}")
    cov = report.schema_coverage or {}
    if cov:
        print(
            f"  primary attempted: {cov.get('n_primary_parsed', 0)}/"
            f"{cov.get('n_primary_attempted', 0)}; full-scope attempted parse "
            f"{cov.get('schema_rate_attempted_all', 0.0):.4f} "
            f"({cov.get('n_unavailable_all', 0)} cells unavailable at positions 4 to 5)"
        )
    for name, g in report.gates.items():
        print(f"{name}: {'PASS' if g.passed else 'FAIL'}")
    print(f"ALL GATES: {'PASS' if report.all_gates_passed() else 'FAIL'}")
    p1 = report.position1_diagnostic or {}
    if p1.get("n_position1_turns"):
        print(
            f"[diagnostic] position-1 parse rate {p1.get('position1_parse_rate', 0.0):.4f}; "
            f"S3/S5 opening-collision rate {p1.get('s3_s5_opening_collision_rate', 0.0):.4f}"
        )
    print(f"Report JSON : {json_path}")
    print(f"Report MD   : {md_path}")
    print(f"Total cost  : {cost_logger.run_total_usd:.4f} USD")
    return 0


def _price_table() -> dict[str, dict[str, float]]:
    """Extend the default price table with a stub Gemini price so the
    classifier and rubric judge log non-crashing costs.
    """
    from negotiation.cost import DEFAULT_PRICE_TABLE_USD_PER_MTOK

    table = dict(DEFAULT_PRICE_TABLE_USD_PER_MTOK)
    # Gemini Flash-class indicative pricing at July 2026 (USD per Mtok);
    # cache read/write parity with input for the classifier's short calls.
    # These are auxiliary-tooling costs, not the negotiation cost model.
    table["gemini-2.5-flash"] = {
        "input": 0.075,
        "output": 0.30,
        "cache_read": 0.019,
        "cache_write": 0.075,
    }
    # On Vertex AI this project can serve the GA 2.5 series but not the 3.x
    # models (404, not allowlisted), so the C6 classifier and rubric judge
    # run on gemini-2.5-flash-lite. Indicative flash-lite pricing, set
    # conservatively (not understated).
    table["gemini-2.5-flash-lite"] = {
        "input": 0.10,
        "output": 0.40,
        "cache_read": 0.025,
        "cache_write": 0.10,
    }
    # Claude Sonnet 4.6, USD per Mtok, for the C6 Sonnet gate comparison
    # (2026-07-27 DESIGN ANSWER). Same cache formula as Haiku (read = input/10,
    # write = 1.25x input); this prices cost logging only and freezes no model.
    table["claude-sonnet-4-6"] = {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.30,
        "cache_write": 3.75,
    }
    table.setdefault("stub-classifier", {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0})
    return table


if __name__ == "__main__":
    raise SystemExit(main())
