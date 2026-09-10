"""End-to-end mock-mode integration of BO + objective + orchestrator.

Confirms the whole tuning-loop vertical slice runs without real API calls:
BoTorch proposes candidates, the objective evaluator runs mock negotiations
under the CRN plan, the reward function scores at the pinned w_rel, and the
BO loop lands on a finalist set that is confirmable at F2. Small budget so
the test finishes in seconds.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import pytest

from negotiation.bo_loop import BOConfig, _read_checkpoint, bo_run, confirm_finalists
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.encoding import N_PARAMS
from negotiation.mock_client import MockClient
from negotiation.objective import build_tier_plan, evaluate_policy
from negotiation.orchestrator import OrchestrationConfig
from negotiation.splits import load_scenarios


warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)


def test_bo_end_to_end_over_mock_negotiations(tmp_path: Path, weights_path):
    """Small BO run (5 initial + 3 acquisition = 8 total) against the mock,
    then confirm the finalists at F2. Verifies the full tuning-loop
    plumbing: encoding -> orchestrator -> reward -> BO -> finalist confirm."""
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=train,
        rng_seed=20260730,
        n_screen_scenarios=3,  # tiny, mock is deterministic
        n_confirm_scenarios=5,
        screen_seeds=(1, 2),
        confirm_seeds=(1, 2, 3),
    )
    weights = load_weights(weights_path)
    orch = OrchestrationConfig(max_rounds=8)
    cache = NegotiationCache(tmp_path / "cache")

    def screen_evaluator(theta: list[float]) -> float:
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
        return r.mean_creditor_reward

    def confirm_evaluator(theta: list[float]) -> float:
        r = evaluate_policy(
            theta=theta,
            tier="confirm",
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

    cfg = BOConfig(
        n_initial_sobol=4,
        include_prior_point=True,
        n_total_evaluations=8,
        batch_size=2,
        n_finalists=2,
        acqf_num_restarts=2,
        acqf_raw_samples=32,
    )

    result = bo_run(
        evaluator=screen_evaluator,
        config=cfg,
        checkpoint_path=tmp_path / "bo_state.json",
        tier_plan=plan,
        search_tier="screen",
    )
    assert len(result.thetas) == cfg.n_total_evaluations
    assert len(result.finalists) == cfg.n_finalists

    # The checkpoint's tier-plan fingerprint is serialised from the real
    # TierPlan's public fields (bo_loop does not import objective.py), so this
    # asserts the interface between the two modules.
    state = json.loads((tmp_path / "bo_state.json").read_text())
    fp_plan = state["fingerprint"]["tier_plan"]
    assert fp_plan["debtor_type"] == plan.debtor_type
    assert fp_plan["screen_scenario_ids"] == list(plan.screen_scenario_ids)
    assert fp_plan["confirm_scenario_ids"] == list(plan.confirm_scenario_ids)
    assert fp_plan["screen_seeds"] == list(plan.screen_seeds)
    assert fp_plan["confirm_seeds"] == list(plan.confirm_seeds)
    # Every evaluation records its tier and its exact (scenario, seed) block.
    assert state["eval_tiers"] == ["screen"] * cfg.n_total_evaluations
    expected_cells = [list(c) for c in plan.screen_cells()]
    assert all(c == expected_cells for c in state["eval_cells"])

    # Confirm the finalists at F2: this must reuse the finalists' screen
    # records from the cache (screen cells are a subset of confirm cells) and
    # only newly generate the top-up.
    best_theta, confirm_scores, best_i = confirm_finalists(
        result.finalists, confirm_evaluator
    )
    assert len(confirm_scores) == cfg.n_finalists
    assert best_theta == result.finalists[best_i]
    assert confirm_scores[best_i] == max(confirm_scores)


class _Killed(Exception):
    """Simulates the tuning run being killed partway through."""


def _screen_evaluator_factory(plan, scenarios_by_id, weights, cache, orch):
    """A screen-tier evaluator over mock negotiations that counts its calls and
    can be told to die after `stop_after` evaluations."""

    class _Ev:
        def __init__(self, stop_after=None):
            self.calls = 0
            self.thetas: list[list[float]] = []
            self._stop_after = stop_after

        def __call__(self, theta):
            if self._stop_after is not None and self.calls >= self._stop_after:
                raise _Killed(f"killed after {self.calls} evaluations")
            self.calls += 1
            self.thetas.append(list(theta))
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
            return r.mean_creditor_reward

    return _Ev


def test_bo_resume_lands_on_the_uninterrupted_trajectory(tmp_path: Path, weights_path):
    """A run killed mid-acquisition-batch and resumed with the same config and
    TierPlan reproduces exactly the trajectory it would have followed
    uninterrupted, and pays only for the evaluations it had not reached.

    Asserting only the resumed call count (as an earlier version of this test
    did) passes even when the resumed run wanders onto a different design, so
    the thetas themselves are compared.
    """
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    plan = build_tier_plan(
        debtor_type="distressed",
        train_pool=train,
        rng_seed=1,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    weights = load_weights(weights_path)
    orch = OrchestrationConfig(max_rounds=8)
    cache = NegotiationCache(tmp_path / "cache")
    make_ev = _screen_evaluator_factory(plan, scenarios_by_id, weights, cache, orch)

    cfg = BOConfig(
        n_initial_sobol=3,
        include_prior_point=True,
        n_total_evaluations=6,  # 4 initial + 2 acquisition at q=2
        batch_size=2,
        n_finalists=2,
        acqf_num_restarts=2,
        acqf_raw_samples=32,
        acqf_mc_samples=16,
    )

    # Reference: uninterrupted.
    ref_ev = make_ev()
    reference = bo_run(
        evaluator=ref_ev,
        config=cfg,
        checkpoint_path=tmp_path / "reference.json",
        tier_plan=plan,
    )
    assert ref_ev.calls == cfg.n_total_evaluations

    # Killed after 5 evaluations, i.e. one candidate into the first acquisition
    # batch, so the pending candidate must survive the restart.
    path = tmp_path / "state.json"
    killed = make_ev(stop_after=5)
    with pytest.raises(_Killed):
        bo_run(evaluator=killed, config=cfg, checkpoint_path=path, tier_plan=plan)
    assert killed.calls == 5
    on_disk = _read_checkpoint(path)
    assert on_disk is not None
    assert on_disk.n_evaluations() == 5
    assert on_disk.pending_batch  # the unevaluated remainder of the batch

    # Resume: same config, same TierPlan.
    resumed_ev = make_ev()
    resumed = bo_run(
        evaluator=resumed_ev, config=cfg, checkpoint_path=path, tier_plan=plan
    )
    assert resumed_ev.calls == cfg.n_total_evaluations - 5
    assert len(resumed.thetas) == cfg.n_total_evaluations
    flat_resumed = [v for t in resumed.thetas for v in t]
    flat_reference = [v for t in reference.thetas for v in t]
    assert flat_resumed == pytest.approx(flat_reference)
    assert resumed.scores == pytest.approx(reference.scores)
    # No candidate was evaluated twice across the interrupt.
    assert len({tuple(t) for t in resumed.thetas}) == len(resumed.thetas)
    assert resumed.eval_tiers == ["screen"] * cfg.n_total_evaluations


def test_bo_resume_refuses_a_different_tier_plan(tmp_path: Path, weights_path):
    """The TierPlan is the run's CRN schedule. Resuming a checkpoint under a
    different schedule would break the pairing every comparison relies on, so
    it must raise rather than continue."""
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights = load_weights(weights_path)
    orch = OrchestrationConfig(max_rounds=8)
    cache = NegotiationCache(tmp_path / "cache")

    plan_a = build_tier_plan(
        debtor_type="distressed",
        train_pool=train,
        rng_seed=1,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    plan_b = build_tier_plan(
        debtor_type="distressed",
        train_pool=train,
        rng_seed=99,  # a different draw, hence a different CRN schedule
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    assert plan_a.confirm_scenario_ids != plan_b.confirm_scenario_ids

    cfg = BOConfig(
        n_initial_sobol=2,
        include_prior_point=True,
        n_total_evaluations=3,
        batch_size=1,
        n_finalists=2,
        acqf_num_restarts=2,
        acqf_raw_samples=32,
        acqf_mc_samples=16,
    )
    path = tmp_path / "state.json"
    make_ev = _screen_evaluator_factory(plan_a, scenarios_by_id, weights, cache, orch)
    killed = make_ev(stop_after=2)
    with pytest.raises(_Killed):
        bo_run(evaluator=killed, config=cfg, checkpoint_path=path, tier_plan=plan_a)

    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=make_ev(), config=cfg, checkpoint_path=path, tier_plan=plan_b
        )
