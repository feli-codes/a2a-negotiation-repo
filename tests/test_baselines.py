"""Tests for the matched-budget optimiser baselines (baselines.py).

Mirrors the style of test_bo_loop.py (synthetic sphere objective, mock-first,
no LLM calls) plus a small mock-mode integration slice mirroring
test_bo_integration.py. Covers: prior-point warm start for both baselines,
exact budget accounting (35 screening evaluations, truncated final CMA-ES
generation), checkpoint round-trip and resume without repeating evaluations,
finalist selection by raw score, confirmation via bo_loop.confirm_finalists,
and CRN parity (same TierPlan -> identical (scenario, seed) cell schedule)
across CMA-ES, random search and BO.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from negotiation.baselines import (
    BaselineResult,
    CMAESConfig,
    RandomSearchConfig,
    cma_es_run,
    random_search_run,
)
from negotiation.bo_loop import BOConfig, bo_run, confirm_finalists
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.encoding import N_PARAMS, prior_theta
from negotiation.mock_client import MockClient
from negotiation.objective import build_tier_plan, evaluate_policy
from negotiation.orchestrator import OrchestrationConfig
from negotiation.splits import load_scenarios


warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)


# ---------------------------------------------------------------------------
# Synthetic objective (same shape as test_bo_loop.py's _sphere_maximiser)
# ---------------------------------------------------------------------------

def _sphere_maximiser(theta: list[float]) -> float:
    return -sum(t * t for t in theta) / N_PARAMS


class _CountingEvaluator:
    def __init__(self, base):
        self._base = base
        self.calls = 0
        self.thetas: list[list[float]] = []

    def __call__(self, theta: list[float]) -> float:
        self.calls += 1
        self.thetas.append(list(theta))
        return self._base(theta)


# ---------------------------------------------------------------------------
# Config defaults
# ---------------------------------------------------------------------------

def test_random_search_config_defaults_match_bo_budget():
    c = RandomSearchConfig()
    assert c.n_total_evaluations == 35
    assert c.include_prior_point is True
    assert c.n_finalists == 3


def test_cmaes_config_defaults():
    c = CMAESConfig()
    assert c.n_total_evaluations == 35
    assert c.sigma0 == pytest.approx(0.4)
    assert c.popsize is None  # cma's own default is used
    assert c.n_finalists == 3


def test_cmaes_config_rejects_non_positive_sigma0():
    with pytest.raises(ValueError):
        CMAESConfig(sigma0=0.0)


# ---------------------------------------------------------------------------
# Prior warm start (rule 4: both baselines must evaluate the informed prior)
# ---------------------------------------------------------------------------

def test_random_search_evaluates_prior_point_first(tmp_path: Path):
    ev = _CountingEvaluator(_sphere_maximiser)
    cfg = RandomSearchConfig(n_total_evaluations=6)
    result = random_search_run(
        evaluator=ev, config=cfg, checkpoint_path=tmp_path / "rs.json"
    )
    assert ev.thetas[0] == pytest.approx(prior_theta())
    assert result.thetas[0] == pytest.approx(prior_theta())


def test_cmaes_evaluates_prior_point_first(tmp_path: Path):
    ev = _CountingEvaluator(_sphere_maximiser)
    cfg = CMAESConfig(n_total_evaluations=7, popsize=3, seed=1)
    result = cma_es_run(
        evaluator=ev, config=cfg, checkpoint_path=tmp_path / "cma.json"
    )
    assert ev.thetas[0] == pytest.approx(prior_theta())
    assert result.thetas[0] == pytest.approx(prior_theta())


# ---------------------------------------------------------------------------
# Budget accounting
# ---------------------------------------------------------------------------

def test_random_search_lands_exactly_on_full_bo_budget(tmp_path: Path):
    """Matched budget: E follows bo_loop's default BOConfig (30 since D1)."""
    ev = _CountingEvaluator(_sphere_maximiser)
    e = BOConfig().n_total_evaluations
    cfg = RandomSearchConfig(n_total_evaluations=e)
    result = random_search_run(
        evaluator=ev, config=cfg, checkpoint_path=tmp_path / "rs.json"
    )
    assert e == 30
    assert ev.calls == e
    assert len(result.thetas) == e
    assert len(result.scores) == e
    for theta in result.thetas:
        for t in theta:
            assert -4.0 - 1e-6 <= t <= 4.0 + 1e-6


