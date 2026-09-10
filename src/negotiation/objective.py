"""BO objective evaluator: candidate theta -> mean creditor reward.

The inner-loop objective is the full creditor reward at the pinned central
`w_rel`, with the examiner in the loop on every negotiation, settled or not
(2026-07-29 reward correction). Each cell (scenario, seed) is a cached
negotiation record and cache hits are never re-billed. The examiner score is
attached to the record before it is written, so re-scoring at another w_rel is
free afterwards.

Fidelity tiers, per docs/design/F2F3F4_Optimiser_Mechanics.md Section 2 and
the 2026-07-29 DESIGN ANSWER on tier pools: screen (F1) is 10 scenarios x 2
seeds, confirm (F2) is 25 scenarios x 3 seeds. The screen scenario set and
seed block are subsets of the confirm ones, so a candidate screened at F1
reuses those records at F2 and only the top-up is newly paid.

Common random numbers: within one tuning run the (scenario, seed) schedule is
fixed across every candidate, so all pairwise comparisons are paired and the
variance of differences collapses. Each independent run draws a fresh
schedule. Both tiers draw from the per-type train pool only.

Two entry points share one set of semantics. `evaluate_policy` scores one
candidate cell by cell and synchronously: it is the probe, development and
immediate-API path. `evaluate_policies_batched` scores one or more candidates
through the wave-wise Batch API executor (batch_exec.py), which every real
tuning call must use. Everything reaching the cache or the score is shared
between them (`_candidate_setup`, `_attach_examiner_and_cache`,
`_score_from_cache`), so for the same inputs a batched evaluation produces
byte-identical cached records and identical scores.

The opponent. By default the debtor side of every cell is `fixed-debtor-v2`,
as in all of Step 1. The Phase B step 4 NashConv driver
(scripts/run_nashconv_creditor_br.py) instead passes a frozen best-responding
debtor, a Step 2 winner, per PREREGISTRATION_PHASE_B.md section 3.4 as
corrected by Amendment 3. Its logits enter `policy_hash` exactly as the fixed
debtor's do, so a frozen-debtor cell and a fixed-debtor cell cannot share a
cache key unless the two debtor policies are numerically identical, in which
case they are the same negotiation. `config_hash` keeps
`debtor_policy_version="fixed-debtor-v2"` in both cases per the COMMS_LOG
2026-08-04 DESIGN ANSWER Q2 ruling: the tag names the debtor family the
environment was built around, and the parameters actually playing live in
`policy_hash`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional, Sequence

from .batch_exec import BatchExecutor, NegotiationCell
from .cache import NegotiationCache
from .config import Weights, with_w_rel
from .encoding import unpack_to_logits_and_opener
from .examiner import score_transcript_mock_brief
from .hashing import config_hash as _config_hash
from .hashing import policy_hash as _policy_hash
from .llm_client import LLMClient
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import FIXED_DEBTOR_V2_VERSION, fixed_debtor_v2_logits
from .reward import score as _score_reward
from .schemas import CachedRecord, ExaminerScore, Resolution


# ---------------------------------------------------------------------------
# Cell schedule (CRN)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TierPlan:
    """One tuning run's fixed (scenario, seed) schedule for a single debtor type.

    Fixed across every candidate policy and every optimiser within the run, and
    fresh per run. `screen_*` is always a subset of `confirm_*`, so a candidate
    screened at F1 reuses those records unchanged at F2 and only the top-up is
    newly generated.
    """

    debtor_type: str
    screen_scenario_ids: tuple[str, ...]
    confirm_scenario_ids: tuple[str, ...]
    screen_seeds: tuple[int, ...]
    confirm_seeds: tuple[int, ...]

    def __post_init__(self) -> None:
        s_scen = set(self.screen_scenario_ids)
        c_scen = set(self.confirm_scenario_ids)
        if not s_scen <= c_scen:
            raise ValueError(
                "TierPlan: screen scenarios must be a subset of confirm scenarios"
            )
        s_seed = set(self.screen_seeds)
        c_seed = set(self.confirm_seeds)
        if not s_seed <= c_seed:
            raise ValueError(
                "TierPlan: screen seeds must be a subset of confirm seeds"
            )

    def screen_cells(self) -> list[tuple[str, int]]:
        return [(sid, s) for sid in self.screen_scenario_ids for s in self.screen_seeds]

    def confirm_cells(self) -> list[tuple[str, int]]:
        return [
            (sid, s) for sid in self.confirm_scenario_ids for s in self.confirm_seeds
        ]

    def cells_for(self, tier: str) -> list[tuple[str, int]]:
        if tier == "screen":
            return self.screen_cells()
        if tier == "confirm":
            return self.confirm_cells()
        raise ValueError(f"TierPlan: unknown tier {tier!r}")


def build_tier_plan(
    *,
    debtor_type: str,
    train_pool: Sequence[dict],
    rng_seed: int,
    n_screen_scenarios: int = 10,
    n_confirm_scenarios: int = 25,
    screen_seeds: Sequence[int] = (1, 2),
    confirm_seeds: Sequence[int] = (1, 2, 3),
) -> TierPlan:
    """Draw one run's CRN schedule from the per-type train pool.

    Deterministic on `rng_seed`. Confirm scenarios are drawn first from a
    seeded shuffle; screen is the first `n_screen_scenarios` of that set (so
    screen is a subset of confirm by construction). Seed blocks are given by
    the caller; screen_seeds must be a subset of confirm_seeds.
    """
    type_pool = sorted(
        (r for r in train_pool if r["debtor_type"] == debtor_type),
        key=lambda r: r["scenario_id"],
    )
    for r in type_pool:
        if r.get("split") not in (None, "train"):
            raise ValueError(
                f"build_tier_plan: scenario {r['scenario_id']!r} is in the "
                f"{r['split']!r} split; tuning draws from the train pool only"
            )
    if n_confirm_scenarios > len(type_pool):
        raise ValueError(
            f"build_tier_plan: need {n_confirm_scenarios} confirm scenarios but "
            f"only {len(type_pool)} available for debtor_type={debtor_type!r}"
        )
    if n_screen_scenarios > n_confirm_scenarios:
        raise ValueError(
            "build_tier_plan: n_screen_scenarios must be <= n_confirm_scenarios"
        )
    if set(screen_seeds) - set(confirm_seeds):
        raise ValueError(
            "build_tier_plan: screen_seeds must be a subset of confirm_seeds"
        )
    rng = random.Random(rng_seed)
    # Confirm is stratified proportionally over the invoice-band x overdue-band
    # cells (2026-07-30 DESIGN ANSWER, ruling 4), since representativeness
    # belongs at the confirm tier. Allocation is largest-remainder with
    # deterministic tie-breaks, capped at cell size, spilling any saturated
    # remainder over the other cells.
    strata: dict[tuple[str, str], list[dict]] = {}
    for r in type_pool:
        strata.setdefault(
            (r["invoice_size_band"], r["days_overdue_band"]), []
        ).append(r)
    keys = sorted(strata)
    total = len(type_pool)
    quota = {k: n_confirm_scenarios * len(strata[k]) / total for k in keys}
    alloc = {k: min(int(quota[k]), len(strata[k])) for k in keys}
    remaining = n_confirm_scenarios - sum(alloc.values())
    order = sorted(keys, key=lambda k: (-(quota[k] - alloc[k]), k))
    while remaining > 0:
        progressed = False
        for k in order:
            if remaining == 0:
                break
            if alloc[k] < len(strata[k]):
                alloc[k] += 1
                remaining -= 1
                progressed = True
        if not progressed:  # pragma: no cover - unreachable while n <= pool
            raise ValueError("build_tier_plan: cannot fill the confirm allocation")
    draw_records: list[dict] = []
    for k in keys:
        members = list(strata[k])
        rng.shuffle(members)
        draw_records.extend(members[: alloc[k]])
    # Screen is a uniform random subset of the stratified confirm draw (same
    # ruling: the screen ranks under common random numbers rather than
    # estimating a population). Shuffle, then slice, then sort: slicing a
    # sorted set would deterministically exclude the top ids from screening.
    rng.shuffle(draw_records)
    draw = [r["scenario_id"] for r in draw_records]
    screen_ids = tuple(sorted(draw[:n_screen_scenarios]))
    confirm_ids = tuple(sorted(draw))
    return TierPlan(
        debtor_type=debtor_type,
        screen_scenario_ids=screen_ids,
        confirm_scenario_ids=confirm_ids,
        screen_seeds=tuple(screen_seeds),
        confirm_seeds=tuple(confirm_seeds),
    )


# ---------------------------------------------------------------------------
# Result payload
# ---------------------------------------------------------------------------

class CandidateViolationRateExceeded(RuntimeError):
    """A single candidate exceeded the 20 percent protocol-violation guard.

    2026-07-30 DESIGN ANSWER, ruling 5: above that rate the surviving cells
    are not a trustworthy sample of the candidate's behaviour, so the run
    halts and raises rather than scoring it on the remainder.
    """


@dataclass
class EvalResult:
    """Payload returned by evaluate_policy for one tier of one candidate.

    Protocol-violation records are excluded from the reward mean and from
    per_cell_rewards and per_cell_ids (2026-07-23 ruling, re-affirmed
    2026-07-30); they feed the run-quality metric through
    excluded_violation_ids instead.
    """

    theta: list[float]
    tier: str
    debtor_type: str
    mean_creditor_reward: float
    per_cell_rewards: list[float]
    per_cell_ids: list[tuple[str, int]]
    cache_hits: int
    cells_evaluated: int
    policy_hash: str
    config_hash: str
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
            "mean_creditor_reward": self.mean_creditor_reward,
            # n_cells counts every cell including cache hits; new_cells is the
            # newly generated, and in real mode newly paid, count.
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

def evaluate_policy(
    *,
    theta: Sequence[float],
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
    frozen_debtor: Optional[Any] = None,
) -> EvalResult:
    """Score one candidate theta at one fidelity tier.

    Every cell is cached under (candidate policy_hash, config_hash, scenario,
    seed). Cache hits are reused unchanged. Cache misses are generated by the
    orchestrator, optionally scored by `examiner`, and written to the cache
    with the examiner attached so re-scoring at any other w_rel is free
    afterwards.

    `examiner` is an object with a `score(transcript) -> ExaminerScore` method
    and a `model_id`, e.g. GeminiRelationshipDamageExaminer. When None the
    deterministic mock brief examiner is used, which is permitted only when the
    negotiator clients are mock: a real run without a real examiner is refused
    so that mock relationship scores cannot land in the real cache namespace.

    `w_rel` defaults to the pinned central value in the versioned weights
    config (`creditor.w_rel_central`). Pass a value only for re-scoring
    experiments.

    `require_real`: when True, a real run refuses to resume a mock record.
    Enabled whenever the creditor client reports is_mock=False.

    `frozen_debtor`: None, the default and the whole of Step 1, plays
    `fixed-debtor-v2`; an object with `logits_as_lists()` (a
    `br_objective.FrozenDebtor`) plays that frozen policy instead. See the
    module docstring for the cache-identity consequences.
    """
    # Detect the client kind from a throwaway probe client so that client_kind
    # in config_hash is correct even if the caller has set
    # orch_config_base.negotiator_model_id to a real model id.
    probe_creditor = creditor_client_factory()
    is_mock = bool(getattr(probe_creditor, "is_mock", False))
    del probe_creditor  # per-cell factories issue fresh clients

    examiner_model_id = _examiner_model_id(
        examiner, is_mock=is_mock, caller="evaluate_policy"
    )
    setup = _candidate_setup(
        theta=theta,
        orch_config_base=orch_config_base,
        examiner_model_id=examiner_model_id,
        is_mock=is_mock,
        frozen_debtor=frozen_debtor,
    )
    cfg, ph, ch = setup.config, setup.policy_hash, setup.config_hash
    id_prefix = _id_prefix(frozen_debtor)

    if w_rel is None:
        w_rel = weights.creditor.w_rel_central

    require = require_real or (not is_mock)
    cells = plan.cells_for(tier)
    hits = 0

    for scenario_id, seed in cells:
        scenario = _scenario_for(scenarios_by_id, scenario_id, caller="evaluate_policy")
        record = cache.read(ch, ph, scenario_id, seed, require_real=require)
        if record is None:
            record = run_negotiation(
                scenario=scenario,
                seed=seed,
                creditor_client=creditor_client_factory(),
                debtor_client=debtor_client_factory(),
                creditor_logits=setup.creditor_logits,
                debtor_logits=setup.debtor_logits,
                config=cfg,
                cost_logger=cost_logger,
                negotiation_id=_negotiation_id(
                    plan, setup, scenario_id, seed, prefix=id_prefix
                ),
            )
            _attach_examiner_and_cache(record, examiner=examiner, cache=cache)
        else:
            hits += 1

    return _score_from_cache(
        theta=theta,
        tier=tier,
        plan=plan,
        cells=cells,
        cache=cache,
        weights=weights,
        w_rel=w_rel,
        setup=setup,
        cache_hits=hits,
        require_real=require,
        caller="evaluate_policy",
    )


def evaluate_policies_batched(
    *,
    thetas: Sequence[Sequence[float]],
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
    frozen_debtor: Optional[Any] = None,
) -> list[EvalResult]:
    """Score one or more candidate thetas at one tier through the batch executor.

    This is the tuning-loop entry point: the Batch API is mandated for every
    tuning call (Phase9 Section 3) and batching only works across negotiations,
    so the wider the cohort the fewer round trips.

    Semantics match `evaluate_policy` in every respect that reaches the cache or
    the score (hashes, OrchestrationConfig, negotiation ids, examiner
    attachment, reward); only the transport differs. Cache hits are consumed
    before anything is batched, so a cached cell is never regenerated and
    duplicate proposals sharing a policy hash share one generation.

    `backend` is a `batch_exec` wave backend and owns the cost logger, so
    negotiator calls are logged once with the batch flag and batch-tier pricing.

    The examiner stays outside the Anthropic batch: it is a different provider
    and is called sequentially from the coordinator thread as each negotiation
    finishes. Results are returned in the order of `thetas`.

    `frozen_debtor`: as for `evaluate_policy`.
    """
    if not thetas:
        return []
    is_mock = bool(getattr(backend, "is_mock", False))
    examiner_model_id = _examiner_model_id(
        examiner, is_mock=is_mock, caller="evaluate_policies_batched"
    )
    if w_rel is None:
        w_rel = weights.creditor.w_rel_central

    setups = [
        _candidate_setup(
            theta=theta,
            orch_config_base=orch_config_base,
            examiner_model_id=examiner_model_id,
            is_mock=is_mock,
            frozen_debtor=frozen_debtor,
        )
        for theta in thetas
    ]
    require = require_real or (not is_mock)
    cells = plan.cells_for(tier)
    id_prefix = _id_prefix(frozen_debtor)

    # --- Pass 1: consume cache hits, collect the misses to generate. ---
    hits = [0] * len(setups)
    to_generate: dict[str, NegotiationCell] = {}
    for candidate_index, setup in enumerate(setups):
        for scenario_id, seed in cells:
            scenario = _scenario_for(
                scenarios_by_id, scenario_id, caller="evaluate_policies_batched"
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
            # Keyed on the record's own identity, so two identical candidate
            # thetas in one call generate the cell once rather than twice.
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
                negotiation_id=_negotiation_id(
                    plan, setup, scenario_id, seed, prefix=id_prefix
                ),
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
                "evaluate_policies_batched: "
                f"{len(result.failures)} of {len(to_generate)} negotiations failed "
                "and the tier cannot be scored on a partial cohort (averaging "
                "over the survivors would silently change the estimator). First "
                f"failure, cell {first_key}: {first_exc!r}"
            ) from first_exc

    # --- Pass 3: score every candidate from the cache. ---
    return [
        _score_from_cache(
            theta=theta,
            tier=tier,
            plan=plan,
            cells=cells,
            cache=cache,
            weights=weights,
            w_rel=w_rel,
            setup=setup,
            cache_hits=hit_count,
            require_real=require,
            caller="evaluate_policies_batched",
        )
        for theta, setup, hit_count in zip(thetas, setups, hits)
    ]


# ---------------------------------------------------------------------------
# Shared internals: the sequential and batched paths MUST agree on all of this
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _CandidateSetup:
    """Everything derived from one candidate theta that fixes its cache identity.

    Shared by `evaluate_policy` and `evaluate_policies_batched` so the two paths
    cannot drift on the hashes, the orchestration config or the debtor pin.
    Drift would not raise: it would write the same negotiation under two keys
    and pay for it twice.
    """

    creditor_logits: list[list[float]]
    debtor_logits: list[list[float]]
    opener_probs: list[float]
    config: OrchestrationConfig
    policy_hash: str
    config_hash: str


def _candidate_setup(
    *,
    theta: Sequence[float],
    orch_config_base: OrchestrationConfig,
    examiner_model_id: str,
    is_mock: bool,
    frozen_debtor: Optional[Any] = None,
) -> _CandidateSetup:
    creditor_logits, opener_probs = unpack_to_logits_and_opener(theta)
    # The opponent. None, meaning every Step 1 call, is the fixed scripted
    # debtor; a frozen best-responding debtor (Phase B step 4) supplies its own
    # logits, which flow into policy_hash below exactly as the fixed debtor's
    # do, so the two opponents cannot share a cache key unless their parameters
    # are numerically identical.
    if frozen_debtor is None:
        debtor_logits = fixed_debtor_v2_logits()
    else:
        debtor_logits = frozen_debtor.logits_as_lists()

    # The examiner is kept off the orchestrator's internal path, which is the
    # milestone-2 mock brief scorer, and scored post-hoc with the passed-in
    # examiner so a real Gemini judge can plug in. The debtor policy version tag
    # stays fixed-debtor-v2 whatever the base config says and whatever debtor is
    # actually playing, per the COMMS_LOG 2026-08-04 DESIGN ANSWER Q2 ruling
    # (see br_objective.DEBTOR_POLICY_VERSION_NOTE): the field names the debtor
    # family, and the parameters are carried by policy_hash.
    cfg = OrchestrationConfig(
        max_rounds=orch_config_base.max_rounds,
        examiner_enabled=False,
        fragment_set_version=orch_config_base.fragment_set_version,
        negotiator_model_id=orch_config_base.negotiator_model_id,
        examiner_model_id=examiner_model_id,
        reasoning_mode=orch_config_base.reasoning_mode,
        prompt_versions=dict(orch_config_base.prompt_versions),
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


def _examiner_model_id(examiner: Optional[Any], *, is_mock: bool, caller: str) -> str:
    """Validate the examiner against the client kind and return its model id.

    The model recorded in the cache key is derived from the examiner actually
    used rather than asserted separately, so a record cannot be keyed under an
    instrument that did not score it.
    """
    if not is_mock:
        if examiner is None:
            raise ValueError(
                f"{caller}: real negotiator clients require a real "
                "examiner; refusing to write mock relationship scores into "
                "the real cache namespace"
            )
        if getattr(examiner, "cost_logger", None) is None:
            raise ValueError(
                f"{caller}: the real examiner must carry a cost_logger "
                "(per-call cost logging is mandatory on every real call)"
            )
    return getattr(examiner, "model_id", "mock") if examiner is not None else "mock"


def _scenario_for(scenarios_by_id: dict[str, dict], scenario_id: str, *, caller: str) -> dict:
    scenario = scenarios_by_id.get(scenario_id)
    if scenario is None:
        raise KeyError(f"{caller}: scenario_id {scenario_id!r} not in scenarios_by_id")
    return scenario


def _id_prefix(frozen_debtor: Optional[Any]) -> str:
    """Ledger prefix: "bo" for Step 1's fixed-debtor cells, "nc" when a frozen
    best-responding debtor is playing, mirroring how "br-" separates Step 2
    spend."""
    return "bo" if frozen_debtor is None else "nc"


def _negotiation_id(
    plan: TierPlan,
    setup: _CandidateSetup,
    scenario_id: str,
    seed: int,
    *,
    prefix: str = "bo",
) -> str:
    """Cost-attribution id, unique per (candidate, scenario, seed).

    The policy hash is in the id because a tuning run scores the same
    (scenario, seed) cell under every candidate policy. Without it, all of
    those costs would aggregate under one id and the per-negotiation unit cost
    that the cost checkpoint reports would over-count by the number of
    candidates. The id is identical on both paths, so a sequential probe and a
    batched tuning run stay comparable. `prefix` defaults to Step 1's "bo"; the
    NashConv frozen-debtor path passes "nc" so its spend is separable in the
    cost ledger, as Step 2's "br-" is.
    """
    return f"{prefix}-{plan.debtor_type}-{setup.policy_hash[:8]}-{scenario_id}-seed{seed}"


def _attach_examiner_and_cache(
    record: CachedRecord, *, examiner: Optional[Any], cache: NegotiationCache
) -> CachedRecord:
    """Score the transcript and persist the record with the examiner attached.

    Attaching before the write is what makes re-scoring at another w_rel free;
    a record cached without it would be a silent cache hit carrying no
    relationship term.
    """
    exam = _run_examiner(examiner, record.transcript, record.seed)
    scored = record.model_copy(update={"examiner": exam})
    cache.write(scored)
    return scored


def _score_from_cache(
    *,
    theta: Sequence[float],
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
) -> EvalResult:
    """Reduce one candidate's cell block to an EvalResult, reading the cache.

    Reward computation is a pure function over cached records, so both paths
    reduce through here and cannot disagree on the score.
    """
    if not cells:
        raise ValueError(f"{caller}: no cells to evaluate at tier={tier!r}")
    scoring_weights = with_w_rel(weights, w_rel)
    per_cell_rewards: list[float] = []
    per_cell_ids: list[tuple[str, int]] = []
    excluded: list[tuple[str, int]] = []
    for scenario_id, seed in cells:
        record = cache.read(
            setup.config_hash,
            setup.policy_hash,
            scenario_id,
            seed,
            require_real=require_real,
        )
        if record is None:
            raise RuntimeError(
                f"{caller}: cell ({scenario_id}, seed {seed}) is missing from the "
                "cache after generation; refusing to score an incomplete tier"
            )
        # Protocol violations are excluded from reward aggregation and from
        # every outcome statistic (2026-07-23 ruling, re-affirmed 2026-07-30
        # ruling 5). Scoring them as BATNA with rel = 0 would make an immediate
        # violation the best available non-settled outcome, the same loophole
        # the all-terminal relationship penalty closed for timeouts. They are
        # still cached and still cost money, and they feed the run-quality
        # metric through excluded_violation_ids.
        if record.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION:
            excluded.append((scenario_id, seed))
            continue
        per_cell_rewards.append(_score_reward(record, scoring_weights).creditor)
        per_cell_ids.append((scenario_id, seed))
    violation_rate = len(excluded) / len(cells)
    if violation_rate > 0.20:
        raise CandidateViolationRateExceeded(
            f"{caller}: candidate policy {setup.policy_hash[:12]} violated the "
            f"protocol on {len(excluded)} of {len(cells)} cells "
            f"({violation_rate:.0%}); above 20 percent the surviving cells are "
            "not a trustworthy sample, halting rather than scoring the remainder"
        )
    if not per_cell_rewards:
        raise RuntimeError(
            f"{caller}: every cell of candidate {setup.policy_hash[:12]} was "
            "excluded as a protocol violation; nothing to score"
        )
    return EvalResult(
        theta=list(theta),
        tier=tier,
        debtor_type=plan.debtor_type,
        mean_creditor_reward=sum(per_cell_rewards) / len(per_cell_rewards),
        per_cell_rewards=per_cell_rewards,
        per_cell_ids=per_cell_ids,
        cache_hits=cache_hits,
        cells_evaluated=len(cells),
        policy_hash=setup.policy_hash,
        config_hash=setup.config_hash,
        excluded_violation_ids=excluded,
    )


def _run_examiner(
    examiner: Optional[Any], transcript: list, seed: int
) -> ExaminerScore:
    """Score the transcript with the provided examiner, or the mock brief judge.

    An empty transcript, meaning a protocol violation on the opening turn,
    returns a not-run score. That never reaches the reward, since
    protocol-violation records are excluded from the mean entirely (2026-07-30
    DESIGN ANSWER, ruling 5).
    """
    if not transcript:
        return ExaminerScore(ran=False)
    if examiner is None:
        return score_transcript_mock_brief(transcript, seed)
    return examiner.score(transcript)


__all__ = [
    "TierPlan",
    "build_tier_plan",
    "CandidateViolationRateExceeded",
    "EvalResult",
    "evaluate_policy",
    "evaluate_policies_batched",
]
