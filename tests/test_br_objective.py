"""Tests for the Step 2 best-response evaluator (br_objective.py).

Mock-first: every test runs against MockClient (zero cost). Mirrors
test_objective.py, plus the properties specific to reversing the tuned side:

- the frozen creditor is loaded from a Step 1 report and validated
- cache identity is built by the same hashing calls as Step 1, so a Step 2
  evaluation at the fixed-debtor-v2 point lands on the Step 1 cache key
- the objective is the debtor utility, and it is invariant to w_rel
- the protocol-violation exclusion and the 20 percent guard apply to the
  debtor-side mean over exactly the same surviving cells
"""

from __future__ import annotations

import json

import pytest

from negotiation.batch_exec import MockWaveBackend
from negotiation.br_objective import (
    BREvalResult,
    FrozenCreditor,
    br_candidate_setup,
    evaluate_debtor_policies_batched,
    evaluate_debtor_policy,
    frozen_creditor_from_theta,
    load_frozen_creditor,
)
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.debtor_encoding import (
    N_PARAMS as N_DEBTOR_PARAMS,
)
from negotiation.debtor_encoding import fixed_debtor_v2_theta, uniform_theta
from negotiation.encoding import prior_theta as creditor_prior_theta
from negotiation.mock_client import MockClient
from negotiation.objective import (
    CandidateViolationRateExceeded,
    TierPlan,
    build_tier_plan,
    evaluate_policy,
)
from negotiation.orchestrator import OrchestrationConfig
from negotiation.splits import load_scenarios


DEBTOR_TYPE = "staller"
SCREEN_SEEDS = (1, 2)
CONFIRM_SEEDS = (1, 2, 3)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def train_scenarios() -> list[dict]:
    return load_scenarios("train")


@pytest.fixture(scope="module")
def scenarios_by_id(train_scenarios: list[dict]) -> dict[str, dict]:
    return {r["scenario_id"]: r for r in train_scenarios}


@pytest.fixture()
def small_plan(train_scenarios: list[dict]) -> TierPlan:
    return build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=20260904,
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


@pytest.fixture()
def frozen() -> FrozenCreditor:
    """A frozen creditor at the C5 informed-prior point (a valid 14-vector)."""
    return frozen_creditor_from_theta(creditor_prior_theta())


def _step1_report(tmp_path, theta=None, **overrides) -> str:
    """A minimal but realistically shaped Step 1 condition report."""
    report = {
        "tag": "step1_staller_20260804_real",
        "mode": "real",
        "run_id": "step1_staller_20260804_real-1",
        "debtor_type": "staller",
        "rng_seed": 20260804,
        "negotiator_model": "claude-haiku-4-5-20251001",
        "examiner_model": "gemini-2.5-flash",
        "round_cap": 8,
        "debtor_policy_version": "fixed-debtor-v2",
        "weights_version": "preregistered-2026-07-30",
        "bo_config": {"sobol_seed": 101},
        "confirm": {
            "scores": [0.1, 0.2],
            "winner_index": 1,
            "winner_theta": list(theta if theta is not None else creditor_prior_theta()),
            "winner_score": 0.2,
        },
    }
    report.update(overrides)
    path = tmp_path / "step1_report.json"
    path.write_text(json.dumps(report))
    return str(path)


def _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base) -> dict:
    return dict(
        frozen_creditor=frozen,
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


# ---------------------------------------------------------------------------
# Loading and validating the frozen creditor
# ---------------------------------------------------------------------------

def test_load_frozen_creditor_reads_the_confirm_winner(tmp_path):
    frozen = load_frozen_creditor(_step1_report(tmp_path))
    assert list(frozen.theta) == creditor_prior_theta()
    assert len(frozen.logits) == 4 and len(frozen.logits[0]) == 4
    assert len(frozen.opener_probs) == 4
    assert frozen.opener_probs[3] == 0.0  # S5 never opens
    assert abs(sum(frozen.opener_probs) - 1.0) < 1e-9


def test_load_frozen_creditor_carries_provenance(tmp_path):
    frozen = load_frozen_creditor(_step1_report(tmp_path))
    assert frozen.provenance["tag"] == "step1_staller_20260804_real"
    assert frozen.provenance["mode"] == "real"
    assert frozen.provenance["debtor_type"] == "staller"
    assert frozen.provenance["winner_score"] == 0.2
    assert frozen.provenance["sobol_seed"] == 101


def test_load_frozen_creditor_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_frozen_creditor(tmp_path / "nope.json")


def test_load_frozen_creditor_refuses_a_report_without_a_winner(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"tag": "not-a-step1-report"}))
    with pytest.raises(ValueError, match="confirm.winner_theta"):
        load_frozen_creditor(path)


