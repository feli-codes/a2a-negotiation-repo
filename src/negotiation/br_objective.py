"""Step 2 best-response objective: candidate debtor theta -> mean debtor utility.

Step 1 tuned the creditor against the fixed debtor. Step 2 reverses the roles:
the creditor is frozen at a Step 1 run winner (a 14-vector read from that run's
report JSON) and the debtor's 20-vector is searched, maximising the debtor's own
utility. This computes BR_d(pi_c*) and hence the debtor-side best-response gain
delta_d, the primary RQ4 quantity (docs/design/A2F6_Exploitability_Scope.md
Sections 1 and 2, rung 1).

Several pieces are shared with objective.py by import rather than by copy,
because drift would not raise: it would write the same negotiation under two
keys and pay for it twice.

- `TierPlan` and `build_tier_plan`: the same CRN machinery, tiers and per-type
  train pool. The schedule does not change when the tuned side changes.
- `_CandidateSetup`, `_examiner_model_id`, `_scenario_for` and
  `_attach_examiner_and_cache`, with identical semantics.
- `_score_from_cache`, which carries the protocol-violation exclusion path and
  the per-candidate 20 percent guard (2026-07-30 DESIGN ANSWER, ruling 5). It
  returns the surviving cell ids and the debtor mean is taken over exactly that
  set, so the two sides of a negotiation are never averaged over different
  cells. The cost is one extra cache read per surviving cell.

Direction. `reward.score(...).debtor` is a utility the debtor maximises:
`b_t * t + b_c * kappa * c` on settlement, `b_t * t_court - p_ccj` on breakdown.
It is returned unnegated and bo_loop maximises, so higher-is-better flows
through unchanged.

Cache identity. `policy_hash` is built by `hashing.policy_hash` exactly as
objective.py builds it: `creditor_logits + debtor_logits`, the fragment set
version, and the creditor opener. Here the frozen creditor theta supplies the
creditor logits and the opener and the candidate supplies the debtor logits,
with no change to hash composition. `config_hash` is likewise unchanged in
composition; see `DEBTOR_POLICY_VERSION_NOTE` for the value passed for
`debtor_policy_version`, confirmed by the design layer on 2026-08-04.

The paired baseline is what that cache identity holds open. Under COMMS_LOG
2026-08-04 DESIGN ANSWER ruling Q3 the incumbent (the fixed-debtor-v2
pre-image, evaluation 0 of the search under deviation D4) is confirmed as an
extra candidate in the same confirmation stage as the finalists, on the same
cells, so delta_d is a within-run difference at matched fidelity. The reuse
that funds it is within a run: the incumbent's screen records are already paid
and the seed-superset design carries them into its confirmation, leaving only
the top-up. Reuse across steps is opportunistic on top of that, since a Step 2
evaluation at the fixed-v2 debtor reproduces Step 1's cache keys byte for byte.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Sequence

from .batch_exec import BatchExecutor, NegotiationCell
from .cache import NegotiationCache
from .config import Weights, with_w_rel
from .debtor_encoding import N_PARAMS as N_DEBTOR_PARAMS
from .debtor_encoding import theta_in_box as _debtor_theta_in_box
from .debtor_encoding import unpack_to_logits as _debtor_theta_to_logits
from .encoding import N_PARAMS as N_CREDITOR_PARAMS
from .encoding import theta_in_box as _creditor_theta_in_box
from .encoding import unpack_to_logits_and_opener
from .hashing import config_hash as _config_hash
from .hashing import policy_hash as _policy_hash
from .llm_client import LLMClient
from .objective import (  # shared internals: see the module docstring
    TierPlan,
    _attach_examiner_and_cache,
    _CandidateSetup,
    _examiner_model_id,
    _scenario_for,
    _score_from_cache,
)
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import FIXED_DEBTOR_V2_VERSION
from .reward import score as _score_reward
from .schemas import CachedRecord, Resolution


# ---------------------------------------------------------------------------
# Settled design note, kept next to the code it governs
# ---------------------------------------------------------------------------

#: `config_hash` carries a `debtor_policy_version` field, which Step 1 pins to
#: "fixed-debtor-v2". In Step 2 the debtor is no longer that fixed policy, and
#: the 2026-08-04 DESIGN ANSWER (Q2) ruled that the tag nonetheless stays
#: "fixed-debtor-v2": the debtor's parameters already live in `policy_hash`, so
#: the tag adds no identity, whereas changing it would move every Step 2 record
#: into a fresh config namespace and re-pay cells already bought. For the
#: write-up the field means the fixed opponent the environment was built
#: around, not the debtor actually playing.
DEBTOR_POLICY_VERSION_NOTE = (
    "Step 2 records are written with debtor_policy_version="
    f"{FIXED_DEBTOR_V2_VERSION!r} (COMMS_LOG 2026-08-04 DESIGN ANSWER, Q2); the "
    "tuned debtor's identity is carried by policy_hash (the debtor logits), and "
    "the tag names the fixed opponent the environment was built around, not the "
    "debtor actually playing."
)


# ---------------------------------------------------------------------------
# The frozen creditor
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FrozenCreditor:
    """The Step 1 winner, held fixed for the whole Step 2 run.

    `theta` is the 14-vector as recorded in the Step 1 report; `logits` and
    `opener_probs` are its unpacked form and are what reach the orchestrator
    and the policy hash.
    """

    theta: tuple[float, ...]
    logits: tuple[tuple[float, ...], ...]
    opener_probs: tuple[float, ...]
    provenance: dict = field(default_factory=dict)

    def logits_as_lists(self) -> list[list[float]]:
        return [list(row) for row in self.logits]

    def opener_as_list(self) -> list[float]:
        return list(self.opener_probs)


def frozen_creditor_from_theta(
    theta: Sequence[float], *, provenance: Optional[dict] = None
) -> FrozenCreditor:
    """Validate a 14-vector creditor theta and unpack it once."""
    values = [float(t) for t in theta]
    if len(values) != N_CREDITOR_PARAMS:
        raise ValueError(
            "frozen_creditor_from_theta: expected a "
            f"{N_CREDITOR_PARAMS}-dimensional creditor theta, got {len(values)}"
        )
    # A tolerance is required: `optimize_acqf` returns candidates on the box
    # boundary and the JSON round-trip can land a hair outside.
    if not _creditor_theta_in_box(values, tol=1e-6):
        raise ValueError(
            "frozen_creditor_from_theta: the frozen creditor theta escapes the "
            f"design box [-4, +4]: {values}"
        )
    logits, opener = unpack_to_logits_and_opener(values)
    return FrozenCreditor(
        theta=tuple(values),
        logits=tuple(tuple(row) for row in logits),
        opener_probs=tuple(opener),
        provenance=dict(provenance or {}),
    )


def load_frozen_creditor(report_path: str | Path) -> FrozenCreditor:
    """Read the winner theta out of a Step 1 condition report JSON.

    The Step 1 driver writes `confirm.winner_theta`, the confirm-tier argmax
    rather than the screen-tier one, and that is the policy the run designates.
    It is the only field read for the policy itself; everything else is carried
    through as provenance so the Step 2 report records which run it is
    best-responding to.
    """
    path = Path(report_path)
    if not path.exists():
        raise FileNotFoundError(
            f"load_frozen_creditor: no such Step 1 report: {path}"
        )
    report = json.loads(path.read_text())
    confirm = report.get("confirm")
    if not isinstance(confirm, dict) or "winner_theta" not in confirm:
        raise ValueError(
            f"load_frozen_creditor: {path} has no confirm.winner_theta; it does "
            "not look like a Step 1 condition report"
        )
    if not isinstance(report.get("bo_config"), dict):
        raise ValueError(
            f"load_frozen_creditor: {path} has no bo_config block, so it does "
            "not look like a Step 1 BO condition report. DESIGN designates the "
            "BO median run as the frozen creditor (COMMS_LOG 2026-08-03 ruling "
            "2), never a CMA-ES/random baseline run; a baseline report carries "
            f"an optimiser_config block instead. Found top-level keys: "
            f"{sorted(report.keys())}"
        )
    if "mode" not in report:
        raise ValueError(
            f'load_frozen_creditor: {path} has no "mode" field, so real vs '
            "mock cannot be told apart; refusing rather than treating an "
            "unconfirmed report as either"
        )
    provenance = {
        "report_path": str(path),
        "tag": report.get("tag"),
        "mode": report.get("mode"),
        "run_id": report.get("run_id"),
        "debtor_type": report.get("debtor_type"),
        "rng_seed": report.get("rng_seed"),
        "sobol_seed": (report.get("bo_config") or {}).get("sobol_seed"),
        "negotiator_model": report.get("negotiator_model"),
        "examiner_model": report.get("examiner_model"),
        "round_cap": report.get("round_cap"),
        "weights_version": report.get("weights_version"),
        "debtor_policy_version": report.get("debtor_policy_version"),
        "winner_index": confirm.get("winner_index"),
        "winner_score": confirm.get("winner_score"),
    }
    return frozen_creditor_from_theta(
        confirm["winner_theta"], provenance=provenance
    )


# ---------------------------------------------------------------------------
# The frozen debtor (Phase B step 4: NashConv creditor best response)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FrozenDebtor:
    """A Step 2 best-response winner, held fixed for a whole NashConv run.

    The mirror of `FrozenCreditor`. Phase B step 4 (PREREGISTRATION_PHASE_B.md
    section 3.4 as corrected by Amendment 3) tunes a creditor against the
    best-responding debtor of a condition, so the debtor's 20-vector is frozen
    and its unpacked logits reach the orchestrator and the policy hash through
    `objective.evaluate_policies_batched(frozen_debtor=...)`.

    There are no opener parameters, the debtor opener being the fixed D2
    constant (Phase9 Section 2.3), so `theta` and `logits` are the whole policy.
    """

    theta: tuple[float, ...]
    logits: tuple[tuple[float, ...], ...]
    provenance: dict = field(default_factory=dict)

    def logits_as_lists(self) -> list[list[float]]:
        return [list(row) for row in self.logits]


def frozen_debtor_from_theta(
    theta: Sequence[float], *, provenance: Optional[dict] = None
) -> FrozenDebtor:
    """Validate a 20-vector debtor theta and unpack it once."""
    values = [float(t) for t in theta]
    if len(values) != N_DEBTOR_PARAMS:
        raise ValueError(
            "frozen_debtor_from_theta: expected a "
            f"{N_DEBTOR_PARAMS}-dimensional debtor theta, got {len(values)}"
        )
    # Same tolerance rationale as the frozen creditor.
    if not _debtor_theta_in_box(values, tol=1e-6):
        raise ValueError(
            "frozen_debtor_from_theta: the frozen debtor theta escapes the "
            f"design box [-4, +4]: {values}"
        )
    logits = _debtor_theta_to_logits(values)
    return FrozenDebtor(
        theta=tuple(values),
        logits=tuple(tuple(row) for row in logits),
        provenance=dict(provenance or {}),
    )


def load_frozen_debtor(report_path: str | Path) -> FrozenDebtor:
    """Read the winner theta out of a Step 2 condition report JSON.

    The Step 2 driver writes `confirm.winner_theta`, the confirm-tier argmax
    over the tuned finalists, the incumbent baseline never being selectable, so
    that field is the best-responding debtor the run designates. Everything
    else is carried through as provenance, including which frozen creditor the
    debtor best-responded to, so the NashConv report can state the full P1
    profile it is searching against.
    """
    path = Path(report_path)
    if not path.exists():
        raise FileNotFoundError(
            f"load_frozen_debtor: no such Step 2 report: {path}"
        )
    report = json.loads(path.read_text())
    if report.get("step") != "step2_best_response":
        raise ValueError(
            f"load_frozen_debtor: {path} is not a Step 2 best-response report "
            f"(step={report.get('step')!r}). The frozen debtor is a tuned "
            "best-responding DEBTOR; a Step 1 or baseline report holds a "
            "14-dimensional CREDITOR and cannot supply one."
        )
    confirm = report.get("confirm")
    if not isinstance(confirm, dict) or "winner_theta" not in confirm:
        raise ValueError(
            f"load_frozen_debtor: {path} has no confirm.winner_theta; it does "
            "not look like a completed Step 2 condition report"
        )
    if "mode" not in report:
        raise ValueError(
            f'load_frozen_debtor: {path} has no "mode" field, so real vs '
            "mock cannot be told apart; refusing rather than treating an "
            "unconfirmed report as either"
        )
    frozen_creditor = report.get("frozen_creditor") or {}
    provenance = {
        "report_path": str(path),
        "tag": report.get("tag"),
        "mode": report.get("mode"),
        "run_id": report.get("run_id"),
        "condition": report.get("condition") or report.get("debtor_type"),
        "rng_seed": report.get("rng_seed"),
        "sobol_seed": (report.get("bo_config") or {}).get("sobol_seed"),
        "warm_start": report.get("warm_start"),
        "negotiator_model": report.get("negotiator_model"),
        "examiner_model": report.get("examiner_model"),
        "round_cap": report.get("round_cap"),
        "weights_version": report.get("weights_version"),
        "debtor_policy_version_tag": report.get("debtor_policy_version_tag"),
        "winner_index": confirm.get("winner_index"),
        # The Step 2 winner score is the best-response debtor utility, not a
        # creditor reward, and is named accordingly so no report mixes the two.
        "winner_debtor_utility": confirm.get("winner_score"),
        # The creditor this debtor best-responded to: the other half of P1.
        "best_responded_to_report": frozen_creditor.get("report_path"),
        "best_responded_to_tag": frozen_creditor.get("tag"),
        # The recorded theta of that creditor, kept so a consumer loading the
        # incumbent pi_c_star from the Step 1 report can check that the report
        # on disk still designates the same policy this debtor best-responded
        # to (2026-08-22 DESIGN ANSWER, option (b)).
        "best_responded_to_theta": frozen_creditor.get("theta"),
    }
    return frozen_debtor_from_theta(
        confirm["winner_theta"], provenance=provenance
    )


def frozen_debtor_policy_hash(
    frozen_debtor: FrozenDebtor, fragment_set_version: str
) -> str:
    """The frozen debtor's own policy hash, for reporting and cache-key audit.

    Built by `hashing.policy_hash` over the debtor logits alone, with no opener
    since the debtor opener is the fixed D2 constant. This is an identity for
    the report, not a cache key: cached records are keyed by the combined
    creditor-plus-debtor `policy_hash` that `objective._candidate_setup` builds,
    into which these same logits flow, so recording this hash pins which
    opponent every cell of the run was played against.
    """
    return _policy_hash(
        frozen_debtor.logits_as_lists(), fragment_set_version, opener=None
    )


# ---------------------------------------------------------------------------
# Result payload
# ---------------------------------------------------------------------------

@dataclass
class BREvalResult:
    """One tier of one candidate debtor policy, against the frozen creditor.

    `mean_debtor_utility` is the objective and is maximised.
    `mean_creditor_reward` comes free from the same cached records and is kept
    because the exploitability strand reports both sides of the profile; it is
    not optimised here.

    Protocol-violation records are excluded from both means and from
    `per_cell_ids` over the same cell set, since both derive from one
    `objective._score_from_cache` call.
    """

    theta: list[float]
    tier: str
    debtor_type: str
    mean_debtor_utility: float
    mean_creditor_reward: float
    per_cell_debtor_utilities: list[float]
    per_cell_creditor_rewards: list[float]
    per_cell_ids: list[tuple[str, int]]
    cache_hits: int
    cells_evaluated: int
    policy_hash: str
    config_hash: str
    frozen_creditor_theta: list[float]
    excluded_violation_ids: list[tuple[str, int]] = field(default_factory=list)

    @property
    def violation_rate(self) -> float:
        return (
            len(self.excluded_violation_ids) / self.cells_evaluated
            if self.cells_evaluated
            else 0.0
        )

    def to_dict(self) -> dict:
        return {
            "tier": self.tier,
            "debtor_type": self.debtor_type,
            "mean_debtor_utility": self.mean_debtor_utility,
            "mean_creditor_reward": self.mean_creditor_reward,
            "n_cells": self.cells_evaluated,
            "cache_hits": self.cache_hits,
            "new_cells": self.cells_evaluated - self.cache_hits,
            "n_violations_excluded": len(self.excluded_violation_ids),
            "violation_rate": self.violation_rate,
            "policy_hash": self.policy_hash[:12],
            "config_hash": self.config_hash[:12],
        }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def evaluate_debtor_policy(
    *,
    theta: Sequence[float],
    frozen_creditor: FrozenCreditor,
    tier: Literal["screen", "confirm"],
    plan: TierPlan,
    scenarios_by_id: dict[str, dict],
    weights: Weights,
    cache: NegotiationCache,
    orch_config_base: OrchestrationConfig,
    creditor_client_factory: Callable[[], LLMClient],
    debtor_client_factory: Callable[[], LLMClient],
    examiner: Optional[Any] = None,
    w_rel: Optional[float] = None,
    cost_logger: Optional[Any] = None,
    require_real: bool = False,
) -> BREvalResult:
    """Score one candidate debtor theta at one fidelity tier, synchronously.

    The sequential probe and development path, mirroring
    `objective.evaluate_policy`. Every real tuning call goes through
    `evaluate_debtor_policies_batched` instead.

    `w_rel` affects only the creditor side of the report: the debtor utility
    carries no relationship term (docs/design/Reward_and_Utility_D1_D3_D4.md
    Section 4), so the objective is invariant to it. The examiner is still run
    and attached to every record, so the records stay re-scorable at any w_rel.
    """
    probe_creditor = creditor_client_factory()
    is_mock = bool(getattr(probe_creditor, "is_mock", False))
    del probe_creditor

    examiner_model_id = _examiner_model_id(
        examiner, is_mock=is_mock, caller="evaluate_debtor_policy"
    )
    setup = br_candidate_setup(
        debtor_theta=theta,
        frozen_creditor=frozen_creditor,
        orch_config_base=orch_config_base,
        examiner_model_id=examiner_model_id,
        is_mock=is_mock,
    )

    if w_rel is None:
        w_rel = weights.creditor.w_rel_central

    require = require_real or (not is_mock)
    cells = plan.cells_for(tier)
    hits = 0

    for scenario_id, seed in cells:
        scenario = _scenario_for(
            scenarios_by_id, scenario_id, caller="evaluate_debtor_policy"
        )
        record = cache.read(
            setup.config_hash, setup.policy_hash, scenario_id, seed,
            require_real=require,
        )
        if record is None:
            record = run_negotiation(
                scenario=scenario,
                seed=seed,
                creditor_client=creditor_client_factory(),
                debtor_client=debtor_client_factory(),
                creditor_logits=setup.creditor_logits,
                debtor_logits=setup.debtor_logits,
                config=setup.config,
                cost_logger=cost_logger,
                negotiation_id=br_negotiation_id(plan, setup, scenario_id, seed),
            )
            _attach_examiner_and_cache(record, examiner=examiner, cache=cache)
        else:
            hits += 1

    return _score_debtor_from_cache(
        theta=theta,
        frozen_creditor=frozen_creditor,
        tier=tier,
        plan=plan,
        cells=cells,
        cache=cache,
        weights=weights,
        w_rel=w_rel,
        setup=setup,
        cache_hits=hits,
        require_real=require,
        caller="evaluate_debtor_policy",
    )


def evaluate_debtor_policies_batched(
    *,
    thetas: Sequence[Sequence[float]],
    frozen_creditor: FrozenCreditor,
    tier: Literal["screen", "confirm"],
    plan: TierPlan,
    scenarios_by_id: dict[str, dict],
    weights: Weights,
    cache: NegotiationCache,
    orch_config_base: OrchestrationConfig,
    backend: Any,
    examiner: Optional[Any] = None,
    w_rel: Optional[float] = None,
    max_concurrent: Optional[int] = None,
    require_real: bool = False,
) -> list[BREvalResult]:
    """Score one or more candidate debtor thetas at one tier via the batch API.

    The Step 2 tuning-loop entry point, structurally identical to
    `objective.evaluate_policies_batched`: cache hits are consumed before
    anything is batched, duplicate candidates share one generation, a partial
    cohort is refused rather than averaged over survivors, and the examiner
    stays outside the Anthropic batch. Results are returned in the order of
    `thetas`.
    """
    if not thetas:
        return []
    is_mock = bool(getattr(backend, "is_mock", False))
    examiner_model_id = _examiner_model_id(
        examiner, is_mock=is_mock, caller="evaluate_debtor_policies_batched"
    )
    if w_rel is None:
        w_rel = weights.creditor.w_rel_central

    setups = [
        br_candidate_setup(
            debtor_theta=theta,
            frozen_creditor=frozen_creditor,
            orch_config_base=orch_config_base,
            examiner_model_id=examiner_model_id,
            is_mock=is_mock,
        )
        for theta in thetas
    ]
    require = require_real or (not is_mock)
    cells = plan.cells_for(tier)

    # --- Pass 1: consume cache hits, collect the misses to generate. ---
    hits = [0] * len(setups)
    to_generate: dict[str, NegotiationCell] = {}
    for candidate_index, setup in enumerate(setups):
        for scenario_id, seed in cells:
            scenario = _scenario_for(
                scenarios_by_id, scenario_id, caller="evaluate_debtor_policies_batched"
            )
            if cache.exists(setup.config_hash, setup.policy_hash, scenario_id, seed):
                # read(), unlike exists(), enforces the mock-contamination
                # refusal, so a real run must still open the record.
                record = cache.read(
                    setup.config_hash,
                    setup.policy_hash,
                    scenario_id,
                    seed,
                    require_real=require,
                )
                if record is not None:
                    hits[candidate_index] += 1
                    continue
            key = f"{setup.config_hash[:8]}|{setup.policy_hash[:16]}|{scenario_id}|s{seed}"
            if key in to_generate:
                continue
            to_generate[key] = NegotiationCell(
                key=key,
                scenario=scenario,
                seed=seed,
                creditor_logits=setup.creditor_logits,
                debtor_logits=setup.debtor_logits,
                config=setup.config,
                negotiation_id=br_negotiation_id(plan, setup, scenario_id, seed),
            )

    # --- Pass 2: generate the misses in waves. ---
    if to_generate:

        def _on_complete(key: str, record: CachedRecord) -> None:
            del key  # the record carries its own cache identity
            _attach_examiner_and_cache(record, examiner=examiner, cache=cache)

        executor = BatchExecutor(
            backend=backend,
            max_concurrent=max_concurrent,
            on_complete=_on_complete,
        )
        result = executor.run(list(to_generate.values()))
        if result.failures:
            first_key, first_exc = sorted(result.failures.items())[0]
            raise RuntimeError(
                "evaluate_debtor_policies_batched: "
                f"{len(result.failures)} of {len(to_generate)} negotiations failed "
                "and the tier cannot be scored on a partial cohort (averaging "
                "over the survivors would silently change the estimator). First "
                f"failure, cell {first_key}: {first_exc!r}"
            ) from first_exc

    # --- Pass 3: score every candidate from the cache. ---
    return [
        _score_debtor_from_cache(
            theta=theta,
            frozen_creditor=frozen_creditor,
            tier=tier,
            plan=plan,
            cells=cells,
            cache=cache,
            weights=weights,
            w_rel=w_rel,
            setup=setup,
            cache_hits=hit_count,
            require_real=require,
            caller="evaluate_debtor_policies_batched",
        )
        for theta, setup, hit_count in zip(thetas, setups, hits)
    ]


# ---------------------------------------------------------------------------
# Shared internals
# ---------------------------------------------------------------------------

def br_candidate_setup(
    *,
    debtor_theta: Sequence[float],
    frozen_creditor: FrozenCreditor,
    orch_config_base: OrchestrationConfig,
    examiner_model_id: str,
    is_mock: bool,
) -> _CandidateSetup:
    """Everything derived from one candidate debtor theta that fixes its cache
    identity, as a plain `objective._CandidateSetup`.

    Mirrors `objective._candidate_setup` with the roles swapped: the creditor
    logits and opener come from the frozen Step 1 winner rather than the
    candidate, and the debtor logits from the candidate rather than
    `fixed_debtor_v2_logits()`. Everything else, the hash calls included, is
    the same construction byte for byte, so a Step 2 record whose creditor and
    debtor both match a Step 1 record lands on the identical cache key and is
    reused rather than re-paid.
    """
    values = [float(t) for t in debtor_theta]
    if len(values) != N_DEBTOR_PARAMS:
        raise ValueError(
            "br_candidate_setup: expected a "
            f"{N_DEBTOR_PARAMS}-dimensional debtor theta, got {len(values)}"
        )
    if not _debtor_theta_in_box(values, tol=1e-6):
        raise ValueError(
            f"br_candidate_setup: debtor theta escapes the design box: {values}"
        )
    debtor_logits = _debtor_theta_to_logits(values)
    creditor_logits = frozen_creditor.logits_as_lists()
    opener_probs = frozen_creditor.opener_as_list()

    cfg = OrchestrationConfig(
        max_rounds=orch_config_base.max_rounds,
        examiner_enabled=False,
        fragment_set_version=orch_config_base.fragment_set_version,
        negotiator_model_id=orch_config_base.negotiator_model_id,
        examiner_model_id=examiner_model_id,
        reasoning_mode=orch_config_base.reasoning_mode,
        prompt_versions=dict(orch_config_base.prompt_versions),
        # See DEBTOR_POLICY_VERSION_NOTE: the tuned debtor's identity is in
        # policy_hash; this tag names the debtor family and is held so the
        # Step 1 paired-baseline cells stay reachable.
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
        creditor_initial_prior=list(opener_probs),
    )
    ph = _policy_hash(
        creditor_logits + debtor_logits,
        cfg.fragment_set_version,
        opener=list(opener_probs),
    )
    ch = _config_hash(
        negotiator_model_id=cfg.negotiator_model_id,
        examiner_model_id=cfg.examiner_model_id,
        prompt_versions=cfg.prompt_versions,
        round_limit=cfg.max_rounds,
        reasoning_mode=cfg.reasoning_mode,
        debtor_policy_version=cfg.debtor_policy_version,
        client_kind="mock" if is_mock else "real",
    )
    return _CandidateSetup(
        creditor_logits=creditor_logits,
        debtor_logits=debtor_logits,
        opener_probs=list(opener_probs),
        config=cfg,
        policy_hash=ph,
        config_hash=ch,
    )


def br_negotiation_id(
    plan: TierPlan, setup: _CandidateSetup, scenario_id: str, seed: int
) -> str:
    """Cost-attribution id, unique per (candidate, scenario, seed).

    The "br-" prefix separates Step 2 spend from Step 1's "bo-" in the cost
    ledger, and the policy hash keeps the per-negotiation unit cost honest,
    since a Step 2 run scores the same cell under every candidate debtor.
    """
    return f"br-{plan.debtor_type}-{setup.policy_hash[:8]}-{scenario_id}-seed{seed}"


def _score_debtor_from_cache(
    *,
    theta: Sequence[float],
    frozen_creditor: FrozenCreditor,
    tier: str,
    plan: TierPlan,
    cells: Sequence[tuple[str, int]],
    cache: NegotiationCache,
    weights: Weights,
    w_rel: float,
    setup: _CandidateSetup,
    cache_hits: int,
    require_real: bool,
    caller: str,
) -> BREvalResult:
    """Reduce one candidate's cell block to a BREvalResult, reading the cache.

    The exclusion path and the 20 percent per-candidate guard are not
    re-implemented: `objective._score_from_cache` runs first, exactly as for
    Step 1, raising `CandidateViolationRateExceeded` on the same condition and
    returning the surviving cell ids. The debtor mean is taken over those same
    cells, so the guard applies identically to both sides and there is one
    implementation of the rule.
    """
    creditor_result = _score_from_cache(
        theta=theta,
        tier=tier,
        plan=plan,
        cells=cells,
        cache=cache,
        weights=weights,
        w_rel=w_rel,
        setup=setup,
        cache_hits=cache_hits,
        require_real=require_real,
        caller=caller,
    )

    scoring_weights = with_w_rel(weights, w_rel)
    debtor_utilities: list[float] = []
    for scenario_id, seed in creditor_result.per_cell_ids:
        record = cache.read(
            setup.config_hash,
            setup.policy_hash,
            scenario_id,
            seed,
            require_real=require_real,
        )
        if record is None:  # pragma: no cover - _score_from_cache just read it
            raise RuntimeError(
                f"{caller}: cell ({scenario_id}, seed {seed}) vanished from the "
                "cache between the creditor and debtor passes"
            )
        if record.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION:
            # pragma: no cover - excluded upstream; asserts that the two passes
            # agree on the surviving set.
            raise RuntimeError(
                f"{caller}: cell ({scenario_id}, seed {seed}) is a protocol "
                "violation but survived the exclusion pass"
            )
        debtor_utilities.append(_score_reward(record, scoring_weights).debtor)

    return BREvalResult(
        theta=[float(t) for t in theta],
        tier=tier,
        debtor_type=plan.debtor_type,
        mean_debtor_utility=sum(debtor_utilities) / len(debtor_utilities),
        mean_creditor_reward=creditor_result.mean_creditor_reward,
        per_cell_debtor_utilities=debtor_utilities,
        per_cell_creditor_rewards=list(creditor_result.per_cell_rewards),
        per_cell_ids=list(creditor_result.per_cell_ids),
        cache_hits=creditor_result.cache_hits,
        cells_evaluated=creditor_result.cells_evaluated,
        policy_hash=creditor_result.policy_hash,
        config_hash=creditor_result.config_hash,
        frozen_creditor_theta=list(frozen_creditor.theta),
        excluded_violation_ids=list(creditor_result.excluded_violation_ids),
    )


__all__ = [
    "DEBTOR_POLICY_VERSION_NOTE",
    "FrozenCreditor",
    "frozen_creditor_from_theta",
    "load_frozen_creditor",
    "FrozenDebtor",
    "frozen_debtor_from_theta",
    "load_frozen_debtor",
    "frozen_debtor_policy_hash",
    "BREvalResult",
    "evaluate_debtor_policy",
    "evaluate_debtor_policies_batched",
    "br_candidate_setup",
    "br_negotiation_id",
]
