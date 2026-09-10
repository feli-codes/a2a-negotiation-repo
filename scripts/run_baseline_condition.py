"""Baseline condition driver: one CMA-ES or random-search tuning run.

The matched-budget comparison arms for the Step 1 programme (RQ1). This is the
same assembly as `run_step1_condition.py` with the Bayesian optimiser swapped
for one of the two baselines in `negotiation.baselines`; everything that could
confound the comparison is shared rather than re-implemented, including the
reward-coverage pre-flight, the budget arithmetic, the orchestration base, the
real backend and examiner builders and the cost-ledger counter, all imported
from the BO driver itself.

Matched budget (identical to a BO condition, counted in unique charged
negotiation records):

    screen  E evaluations x (10 scenarios x 2 seeds) = 600 negotiations
    confirm 3 finalists   x (25x3 minus the 20 already cached) = 165
    total   765 negotiations per run, about 24.25 USD at the measured
    0.0317 USD per negotiation

E = 30 including the informed-prior start, per deviation D1 (COMMS_LOG
2026-08-03 ruling 1); the pre-registered figure was 35.

Phase A runs the baselines on the staller type only (COMMS_LOG 2026-07-28,
step B): CMA-ES at N=3, random search at N=2, the deliberate asymmetry of
deviation D2, with random search as the floor comparison.

What differs from the BO driver, and only this:

- The optimiser. CMA-ES parameters are the ones committed in baselines.py
  (sigma0 0.4, the `cma` library's own default population size, which is 11
  for 14 dimensions). At E=30 the budget lands on 1 prior-point evaluation,
  2 full generations of 11 and 1 truncated generation of 7; the truncated
  generation is asked and scored but never `tell`-ed, as baselines.py does.
- Finalist ranking. There is no GP posterior mean, so the finalists are the
  top n by raw screening score (baselines._select_finalists). Confirmation
  still NEVER selects on the screen tier alone: the winner is the confirm-tier
  argmax via the shared `bo_loop.confirm_finalists`.
- Batch prefetching. `bo_run` takes a `batch_prefetch` hook; the baseline
  runners do not, so this driver drives the cohort itself (see
  `_CandidateProbe`): it asks the same runner, on a scratch copy of the
  checkpoint, which candidates it is about to evaluate, generates that whole
  cohort in wide waves through `evaluate_policies_batched`, then advances the
  real run so that every `evaluator(theta)` call is a pure cache read. Random
  search prefetches its whole remaining cohort at once, its candidates being
  score-independent; CMA-ES prefetches one generation at a time, a
  generation's `ask()` preceding any `tell()` of that generation's scores.

Mock mode (the default) runs the whole thing end to end against the
deterministic mock at zero tokens and zero cost. Real mode additionally
requires --i-understand-this-spends-money and an ANTHROPIC_API_KEY in .env,
and is refused if the forecast exceeds the run cap or if the weights table
cannot score every planned cell.

Usage:
    # mock, zero cost, full E=30 run
    python scripts/run_baseline_condition.py --optimiser cmaes --rng-seed 20260824

    # tiny mock smoke test
    python scripts/run_baseline_condition.py --optimiser random \
        --n-total-evaluations 3 --n-screen-scenarios 2 --n-confirm-scenarios 3

    # a real baseline run (SPENDS MONEY)
    python scripts/run_baseline_condition.py --real \
        --i-understand-this-spends-money --optimiser cmaes \
        --debtor-type staller --rng-seed 20260824 --optimiser-seed 301 \
        --run-cap 30 --phase-a-cap 500

    # resume an interrupted run from its checkpoint
    python scripts/run_baseline_condition.py --real \
        --i-understand-this-spends-money --resume ...
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.baselines import (  # noqa: E402
    BaselineResult,
    CMAESConfig,
    RandomSearchConfig,
    _default_popsize,
    cma_es_run,
    random_search_run,
)
from negotiation.batch_exec import MockWaveBackend  # noqa: E402
from negotiation.bo_loop import _read_checkpoint, confirm_finalists  # noqa: E402
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.objective import (  # noqa: E402
    build_tier_plan,
    evaluate_policies_batched,
)
from negotiation.policy import FIXED_DEBTOR_V2_VERSION  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402


# ---------------------------------------------------------------------------
# Shared guards, imported from the BO driver rather than duplicated
# ---------------------------------------------------------------------------

_SHARED_MODULE_NAME = "_step1_driver_shared"


def _load_bo_driver():
    """Import `scripts/run_step1_condition.py` by path.

    scripts/ is not a package, so this is an explicit path import. The
    reward-coverage check, the budget arithmetic, the orchestration base, the
    real backend and examiner builders and the ledger counter are deliberately
    not copied here: the baselines are matched-budget arms of the same
    programme, so a change to any of those must reach both drivers or the
    matching silently breaks. The BO driver has no import-time side effects
    beyond its own imports; its `main()` is guarded by `__name__`.
    """
    existing = sys.modules.get(_SHARED_MODULE_NAME)
    if existing is not None:
        return existing
    path = _REPO / "scripts" / "run_step1_condition.py"
    spec = importlib.util.spec_from_file_location(_SHARED_MODULE_NAME, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot import the BO driver from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_SHARED_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


_BO = _load_bo_driver()

# Re-exported so this driver's guards are the BO driver's guards, byte for byte.
negotiation_budget = _BO.negotiation_budget
unmapped_reward_keys = _BO.unmapped_reward_keys

NEGOTIATOR_MODEL = _BO.NEGOTIATOR_MODEL
ROUND_CAP = _BO.ROUND_CAP

# The measured batch-adjusted unit cost from the Step 1 cost checkpoint
# (results/step1_staller_20260730_real_report.json: 0.031685 USD over 865
# negotiations), not the 0.0264 forecast it replaced. 765 x 0.0317 = 24.25 USD.
UNIT_COST_MEASURED_USD = 0.0317
DEFAULT_RUN_CAP_USD = 30.0
# The corrected Phase A ceiling (COMMS_LOG 2026-08-02). The old 1,000 USD
# figure is dead; 500 is the one in force.
DEFAULT_PHASE_A_CAP_USD = 500.0

OPTIMISERS = ("cmaes", "random")
# Phase A runs the baselines on this type only (COMMS_LOG 2026-07-28, step B).
PHASE_A_BASELINE_DEBTOR_TYPE = "staller"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "--optimiser",
        required=True,
        choices=list(OPTIMISERS),
        help="cmaes (evolution-strategy baseline) or random (floor comparison)",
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
    p.add_argument(
        "--debtor-type",
        default=PHASE_A_BASELINE_DEBTOR_TYPE,
        choices=["cooperative", "staller", "distressed"],
    )
    p.add_argument(
        "--rng-seed",
        type=int,
        default=20260730,
        help="draws this run's fresh CRN (scenario, seed) schedule; one per replicate",
    )
    p.add_argument("--resume", action="store_true", help="continue from the checkpoint")

    # Optimiser sizing. Defaults are the locked matched-budget spec; the sizes
    # are overridable for tests exactly as in the BO driver.
    p.add_argument("--n-total-evaluations", "-E", type=int, default=30)
    p.add_argument("--n-finalists", type=int, default=3)
    p.add_argument("--n-screen-scenarios", type=int, default=10)
    p.add_argument("--n-confirm-scenarios", type=int, default=25)
    p.add_argument("--screen-seeds", default="1,2")
    p.add_argument("--confirm-seeds", default="1,2,3")
    p.add_argument(
        "--optimiser-seed",
        "--sobol-seed",
        dest="optimiser_seed",
        type=int,
        default=20260730,
        help=(
            "the optimiser's own seed: the Sobol scramble for random search, "
            "the CMA-ES seed for cmaes. Distinct per replicate so trajectories "
            "are independent (the BO runs' --sobol-seed analogue)."
        ),
    )
    # CMA-ES parameters stay as committed in baselines.py; these exist so the
    # tests can shrink the population, not so the design can be changed.
    p.add_argument("--cma-sigma0", type=float, default=CMAESConfig.sigma0)
    p.add_argument(
        "--cma-popsize",
        type=int,
        default=None,
        help="default: the cma library's own default (11 for 14 dimensions)",
    )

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
        help="default: PHASE_A_BUDGET_CAP env or 500 USD (the corrected ceiling)",
    )

    # Paths.
    p.add_argument(
        "--weights",
        default=None,
        help="weights JSON; default config/weights.json (the pre-registration artefact)",
    )
    p.add_argument("--out-dir", default="results")
    p.add_argument(
        "--tag", default=None, help="run tag; default baseline_<opt>_<type>_<seed>_<mode>"
    )
    p.add_argument(
        "--cache-dir",
        default=None,
        help="default <out-dir>/step1_cache, SHARED with the BO runs so any "
        "record both arms need (the informed-prior point, above all) is paid "
        "for once",
    )
    p.add_argument("--report", default=None, help="default <out-dir>/<tag>_report.json")

    # Examiner (real mode only).
    p.add_argument("--vertex-project", default=None, help="default GOOGLE_CLOUD_PROJECT")
    p.add_argument(
        "--vertex-location", default=None, help="default GOOGLE_CLOUD_LOCATION or us-central1"
    )
    p.add_argument(
        "--examiner-ledger", default=None, help="default <out-dir>/spend_totals_google.json"
    )
    return p


def _seeds(raw: str) -> tuple[int, ...]:
    return tuple(int(s) for s in raw.split(",") if s.strip())


# ---------------------------------------------------------------------------
# Optimiser configuration
# ---------------------------------------------------------------------------

def build_optimiser_config(args) -> Any:
    """The CMAESConfig or RandomSearchConfig for this run."""
    if args.optimiser == "cmaes":
        return CMAESConfig(
            n_total_evaluations=args.n_total_evaluations,
            sigma0=args.cma_sigma0,
            popsize=args.cma_popsize,
            seed=args.optimiser_seed,
            n_finalists=args.n_finalists,
        )
    return RandomSearchConfig(
        n_total_evaluations=args.n_total_evaluations,
        include_prior_point=True,
        sobol_seed=args.optimiser_seed,
        n_finalists=args.n_finalists,
    )


def cmaes_generation_plan(n_total: int, popsize: int) -> list[int]:
    """The cohort sizes `baselines.cma_es_run` consumes, in order.

    The informed-prior evaluation is folded into the FIRST cohort: the
    strategy object is constructed at `prior_theta()` with a fixed seed, so
    generation 1's `ask()` does not depend on the prior point's score and both
    can be generated in one go. Every later cohort is one generation, the last
    of them possibly truncated.

    At the locked E=30 with the cma library's default popsize of 11 this is
    [12, 11, 7]: 1 prior + 2 full generations + a truncated generation of 7.
    """
    plan: list[int] = []
    n = 0
    while n < n_total:
        chunk = 1 + min(popsize, n_total - 1) if n == 0 else min(popsize, n_total - n)
        plan.append(chunk)
        n += chunk
    return plan


# ---------------------------------------------------------------------------
# Candidate prefetch
# ---------------------------------------------------------------------------

class _ProbeComplete(Exception):
    """Raised to stop a probe run once the wanted cohort has been collected."""


class _CandidateProbe:
    """Ask the optimiser itself which candidates it is about to evaluate.

    The baseline runners take no `batch_prefetch` hook (only `bo_run` does), so
    the cohort has to be discovered rather than intercepted. Re-deriving the
    candidate stream here would be a second implementation of the search, free
    to drift from the real one and to make the run pay twice when it did, so
    the probe instead re-runs the same runner against a scratch copy of the
    real checkpoint with a collector in place of the evaluator, and stops the
    moment it has the cohort.

    Two properties make the collected cohort exactly the one the real run then
    evaluates:

    - The scratch copy carries the real (theta, score) history, so a CMA-ES
      probe replays the identical `tell` sequence and therefore the identical
      distribution state before it asks.
    - The probe never lets a placeholder score influence a candidate. It stops
      on the last candidate of a cohort, and a cohort is exactly one
      generation, whose `ask()` precedes that generation's `tell()`. Random
      search's candidates do not depend on scores at all.

    The scratch checkpoint is deleted afterwards and the real one is never
    touched by a probe.
    """

    def __init__(
        self,
        *,
        runner: Callable[..., BaselineResult],
        config: Any,
        checkpoint_path: Path,
        scratch_path: Path,
    ):
        self._runner = runner
        self._config = config
        self._checkpoint_path = checkpoint_path
        self._scratch_path = scratch_path

    def next_cohort(self, size: int) -> list[list[float]]:
        if size <= 0:
            return []
        if self._checkpoint_path.exists():
            shutil.copyfile(self._checkpoint_path, self._scratch_path)
        elif self._scratch_path.exists():
            self._scratch_path.unlink()

        wanted: list[list[float]] = []

        def collect(theta: Sequence[float]) -> float:
            wanted.append([float(v) for v in theta])
            if len(wanted) >= size:
                raise _ProbeComplete()
            return 0.0  # placeholder; never reaches a `tell` or the real state

        try:
            self._runner(
                evaluator=collect,
                config=self._config,
                checkpoint_path=self._scratch_path,
            )
        except _ProbeComplete:
            pass
        finally:
            if self._scratch_path.exists():
                self._scratch_path.unlink()
        return wanted


def _n_evaluations(checkpoint_path: Path) -> int:
    state = _read_checkpoint(checkpoint_path) if checkpoint_path.exists() else None
    return state.n_evaluations() if state is not None else 0


def run_search(
    *,
    optimiser: str,
    config: Any,
    checkpoint_path: Path,
    scratch_path: Path,
    evaluator: Callable[[list[float]], float],
    prefetch: Callable[[list[list[float]]], None],
    popsize: Optional[int] = None,
) -> tuple[BaselineResult, list[list[float]], int]:
    """Drive one baseline search with cohort-wide batch prefetching.

    Returns (result, prefetched_thetas, n_already_done_at_entry). The caller
    checks the prefetched list against the thetas the run actually evaluated:
    a divergence would mean the run paid for two cohorts instead of one, and
    it must be visible in the report rather than inferred from the bill.
    """
    runner = cma_es_run if optimiser == "cmaes" else random_search_run
    probe = _CandidateProbe(
        runner=runner,
        config=config,
        checkpoint_path=checkpoint_path,
        scratch_path=scratch_path,
    )
    total = config.n_total_evaluations
    started_at = _n_evaluations(checkpoint_path)
    prefetched: list[list[float]] = []

    if optimiser == "random":
        # Candidates are the prior point plus bo_loop's own Sobol draw and do
        # not depend on any score, so the whole remaining cohort is knowable
        # (and therefore batchable) in one go.
        cohort = probe.next_cohort(total - started_at)
        prefetched.extend(cohort)
        prefetch(cohort)
        result = runner(
            evaluator=evaluator, config=config, checkpoint_path=checkpoint_path
        )
        return result, prefetched, started_at

    assert popsize is not None
    while True:
        done = _n_evaluations(checkpoint_path)
        if done >= total:
            break
        chunk = 1 + min(popsize, total - 1) if done == 0 else min(popsize, total - done)
        cohort = probe.next_cohort(chunk)
        prefetched.extend(cohort)
        prefetch(cohort)
        # Advance the real run by exactly this cohort. Stopping the runner on
        # the cohort boundary rather than letting it run on is what keeps every
        # evaluator call a cache read; baselines.py's own resume machinery
        # guarantees the stitched trajectory is bit-identical to an
        # uninterrupted one.
        runner(
            evaluator=evaluator,
            config=dataclasses.replace(config, n_total_evaluations=done + chunk),
            checkpoint_path=checkpoint_path,
        )
    result = runner(
        evaluator=evaluator, config=config, checkpoint_path=checkpoint_path
    )
    return result, prefetched, started_at


# ---------------------------------------------------------------------------
# Resume fingerprint
# ---------------------------------------------------------------------------

def run_fingerprint(
    *,
    args,
    plan,
    config,
    weights_version: str,
    resolved_popsize: Optional[int] = None,
) -> dict:
    """Everything a resume must agree with.

    `bo_run` refuses a checkpoint whose fingerprint does not match the run, but
    the baseline runners reuse `BOState` purely as a (theta, score) ledger and
    leave its fingerprint field null, so the same protection has to live here.
    Without it, resuming with a different seed, budget or CRN schedule would
    silently mix two designs into one evaluation history.

    `resolved_popsize` is recorded separately from `config.popsize`, which
    defaults to None meaning "let the cma library choose". The resolved value
    is what drives the CMA-ES cohort and generation partition
    (`cmaes_generation_plan`), so a resume under a different resolved popsize
    would mis-partition generations even though `config.popsize` never changed.
    """
    return json.loads(
        json.dumps(
            {
                "optimiser": args.optimiser,
                "config": dataclasses.asdict(config),
                "resolved_popsize": resolved_popsize,
                "debtor_type": args.debtor_type,
                "rng_seed": args.rng_seed,
                "model": args.model if not args.mock else "mock",
                "weights_version": weights_version,
                "tier_plan": {
                    "screen_scenario_ids": list(plan.screen_scenario_ids),
                    "confirm_scenario_ids": list(plan.confirm_scenario_ids),
                    "screen_seeds": list(plan.screen_seeds),
                    "confirm_seeds": list(plan.confirm_seeds),
                },
            },
            sort_keys=True,
        )
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv(_REPO / ".env")

    mode = "mock" if args.mock else "real"
    if args.tag is None:
        args.tag = (
            f"baseline_{args.optimiser}_{args.debtor_type}_{args.rng_seed}_{mode}"
        )
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir) if args.cache_dir else out_dir / "step1_cache"
    checkpoint_path = out_dir / f"{args.tag}_state.json"
    scratch_path = out_dir / f"{args.tag}_probe_state.json"
    fingerprint_path = out_dir / f"{args.tag}_fingerprint.json"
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
    opt_config = build_optimiser_config(args)
    popsize = _default_popsize(opt_config) if args.optimiser == "cmaes" else None
    generation_plan = (
        cmaes_generation_plan(opt_config.n_total_evaluations, popsize)
        if popsize is not None
        else None
    )

    budget = negotiation_budget(
        n_evaluations=opt_config.n_total_evaluations,
        n_screen_cells=len(plan.screen_cells()),
        n_confirm_cells=len(plan.confirm_cells()),
        n_finalists=opt_config.n_finalists,
    )
    forecast_usd = budget["total_negotiations"] * UNIT_COST_MEASURED_USD

    phase_a_cap = args.phase_a_cap
    cap_source = "--phase-a-cap"
    if phase_a_cap is None:
        env_cap = os.environ.get("PHASE_A_BUDGET_CAP")
        if env_cap is not None:
            phase_a_cap = float(env_cap)
            cap_source = "PHASE_A_BUDGET_CAP env"
        else:
            phase_a_cap = DEFAULT_PHASE_A_CAP_USD
            cap_source = "default"

    run_id = f"{args.tag}-{int(time.time())}"
    cost_logger = CostLogger(
        ledger_path=out_dir / f"{args.tag}_cost_log.jsonl",
        totals_path=out_dir / "spend_totals.json",
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )

    # --- Pre-flight summary. ---
    print("=" * 72)
    print(
        f"BASELINE CONDITION  [{mode.upper()}]  optimiser={args.optimiser}  "
        f"tag={args.tag}"
    )
    print("=" * 72)
    print(f"  debtor type        : {args.debtor_type}")
    if args.debtor_type != PHASE_A_BASELINE_DEBTOR_TYPE:
        print(
            f"  NOTE               : Phase A runs the baselines on "
            f"{PHASE_A_BASELINE_DEBTOR_TYPE} ONLY (2026-07-28 STEP B). "
            "This run is off-plan."
        )
    print(f"  CRN rng_seed       : {args.rng_seed}  (fresh schedule per run)")
    print(f"  optimiser seed     : {args.optimiser_seed}")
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
    if args.optimiser == "cmaes":
        print(
            f"  optimiser          : CMA-ES E={opt_config.n_total_evaluations}, "
            f"sigma0={opt_config.sigma0}, popsize={popsize}, "
            f"{opt_config.n_finalists} finalists"
        )
        print(
            f"  cohort plan        : {generation_plan}  "
            "(1 prior + full generations + one truncated generation)"
        )
    else:
        print(
            f"  optimiser          : random search E="
            f"{opt_config.n_total_evaluations} (prior + Sobol), "
            f"{opt_config.n_finalists} finalists"
        )
    print(
        f"  negotiation budget : {budget['screen_negotiations']} screen + "
        f"{budget['confirm_negotiations']} confirm top-up = "
        f"{budget['total_negotiations']}"
    )
    print(
        f"  forecast cost      : {forecast_usd:.2f} USD "
        f"at {UNIT_COST_MEASURED_USD:.4f} USD/negotiation (measured, batch-adjusted)"
    )
    print(f"  run cap            : {args.run_cap:.2f} USD")
    print(
        f"  Phase A cap        : {phase_a_cap:.2f} USD from {cap_source} "
        f"(spent so far {cost_logger.phase_a_total_usd:.2f})"
    )
    if phase_a_cap > DEFAULT_PHASE_A_CAP_USD:
        print(
            f"  WARNING            : that is above the corrected Phase A "
            f"ceiling of {DEFAULT_PHASE_A_CAP_USD:.2f} USD (COMMS_LOG "
            "2026-08-02). .env still carries the dead 1,000 figure; pass "
            f"--phase-a-cap {DEFAULT_PHASE_A_CAP_USD:.0f} explicitly, as the "
            "BO run script does."
        )
    print(f"  weights            : {weights.weights_version} ({weights.status})")
    print(f"  cache              : {cache_dir}")
    print(f"  checkpoint         : {checkpoint_path}  (resume={args.resume})")
    print("=" * 72)

    # --- Reward-coverage pre-flight (the BO driver's own check). ---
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

    # --- Checkpoint identity. ---
    fingerprint = run_fingerprint(
        args=args,
        plan=plan,
        config=opt_config,
        weights_version=weights.weights_version,
        resolved_popsize=popsize,
    )
    if not args.resume and checkpoint_path.exists():
        print(
            f"REFUSED: {checkpoint_path} exists. Pass --resume to continue that "
            "run, or delete the checkpoint to start a fresh one. (Refusing "
            "protects a paid-for evaluation history from being silently "
            "overwritten.)"
        )
        return 2
    if args.resume and checkpoint_path.exists() and not fingerprint_path.exists():
        print(
            f"REFUSED: {checkpoint_path} exists but its fingerprint file "
            f"({fingerprint_path}) does not. Resuming without a fingerprint "
            "would resume blind, with no record of the design that wrote this "
            "checkpoint; the checkpoint is left untouched. Restore the "
            "fingerprint file, or start a fresh run under a new --tag/--out-dir."
        )
        return 2
    if args.resume and fingerprint_path.exists():
        stored = json.loads(fingerprint_path.read_text())
        if stored != fingerprint:
            differing = sorted(
                k
                for k in set(stored) | set(fingerprint)
                if stored.get(k) != fingerprint.get(k)
            )
            print(
                "REFUSED: this checkpoint was written by a run with a different "
                "fingerprint, and mixing two designs in one evaluation history "
                f"would invalidate the run. Mismatching fields: {differing}"
            )
            return 2
    fingerprint_path.write_text(json.dumps(fingerprint, indent=2, sort_keys=True))
    if scratch_path.exists():  # a probe scratch left behind by a crashed run
        scratch_path.unlink()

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
        examiner = _BO._build_real_examiner(args, out_dir)
        examiner_model_id = examiner.model_id
        backend = _BO._build_real_backend(args, cost_logger, run_id, out_dir)

    orch_base = _BO._orch_base(args.model if not args.mock else "mock", examiner_model_id)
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
        # Run-level 2 per cent protocol-violation alarm (2026-07-23 ruling,
        # kept by the 2026-07-30 ruling 5): halt rather than score around a
        # degrading run. The per-candidate 20 per cent guard lives in the
        # evaluator itself.
        run_rate = stats["violations"] / stats["cells"] if stats["cells"] else 0.0
        if _BO.violation_alarm_should_trip(stats["violations"], stats["cells"]):
            raise RuntimeError(
                f"run-level protocol-violation alarm: {stats['violations']} of "
                f"{stats['cells']} cells ({run_rate:.1%}) exceed the 2 percent "
                "threshold; halting the run for investigation"
            )
        return results

    def prefetch(thetas: list[list[float]], tier: str = "screen") -> None:
        """Generate a whole cohort of candidates in wide waves.

        Chunked so one executor run stays near the intended wave width
        (prefetch_chunk x cells per wave, the same 80-negotiation wave the six
        BO runs use); the subsequent per-theta evaluator calls are then pure
        cache reads.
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
    result, prefetched, started_at = run_search(
        optimiser=args.optimiser,
        config=opt_config,
        checkpoint_path=checkpoint_path,
        scratch_path=scratch_path,
        evaluator=screen_evaluator,
        prefetch=lambda thetas: prefetch(thetas, "screen"),
        popsize=popsize,
    )
    prefetch_exact = prefetched == result.thetas[started_at:]
    if not prefetch_exact:
        if args.mock:
            print(
                "WARNING: the prefetched cohort does not match the candidates the "
                "optimiser evaluated. The run is still correct (the record cache is "
                "the source of truth), but it has generated negotiations nobody "
                "scored; investigate before the next paid run."
            )
        else:
            print(
                "ERROR: the prefetched cohort does not match the candidates the "
                "optimiser evaluated. This is a REAL run: money was spent on "
                "negotiations nobody scored. The run's accounting is written "
                "below regardless (the record cache is the source of truth), "
                "but this run must be flagged and investigated before the next "
                "paid run; the process will exit non-zero once the report is "
                "written."
            )
    print(
        f"screen done: {len(result.thetas)} evaluations, "
        f"best observed {result.best_observed_score:.4f}"
    )

    # Confirmation NEVER selects on the screen tier alone: the finalists are
    # re-scored at F2 and the winner is the confirm-tier argmax.
    prefetch([list(t) for t in result.finalists], "confirm")
    best_theta, confirm_scores, best_i = confirm_finalists(
        result.finalists, confirm_evaluator
    )
    print(f"confirm done: scores {[round(s, 4) for s in confirm_scores]}")

    # --- Report. ---
    ledger_path = out_dir / f"{args.tag}_cost_log.jsonl"
    n_paid_negotiations = _BO._count_negotiations(ledger_path, run_id)
    total_cost = cost_logger.run_total_usd
    optimiser_config: dict[str, Any] = {
        "optimiser": args.optimiser,
        "n_total_evaluations": opt_config.n_total_evaluations,
        "n_finalists": opt_config.n_finalists,
        "seed": args.optimiser_seed,
    }
    if args.optimiser == "cmaes":
        optimiser_config.update(
            {
                "sigma0": opt_config.sigma0,
                "popsize": popsize,
                "generation_plan": generation_plan,
            }
        )
    else:
        optimiser_config["include_prior_point"] = opt_config.include_prior_point

    report = {
        "tag": args.tag,
        "mode": mode,
        "optimiser": args.optimiser,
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
        "optimiser_config": optimiser_config,
        "budget_forecast": {
            **budget,
            "unit_cost_forecast_usd": UNIT_COST_MEASURED_USD,
            "forecast_cost_usd": round(forecast_usd, 2),
        },
        "measured": {
            "total_cost_usd": round(total_cost, 4),
            "negotiations_paid": n_paid_negotiations,
            "unit_cost_usd": (
                round(total_cost / n_paid_negotiations, 6)
                if n_paid_negotiations
                else None
            ),
            "unit_cost_vs_forecast": (
                round((total_cost / n_paid_negotiations) / UNIT_COST_MEASURED_USD, 3)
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
            "prefetched_candidates": len(prefetched),
            "prefetch_exact": prefetch_exact,
        },
        "search": {
            "scores": result.scores,
            "best_observed_score": result.best_observed_score,
            "best_observed_theta": result.best_observed_theta,
            "finalists": [list(t) for t in result.finalists],
            # Ranked by raw screening score: no GP posterior mean exists here.
            "finalist_scores": result.finalist_scores,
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
    if not args.mock and not prefetch_exact:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