def test_load_frozen_creditor_refuses_a_baseline_shaped_report(tmp_path):
    """F5: a CMA-ES/random baseline report carries confirm.winner_theta too
    (it is a matched-budget arm of the same programme), but DESIGN designates
    the BO median run as the frozen creditor (COMMS_LOG 2026-08-03 ruling 2),
    never a baseline winner. A baseline report has no bo_config block (it has
    optimiser_config instead), which is exactly what must be refused."""
    report = {
        "tag": "baseline_cmaes_staller_20260824_real",
        "mode": "real",
        "optimiser": "cmaes",
        "optimiser_config": {"optimiser": "cmaes", "sigma0": 0.4, "popsize": 11},
        "debtor_type": "staller",
        "confirm": {
            "scores": [0.1, 0.2],
            "winner_index": 1,
            "winner_theta": creditor_prior_theta(),
            "winner_score": 0.2,
        },
    }
    path = tmp_path / "baseline_report.json"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="bo_config"):
        load_frozen_creditor(path)


def test_load_frozen_creditor_refuses_a_report_with_no_mode_field(tmp_path):
    """F5: a report missing "mode" must be refused outright, rather than let a
    None mode silently reach the driver's real-mode mock-creditor refusal
    (where it used to compare unequal to "mock" and bypass the check)."""
    report = {
        "tag": "step1_staller_20260804_no_mode",
        "debtor_type": "staller",
        "bo_config": {"sobol_seed": 101},
        "confirm": {
            "scores": [0.1, 0.2],
            "winner_index": 1,
            "winner_theta": creditor_prior_theta(),
            "winner_score": 0.2,
        },
    }
    path = tmp_path / "no_mode_report.json"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match='"mode"'):
        load_frozen_creditor(path)


def test_frozen_creditor_refuses_the_wrong_dimension():
    with pytest.raises(ValueError, match="14-dimensional"):
        frozen_creditor_from_theta([0.0] * 20)


def test_frozen_creditor_refuses_a_theta_outside_the_box():
    bad = creditor_prior_theta()
    bad[0] = 9.0
    with pytest.raises(ValueError, match="escapes the design box"):
        frozen_creditor_from_theta(bad)


def test_frozen_creditor_accepts_a_theta_on_the_box_boundary():
    """optimize_acqf returns candidates ON the boundary; a real Step 1 winner
    has coordinates at exactly +/-4, so the tolerance must admit them."""
    boundary = [4.0, -4.0] + creditor_prior_theta()[2:]
    frozen_creditor_from_theta(boundary)


# ---------------------------------------------------------------------------
# Cache identity: no hash-composition change
# ---------------------------------------------------------------------------

def test_step2_at_the_fixed_debtor_reproduces_the_step1_cache_key(
    frozen, orch_base
):
    """The cross-step property. A Step 2 evaluation of the fixed-debtor-v2
    point against a frozen creditor must land on exactly the cache key Step 1
    wrote for that same creditor, because both are built by the same
    hashing.policy_hash / hashing.config_hash calls over
    (creditor_logits + debtor_logits, fragment version, opener).

    If this ever fails, the paired baseline u_d(pi_c*, pi_fixed) would be
    re-generated rather than read, and the exploitability gap would cost an
    extra tier of negotiations.
    """
    from negotiation.objective import _candidate_setup

    step1 = _candidate_setup(
        theta=list(frozen.theta),
        orch_config_base=orch_base,
        examiner_model_id="mock",
        is_mock=True,
    )
    step2 = br_candidate_setup(
        debtor_theta=fixed_debtor_v2_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_base,
        examiner_model_id="mock",
        is_mock=True,
    )
    assert step2.policy_hash == step1.policy_hash
    assert step2.config_hash == step1.config_hash
    assert step2.creditor_logits == step1.creditor_logits
    assert step2.debtor_logits == step1.debtor_logits
    assert step2.opener_probs == step1.opener_probs


def test_distinct_debtor_thetas_give_distinct_policy_hashes(frozen, orch_base):
    a = br_candidate_setup(
        debtor_theta=uniform_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_base,
        examiner_model_id="mock",
        is_mock=True,
    )
    b = br_candidate_setup(
        debtor_theta=fixed_debtor_v2_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_base,
        examiner_model_id="mock",
        is_mock=True,
    )
    assert a.policy_hash != b.policy_hash
    assert a.config_hash == b.config_hash  # only the policy moved


