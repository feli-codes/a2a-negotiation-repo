"""Tests for the BO objective evaluator (objective.py).

Mock-first: every test runs against MockClient (zero cost). Covers:
- TierPlan construction (screen subset of confirm on scenarios and seeds)
- Cache-first evaluation: first call generates, second call re-uses records
- CRN: identical (scenario, seed) sets across candidates within a run
- Screen-to-confirm reuse: confirm reads the screen records for free
- Deterministic reward from a fixed policy at a fixed w_rel
- Distinct policies produce distinct scores (no accidental collapse)
"""

from __future__ import annotations

import random

import pytest

from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.encoding import N_PARAMS, prior_theta
from negotiation.mock_client import MockClient
from negotiation.objective import (
    TierPlan,
    build_tier_plan,
    evaluate_policy,
)
from negotiation.orchestrator import OrchestrationConfig
from negotiation.splits import load_scenarios


DEBTOR_TYPE = "staller"
SCREEN_SEEDS = (1, 2)
CONFIRM_SEEDS = (1, 2, 3)


@pytest.fixture(scope="module")
def train_scenarios() -> list[dict]:
    return load_scenarios("train")


@pytest.fixture(scope="module")
def scenarios_by_id(train_scenarios: list[dict]) -> dict[str, dict]:
    return {r["scenario_id"]: r for r in train_scenarios}


@pytest.fixture()
def small_plan(train_scenarios: list[dict]) -> TierPlan:
    """A small (3 screen scenarios, 5 confirm scenarios) plan to keep tests fast."""
    return build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=20260730,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
        screen_seeds=SCREEN_SEEDS,
        confirm_seeds=CONFIRM_SEEDS,
    )


@pytest.fixture()
def weights(weights_path):
    return load_weights(weights_path)


@pytest.fixture()
def orch_base() -> OrchestrationConfig:
    return OrchestrationConfig(max_rounds=8)


# ---------------------------------------------------------------------------
# TierPlan
# ---------------------------------------------------------------------------

def test_tier_plan_screen_scenarios_are_subset_of_confirm(small_plan: TierPlan):
    assert set(small_plan.screen_scenario_ids) <= set(small_plan.confirm_scenario_ids)


def test_tier_plan_screen_seeds_are_subset_of_confirm(small_plan: TierPlan):
    assert set(small_plan.screen_seeds) <= set(small_plan.confirm_seeds)


def test_build_tier_plan_is_deterministic(train_scenarios: list[dict]):
    a = build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=1,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
    )
    b = build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=1,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
    )
    assert a == b


def test_build_tier_plan_different_seeds_may_differ(train_scenarios: list[dict]):
    a = build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=1,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
    )
    b = build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=999,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
    )
    # Different seeds should permute the pool differently, so the confirm sets
    # are unlikely to be identical.
    assert a != b


def test_build_tier_plan_confirms_all_scenarios_are_of_requested_type(
    train_scenarios: list[dict], scenarios_by_id: dict[str, dict], small_plan: TierPlan
):
    for sid in small_plan.confirm_scenario_ids:
        assert scenarios_by_id[sid]["debtor_type"] == DEBTOR_TYPE


def test_tier_plan_screen_cells_count(small_plan: TierPlan):
    assert len(small_plan.screen_cells()) == len(small_plan.screen_scenario_ids) * len(
        small_plan.screen_seeds
    )


def test_tier_plan_rejects_screen_seeds_not_in_confirm(train_scenarios: list[dict]):
    with pytest.raises(ValueError):
        build_tier_plan(
            debtor_type=DEBTOR_TYPE,
            train_pool=train_scenarios,
            rng_seed=1,
            n_screen_scenarios=3,
            n_confirm_scenarios=5,
            screen_seeds=(7,),  # not in confirm_seeds
            confirm_seeds=(1, 2, 3),
        )


# ---------------------------------------------------------------------------
# evaluate_policy
# ---------------------------------------------------------------------------

