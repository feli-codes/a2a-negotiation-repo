"""Step 1 condition driver: one BO tuning run on one debtor type.

This is the unit of the Step 1 programme. One condition is:

    screen  E evaluations x (10 scenarios x 2 seeds) = 600 negotiations
    confirm 3 finalists   x (25x3 minus the 20 already cached) = 165
    total   765 negotiations per run (E=30 since deviation D1, 2026-08-03;
    was 865 at the pre-registered E=35)

The negotiations run through the wave-wise Batch API executor (batch_exec.py),
which Phase9 Section 3 mandates for every tuning-loop call: the 0.0264 USD
per-negotiation forecast is batch-adjusted, and the immediate endpoint would
roughly double it and breach the 1,000 USD Phase A ceiling.

Mock mode (the default) runs the whole thing end to end against the
deterministic mock at zero tokens and zero cost, including a full-size run.
Real mode additionally requires --i-understand-this-spends-money and an
ANTHROPIC_API_KEY in .env, and is refused if the forecast exceeds the run cap.

The deliverable of the eventual real run is the measured unit cost in the JSON
report, to be checked against the 0.0264 USD estimate before the remaining 29
runs are authorised (COMMS_LOG 2026-07-30, item 4).

Usage:
    # mock, zero cost, full-size run
    python scripts/run_step1_condition.py --debtor-type staller --rng-seed 20260730

    # tiny mock smoke test
    python scripts/run_step1_condition.py --n-total-evaluations 3 \
        --n-screen-scenarios 2 --n-confirm-scenarios 3 --batch-size 2

    # the real cost checkpoint (spends money)
    python scripts/run_step1_condition.py --real \
        --i-understand-this-spends-money \
        --debtor-type staller --rng-seed 20260730 --run-cap 30

    # resume an interrupted run from its checkpoint
    python scripts/run_step1_condition.py --real \
        --i-understand-this-spends-money --resume ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.batch_exec import (  # noqa: E402
    AnthropicWaveBackend,
    MockWaveBackend,
)
from negotiation.bo_loop import BOConfig, bo_run, confirm_finalists  # noqa: E402
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.objective import (  # noqa: E402
    build_tier_plan,
    evaluate_policies_batched,
)
from negotiation.orchestrator import OrchestrationConfig  # noqa: E402
from negotiation.policy import FIXED_DEBTOR_V2_VERSION  # noqa: E402
from negotiation.prompts import ROLE_PROMPT_VERSIONS  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402


# The negotiator model is fixed by the C6 manipulation-check gate and is never
# upgraded (Phase9 invariant 1).
NEGOTIATOR_MODEL = "claude-haiku-4-5-20251001"
ROUND_CAP = 8  # COMMS_LOG 2026-07-28, Phase1 B5
# Measured batch-adjusted unit cost from step A (COMMS_LOG 2026-07-30); the real
# run tests this number rather than trusting it.
UNIT_COST_FORECAST_USD = 0.0264
# Deliberately conservative default: one condition forecasts at about 23 USD.
DEFAULT_RUN_CAP_USD = 30.0
DEFAULT_PHASE_A_CAP_USD = 1000.0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def violation_alarm_should_trip(violations: int, cells: int) -> bool:
    """Binomial run-level alarm (deviation D6, 2026-08-04 DESIGN ANSWER).

    Trips when the one-sided 95 percent Clopper-Pearson LOWER bound of the
    observed violation rate exceeds 2 percent, i.e. when the evidence says
    the TRUE rate exceeds tolerance, not merely the observed one. The
    pre-registered plain-rate rule halted a compliant run about one time in
    five at its first cohort (2 of 80 trips at 2.5 percent observed while
    the lower bound is 0.45 percent); this estimator asks the question the
    original rule intended. Reference trip thresholds, asserted in tests:
    n=20 needs 3 violations, n=80 needs 5, n=300 needs 11, n=1850 needs 48.
    """
    if violations <= 0 or cells <= 0:
        return False
    from scipy.stats import beta as _beta

    lower = float(_beta.ppf(0.05, violations, cells - violations + 1))
    return lower > 0.02


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--mock",
        dest="mock",
        action="store_true",
        default=True,
        help="deterministic mock clients, zero tokens, zero cost (DEFAULT)",
    )
    mode.add_argument(
        "--real",
        dest="mock",
        action="store_false",
        help="real Anthropic Batch API; SPENDS MONEY",
    )
    p.add_argument(
        "--i-understand-this-spends-money",
        dest="confirm_spend",
        action="store_true",
        help="required with --real",
    )
    p.add_argument("--debtor-type", default="staller", choices=["cooperative", "staller", "distressed"])
    p.add_argument(
        "--rng-seed",
        type=int,
        default=20260730,
        help="draws this run's fresh CRN (scenario, seed) schedule; one per replicate",
    )
    p.add_argument("--resume", action="store_true", help="continue from the checkpoint")

    # Optimiser sizing (defaults are the locked spec; overridable for tests).
    # E=30 with 12 Sobol points is deviation D1 (2026-08-03 design ruling 1)
    # from the pre-registered E=35/16, forced by the corrected 437 USD ceiling;
    # 17 guided iterations remain, above the 15 floor. See DEVIATIONS.md.
    p.add_argument("--n-total-evaluations", "-E", type=int, default=30)
    p.add_argument("--n-initial-sobol", type=int, default=12)
    p.add_argument("--batch-size", type=int, default=4, help="q for qLogNEI")
    p.add_argument("--n-finalists", type=int, default=3)
    p.add_argument("--n-screen-scenarios", type=int, default=10)
    p.add_argument("--n-confirm-scenarios", type=int, default=25)
    p.add_argument("--screen-seeds", default="1,2")
    p.add_argument("--confirm-seeds", default="1,2,3")
    p.add_argument("--sobol-seed", type=int, default=20260730)
    p.add_argument("--acqf-num-restarts", type=int, default=10)
    p.add_argument("--acqf-raw-samples", type=int, default=512)
    p.add_argument("--acqf-mc-samples", type=int, default=128)

    # Batch execution.
    p.add_argument(
        "--prefetch-chunk",
        type=int,
        default=4,
        help="candidates generated per executor run (wave width = chunk x cells)",
    )
    p.add_argument(
        "--max-concurrent",
        type=int,
        default=None,
        help="cap on simultaneously live negotiations (default: no cap)",
    )
    p.add_argument("--poll-interval", type=float, default=30.0)
    p.add_argument("--max-item-retries", type=int, default=2)
    p.add_argument("--model", default=NEGOTIATOR_MODEL)

    # Budget.
    p.add_argument("--run-cap", type=float, default=DEFAULT_RUN_CAP_USD)
    p.add_argument(
        "--phase-a-cap",
        type=float,
        default=None,
        help="default: PHASE_A_BUDGET_CAP env or 1000 USD",
    )

    # Paths.
    p.add_argument(
        "--weights",
        default=None,
        help="weights JSON; default config/weights.json (the pre-registration artefact)",
    )
    p.add_argument("--out-dir", default="results")
    p.add_argument("--tag", default=None, help="run tag; default step1_<type>_<seed>_<mode>")
    p.add_argument("--cache-dir", default=None, help="default <out-dir>/step1_cache")
    p.add_argument("--report", default=None, help="default <out-dir>/<tag>_report.json")

    # Examiner (real mode only).
    p.add_argument("--vertex-project", default=None, help="default GOOGLE_CLOUD_PROJECT")
    p.add_argument("--vertex-location", default=None, help="default GOOGLE_CLOUD_LOCATION or us-central1")
    p.add_argument("--examiner-ledger", default=None, help="default <out-dir>/spend_totals_google.json")
    return p


def _seeds(raw: str) -> tuple[int, ...]:
    return tuple(int(s) for s in raw.split(",") if s.strip())


# ---------------------------------------------------------------------------
# Budget arithmetic
# ---------------------------------------------------------------------------

def negotiation_budget(
    *,
    n_evaluations: int,
    n_screen_cells: int,
    n_confirm_cells: int,
    n_finalists: int,
) -> dict:
    """Negotiations a full condition generates, on a cold cache.

    Confirmation only pays the TOP-UP: the screen cells are a subset of the
    confirm cells (seed-superset design), so a finalist's already-cached screen
    records count towards its confirmation.
    """
    screen = n_evaluations * n_screen_cells
    confirm = n_finalists * max(n_confirm_cells - n_screen_cells, 0)
    return {
        "screen_negotiations": screen,
        "confirm_negotiations": confirm,
        "total_negotiations": screen + confirm,
    }


# ---------------------------------------------------------------------------
# Wiring
# ---------------------------------------------------------------------------

def unmapped_reward_keys(scenarios: Sequence[dict], weights) -> dict[str, list[str]]:
    """Scenario field values the weights table cannot score.

    The breakdown/timeout reward path indexes `p_enforce_by_ability`,
    `p_ccj_by_ability` and `c_court_by_size_band` by scenario fields, and raises
    KeyError on a value it does not carry. Since the 2026-07-29 reward
    correction the relationship term applies to ALL terminal outcomes, so the
    breakdown path is on the tuning objective's critical path and a missing key
    is a mid-run crash rather than a cosmetic gap. Checking upfront turns that
    into a pre-flight refusal at zero cost.
    """
    abilities = {r["debtor_ability_to_pay"] for r in scenarios}
    size_bands = {r["invoice_size_band"] for r in scenarios}
    sme_sizes = {r["creditor_sme_size"] for r in scenarios}
    debtor_types = {r["debtor_type"] for r in scenarios}
    missing = {
        "p_enforce_by_ability": sorted(
            abilities - set(weights.batna_creditor.p_enforce_by_ability)
        ),
        "p_ccj_by_ability": sorted(abilities - set(weights.debtor.p_ccj_by_ability)),
        "c_court_by_size_band": sorted(
            size_bands - set(weights.batna_creditor.c_court_by_size_band)
        ),
        "a_t_by_size": sorted(sme_sizes - set(weights.creditor.a_t_by_size)),
        "b_t_by_type": sorted(debtor_types - set(weights.debtor.b_t_by_type)),
        "batna_court_days": sorted(debtor_types - set(weights.batna_court_days)),
    }
    return {field: values for field, values in missing.items() if values}


def _orch_base(model_id: str, examiner_model_id: str) -> OrchestrationConfig:
    return OrchestrationConfig(
        max_rounds=ROUND_CAP,
        examiner_enabled=False,
        negotiator_model_id=model_id,
        examiner_model_id=examiner_model_id,
        reasoning_mode="off",
        prompt_versions=dict(ROLE_PROMPT_VERSIONS),
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
    )


def _build_real_backend(args, cost_logger: CostLogger, run_id: str, out_dir: Path):
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key.startswith("sk-ant-"):
        raise SystemExit(
            "ERROR: --real needs ANTHROPIC_API_KEY in .env (expected an sk-ant- key)."
        )
    from negotiation.anthropic_client import AnthropicClient  # local: real mode only

    client = AnthropicClient(
        api_key=api_key, model_id=args.model, max_rounds=ROUND_CAP
    )
    return AnthropicWaveBackend(
        client=client,
        cost_logger=cost_logger,
        poll_interval_s=args.poll_interval,
        max_item_retries=args.max_item_retries,
        batch_state_path=out_dir / f"{args.tag}_batches.jsonl",
        run_id=run_id,
    )


def _build_real_examiner(args, out_dir: Path):
    from negotiation.examiner import GeminiRelationshipDamageExaminer

    project = args.vertex_project or os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise SystemExit(
            "ERROR: --real needs a Vertex project for the examiner "
            "(--vertex-project or GOOGLE_CLOUD_PROJECT)."
        )
    location = (
        args.vertex_location
        or os.environ.get("GOOGLE_CLOUD_LOCATION")
        or "us-central1"
    )
    # The examiner is billed to the separate Google pool, never to the Anthropic
    # ceiling (2026-07-29 design change), so it carries its own logger.
    google_logger = CostLogger(
        ledger_path=out_dir / f"{args.tag}_examiner_cost_log.jsonl",
        totals_path=Path(
            args.examiner_ledger or (out_dir / "spend_totals_google.json")
        ),
        run_cap_usd=None,
        phase_a_cap_usd=None,
    )
    return GeminiRelationshipDamageExaminer(
        project=project, location=location, cost_logger=google_logger
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv(_REPO / ".env")

    mode = "mock" if args.mock else "real"
    if args.tag is None:
        args.tag = f"step1_{args.debtor_type}_{args.rng_seed}_{mode}"
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir) if args.cache_dir else out_dir / "step1_cache"
    checkpoint_path = out_dir / f"{args.tag}_bo_state.json"
    report_path = Path(args.report) if args.report else out_dir / f"{args.tag}_report.json"

    screen_seeds = _seeds(args.screen_seeds)
    confirm_seeds = _seeds(args.confirm_seeds)

    # --- Plan: one fresh CRN schedule per run, from the per-type TRAIN pool. ---
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights_path = Path(args.weights) if args.weights else _REPO / "config" / "weights.json"
    weights = load_weights(weights_path)
    plan = build_tier_plan(
        debtor_type=args.debtor_type,
        train_pool=train,
        rng_seed=args.rng_seed,
        n_screen_scenarios=args.n_screen_scenarios,
        n_confirm_scenarios=args.n_confirm_scenarios,
        screen_seeds=screen_seeds,
        confirm_seeds=confirm_seeds,
    )
    bo_config = BOConfig(
        n_initial_sobol=args.n_initial_sobol,
        include_prior_point=True,
        sobol_seed=args.sobol_seed,
        n_total_evaluations=args.n_total_evaluations,
        batch_size=args.batch_size,
        n_finalists=args.n_finalists,
        acqf_num_restarts=args.acqf_num_restarts,
        acqf_raw_samples=args.acqf_raw_samples,
        acqf_mc_samples=args.acqf_mc_samples,
    )

    budget = negotiation_budget(
        n_evaluations=bo_config.n_total_evaluations,
        n_screen_cells=len(plan.screen_cells()),
        n_confirm_cells=len(plan.confirm_cells()),
        n_finalists=bo_config.n_finalists,
    )
    forecast_usd = budget["total_negotiations"] * UNIT_COST_FORECAST_USD

    phase_a_cap = args.phase_a_cap
    if phase_a_cap is None:
        phase_a_cap = float(
            os.environ.get("PHASE_A_BUDGET_CAP", DEFAULT_PHASE_A_CAP_USD)
        )

    run_id = f"{args.tag}-{int(time.time())}"
    cost_logger = CostLogger(
        ledger_path=out_dir / f"{args.tag}_cost_log.jsonl",
        totals_path=out_dir / "spend_totals.json",
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )

    # --- Pre-flight summary. ---
    print("=" * 72)
    print(f"STEP 1 CONDITION  [{mode.upper()}]  tag={args.tag}")
    print("=" * 72)
    print(f"  debtor type        : {args.debtor_type}")
    print(f"  CRN rng_seed       : {args.rng_seed}  (fresh schedule per run)")
    print(f"  negotiator model   : {args.model if not args.mock else 'mock'}")
    print(f"  round cap          : {ROUND_CAP}   debtor: {FIXED_DEBTOR_V2_VERSION}")
    print(
        f"  screen tier        : {len(plan.screen_scenario_ids)} scenarios x "
        f"{len(screen_seeds)} seeds = {len(plan.screen_cells())} cells"
    )
    print(
        f"  confirm tier       : {len(plan.confirm_scenario_ids)} scenarios x "
        f"{len(confirm_seeds)} seeds = {len(plan.confirm_cells())} cells"
    )
    print(
        f"  optimiser          : E={bo_config.n_total_evaluations} "
        f"({bo_config.n_initial_sobol} Sobol + prior), q={bo_config.batch_size}, "
        f"{bo_config.n_finalists} finalists"
    )
    print(
        f"  negotiation budget : {budget['screen_negotiations']} screen + "
        f"{budget['confirm_negotiations']} confirm top-up = "
        f"{budget['total_negotiations']}"
    )
    print(
        f"  forecast cost      : {forecast_usd:.2f} USD "
        f"at {UNIT_COST_FORECAST_USD:.4f} USD/negotiation (batch-adjusted)"
    )
    print(f"  run cap            : {args.run_cap:.2f} USD")
    print(
        f"  Phase A cap        : {phase_a_cap:.2f} USD "
        f"(spent so far {cost_logger.phase_a_total_usd:.2f})"
    )
    print(f"  weights            : {weights.weights_version} ({weights.status})")
    print(f"  cache              : {cache_dir}")
    print(f"  checkpoint         : {checkpoint_path}  (resume={args.resume})")
    print("=" * 72)

    # --- Reward-coverage pre-flight. ---
    plan_scenarios = [scenarios_by_id[sid] for sid in plan.confirm_scenario_ids]
    unmapped = unmapped_reward_keys(plan_scenarios, weights)
    if unmapped:
        print("REWARD COVERAGE GAP: the weights table cannot score every scenario")
        for field, values in unmapped.items():
            print(f"  {field}: missing {values}")
        print(
            "  These fields are read on the breakdown/timeout reward path, which\n"
            "  since the 2026-07-29 reward correction applies to every terminal\n"
            "  outcome. A negotiation that times out on one of these scenarios\n"
            "  raises KeyError mid-run. This is a DESIGN question (weight values\n"
            "  and key names come from Reward_and_Utility_D1_D3_D4.md); it must be\n"
            "  answered before any paid run."
        )
        if not args.mock:
            print("REFUSED: not spending money on a run that cannot score its own cells.")
            return 2
        print("  Continuing anyway: mock mode is free. Expect a KeyError if a")
        print("  mock negotiation times out on an unmapped scenario.")
        print("=" * 72)

    if args.mock:
        print("MOCK MODE: deterministic clients, zero tokens, zero cost.")
    else:
        if not args.confirm_spend:
            print(
                "REFUSED: --real requires --i-understand-this-spends-money.\n"
                f"This run is forecast to spend about {forecast_usd:.2f} USD."
            )
            return 2
        if forecast_usd > args.run_cap:
            print(
                f"REFUSED: forecast {forecast_usd:.2f} USD exceeds the run cap "
                f"{args.run_cap:.2f} USD. Raise --run-cap deliberately, or "
                "reduce the budget."
            )
            return 2
        headroom = cost_logger.headroom_usd()
        if headroom is not None and headroom < forecast_usd:
            print(
                f"REFUSED: forecast {forecast_usd:.2f} USD exceeds the remaining "
                f"cap headroom {headroom:.2f} USD."
            )
            return 2

    if not args.resume and checkpoint_path.exists():
        print(
            f"REFUSED: {checkpoint_path} exists. Pass --resume to continue that "
            "run, or delete the checkpoint to start a fresh one. (Refusing "
            "protects a paid-for evaluation history from being silently "
            "overwritten.)"
        )
        return 2

    # --- Clients, examiner, backend. ---
    if args.mock:
        examiner = None  # evaluate_policies_batched routes to the mock brief judge
        examiner_model_id = "mock"
        backend: Any = MockWaveBackend(
            creditor_client=MockClient(),
            debtor_client=MockClient(),
            cost_logger=cost_logger,
            run_id=run_id,
        )
    else:
        examiner = _build_real_examiner(args, out_dir)
        examiner_model_id = examiner.model_id
        backend = _build_real_backend(args, cost_logger, run_id, out_dir)

    orch_base = _orch_base(
        args.model if not args.mock else "mock", examiner_model_id
    )
    cache = NegotiationCache(cache_dir)

    # --- Evaluators. ---
    stats = {"evaluations": 0, "cells": 0, "cache_hits": 0, "violations": 0}

    def batched(thetas: list[list[float]], tier: str) -> list:
        results = evaluate_policies_batched(
            thetas=thetas,
            tier=tier,  # type: ignore[arg-type]
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch_base,
            backend=backend,
            examiner=examiner,
            max_concurrent=args.max_concurrent,
        )
        stats["evaluations"] += len(results)
        stats["cells"] += sum(r.cells_evaluated for r in results)
        stats["cache_hits"] += sum(r.cache_hits for r in results)
        stats["violations"] += sum(len(r.excluded_violation_ids) for r in results)
        # Run-level 2 percent protocol-violation alarm (2026-07-23 ruling, kept
        # by the 2026-07-30 ruling 5): halt rather than score around a degrading
        # run. The per-candidate 20 percent guard lives in the evaluator.
        run_rate = stats["violations"] / stats["cells"] if stats["cells"] else 0.0
        if violation_alarm_should_trip(stats["violations"], stats["cells"]):
            raise RuntimeError(
                f"run-level protocol-violation alarm: {stats['violations']} of "
                f"{stats['cells']} cells ({run_rate:.1%}) exceed the 2 percent "
                "threshold; halting the run for investigation"
            )
        return results

    def prefetch(thetas: list[list[float]], tier: str = "screen") -> None:
        """Generate a whole cohort of candidates in wide waves.

        Chunked so one executor run stays near the intended wave width
        (prefetch_chunk x cells per wave); the subsequent per-theta evaluator
        calls are then pure cache reads.
        """
        chunk = max(1, args.prefetch_chunk)
        for i in range(0, len(thetas), chunk):
            batched(thetas[i : i + chunk], tier)

    def screen_evaluator(theta: list[float]) -> float:
        return batched([list(theta)], "screen")[0].mean_creditor_reward

    def confirm_evaluator(theta: list[float]) -> float:
        return batched([list(theta)], "confirm")[0].mean_creditor_reward

    # --- Search, then confirm. ---
    started = time.time()
    result = bo_run(
        evaluator=screen_evaluator,
        config=bo_config,
        checkpoint_path=checkpoint_path,
        tier_plan=plan,
        search_tier="screen",
        batch_prefetch=lambda thetas: prefetch(thetas, "screen"),
    )
    print(
        f"screen done: {len(result.thetas)} evaluations, "
        f"best observed {result.best_observed_score:.4f}"
    )

    # Confirmation never selects on the screen tier alone: the finalists are
    # re-scored at F2 and the winner is the confirm-tier argmax.
    prefetch([list(t) for t in result.finalists], "confirm")
    best_theta, confirm_scores, best_i = confirm_finalists(
        result.finalists, confirm_evaluator
    )
    print(f"confirm done: scores {[round(s, 4) for s in confirm_scores]}")

    # --- Report. ---
    ledger_path = out_dir / f"{args.tag}_cost_log.jsonl"
    n_paid_negotiations = _count_negotiations(ledger_path, run_id)
    total_cost = cost_logger.run_total_usd
    report = {
        "tag": args.tag,
        "mode": mode,
        "run_id": run_id,
        "wall_clock_s": round(time.time() - started, 1),
        "debtor_type": args.debtor_type,
        "rng_seed": args.rng_seed,
        "negotiator_model": args.model if not args.mock else "mock",
        "examiner_model": examiner_model_id,
        "round_cap": ROUND_CAP,
        "debtor_policy_version": FIXED_DEBTOR_V2_VERSION,
        "weights_version": weights.weights_version,
        "tier_plan": {
            "screen_scenario_ids": list(plan.screen_scenario_ids),
            "confirm_scenario_ids": list(plan.confirm_scenario_ids),
            "screen_seeds": list(plan.screen_seeds),
            "confirm_seeds": list(plan.confirm_seeds),
            "screen_cells": len(plan.screen_cells()),
            "confirm_cells": len(plan.confirm_cells()),
        },
        "bo_config": {
            "n_total_evaluations": bo_config.n_total_evaluations,
            "n_initial_sobol": bo_config.n_initial_sobol,
            "batch_size": bo_config.batch_size,
            "n_finalists": bo_config.n_finalists,
            "sobol_seed": bo_config.sobol_seed,
        },
        "budget_forecast": {
            **budget,
            "unit_cost_forecast_usd": UNIT_COST_FORECAST_USD,
            "forecast_cost_usd": round(forecast_usd, 2),
        },
        "measured": {
            # The deliverable of the real run, measured against the 0.0264 forecast.
            "total_cost_usd": round(total_cost, 4),
            "negotiations_paid": n_paid_negotiations,
            "unit_cost_usd": (
                round(total_cost / n_paid_negotiations, 6)
                if n_paid_negotiations
                else None
            ),
            "unit_cost_vs_forecast": (
                round((total_cost / n_paid_negotiations) / UNIT_COST_FORECAST_USD, 3)
                if n_paid_negotiations
                else None
            ),
            "cells_requested": stats["cells"],
            "cache_hits": stats["cache_hits"],
            "cache_hit_fraction": (
                round(stats["cache_hits"] / stats["cells"], 4) if stats["cells"] else 0.0
            ),
            "evaluations_scored": stats["evaluations"],
            "protocol_violations_excluded": stats["violations"],
            "protocol_violation_rate": (
                round(stats["violations"] / stats["cells"], 4)
                if stats["cells"]
                else 0.0
            ),
            "waves_resolved": getattr(backend, "waves_resolved", None),
            "wave_sizes": getattr(backend, "wave_sizes", None),
            "prompt_cache_hit_rate": round(cost_logger.cache_hit_rate, 4),
            "phase_a_total_usd": round(cost_logger.phase_a_total_usd, 4),
        },
        "search": {
            "scores": result.scores,
            "best_observed_score": result.best_observed_score,
            "best_observed_theta": result.best_observed_theta,
            "finalists": [list(t) for t in result.finalists],
            "finalist_posterior_means": result.finalist_posterior_means,
        },
        "confirm": {
            "scores": confirm_scores,
            "winner_index": best_i,
            "winner_theta": list(best_theta),
            "winner_score": confirm_scores[best_i],
        },
    }
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["measured"], indent=2))
    print(f"report written: {report_path}")
    return 0


def _count_negotiations(ledger_path: Path, run_id: str) -> int:
    """Distinct negotiation ids billed by THIS run, from the cost ledger.

    The denominator of the measured unit cost. Read from the ledger rather than
    counted in memory so it reflects what was actually paid for, including any
    guard-retry calls, and so a resumed run's report covers only its own spend.
    """
    if not ledger_path.exists():
        return 0
    ids = set()
    for line in ledger_path.read_text().splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        if entry.get("run_id") != run_id:
            continue
        nid = entry.get("negotiation_id")
        if nid:
            ids.add(nid)
    return len(ids)


if __name__ == "__main__":
    raise SystemExit(main())