def test_mock_and_real_client_kinds_never_share_a_config_hash(frozen, orch_base):
    kwargs = dict(
        debtor_theta=uniform_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_base,
        examiner_model_id="mock",
    )
    assert (
        br_candidate_setup(is_mock=True, **kwargs).config_hash
        != br_candidate_setup(is_mock=False, **kwargs).config_hash
    )


def test_br_candidate_setup_refuses_a_creditor_length_theta(frozen, orch_base):
    with pytest.raises(ValueError, match="20-dimensional debtor theta"):
        br_candidate_setup(
            debtor_theta=creditor_prior_theta(),
            frozen_creditor=frozen,
            orch_config_base=orch_base,
            examiner_model_id="mock",
            is_mock=True,
        )


def test_br_candidate_setup_pins_the_frozen_opener_into_the_config(
    frozen, orch_base
):
    setup = br_candidate_setup(
        debtor_theta=uniform_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_base,
        examiner_model_id="mock",
        is_mock=True,
    )
    assert setup.config.creditor_initial_prior == frozen.opener_as_list()
    assert setup.config.examiner_enabled is False


# ---------------------------------------------------------------------------
# evaluate_debtor_policy
# ---------------------------------------------------------------------------

def test_evaluate_screen_reads_and_writes_cache(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)

    r1 = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    assert isinstance(r1, BREvalResult)
    assert r1.cells_evaluated == len(small_plan.screen_cells())
    assert r1.cache_hits == 0
    assert len(r1.per_cell_debtor_utilities) == r1.cells_evaluated
    assert r1.frozen_creditor_theta == list(frozen.theta)

    r2 = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    assert r2.cache_hits == r2.cells_evaluated
    assert r2.mean_debtor_utility == r1.mean_debtor_utility
    assert r2.per_cell_debtor_utilities == r1.per_cell_debtor_utilities