def test_evaluate_screen_reads_and_writes_cache(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()

    # First call: cold cache, all cells generated.
    r1 = evaluate_policy(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    assert r1.cells_evaluated == len(small_plan.screen_cells())
    assert r1.cache_hits == 0
    assert len(r1.per_cell_rewards) == r1.cells_evaluated

    # Second call: warm cache, every cell should be a hit.
    r2 = evaluate_policy(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    assert r2.cache_hits == r2.cells_evaluated
    # And the mean reward is bit-identical to the cold-cache result.
    assert r2.mean_creditor_reward == r1.mean_creditor_reward
    assert r2.per_cell_rewards == r1.per_cell_rewards


def test_confirm_reuses_screen_records(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()

    # Warm the cache with the screen tier.
    evaluate_policy(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )

    # Confirm at the same tier: the screen cells are a subset, so the
    # cache-hit count should be exactly len(screen_cells) and the rest are new.
    r = evaluate_policy(
        theta=theta,
        tier="confirm",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    expected_hits = len(small_plan.screen_cells())
    assert r.cache_hits == expected_hits
    assert r.cells_evaluated == len(small_plan.confirm_cells())


def test_crn_two_candidates_share_the_same_cell_ids(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """Two different policies (theta values) must see the same (scenario, seed)
    schedule when evaluated under the same plan, so their comparison is paired."""
    cache = NegotiationCache(tmp_path / "cache")
    theta_a = prior_theta()
    theta_b = list(theta_a)
    theta_b[0] += 1.0  # perturb one logit
    common_kwargs = dict(
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    r_a = evaluate_policy(theta=theta_a, **common_kwargs)
    r_b = evaluate_policy(theta=theta_b, **common_kwargs)
    assert r_a.per_cell_ids == r_b.per_cell_ids
    # Different policies -> different policy_hashes, so cache is fresh for B.
    assert r_a.policy_hash != r_b.policy_hash
    assert r_b.cache_hits == 0


def test_perturbed_policy_generally_differs_in_mean_reward(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """A materially different policy should not accidentally produce an
    identical mean reward under the mock. Sanity: distinct policies -> distinct
    means (very high probability under the deterministic mock)."""
    cache = NegotiationCache(tmp_path / "cache")
    theta_a = prior_theta()
    # Push all opener mass to S4 (index 2 in opener 3-state) by making its
    # logit dominate.
    theta_b = list(theta_a)
    theta_b[-1] = 4.0  # opener logit for S4
    theta_b[-2] = -4.0  # opener logit for S3
    common_kwargs = dict(
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    r_a = evaluate_policy(theta=theta_a, **common_kwargs)
    r_b = evaluate_policy(theta=theta_b, **common_kwargs)
    assert r_a.mean_creditor_reward != r_b.mean_creditor_reward


def test_evaluate_uses_pinned_w_rel_by_default(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """The default w_rel is 0.3 (per the 2026-07-29 DESIGN ANSWER); passing 0
    explicitly must produce a different score, so the parameter is threading
    through as expected."""
    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()
    common_kwargs = dict(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    r_default = evaluate_policy(**common_kwargs)
    r_zero = evaluate_policy(w_rel=0.0, **common_kwargs)
    r_high = evaluate_policy(w_rel=0.6, **common_kwargs)
    # Same underlying records (cache hits), so the reward difference must be
    # exactly linear in w_rel across a fixed set of rel scores.
    assert r_default.mean_creditor_reward != r_zero.mean_creditor_reward
    assert r_high.mean_creditor_reward != r_zero.mean_creditor_reward


def test_mock_examiner_scores_are_persisted_in_the_cached_record(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """Records must be written with the examiner attached, so re-scoring at any
    other w_rel later is free and the record does not need re-generation."""
    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()
    r = evaluate_policy(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    # Read one cell back and check the examiner attached.
    sid, seed = r.per_cell_ids[0]
    rec = cache.read(r.config_hash, r.policy_hash, sid, seed)
    assert rec is not None
    assert rec.examiner.ran is True
    assert rec.examiner.relationship_damage is not None


def test_real_clients_require_a_real_examiner(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """A real run with examiner=None must be refused loudly: falling back to
    the mock brief scorer would write mock relationship scores into the real
    cache namespace, invisible to the is_mock refusal guard (which reads the
    negotiator clients, not the examiner)."""

    class FakeRealClient:
        is_mock = False

    common_kwargs = dict(
        theta=prior_theta(),
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
        orch_config_base=orch_base,
        creditor_client_factory=FakeRealClient,
        debtor_client_factory=FakeRealClient,
    )
    with pytest.raises(ValueError, match="require a real examiner"):
        evaluate_policy(examiner=None, **common_kwargs)

    class ExaminerWithoutCostLogger:
        model_id = "gemini-2.5-flash"
        cost_logger = None

        def score(self, transcript):  # pragma: no cover - never reached
            raise AssertionError("should be refused before scoring")

    with pytest.raises(ValueError, match="cost_logger"):
        evaluate_policy(examiner=ExaminerWithoutCostLogger(), **common_kwargs)


def test_relationship_penalty_bites_harder_for_escalatory_policies(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """The w_rel channel must carry policy signal in mock mode: an
    escalation-heavy policy realises more S5/S3 states, draws higher mock
    relationship damage, and therefore loses strictly more reward when the
    relationship term switches on than the cooperative prior does."""
    from negotiation.encoding import pack

    esc_matrix = [
        [0.05, 0.10, 0.10, 0.75],
        [0.05, 0.10, 0.10, 0.75],
        [0.05, 0.10, 0.10, 0.75],
        [0.05, 0.05, 0.10, 0.80],
    ]
    esc_theta = pack(esc_matrix, [0.20, 0.20, 0.60, 0.0])
    cache = NegotiationCache(tmp_path / "cache")

    def deltas(theta):
        common_kwargs = dict(
            theta=theta,
            tier="screen",
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch_base,
            creditor_client_factory=MockClient,
            debtor_client_factory=MockClient,
            examiner=None,
        )
        r0 = evaluate_policy(w_rel=0.0, **common_kwargs)
        r3 = evaluate_policy(w_rel=0.3, **common_kwargs)
        return r0.mean_creditor_reward - r3.mean_creditor_reward

    delta_esc = deltas(esc_theta)
    delta_coop = deltas(prior_theta())
    assert delta_esc > 0
    assert delta_esc > delta_coop


def test_screen_subset_is_a_random_subset_not_the_lowest_ids(train_scenarios):
    """Regression: slicing the screen tier from a sorted confirm set makes the
    screen always the lowest scenario_ids, deterministically excluding the top
    of the pool from screening under every seed. Across seeds, at least one
    draw must differ from the lowest-ids prefix."""
    differs = False
    for rng_seed in range(20):
        plan = build_tier_plan(
            debtor_type=DEBTOR_TYPE,
            train_pool=train_scenarios,
            rng_seed=rng_seed,
            n_screen_scenarios=3,
            n_confirm_scenarios=10,
        )
        lowest = tuple(sorted(plan.confirm_scenario_ids)[:3])
        if plan.screen_scenario_ids != lowest:
            differs = True
            break
    assert differs


def test_confirm_tier_is_stratified_proportionally(train_scenarios):
    """Ruling 4 (2026-07-30): the confirm tier is stratified proportionally
    over the invoice-band x overdue-band cells, largest-remainder allocation
    capped at cell size. The screen stays a uniform random subset."""
    pool = [r for r in train_scenarios if r["debtor_type"] == "distressed"]
    by_cell: dict[tuple, int] = {}
    for r in pool:
        key = (r["invoice_size_band"], r["days_overdue_band"])
        by_cell[key] = by_cell.get(key, 0) + 1

    n_confirm = 25
    keys = sorted(by_cell)
    quota = {k: n_confirm * by_cell[k] / len(pool) for k in keys}
    expected = {k: min(int(quota[k]), by_cell[k]) for k in keys}
    remaining = n_confirm - sum(expected.values())
    for k in sorted(keys, key=lambda k: (-(quota[k] - expected[k]), k)):
        if remaining == 0:
            break
        if expected[k] < by_cell[k]:
            expected[k] += 1
            remaining -= 1

    for rng_seed in (1, 20260730):
        plan = build_tier_plan(
            debtor_type="distressed",
            train_pool=train_scenarios,
            rng_seed=rng_seed,
            n_screen_scenarios=10,
            n_confirm_scenarios=n_confirm,
        )
        pool_by_id = {r["scenario_id"]: r for r in pool}
        got: dict[tuple, int] = {}
        for sid in plan.confirm_scenario_ids:
            r = pool_by_id[sid]
            key = (r["invoice_size_band"], r["days_overdue_band"])
            got[key] = got.get(key, 0) + 1
        assert got == expected, f"allocation mismatch at rng_seed={rng_seed}"
        assert set(plan.screen_scenario_ids) <= set(plan.confirm_scenario_ids)


def test_protocol_violations_are_excluded_from_the_reward_mean(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """Ruling 5 (2026-07-30, re-affirming 2026-07-23): violation records are
    excluded from aggregation (they feed the run-quality metric), and a single
    candidate above 20 percent violations halts loudly."""
    from negotiation.objective import CandidateViolationRateExceeded
    from negotiation.schemas import Resolution

    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()
    common_kwargs = dict(
        theta=theta,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        examiner=None,
    )
    clean = evaluate_policy(**common_kwargs)
    assert clean.excluded_violation_ids == []
    n_cells = clean.cells_evaluated

    def _tamper(n: int):
        """Rewrite the first n cached records as protocol violations."""
        for sid, seed in clean.per_cell_ids[:n]:
            rec = cache.read(clean.config_hash, clean.policy_hash, sid, seed)
            out = rec.derived_outcomes.model_copy(
                update={"resolution": Resolution.PROTOCOL_VIOLATION}
            )
            cache.write(rec.model_copy(update={"derived_outcomes": out}))

    # One violation (under 20 percent of 6 cells): excluded, mean over the rest.
    _tamper(1)
    r = evaluate_policy(**common_kwargs)
    assert r.excluded_violation_ids == clean.per_cell_ids[:1]
    assert r.violation_rate == pytest.approx(1 / n_cells)
    assert len(r.per_cell_rewards) == n_cells - 1
    assert r.mean_creditor_reward == pytest.approx(
        sum(clean.per_cell_rewards[1:]) / (n_cells - 1)
    )

    # Push past 20 percent: the guard halts rather than scoring the remainder.
    _tamper(2)
    with pytest.raises(CandidateViolationRateExceeded, match="not a trustworthy sample"):
        evaluate_policy(**common_kwargs)