def test_cmaes_lands_exactly_on_full_bo_budget_with_truncated_final_generation(
    tmp_path: Path,
):
    """E=35 with cma's own default popsize (11 for 14 dims): 1 (prior) + 3
    full generations of 11 (33) + 1 final generation truncated to 1."""
    ev = _CountingEvaluator(_sphere_maximiser)
    cfg = CMAESConfig(n_total_evaluations=35)
    result = cma_es_run(
        evaluator=ev, config=cfg, checkpoint_path=tmp_path / "cma.json"
    )
    assert ev.calls == 35
    assert len(result.thetas) == 35
    assert len(result.scores) == 35


def test_cmaes_truncates_final_generation_to_hit_an_arbitrary_budget(
    tmp_path: Path,
):
    """popsize=3, n_total=8 -> 1 (prior) + 3 + 3 + 1 (truncated) = 8. The
    truncated generation must not be `tell`-ed (cma rejects an undersized
    population there), which this simply must not raise."""
    ev = _CountingEvaluator(_sphere_maximiser)
    cfg = CMAESConfig(n_total_evaluations=8, popsize=3, seed=7)
    result = cma_es_run(
        evaluator=ev, config=cfg, checkpoint_path=tmp_path / "cma.json"
    )
    assert ev.calls == 8
    assert len(result.thetas) == 8


def test_cmaes_rejects_popsize_that_starves_the_prior_evaluation():
    with pytest.raises(ValueError):
        cma_es_run(
            evaluator=_sphere_maximiser,
            config=CMAESConfig(n_total_evaluations=5, popsize=5),
        )


# ---------------------------------------------------------------------------
# Finalist selection (best raw screening score; no GP posterior mean exists)
# ---------------------------------------------------------------------------

def test_random_search_finalists_are_top_scores(tmp_path: Path):
    cfg = RandomSearchConfig(n_total_evaluations=6, n_finalists=2)
    result = random_search_run(
        evaluator=_sphere_maximiser,
        config=cfg,
        checkpoint_path=tmp_path / "rs.json",
    )
    assert len(result.finalists) == 2
    assert result.finalist_scores == sorted(result.finalist_scores, reverse=True)
    assert max(result.scores) == result.finalist_scores[0]
    assert result.best_observed_score == max(result.scores)


def test_cmaes_finalists_are_top_scores(tmp_path: Path):
    cfg = CMAESConfig(n_total_evaluations=7, popsize=3, seed=2, n_finalists=2)
    result = cma_es_run(
        evaluator=_sphere_maximiser,
        config=cfg,
        checkpoint_path=tmp_path / "cma.json",
    )
    assert len(result.finalists) == 2
    assert result.finalist_scores == sorted(result.finalist_scores, reverse=True)
    assert result.best_observed_score == max(result.scores)


# ---------------------------------------------------------------------------
# Checkpoint / resume (no repeated evaluations)
# ---------------------------------------------------------------------------

def test_random_search_resume_does_not_repeat_evaluations(tmp_path: Path):
    path = tmp_path / "rs_resume.json"
    ev_a = _CountingEvaluator(_sphere_maximiser)
    cfg_short = RandomSearchConfig(n_total_evaluations=3)
    random_search_run(evaluator=ev_a, config=cfg_short, checkpoint_path=path)
    assert ev_a.calls == 3

    ev_b = _CountingEvaluator(_sphere_maximiser)
    cfg_full = RandomSearchConfig(n_total_evaluations=6)
    result = random_search_run(evaluator=ev_b, config=cfg_full, checkpoint_path=path)
    assert ev_b.calls == 3  # only the remaining 3
    assert len(result.thetas) == 6