def test_confirm_reuses_screen_records(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    evaluate_debtor_policy(theta=uniform_theta(), **kwargs)

    kwargs["tier"] = "confirm"
    r = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    assert r.cache_hits == len(small_plan.screen_cells())
    assert r.cells_evaluated == len(small_plan.confirm_cells())


def test_crn_two_debtor_candidates_share_the_same_cell_ids(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """Two debtor policies must see the same (scenario, seed) schedule, so the
    best-response comparison is paired exactly as Step 1's was."""
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    a = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    b = evaluate_debtor_policy(theta=fixed_debtor_v2_theta(), **kwargs)
    assert a.per_cell_ids == b.per_cell_ids
    assert a.policy_hash != b.policy_hash
    assert b.cache_hits == 0


def test_distinct_debtor_policies_generally_differ_in_mean_utility(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    stubborn = [0.0] * N_DEBTOR_PARAMS
    stubborn[3] = 4.0  # D1 -> D5
    stubborn[7] = 4.0  # D2 -> D5
    stubborn[11] = 4.0  # D3 -> D5
    a = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    b = evaluate_debtor_policy(theta=stubborn, **kwargs)
    assert a.mean_debtor_utility != b.mean_debtor_utility


def test_debtor_utility_is_invariant_to_w_rel_but_creditor_reward_is_not(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """The debtor utility carries no relationship term
    (Reward_and_Utility_D1_D3_D4.md Section 4), so the Step 2 objective must
    not move with w_rel. The creditor reward, reported alongside it, must."""
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    lo = evaluate_debtor_policy(theta=uniform_theta(), w_rel=0.0, **kwargs)
    hi = evaluate_debtor_policy(theta=uniform_theta(), w_rel=0.6, **kwargs)
    assert lo.mean_debtor_utility == hi.mean_debtor_utility
    assert lo.mean_creditor_reward != hi.mean_creditor_reward


def test_examiner_is_attached_to_every_record(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """The debtor objective needs no examiner, but the records must stay
    re-scorable at any w_rel, so the examiner still runs on every negotiation."""
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    r = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    for sid, seed in r.per_cell_ids:
        rec = cache.read(r.config_hash, r.policy_hash, sid, seed)
        assert rec is not None
        assert rec.examiner.ran is True
        assert rec.examiner.relationship_damage is not None


def test_real_clients_require_a_real_examiner(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    class FakeRealClient:
        is_mock = False

    kwargs = dict(
        theta=uniform_theta(),
        frozen_creditor=frozen,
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
        evaluate_debtor_policy(examiner=None, **kwargs)

    class ExaminerWithoutCostLogger:
        model_id = "gemini-2.5-flash"
        cost_logger = None

        def score(self, transcript):  # pragma: no cover - never reached
            raise AssertionError("should be refused before scoring")

    with pytest.raises(ValueError, match="cost_logger"):
        evaluate_debtor_policy(examiner=ExaminerWithoutCostLogger(), **kwargs)


def test_unknown_scenario_id_is_refused(
    tmp_path, frozen, small_plan, weights, orch_base
):
    kwargs = _common(frozen, small_plan, {}, weights, NegotiationCache(tmp_path), orch_base)
    with pytest.raises(KeyError):
        evaluate_debtor_policy(theta=uniform_theta(), **kwargs)


# ---------------------------------------------------------------------------
# Batched path
# ---------------------------------------------------------------------------

def _backend() -> MockWaveBackend:
    return MockWaveBackend(creditor_client=MockClient(), debtor_client=MockClient())


def test_batched_equals_sequential_in_mock(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """The two transports must agree on every number that reaches the score."""
    seq_cache = NegotiationCache(tmp_path / "seq")
    bat_cache = NegotiationCache(tmp_path / "bat")
    thetas = [uniform_theta(), fixed_debtor_v2_theta()]

    sequential = [
        evaluate_debtor_policy(
            theta=t,
            **_common(frozen, small_plan, scenarios_by_id, weights, seq_cache, orch_base),
        )
        for t in thetas
    ]
    batched = evaluate_debtor_policies_batched(
        thetas=thetas,
        frozen_creditor=frozen,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=bat_cache,
        orch_config_base=orch_base,
        backend=_backend(),
        examiner=None,
    )
    assert len(batched) == len(sequential)
    for s, b in zip(sequential, batched):
        assert b.policy_hash == s.policy_hash
        assert b.config_hash == s.config_hash
        assert b.per_cell_ids == s.per_cell_ids
        assert b.per_cell_debtor_utilities == s.per_cell_debtor_utilities
        assert b.mean_debtor_utility == s.mean_debtor_utility
        assert b.mean_creditor_reward == s.mean_creditor_reward


def test_batched_returns_results_in_the_order_of_thetas(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    thetas = [uniform_theta(), fixed_debtor_v2_theta()]
    results = evaluate_debtor_policies_batched(
        thetas=thetas,
        frozen_creditor=frozen,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
        orch_config_base=orch_base,
        backend=_backend(),
        examiner=None,
    )
    assert [r.theta for r in results] == thetas


def test_batched_deduplicates_identical_candidates(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """Two identical thetas in one cohort must generate each cell once."""
    cache = NegotiationCache(tmp_path / "cache")
    results = evaluate_debtor_policies_batched(
        thetas=[uniform_theta(), uniform_theta()],
        frozen_creditor=frozen,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        backend=_backend(),
        examiner=None,
    )
    assert results[0].mean_debtor_utility == results[1].mean_debtor_utility
    assert results[0].policy_hash == results[1].policy_hash
    # One shared policy hash, one record per cell: the duplicate did not
    # generate (and, in real mode, would not have paid for) a second copy.
    written = list((tmp_path / "cache").glob("*/*/*.json"))
    assert len(written) == len(small_plan.screen_cells())


def test_batched_second_call_is_all_cache_hits(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    kwargs = dict(
        thetas=[uniform_theta()],
        frozen_creditor=frozen,
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        examiner=None,
    )
    evaluate_debtor_policies_batched(backend=_backend(), **kwargs)
    again = evaluate_debtor_policies_batched(backend=_backend(), **kwargs)
    assert again[0].cache_hits == again[0].cells_evaluated


def test_batched_with_no_thetas_returns_empty(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    assert (
        evaluate_debtor_policies_batched(
            thetas=[],
            frozen_creditor=frozen,
            tier="screen",
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=NegotiationCache(tmp_path / "cache"),
            orch_config_base=orch_base,
            backend=_backend(),
            examiner=None,
        )
        == []
    )


# ---------------------------------------------------------------------------
# Cross-step cache reuse, end to end
# ---------------------------------------------------------------------------

def test_step1_records_are_reused_by_the_step2_paired_baseline(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """A Step 1 evaluation of the frozen creditor, then the Step 2 paired
    baseline at the fixed debtor, must be 100 percent cache hits."""
    cache = NegotiationCache(tmp_path / "cache")
    step1 = evaluate_policy(
        theta=list(frozen.theta),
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
    step2 = evaluate_debtor_policy(
        theta=fixed_debtor_v2_theta(),
        **_common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base),
    )
    assert step2.cache_hits == step2.cells_evaluated
    assert step2.policy_hash == step1.policy_hash
    # And the creditor side re-derived in Step 2 equals the Step 1 reward.
    assert step2.mean_creditor_reward == step1.mean_creditor_reward


def test_the_incumbent_confirmation_pays_only_the_seed_superset_top_up(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """Ruling Q3's cost claim, as cache arithmetic.

    The incumbent (the fixed-debtor-v2 pre-image) is evaluation 0 of the search
    under the D4 warm start, so by the time it is forced into the confirmation
    stage its screen records already exist. The screen cells are a subset of the
    confirm cells (seed-superset design), so confirming it re-reads those and
    generates only the top-up. At full size that is 75 - 20 = 55 negotiations,
    about 1.75 USD per run; here it is 15 - 6 = 9.
    """
    cache = NegotiationCache(tmp_path / "cache")
    backend_kwargs = dict(
        thetas=[fixed_debtor_v2_theta()],
        frozen_creditor=frozen,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        examiner=None,
    )
    n_screen = len(small_plan.screen_cells())
    n_confirm = len(small_plan.confirm_cells())
    assert set(small_plan.screen_cells()) < set(small_plan.confirm_cells())

    screened = evaluate_debtor_policies_batched(
        tier="screen", backend=_backend(), **backend_kwargs
    )[0]
    assert screened.cells_evaluated == n_screen
    assert screened.cache_hits == 0  # cold cache: the search paid for these

    confirmed = evaluate_debtor_policies_batched(
        tier="confirm", backend=_backend(), **backend_kwargs
    )[0]
    assert confirmed.cells_evaluated == n_confirm
    assert confirmed.cache_hits == n_screen  # the screen records, reused
    assert confirmed.cells_evaluated - confirmed.cache_hits == n_confirm - n_screen
    # One record per confirm cell on disk: the top-up generated exactly the
    # cells the screen tier did not already hold, and nothing was re-paid.
    assert len(list((tmp_path / "cache").glob("*/*/*.json"))) == n_confirm
    # Same policy, same config: the confirmation is the same cache namespace as
    # the screening, which is what makes the reuse possible at all.
    assert confirmed.policy_hash == screened.policy_hash
    assert confirmed.config_hash == screened.config_hash


# ---------------------------------------------------------------------------
# Protocol-violation exclusion and the guard
# ---------------------------------------------------------------------------

def test_protocol_violations_are_excluded_from_the_debtor_mean(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    """Ruling 5 (2026-07-30) applies to the debtor-side mean identically: the
    excluded cells drop out of BOTH means, over the same surviving set, and a
    candidate above 20 percent halts loudly."""
    from negotiation.schemas import Resolution

    cache = NegotiationCache(tmp_path / "cache")
    kwargs = _common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base)
    clean = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    assert clean.excluded_violation_ids == []
    n_cells = clean.cells_evaluated

    def _tamper(n: int):
        for sid, seed in clean.per_cell_ids[:n]:
            rec = cache.read(clean.config_hash, clean.policy_hash, sid, seed)
            out = rec.derived_outcomes.model_copy(
                update={"resolution": Resolution.PROTOCOL_VIOLATION}
            )
            cache.write(rec.model_copy(update={"derived_outcomes": out}))

    _tamper(1)
    r = evaluate_debtor_policy(theta=uniform_theta(), **kwargs)
    assert r.excluded_violation_ids == clean.per_cell_ids[:1]
    assert r.violation_rate == pytest.approx(1 / n_cells)
    assert len(r.per_cell_debtor_utilities) == n_cells - 1
    assert len(r.per_cell_creditor_rewards) == n_cells - 1
    assert r.per_cell_ids == clean.per_cell_ids[1:]
    assert r.mean_debtor_utility == pytest.approx(
        sum(clean.per_cell_debtor_utilities[1:]) / (n_cells - 1)
    )

    _tamper(2)
    with pytest.raises(CandidateViolationRateExceeded, match="not a trustworthy sample"):
        evaluate_debtor_policy(theta=uniform_theta(), **kwargs)


def test_to_dict_reports_the_objective_and_the_violation_counts(
    tmp_path, frozen, small_plan, scenarios_by_id, weights, orch_base
):
    cache = NegotiationCache(tmp_path / "cache")
    r = evaluate_debtor_policy(
        theta=uniform_theta(),
        **_common(frozen, small_plan, scenarios_by_id, weights, cache, orch_base),
    )
    d = r.to_dict()
    assert d["mean_debtor_utility"] == r.mean_debtor_utility
    assert d["mean_creditor_reward"] == r.mean_creditor_reward
    assert d["n_violations_excluded"] == 0
    assert d["new_cells"] == d["n_cells"] - d["cache_hits"]
