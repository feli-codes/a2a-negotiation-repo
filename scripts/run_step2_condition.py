"""Step 2 condition driver: one best-response BO run against a frozen creditor.

Step 1 tuned the creditor against the fixed debtor. Step 2 freezes the creditor
at a designated Step 1 run winner and tunes the debtor, maximising the debtor's
own utility. The result is BR_d(pi_c*), from which the debtor-side
best-response gain delta_d (the primary RQ4 quantity, docs/design/
A2F6_Exploitability_Scope.md rung 1) is read as

    delta_d = BR_d(pi_c*) - u_d(pi_c*, pi_fixed)

The subtrahend is the frozen creditor against the fixed debtor, the incumbent.
Per COMMS_LOG 2026-08-04 ruling Q3 it is not a separately purchased post-hoc
tier: the incumbent enters the confirmation stage as an additional confirmed
candidate, scored on exactly the finalists' confirm cells, so both sides of
delta_d are measured at the same fidelity on the same cells. A confirm-tier
best response against a screen-tier baseline would inflate the gap by the
screen optimism the confirm stage exists to remove, and Step 1 shows that
optimism is real (0.9120 screening against 0.8958 confirmed). The incumbent is
a baseline and never a competitor: it cannot be selected as the run's winner,
and if it confirms above every tuned finalist the report says so, because that
is itself a result.

Budget (COMMS_LOG 2026-08-03 Plan A, plus the Q3 confirm top-up):

    screen  E evaluations x (10 scenarios x 2 seeds)           = 600 negotiations
    confirm 3 finalists   x (25x3 minus the 20 already cached) = 165
    baseline incumbent    x (25x3 minus its own 20 screen cells) = 55
    total   820 negotiations per run, about 26.00 USD at the measured 0.0317

The incumbent's 55 is a top-up, not a tier: under the D4 warm start it is
evaluation 0 of the search, so its screen records are already paid and the
seed-superset design carries them into its confirmation.

E=30 / Sobol 12 is deviation D1 (DEVIATIONS.md); the fixed-debtor-v2 warm start
is deviation D4. Plan A funds N=2 best-response runs per condition, 4 runs in
total (COMMS_LOG 2026-08-03 rulings 3 and 2, the latter designating one frozen
creditor per condition: the run with the median confirmed score).

Mock mode (the default) runs the whole thing end to end against the
deterministic mock at zero tokens and zero cost. Real mode additionally
requires --i-understand-this-spends-money and an ANTHROPIC_API_KEY in .env, and
is refused if the forecast exceeds the run cap.

Usage:
    # mock, zero cost, full E=30 run against a Step 1 winner
    python scripts/run_step2_condition.py --condition staller \\
        --frozen-creditor-report results/step1_staller_20260804_real_report.json \\
        --rng-seed 20260904

    # tiny mock smoke test
    python scripts/run_step2_condition.py --frozen-creditor-report REPORT \\
        --n-total-evaluations 3 --n-screen-scenarios 2 --n-confirm-scenarios 3 \\
        --batch-size 2

    # the real run (spends money); seeds per COMMS_LOG 2026-08-04 ruling Q4
    python scripts/run_step2_condition.py --real \\
        --i-understand-this-spends-money --condition staller \\
        --frozen-creditor-report REPORT \\
        --rng-seed 20260904 --sobol-seed 301 \\
        --run-cap 30 --phase-a-cap 500

    # resume an interrupted run from its checkpoint
    python scripts/run_step2_condition.py --real \\
        --i-understand-this-spends-money --resume ...
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation import bo_loop as _bo_loop  # noqa: E402
from negotiation.batch_exec import MockWaveBackend  # noqa: E402
from negotiation.bo_loop import BOConfig, bo_run, confirm_finalists  # noqa: E402
from negotiation.br_objective import (  # noqa: E402
    evaluate_debtor_policies_batched,
    load_frozen_creditor,
)
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.debtor_encoding import (  # noqa: E402
    N_PARAMS as N_DEBTOR_PARAMS,
)
from negotiation.debtor_encoding import BOX_HIGH as _DEBTOR_BOX_HIGH  # noqa: E402
from negotiation.debtor_encoding import BOX_LOW as _DEBTOR_BOX_LOW  # noqa: E402
from negotiation.debtor_encoding import (  # noqa: E402
    WARM_STARTS,
    fixed_debtor_v2_theta,
    warm_start_theta,
)
from negotiation.encoding import N_PARAMS as N_CREDITOR_PARAMS  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.objective import build_tier_plan  # noqa: E402
from negotiation.policy import FIXED_DEBTOR_V2_VERSION  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402


# The negotiator model is fixed by the C6 manipulation-check gate and is never
# upgraded (Phase9 invariant 1).
NEGOTIATOR_MODEL = "claude-haiku-4-5-20251001"
ROUND_CAP = 8  # COMMS_LOG 2026-07-28, Phase1 B5
# Measured batch-adjusted unit cost from the Step 1 cost checkpoint
# (COMMS_LOG 2026-08-03: 0.0317 against the 0.0264 forecast).
UNIT_COST_FORECAST_USD = 0.0317
DEFAULT_RUN_CAP_USD = 30.0
# The Phase A ceiling after the 2026-08-02 budget correction; the old 1,000
# figure is dead in the tooling (COMMS_LOG 2026-08-03 code note).
DEFAULT_PHASE_A_CAP_USD = 500.0

# Plan A funds the best-response step on the two tuned conditions only.
CONDITIONS = ["staller", "distressed"]

#: The warm start whose theta is the incumbent (the Step 1 opponent expressed in
#: the Step 2 search space). Naming it once keeps the forecast arithmetic, the
#: resume-identity guard and the paired baseline from drifting apart.
INCUMBENT_WARM_START = "fixed-debtor-v2"
#: Default warm start, deviation D4 (DEVIATIONS.md; COMMS_LOG 2026-08-04 ruling
#: Q1), which deliberately overrides Phase2 Part 5b, where the Step 2 debtor
#: "starts from uniform logits, not from this matrix". A uniform start over 20
#: dimensions with about 17 guided iterations would probably fail to find a
#: meaningful best response, and a failed search reports a small gap
#: indistinguishable from a robust creditor: not conservative, uninterpretable.
#: `--warm-start uniform` remains available as an explicit override.
DEFAULT_WARM_START = INCUMBENT_WARM_START


# ---------------------------------------------------------------------------
# The 20-dimensional search space, supplied to bo_loop without editing it
# ---------------------------------------------------------------------------

@contextmanager
def debtor_search_space(prior: Sequence[float]) -> Iterator[None]:
    """Point bo_loop at the 20-dimensional debtor space for the duration.

    bo_loop.py is not dimension-agnostic and accepts no prior vector: it does
    `from .encoding import BOX_HIGH, BOX_LOW, N_PARAMS, prior_theta` at module
    level, and `_sobol_batch`, `_box_bounds`, `_fit_gp` (the Normalize
    transform's `d`) and `_next_initial_theta` read those globals at call time.
    `BOConfig` exposes `box_low`/`box_high` but neither a dimension nor a prior
    point.

    Adding `n_params` and `prior_point` to `BOConfig` is the permanent fix, but
    `_run_fingerprint` hashes `asdict(config)`, so new fields would change every
    checkpoint's fingerprint and `_assert_fingerprint_match` would then refuse
    to resume the paid Step 1 runs that were in flight when this was written.

    Rebinding the two module globals for the duration of the call is the
    non-invasive alternative: process-local, restored in a `finally`, and
    refused unless bo_loop is in the creditor configuration it expects. The
    optimiser is unaffected, with the same Sobol draw, the same GP and the same
    acquisition function evaluated over 20 coordinates instead of 14.
    """
    saved_n_params = _bo_loop.N_PARAMS
    saved_prior = _bo_loop.prior_theta
    if saved_n_params != N_CREDITOR_PARAMS:
        raise RuntimeError(
            "debtor_search_space: expected bo_loop.N_PARAMS to be the creditor "
            f"dimension {N_CREDITOR_PARAMS}, found {saved_n_params}. bo_loop has "
            "changed shape; re-check this shim before running anything paid."
        )
    if _bo_loop.BOX_LOW != _DEBTOR_BOX_LOW or _bo_loop.BOX_HIGH != _DEBTOR_BOX_HIGH:
        raise RuntimeError(
            "debtor_search_space: bo_loop's box "
            f"[{_bo_loop.BOX_LOW}, {_bo_loop.BOX_HIGH}] does not match the "
            f"debtor encoding's box [{_DEBTOR_BOX_LOW}, {_DEBTOR_BOX_HIGH}]. "
            "The shim assumes the two boxes coincide (both are currently "
            "[-4, +4]); a future divergence must refuse rather than silently "
            "mix box conventions between the creditor and debtor spaces."
        )
    prior_vector = [float(x) for x in prior]
    if len(prior_vector) != N_DEBTOR_PARAMS:
        raise ValueError(
            f"debtor_search_space: prior must have {N_DEBTOR_PARAMS} entries, "
            f"got {len(prior_vector)}"
        )
    _bo_loop.N_PARAMS = N_DEBTOR_PARAMS
    _bo_loop.prior_theta = lambda: list(prior_vector)
    try:
        yield
    finally:
        _bo_loop.N_PARAMS = saved_n_params
        _bo_loop.prior_theta = saved_prior


def _name_warm_start(theta: Sequence[float]) -> str:
    """Identify which named warm start a recorded theta[0] matches, if any."""
    for name in sorted(WARM_STARTS):
        candidate = warm_start_theta(name)
        if len(candidate) == len(theta) and all(
            abs(a - b) <= 1e-9 for a, b in zip(candidate, theta)
        ):
            return name
    return "unknown/unrecognised"


def assert_checkpoint_is_debtor_dimensional(
    checkpoint_path: Path,
    *,
    warm_start_name: Optional[str] = None,
    include_prior_point: bool = True,
) -> None:
    """Refuse to resume a checkpoint written in a different search space.

    bo_loop's own fingerprint covers the BOConfig, the search tier and the
    TierPlan, but not the dimension or the prior point, which are module
    globals rather than config fields, so a 14-dimensional Step 1 checkpoint
    and a 20-dimensional Step 2 checkpoint can carry identical fingerprints.
    This guard closes that gap from the outside and becomes redundant once
    `n_params` moves into `BOConfig`.

    The warm start is likewise absent from that fingerprint, being supplied
    through the `debtor_search_space` shim's rebound `prior_theta`. A run
    started at the D4 default would otherwise resume cleanly under
    `--warm-start uniform`, or the reverse, and the report would misname the
    search that produced it. The check compares against the selected warm start
    rather than a hard-coded one, so it is symmetric. When
    `include_prior_point` is set, `data["thetas"][0]` is the evaluated prior
    point, and the resume is refused on any mismatch, naming both warm starts.
    """
    if not checkpoint_path.exists():
        return
    data = json.loads(checkpoint_path.read_text())
    for field in ("thetas", "pending_batch"):
        for theta in data.get(field, []):
            if len(theta) != N_DEBTOR_PARAMS:
                raise SystemExit(
                    f"REFUSED: {checkpoint_path} holds {len(theta)}-dimensional "
                    f"points but this is the {N_DEBTOR_PARAMS}-dimensional "
                    "debtor search space. That checkpoint belongs to a different "
                    "run; resuming it would mix two designs."
                )
    if include_prior_point and warm_start_name is not None:
        thetas = data.get("thetas") or []
        if thetas:
            recorded = [float(v) for v in thetas[0]]
            expected = warm_start_theta(warm_start_name)
            if any(abs(a - b) > 1e-9 for a, b in zip(recorded, expected)):
                recorded_name = _name_warm_start(recorded)
                raise SystemExit(
                    f"REFUSED: {checkpoint_path} was started at warm start "
                    f"{recorded_name!r} but this run selects "
                    f"{warm_start_name!r}. Resuming would silently mix two "
                    "different Step 2 designs into one evaluation history, and "
                    "the report would then misname the search that produced "
                    "it."
                )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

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
    p.add_argument("--condition", default="staller", choices=CONDITIONS)
    p.add_argument(
        "--frozen-creditor-report",
        required=True,
        help="Step 1 condition report JSON; confirm.winner_theta is frozen",
    )
    p.add_argument(
        "--allow-mock-frozen-creditor",
        action="store_true",
        help="permit a mock-mode Step 1 report as the frozen creditor in a REAL run",
    )
    p.add_argument(
        "--rng-seed",
        type=int,
        default=20260904,
        help="draws this run's fresh CRN (scenario, seed) schedule; one per replicate",
    )
    p.add_argument("--resume", action="store_true", help="continue from the checkpoint")
    p.add_argument(
        "--no-paired-baseline",
        dest="paired_baseline",
        action="store_false",
        default=True,
        help=(
            "drop the incumbent from the confirmation stage, leaving delta_d "
            "uncomputable. With it ON (the default, ruling Q3) the incumbent is "
            "confirmed alongside the finalists on the same cells; under the D4 "
            "warm start that costs the confirm TOP-UP only, about 55 "
            "negotiations or 1.75 USD per run"
        ),
    )
    p.add_argument(
        "--warm-start",
        default=DEFAULT_WARM_START,
        choices=sorted(WARM_STARTS),
        help=(
            "debtor warm start. 'fixed-debtor-v2' (the DEFAULT) starts the "
            "search at the Step 1 opponent: deviation D4, ruled in COMMS_LOG "
            "2026-08-04 DESIGN ANSWER Q1, deliberately overriding Phase2 Part "
            "5b. 'uniform' is the superseded design text and remains available "
            "as an explicit override; note it makes the incumbent's confirm "
            "cells a whole new tier rather than a top-up"
        ),
    )

    # Optimiser sizing (defaults are the locked spec; overridable for tests).
    # E=30, Sobol 12 (deviation D1, 2026-08-03 design ruling 1).
    p.add_argument("--n-total-evaluations", "-E", type=int, default=30)
    p.add_argument("--n-initial-sobol", type=int, default=12)
    p.add_argument("--batch-size", type=int, default=4, help="q for qLogNEI")
    p.add_argument("--n-finalists", type=int, default=3)
    p.add_argument("--n-screen-scenarios", type=int, default=10)
    p.add_argument("--n-confirm-scenarios", type=int, default=25)
    p.add_argument("--screen-seeds", default="1,2")
    p.add_argument("--confirm-seeds", default="1,2,3")
    p.add_argument("--sobol-seed", type=int, default=20260904)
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
        help="default: PHASE_A_BUDGET_CAP env or 500 USD",
    )

    # Paths.
    p.add_argument(
        "--weights",
        default=None,
        help="weights JSON; default config/weights.json (the pre-registration artefact)",
    )
    p.add_argument("--out-dir", default="results")
    p.add_argument("--tag", default=None, help="run tag; default step2_<condition>_<seed>_<mode>")
    p.add_argument("--cache-dir", default=None, help="default <out-dir>/step2_cache")
    p.add_argument("--report", default=None, help="default <out-dir>/<tag>_report.json")

    # Examiner (real mode only).
    p.add_argument("--vertex-project", default=None, help="default GOOGLE_CLOUD_PROJECT")
    p.add_argument("--vertex-location", default=None, help="default GOOGLE_CLOUD_LOCATION or us-central1")
    p.add_argument("--examiner-ledger", default=None, help="default <out-dir>/spend_totals_google.json")
    return p


def _seeds(raw: str) -> tuple[int, ...]:
    return tuple(int(s) for s in raw.split(",") if s.strip())


# ---------------------------------------------------------------------------
# Shared guards, imported from the BO driver rather than duplicated
# ---------------------------------------------------------------------------

_SHARED_MODULE_NAME = "_step1_driver_shared"


def _load_bo_driver():
    """Import `scripts/run_step1_condition.py` by path.

    scripts/ is not a package, so this is an explicit path import: the same
    mechanism `run_baseline_condition.py` uses, including the `sys.modules`
    cache under one shared name, so the BO driver is executed at most once
    whichever caller imports it first. The budget arithmetic, the
    reward-coverage check, the orchestration base, the real backend and
    examiner builders and the ledger counter are deliberately not copied here:
    this driver best-responds against the wiring Step 1 tunes under, and a
    drifted copy would quietly stop meaning the same thing. The BO driver has
    no import-time side effects beyond its own imports.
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
_orch_base = _BO._orch_base
_build_real_backend = _BO._build_real_backend
_build_real_examiner = _BO._build_real_examiner
_count_negotiations = _BO._count_negotiations


def _frozen_creditor_permits_real_run(
    frozen_mode: Optional[str], allow_mock_frozen_creditor: bool
) -> bool:
    """False unless the frozen creditor is confirmed real or the operator has
    explicitly overridden that with --allow-mock-frozen-creditor.

    A missing/None mode is treated as mock, never silently as real: that is
    the hole this closes (frozen_mode None used to compare unequal to "mock"
    and so bypass the refusal entirely, even in real mode).
    """
    if allow_mock_frozen_creditor:
        return True
    return frozen_mode == "real"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv(_REPO / ".env")

    mode = "mock" if args.mock else "real"
    if args.tag is None:
        args.tag = f"step2_{args.condition}_{args.rng_seed}_{mode}"
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir) if args.cache_dir else out_dir / "step2_cache"
    checkpoint_path = out_dir / f"{args.tag}_bo_state.json"
    report_path = Path(args.report) if args.report else out_dir / f"{args.tag}_report.json"

    screen_seeds = _seeds(args.screen_seeds)
    confirm_seeds = _seeds(args.confirm_seeds)

    # --- The frozen creditor. ---
    try:
        frozen = load_frozen_creditor(args.frozen_creditor_report)
    except (FileNotFoundError, ValueError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    frozen_mode = frozen.provenance.get("mode")
    frozen_type = frozen.provenance.get("debtor_type")
    if frozen_type is not None and frozen_type != args.condition:
        print(
            f"REFUSED: the frozen creditor was tuned on debtor_type "
            f"{frozen_type!r} but --condition is {args.condition!r}. The "
            "best response must be computed against the creditor tuned for "
            "this condition."
        )
        return 2
    if not args.mock and not _frozen_creditor_permits_real_run(
        frozen_mode, args.allow_mock_frozen_creditor
    ):
        print(
            "REFUSED: the frozen creditor comes from a MOCK Step 1 report, or "
            "its mode could not be confirmed real "
            f"({args.frozen_creditor_report}, mode={frozen_mode!r}). "
            "Best-responding to a mock-tuned or unconfirmed policy with real "
            "money is almost certainly a mistake; pass "
            "--allow-mock-frozen-creditor if it is deliberate."
        )
        return 2

    # --- Plan: one fresh CRN schedule per run, from the per-type TRAIN pool. ---
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights_path = Path(args.weights) if args.weights else _REPO / "config" / "weights.json"
    weights = load_weights(weights_path)
    plan = build_tier_plan(
        debtor_type=args.condition,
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
    warm_start = warm_start_theta(args.warm_start)

    budget = negotiation_budget(
        n_evaluations=bo_config.n_total_evaluations,
        n_screen_cells=len(plan.screen_cells()),
        n_confirm_cells=len(plan.confirm_cells()),
        n_finalists=bo_config.n_finalists,
    )
    # The paired baseline is not free, but under ruling Q3 it is not a whole
    # extra tier either. Phase9 Section 3 fixes a fresh CRN schedule per run, so
    # Step 1's confirm cells cannot be reused across runs; what can be reused is
    # the incumbent's own screen records within this run, since under the D4
    # warm start it is evaluation 0 and the seed superset carries those cells
    # into its confirmation. Only the confirm top-up is new, 75 - 20 = 55.
    # Under `--warm-start uniform` the incumbent is never screened, so its whole
    # confirm tier is new and the forecast says so. It is counted here rather
    # than at the end because the cap check must see the true forecast.
    incumbent_reuses_screen_records = args.warm_start == INCUMBENT_WARM_START
    if not args.paired_baseline:
        baseline_negotiations = 0
    elif incumbent_reuses_screen_records:
        baseline_negotiations = max(
            len(plan.confirm_cells()) - len(plan.screen_cells()), 0
        )
    else:
        baseline_negotiations = len(plan.confirm_cells())
    budget["paired_baseline_negotiations"] = baseline_negotiations
    budget["paired_baseline_tier"] = "confirm" if args.paired_baseline else None
    budget["paired_baseline_reuses_screen_records"] = bool(
        args.paired_baseline and incumbent_reuses_screen_records
    )
    budget["total_negotiations"] += baseline_negotiations
    forecast_usd = budget["total_negotiations"] * UNIT_COST_FORECAST_USD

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
    # Unconditional, as in the baseline driver: a cap above the corrected
    # ceiling MUST be flagged wherever it came from, an explicit --phase-a-cap
    # included, since checking only the env and default paths let
    # --phase-a-cap 1000 through silently.
    phase_a_cap_warning = None
    if phase_a_cap > DEFAULT_PHASE_A_CAP_USD:
        # .env still carries PHASE_A_BUDGET_CAP=1000, the ceiling the
        # 2026-08-02 budget correction replaced. It silently overrides the 500
        # default, so it is reported rather than run under.
        phase_a_cap_warning = (
            f"WARNING: the Phase A cap in force is {phase_a_cap:.0f} USD, "
            f"above the {DEFAULT_PHASE_A_CAP_USD:.0f} USD ceiling that "
            f"replaced it on 2026-08-02. It came from {cap_source}. Pass "
            "--phase-a-cap 500 explicitly, as scripts/run_phase_a_bo_runs.sh does."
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
    print(f"STEP 2 BEST RESPONSE  [{mode.upper()}]  tag={args.tag}")
    print("=" * 72)
    print(f"  condition          : {args.condition}")
    print(f"  frozen creditor    : {args.frozen_creditor_report}")
    print(
        f"                       tag={frozen.provenance.get('tag')} "
        f"mode={frozen_mode} confirmed={frozen.provenance.get('winner_score')}"
    )
    print(f"  tuned side         : DEBTOR, {N_DEBTOR_PARAMS} logits over D1..D5 (opener D2 fixed)")
    print("  objective          : mean DEBTOR utility (maximised)")
    print(
        f"  warm start         : {args.warm_start}"
        + (" (deviation D4, ruling Q1)" if incumbent_reuses_screen_records else "")
    )
    print(f"  CRN rng_seed       : {args.rng_seed}  (fresh schedule per run)")
    print(f"  negotiator model   : {args.model if not args.mock else 'mock'}")
    print(f"  round cap          : {ROUND_CAP}")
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
        f"{budget['confirm_negotiations']} confirm top-up + "
        f"{budget['paired_baseline_negotiations']} paired baseline "
        "(incumbent forced into the CONFIRM stage, ruling Q3"
        + (
            "; screen records reused"
            if budget["paired_baseline_reuses_screen_records"]
            else ""
        )
        + ") = "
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
    if phase_a_cap_warning:
        print(phase_a_cap_warning)
        print("=" * 72)

    # --- Reward-coverage pre-flight. ---
    plan_scenarios = [scenarios_by_id[sid] for sid in plan.confirm_scenario_ids]
    unmapped = unmapped_reward_keys(plan_scenarios, weights)
    if unmapped:
        print("REWARD COVERAGE GAP: the weights table cannot score every scenario")
        for field, values in unmapped.items():
            print(f"  {field}: missing {values}")
        print(
            "  These fields are read on the breakdown/timeout path of BOTH the\n"
            "  creditor reward and the debtor utility, so a negotiation that\n"
            "  times out on one of these scenarios raises KeyError mid-run. This\n"
            "  is a DESIGN question (weight values and key names come from\n"
            "  Reward_and_Utility_D1_D3_D4.md); it must be answered before any\n"
            "  paid run."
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
    try:
        assert_checkpoint_is_debtor_dimensional(
            checkpoint_path,
            warm_start_name=args.warm_start,
            include_prior_point=bo_config.include_prior_point,
        )
    except SystemExit as exc:
        print(str(exc))
        return 2

    # --- Clients, examiner, backend. ---
    if args.mock:
        examiner = None  # the evaluator routes to the mock brief judge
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
        results = evaluate_debtor_policies_batched(
            thetas=thetas,
            frozen_creditor=frozen,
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
        # by the 2026-07-30 ruling 5). The per-candidate 20 percent guard lives
        # in the evaluator itself.
        run_rate = stats["violations"] / stats["cells"] if stats["cells"] else 0.0
        if _BO.violation_alarm_should_trip(stats["violations"], stats["cells"]):
            raise RuntimeError(
                f"run-level protocol-violation alarm: {stats['violations']} of "
                f"{stats['cells']} cells ({run_rate:.1%}) exceed the 2 percent "
                "threshold; halting the run for investigation"
            )
        return results

    def prefetch(thetas: list[list[float]], tier: str = "screen") -> None:
        """Generate a whole cohort of candidates in wide waves."""
        chunk = max(1, args.prefetch_chunk)
        for i in range(0, len(thetas), chunk):
            batched(thetas[i : i + chunk], tier)

    def screen_evaluator(theta: list[float]) -> float:
        return batched([list(theta)], "screen")[0].mean_debtor_utility

    # Every confirm-tier BREvalResult, kept so the incumbent's cells, cache
    # hits and hashes can be reported without re-evaluating it (which would
    # double-count its cells in `stats`).
    confirm_results: dict[tuple[float, ...], Any] = {}

    def confirm_evaluator(theta: list[float]) -> float:
        result_ = batched([list(theta)], "confirm")[0]
        confirm_results[tuple(result_.theta)] = result_
        return result_.mean_debtor_utility

    # --- Search, then confirm, in the 20-dimensional debtor space. ---
    started = time.time()
    incumbent_theta = (
        [float(v) for v in fixed_debtor_v2_theta()] if args.paired_baseline else None
    )
    with debtor_search_space(warm_start):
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

        # Confirmation never selects on the screen tier alone, and under ruling
        # Q3 the incumbent is confirmed alongside the finalists rather than in a
        # separate post-hoc stage. bo_loop.confirm_finalists already takes an
        # explicit candidate list, so the incumbent is simply appended to it and
        # the function is left untouched. Its argmax return values are discarded
        # on purpose: that argmax ranges over the incumbent, which is a baseline
        # and never a competitor, so `select_tuned_winner` re-derives the winner
        # over the tuned finalists alone.
        #
        # No try/except is needed. The incumbent's cells go through the same
        # `batched()` wrapper, prefetch waves and run-level alarm as any other
        # candidate, so a SpendCapExceeded or a ruling-5 trip propagates by
        # construction. A failure here loses no paid work: the search checkpoint
        # is on disk and every generated cell is cached, so --resume replays the
        # confirmation from cache at zero cost.
        confirm_candidates = [list(t) for t in result.finalists]
        n_tuned_finalists = len(confirm_candidates)
        if incumbent_theta is not None:
            confirm_candidates.append(list(incumbent_theta))
        prefetch(confirm_candidates, "confirm")
        _, all_confirm_scores, _ = confirm_finalists(
            confirm_candidates, confirm_evaluator
        )

    selection = select_tuned_winner(
        candidates=confirm_candidates,
        scores=all_confirm_scores,
        n_tuned=n_tuned_finalists,
        incumbent_index=(None if incumbent_theta is None else n_tuned_finalists),
    )
    best_theta = selection["winner_theta"]
    confirm_scores = selection["tuned_scores"]
    best_i = selection["winner_index"]
    print(f"confirm done: scores {[round(s, 4) for s in confirm_scores]}")

    # --- The paired baseline: u_d(pi_c*, pi_fixed) at confirm fidelity. ---
    baseline = None
    if incumbent_theta is not None:
        print(
            f"confirm baseline (incumbent, {INCUMBENT_WARM_START}): "
            f"{selection['incumbent_score']:.4f}"
        )
        baseline = _paired_baseline_block(
            incumbent_result=confirm_results[tuple(incumbent_theta)],
            winner_result=confirm_results[tuple(best_theta)],
            reused_screen_records=incumbent_reuses_screen_records,
            incumbent_is_also_a_finalist=any(
                list(t) == list(incumbent_theta)
                for t in confirm_candidates[:n_tuned_finalists]
            ),
        )
        if not baseline["paired_cells_identical"]:
            print(
                "WARNING: the incumbent and the winning finalist survived on "
                "DIFFERENT confirm cells (protocol-violation exclusions differ), "
                "so delta_d is a difference of means over non-identical cell "
                "sets. Report it with that caveat; do not present it as paired."
            )
        if selection["incumbent_outperformed_all_tuned"]:
            print("=" * 72)
            print(
                "RESULT: the INCUMBENT out-confirmed every tuned finalist "
                f"({selection['incumbent_score']:.4f} against the best tuned "
                f"{selection['winner_score']:.4f}), so delta_d is NEGATIVE. The "
                "incumbent is a baseline and is NOT selectable as the winner; "
                "the best TUNED finalist is designated. An incumbent that no "
                "tuned candidate beats is itself a result about the search, not "
                "an error."
            )
            print("=" * 72)

    # --- Report. ---
    ledger_path = out_dir / f"{args.tag}_cost_log.jsonl"
    n_paid_negotiations = _count_negotiations(ledger_path, run_id)
    total_cost = cost_logger.run_total_usd
    winner_utility = confirm_scores[best_i]
    report = {
        "tag": args.tag,
        "mode": mode,
        "step": "step2_best_response",
        "run_id": run_id,
        "wall_clock_s": round(time.time() - started, 1),
        "condition": args.condition,
        "debtor_type": args.condition,
        "tuned_side": "debtor",
        "n_search_dimensions": N_DEBTOR_PARAMS,
        "warm_start": args.warm_start,
        # D4 (DEVIATIONS.md): fixed-debtor-v2 is the default warm start and
        # deliberately overrides Phase2 Part 5b's uniform start.
        "warm_start_is_deviation_d4": args.warm_start == INCUMBENT_WARM_START,
        "rng_seed": args.rng_seed,
        "negotiator_model": args.model if not args.mock else "mock",
        "examiner_model": examiner_model_id,
        "round_cap": ROUND_CAP,
        "debtor_policy_version_tag": FIXED_DEBTOR_V2_VERSION,
        "weights_version": weights.weights_version,
        "frozen_creditor": {
            "theta": list(frozen.theta),
            "opener_probs": frozen.opener_as_list(),
            **frozen.provenance,
        },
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
            # Tuned finalists only. The incumbent was confirmed in the same
            # stage on the same cells, but it is a baseline: it is reported
            # under best_response.paired_baseline and can never be the winner.
            "scores": confirm_scores,
            "winner_index": best_i,
            "winner_theta": list(best_theta),
            "winner_score": winner_utility,
            "winner_is_tuned_finalist": True,
            "winner_cell_ids": [
                [sid, seed]
                for sid, seed in confirm_results[tuple(best_theta)].per_cell_ids
            ],
            "n_candidates_confirmed": len(confirm_candidates),
            "n_tuned_finalists": n_tuned_finalists,
            "incumbent_confirmed": incumbent_theta is not None,
            "incumbent_score": selection["incumbent_score"],
        },
        "best_response": {
            "br_debtor_utility": winner_utility,
            "paired_baseline": baseline,
            # delta_d = BR_d(pi_c*) - u_d(pi_c*, pi_fixed). Ruling Q3: both
            # sides are confirm-tier means over the same confirm cells of the
            # same run, so the screen optimism the confirm stage exists to
            # remove cannot enter the difference.
            "delta_d": (
                winner_utility - baseline["mean_debtor_utility"]
                if baseline is not None
                else None
            ),
            "delta_d_tier": "confirm" if baseline is not None else None,
            "incumbent_outperformed_all_tuned": selection[
                "incumbent_outperformed_all_tuned"
            ],
            # D4's cost, disclosed with the number: warm-starting at the
            # incumbent biases the search towards its neighbourhood, so delta_d
            # is a lower bound. search.scores is the curve a reader can judge
            # tightness from (a plateau is converged, still climbing is loose).
            "delta_d_is_a_lower_bound": True,
        },
    }
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["measured"], indent=2))
    print(json.dumps(report["best_response"], indent=2, default=str))
    print(f"report written: {report_path}")
    return 0


def select_tuned_winner(
    *,
    candidates: Sequence[Sequence[float]],
    scores: Sequence[float],
    n_tuned: int,
    incumbent_index: Optional[int] = None,
) -> dict:
    """Designate the run's winner over the TUNED finalists alone.

    Ruling Q3 forces the incumbent into the confirmation stage so that delta_d
    is a matched-fidelity difference, but the incumbent is a BASELINE and must
    never be selectable as the winner: it is not a product of the search, and
    designating it would silently turn a best-response run into a no-op.

    `candidates[:n_tuned]` are the tuned finalists in `BOResult.finalists`
    order, so the returned `winner_index` indexes straight back into that list
    and the report's `confirm.winner_index` keeps meaning what it always meant.
    Anything after `n_tuned` is a baseline. `bo_loop.confirm_finalists` scores
    the whole list and returns its own argmax over the whole list; that argmax
    is what this function exists to override, which is why the driver discards
    it.

    If the incumbent out-confirms every tuned finalist the best tuned finalist
    is still designated, `incumbent_outperformed_all_tuned` is set, and delta_d
    comes out NEGATIVE. That is a reportable result about the search, not an
    error, so nothing here raises on it.
    """
    if n_tuned < 1:
        raise ValueError(
            "select_tuned_winner: there must be at least one tuned finalist; "
            "the winner can never be the incumbent"
        )
    if len(candidates) != len(scores):
        raise ValueError(
            f"select_tuned_winner: {len(candidates)} candidates but "
            f"{len(scores)} scores"
        )
    if n_tuned > len(candidates):
        raise ValueError(
            f"select_tuned_winner: n_tuned={n_tuned} exceeds the "
            f"{len(candidates)} candidates confirmed"
        )
    if incumbent_index is not None and not (
        n_tuned <= incumbent_index < len(candidates)
    ):
        raise ValueError(
            f"select_tuned_winner: incumbent_index={incumbent_index} is not "
            f"outside the tuned block [0, {n_tuned}); the incumbent must never "
            "sit among the candidates the winner is chosen from"
        )
    tuned_scores = [float(s) for s in scores[:n_tuned]]
    winner_index = max(range(n_tuned), key=lambda i: tuned_scores[i])
    incumbent_score = (
        None if incumbent_index is None else float(scores[incumbent_index])
    )
    return {
        "winner_theta": [float(v) for v in candidates[winner_index]],
        "winner_index": winner_index,
        "winner_score": tuned_scores[winner_index],
        "tuned_scores": tuned_scores,
        "incumbent_score": incumbent_score,
        "incumbent_outperformed_all_tuned": (
            incumbent_score is not None
            and incumbent_score > tuned_scores[winner_index]
        ),
    }


def _paired_baseline_block(
    *,
    incumbent_result: Any,
    winner_result: Any,
    reused_screen_records: bool,
    incumbent_is_also_a_finalist: bool,
) -> dict:
    """The `paired_baseline` report block: u_d(pi_c*, pi_fixed) at CONFIRM tier.

    Both arguments are `BREvalResult`s produced inside the confirmation stage by
    the SAME `batched()` wrapper, so nothing is re-evaluated here and the
    incumbent's cells are already counted once in the run statistics.

    `cell_ids` is recorded in full, and checked against the winner's surviving
    cells, because ruling Q3's whole point is that delta_d is a difference over
    IDENTICAL cells at IDENTICAL fidelity. The two sets can only diverge if a
    protocol violation was excluded for one policy and not the other; that is
    rare, and it is flagged rather than silently absorbed into the number.
    """
    incumbent_cells = [
        [sid, seed] for sid, seed in incumbent_result.per_cell_ids
    ]
    winner_cells = [[sid, seed] for sid, seed in winner_result.per_cell_ids]
    return {
        "role": "incumbent_baseline_never_selectable_as_winner",
        "policy": INCUMBENT_WARM_START,
        "mean_debtor_utility": incumbent_result.mean_debtor_utility,
        "mean_creditor_reward": incumbent_result.mean_creditor_reward,
        "tier": incumbent_result.tier,
        "confirmed_alongside_finalists": True,
        "n_cells": incumbent_result.cells_evaluated,
        "cache_hits": incumbent_result.cache_hits,
        "n_violations_excluded": len(incumbent_result.excluded_violation_ids),
        "cell_ids": incumbent_cells,
        "paired_cells_identical": incumbent_cells == winner_cells,
        "reused_own_screen_records": reused_screen_records,
        "is_also_a_tuned_finalist": incumbent_is_also_a_finalist,
        "policy_hash": incumbent_result.policy_hash[:12],
        "config_hash": incumbent_result.config_hash[:12],
    }


if __name__ == "__main__":
    raise SystemExit(main())