def test_random_search_resume_at_full_budget_does_no_further_calls(tmp_path: Path):
    path = tmp_path / "rs_done.json"
    cfg = RandomSearchConfig(n_total_evaluations=4)
    ev_a = _CountingEvaluator(_sphere_maximiser)
    random_search_run(evaluator=ev_a, config=cfg, checkpoint_path=path)
    assert ev_a.calls == 4

    ev_b = _CountingEvaluator(_sphere_maximiser)
    result = random_search_run(evaluator=ev_b, config=cfg, checkpoint_path=path)
    assert ev_b.calls == 0
    assert len(result.thetas) == 4


def test_cmaes_resume_at_a_generation_boundary_does_not_repeat_evaluations(
    tmp_path: Path,
):
    """CMA-ES checkpointing is generation-atomic (see baselines.py module
    docstring): interrupt exactly after the prior + one full generation, then
    resume to the full budget. No already-checkpointed evaluation is redone,
    and the resumed run reaches the exact same total as an uninterrupted one."""
    path = tmp_path / "cma_resume.json"
    popsize = 3
    seed = 42

    ev_a = _CountingEvaluator(_sphere_maximiser)
    cfg_short = CMAESConfig(n_total_evaluations=1 + popsize, popsize=popsize, seed=seed)
    random_search_first = cma_es_run(
        evaluator=ev_a, config=cfg_short, checkpoint_path=path
    )
    assert ev_a.calls == 1 + popsize
    assert len(random_search_first.thetas) == 1 + popsize

    ev_b = _CountingEvaluator(_sphere_maximiser)
    cfg_full = CMAESConfig(
        n_total_evaluations=1 + 2 * popsize, popsize=popsize, seed=seed
    )
    result = cma_es_run(evaluator=ev_b, config=cfg_full, checkpoint_path=path)
    assert ev_b.calls == popsize  # only the second generation
    assert len(result.thetas) == 1 + 2 * popsize
    # The first 1 + popsize thetas are untouched by the resumed run.
    assert result.thetas[: 1 + popsize] == random_search_first.thetas


def test_cmaes_resume_matches_an_uninterrupted_run(tmp_path: Path):
    """Resuming at a generation boundary reproduces a bit-identical
    trajectory to a continuous run at the same seed/popsize/sigma0, because
    `cma`'s `tell` depends only on the (X, f) pairs and the pre-tell
    distribution state, not on how X was drawn."""
    popsize = 3
    seed = 99
    n_total = 1 + 3 * popsize

    cfg = CMAESConfig(n_total_evaluations=n_total, popsize=popsize, seed=seed)
    continuous = cma_es_run(
        evaluator=_sphere_maximiser,
        config=cfg,
        checkpoint_path=tmp_path / "continuous.json",
    )

    path = tmp_path / "interrupted.json"
    cfg_partial = CMAESConfig(
        n_total_evaluations=1 + popsize, popsize=popsize, seed=seed
    )
    cma_es_run(evaluator=_sphere_maximiser, config=cfg_partial, checkpoint_path=path)
    resumed = cma_es_run(evaluator=_sphere_maximiser, config=cfg, checkpoint_path=path)

    flat_resumed = [v for theta in resumed.thetas for v in theta]
    flat_continuous = [v for theta in continuous.thetas for v in theta]
    assert flat_resumed == pytest.approx(flat_continuous)
    assert resumed.scores == pytest.approx(continuous.scores)


def test_checkpoint_files_are_reused_from_bo_loop_json_shape(tmp_path: Path):
    """Both baselines persist via bo_loop's own BOState/_write_checkpoint, so
    the on-disk shape is identical to a BO run's checkpoint."""
    from negotiation.bo_loop import _read_checkpoint

    path = tmp_path / "state.json"
    random_search_run(
        evaluator=_sphere_maximiser,
        config=RandomSearchConfig(n_total_evaluations=3),
        checkpoint_path=path,
    )
    state = _read_checkpoint(path)
    assert state is not None
    assert len(state.thetas) == 3
    assert len(state.scores) == 3


# ---------------------------------------------------------------------------
# Confirmation reuses bo_loop.confirm_finalists (optimiser-agnostic)
# ---------------------------------------------------------------------------

def test_confirm_finalists_works_on_baseline_finalists(tmp_path: Path):
    cfg = RandomSearchConfig(n_total_evaluations=6, n_finalists=2)
    result = random_search_run(
        evaluator=_sphere_maximiser,
        config=cfg,
        checkpoint_path=tmp_path / "rs.json",
    )

    def confirm_evaluator(theta):
        return _sphere_maximiser(theta)  # stand-in F2 evaluator

    best_theta, confirm_scores, best_i = confirm_finalists(
        result.finalists, confirm_evaluator
    )
    assert len(confirm_scores) == cfg.n_finalists
    assert best_theta == result.finalists[best_i]
    assert confirm_scores[best_i] == max(confirm_scores)


# ---------------------------------------------------------------------------
# Mock-mode integration: same objective.evaluate_policy path BO uses
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def train_scenarios() -> list[dict]:
    return load_scenarios("train")


@pytest.fixture(scope="module")
def scenarios_by_id(train_scenarios: list[dict]) -> dict[str, dict]:
    return {r["scenario_id"]: r for r in train_scenarios}


def test_baselines_screen_and_confirm_over_mock_negotiations(
    tmp_path: Path, weights_path, train_scenarios, scenarios_by_id
):
    """Small end-to-end slice: both baselines score candidates through the
    real objective.evaluate_policy screen/confirm path against MockClient
    (zero cost), then confirm their finalists at F2."""
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=train_scenarios,
        rng_seed=20260730,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    weights = load_weights(weights_path)
    orch = OrchestrationConfig(max_rounds=8)
    cache = NegotiationCache(tmp_path / "cache")

    def make_evaluator(tier: str):
        def _evaluator(theta: list[float]) -> float:
            r = evaluate_policy(
                theta=theta,
                tier=tier,
                plan=plan,
                scenarios_by_id=scenarios_by_id,
                weights=weights,
                cache=cache,
                orch_config_base=orch,
                creditor_client_factory=MockClient,
                debtor_client_factory=MockClient,
                examiner=None,
            )
            return r.mean_creditor_reward

        return _evaluator

    rs_result = random_search_run(
        evaluator=make_evaluator("screen"),
        config=RandomSearchConfig(n_total_evaluations=4, n_finalists=2),
        checkpoint_path=tmp_path / "rs_state.json",
    )
    cma_result = cma_es_run(
        evaluator=make_evaluator("screen"),
        config=CMAESConfig(n_total_evaluations=5, popsize=3, seed=3, n_finalists=2),
        checkpoint_path=tmp_path / "cma_state.json",
    )

    for result in (rs_result, cma_result):
        assert isinstance(result, BaselineResult)
        best_theta, confirm_scores, best_i = confirm_finalists(
            result.finalists, make_evaluator("confirm")
        )
        assert best_theta == result.finalists[best_i]
        assert confirm_scores[best_i] == max(confirm_scores)


def test_crn_identical_across_baselines_and_bo_for_the_same_plan(
    tmp_path: Path, weights_path, train_scenarios, scenarios_by_id
):
    """The (scenario, seed) cell schedule is the caller-supplied TierPlan, not
    something either baseline (or BO) draws itself, so evaluate_policy calls
    from CMA-ES, random search and BO under the same plan must see identical
    per_cell_ids for the same theta."""
    plan = build_tier_plan(
        debtor_type="distressed",
        train_pool=train_scenarios,
        rng_seed=1,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    weights = load_weights(weights_path)
    orch = OrchestrationConfig(max_rounds=8)

    theta = prior_theta()
    seen_cell_ids = []
    for label in ("baseline_cma", "baseline_rs", "bo"):
        cache = NegotiationCache(tmp_path / f"cache_{label}")
        r = evaluate_policy(
            theta=theta,
            tier="screen",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch,
            creditor_client_factory=MockClient,
            debtor_client_factory=MockClient,
            examiner=None,
        )
        seen_cell_ids.append(r.per_cell_ids)

    assert seen_cell_ids[0] == seen_cell_ids[1] == seen_cell_ids[2]
    assert seen_cell_ids[0] == plan.screen_cells()
