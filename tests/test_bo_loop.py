"""Tests for the BoTorch BO loop (bo_loop.py).

Mock-first: the evaluator is a pure Python function so no LLM calls are made.
Covers: initial design (prior first, then Sobol), acquisition budget, the
raw-space acquisition baseline, the QMC sampler wiring, checkpoint round-trip
and completeness, fingerprinted resume (trajectory-identical, and refused on a
mismatch), and finalist ranking. A tiny end-to-end run with a synthetic
quadratic objective proves the plumbing to BoTorch is correct.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import pytest
import torch

from negotiation import bo_loop
from negotiation.bo_loop import (
    CHECKPOINT_VERSION,
    BOConfig,
    BOResult,
    BOState,
    _read_checkpoint,
    _write_checkpoint,
    bo_run,
    confirm_finalists,
)
from negotiation.encoding import BOX_HIGH, BOX_LOW, N_PARAMS, prior_theta


# Silence gpytorch's "input has features not in feature_names" and BoTorch
# "input is not scaled" warnings; the tests intentionally use tiny data.
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)


# ---------------------------------------------------------------------------
# Synthetic objectives and helpers
# ---------------------------------------------------------------------------

def _sphere_maximiser(theta: list[float]) -> float:
    """Maximum at the origin; smooth quadratic; guarantees a fittable GP.

    Score = -|theta|^2 / N_PARAMS, so the range is bounded and moderate.
    """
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


class _Interrupt(Exception):
    """Simulates a crash or kill signal partway through a run."""


class _InterruptingEvaluator(_CountingEvaluator):
    """Evaluates normally for `stop_after` calls, then raises."""

    def __init__(self, base, stop_after: int):
        super().__init__(base)
        self._stop_after = stop_after

    def __call__(self, theta: list[float]) -> float:
        if self.calls >= self._stop_after:
            raise _Interrupt(f"killed after {self.calls} evaluations")
        return super().__call__(theta)


class _FakeTierPlan:
    """Duck-typed stand-in for objective.TierPlan.

    bo_loop reads only the public fields and `cells_for`, so the tests do not
    need the real scenario pool. Kept structurally identical to the real
    TierPlan (screen scenarios/seeds are subsets of confirm).
    """

    def __init__(
        self,
        debtor_type="staller",
        screen_scenario_ids=("s-1", "s-2"),
        confirm_scenario_ids=("s-1", "s-2", "s-3"),
        screen_seeds=(1, 2),
        confirm_seeds=(1, 2, 3),
    ):
        self.debtor_type = debtor_type
        self.screen_scenario_ids = tuple(screen_scenario_ids)
        self.confirm_scenario_ids = tuple(confirm_scenario_ids)
        self.screen_seeds = tuple(screen_seeds)
        self.confirm_seeds = tuple(confirm_seeds)

    def cells_for(self, tier: str) -> list[tuple[str, int]]:
        if tier == "screen":
            return [
                (sid, s) for sid in self.screen_scenario_ids for s in self.screen_seeds
            ]
        if tier == "confirm":
            return [
                (sid, s)
                for sid in self.confirm_scenario_ids
                for s in self.confirm_seeds
            ]
        raise ValueError(tier)


def _flat(thetas) -> list[float]:
    """Flatten a list of thetas; pytest.approx compares flat number sequences."""
    return [float(v) for theta in thetas for v in theta]


def _small_cfg(**overrides) -> BOConfig:
    base = dict(
        n_initial_sobol=4,
        include_prior_point=True,
        n_total_evaluations=9,
        batch_size=2,
        n_finalists=2,
        acqf_num_restarts=2,  # tiny for speed
        acqf_raw_samples=32,
        acqf_mc_samples=16,
    )
    base.update(overrides)
    return BOConfig(**base)


class _AcqfSpy:
    """Wraps qLogNoisyExpectedImprovement, recording its construction kwargs."""

    def __init__(self, real):
        self._real = real
        self.calls: list[dict] = []

    def __call__(self, **kwargs):
        self.calls.append(
            {
                "X_baseline": kwargs["X_baseline"].detach().clone(),
                "sampler": kwargs.get("sampler"),
            }
        )
        return self._real(**kwargs)


# ---------------------------------------------------------------------------
# Config and state
# ---------------------------------------------------------------------------

def test_bo_config_rejects_initial_design_larger_than_budget():
    with pytest.raises(ValueError):
        BOConfig(n_initial_sobol=40, include_prior_point=True, n_total_evaluations=17)


def test_bo_config_defaults_match_spec():
    # E=30 / Sobol 12 since deviation D1 (2026-08-03 DESIGN RULING 1,
    # DEVIATIONS.md); 17 guided iterations preserved above the 15 floor.
    c = BOConfig()
    assert c.n_initial_sobol == 12
    assert c.include_prior_point is True
    assert c.n_total_evaluations == 30
    assert c.batch_size == 4
    assert c.n_finalists == 3
    assert c.acqf_mc_samples == 128
    assert c.acqf_num_restarts == 10
    assert c.acqf_raw_samples == 512
    assert (c.box_low, c.box_high) == (-4.0, 4.0)


def test_checkpoint_round_trip(tmp_path: Path):
    path = tmp_path / "state.json"
    state = BOState(
        thetas=[[0.0] * N_PARAMS, [1.0] * N_PARAMS],
        scores=[0.1, 0.2],
        initial_designs_consumed=2,
        eval_tiers=["screen", "screen"],
        eval_cells=[[("s-1", 1)], [("s-1", 1)]],
        pending_batch=[[2.0] * N_PARAMS],
        fingerprint={"bo_config": {"n_total_evaluations": 2}},
    )
    _write_checkpoint(state, path)
    loaded = _read_checkpoint(path)
    assert loaded is not None
    assert loaded.thetas == state.thetas
    assert loaded.scores == state.scores
    assert loaded.initial_designs_consumed == state.initial_designs_consumed
    assert loaded.eval_tiers == state.eval_tiers
    assert loaded.eval_cells == state.eval_cells
    assert loaded.pending_batch == state.pending_batch
    assert loaded.fingerprint == state.fingerprint


def test_read_checkpoint_returns_none_on_missing(tmp_path: Path):
    assert _read_checkpoint(tmp_path / "nope.json") is None


def test_read_checkpoint_rejects_pre_fingerprint_version_1_payload(tmp_path: Path):
    """A version-1 checkpoint has no run fingerprint and no per-evaluation
    tier, so it cannot be attributed to a design and must be refused rather
    than silently resumed."""
    path = tmp_path / "old.json"
    path.write_text(
        json.dumps(
            {
                "thetas": [[0.0] * N_PARAMS],
                "scores": [0.0],
                "initial_designs_consumed": 1,
            }
        )
    )
    with pytest.raises(ValueError, match="version-1"):
        _read_checkpoint(path)


# ---------------------------------------------------------------------------
# Initial design
# ---------------------------------------------------------------------------

def test_initial_design_puts_prior_first(tmp_path: Path):
    """The informed prior must be evaluation index 0 when included, so its
    warm-start information enters the GP from the very first fit."""
    cfg = BOConfig(
        n_initial_sobol=3,
        include_prior_point=True,
        n_total_evaluations=4,  # 3 sobol + prior; no acquisition
        batch_size=1,
    )
    ev = _CountingEvaluator(_sphere_maximiser)
    result = bo_run(evaluator=ev, config=cfg, checkpoint_path=tmp_path / "st.json")
    # First evaluated theta is exactly prior_theta().
    assert ev.thetas[0] == pytest.approx(prior_theta())
    # Total evaluations equals the budget.
    assert len(result.thetas) == cfg.n_total_evaluations


def test_initial_design_without_prior_is_all_sobol(tmp_path: Path):
    cfg = BOConfig(
        n_initial_sobol=4,
        include_prior_point=False,
        n_total_evaluations=4,
        batch_size=1,
    )
    ev = _CountingEvaluator(_sphere_maximiser)
    bo_run(evaluator=ev, config=cfg, checkpoint_path=tmp_path / "st.json")
    # None of the evaluated points should coincide with prior_theta().
    for t in ev.thetas:
        assert t != prior_theta()


# ---------------------------------------------------------------------------
# End-to-end (small budget)
# ---------------------------------------------------------------------------

def test_end_to_end_small_run_returns_valid_result(tmp_path: Path):
    """A tiny BO run (4 sobol + prior initial, 4 acquisition-driven) returns a
    BOResult with finalists ranked by GP posterior mean."""
    cfg = _small_cfg(n_finalists=3)
    ev = _CountingEvaluator(_sphere_maximiser)
    result = bo_run(evaluator=ev, config=cfg, checkpoint_path=tmp_path / "st.json")
    assert isinstance(result, BOResult)
    assert len(result.thetas) == cfg.n_total_evaluations
    assert len(result.scores) == cfg.n_total_evaluations
    assert len(result.finalists) == cfg.n_finalists
    assert len(result.finalist_posterior_means) == cfg.n_finalists
    # All evaluated thetas are inside the box.
    for theta in result.thetas:
        for t in theta:
            assert BOX_LOW - 1e-6 <= t <= BOX_HIGH + 1e-6
    # The best_observed report matches the max of scores.
    assert result.best_observed_score == max(result.scores)
    assert ev.calls == cfg.n_total_evaluations


def test_bo_batch_size_respects_remaining_budget(tmp_path: Path):
    """If the remaining budget is less than batch_size, the loop trims the
    batch rather than overshooting."""
    cfg = BOConfig(
        n_initial_sobol=3,
        include_prior_point=True,
        n_total_evaluations=6,  # 4 initial + 2 acquisition
        batch_size=4,  # would overshoot if not trimmed
        n_finalists=2,
        acqf_num_restarts=2,
        acqf_raw_samples=32,
        acqf_mc_samples=16,
    )
    ev = _CountingEvaluator(_sphere_maximiser)
    result = bo_run(evaluator=ev, config=cfg, checkpoint_path=tmp_path / "st.json")
    assert len(result.thetas) == cfg.n_total_evaluations
    assert ev.calls == cfg.n_total_evaluations


# ---------------------------------------------------------------------------
# Acquisition wiring (regression tests)
# ---------------------------------------------------------------------------

def test_acquisition_baseline_is_the_raw_untransformed_design(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """REGRESSION: X_baseline must be the raw thetas in the [-4, +4] box.

    The GP owns a Normalize input transform, so `gp.train_inputs[0]` (which an
    earlier version passed) returns the already-normalised inputs in the unit
    cube; qLogNEI then normalises them a second time and collapses the whole
    observed set towards the centre of the box. This test fails under that
    behaviour on two counts: the captured baseline would lie inside [0, 1], and
    it would not equal the evaluated thetas.
    """
    spy = _AcqfSpy(bo_loop.qLogNoisyExpectedImprovement)
    monkeypatch.setattr(bo_loop, "qLogNoisyExpectedImprovement", spy)

    cfg = _small_cfg()
    ev = _CountingEvaluator(_sphere_maximiser)
    result = bo_run(evaluator=ev, config=cfg, checkpoint_path=tmp_path / "st.json")

    n_initial = cfg.n_initial_sobol + 1
    assert len(spy.calls) == 2  # 4 acquisition evaluations at q=2
    for k, call in enumerate(spy.calls):
        baseline = call["X_baseline"]
        expected = torch.tensor(
            result.thetas[: n_initial + k * cfg.batch_size], dtype=torch.double
        )
        assert baseline.shape == expected.shape
        assert torch.allclose(baseline, expected)
        # Sanity guard on the specific failure mode: normalised inputs live in
        # the unit cube, raw logits do not.
        assert baseline.min().item() < 0.0
        assert baseline.max().item() > 1.0


def test_acquisition_uses_seeded_sobol_qmc_sampler_with_configured_samples(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """REGRESSION: `acqf_mc_samples` was a dead config field; the spec fixes
    128 QMC base samples, so a seeded SobolQMCNormalSampler must be wired in."""
    spy = _AcqfSpy(bo_loop.qLogNoisyExpectedImprovement)
    monkeypatch.setattr(bo_loop, "qLogNoisyExpectedImprovement", spy)

    cfg = _small_cfg(acqf_mc_samples=32)
    bo_run(
        evaluator=_CountingEvaluator(_sphere_maximiser),
        config=cfg,
        checkpoint_path=tmp_path / "st.json",
    )
    assert spy.calls
    for call in spy.calls:
        sampler = call["sampler"]
        assert isinstance(sampler, bo_loop.SobolQMCNormalSampler)
        assert sampler.sample_shape == torch.Size([cfg.acqf_mc_samples])
        assert sampler.seed is not None


def test_repeated_runs_with_same_seed_reproduce_the_trajectory(tmp_path: Path):
    """The pre-registered replicate design requires a reproducible trajectory:
    same seed, same config, same candidates. Unseeded acquisition optimisation
    (initial conditions, baseline pruning, QMC draws) breaks this."""
    cfg = _small_cfg()
    a = _CountingEvaluator(_sphere_maximiser)
    b = _CountingEvaluator(_sphere_maximiser)
    ra = bo_run(evaluator=a, config=cfg, checkpoint_path=tmp_path / "a.json")
    rb = bo_run(evaluator=b, config=cfg, checkpoint_path=tmp_path / "b.json")
    assert _flat(ra.thetas) == pytest.approx(_flat(rb.thetas))
    assert ra.scores == pytest.approx(rb.scores)
    assert _flat(ra.finalists) == pytest.approx(_flat(rb.finalists))


# ---------------------------------------------------------------------------
# Checkpoint completeness
# ---------------------------------------------------------------------------

def test_checkpoint_records_logits_tier_seed_block_and_score(tmp_path: Path):
    """The spec requires (logits, fidelity/tier, seed block, score) per
    evaluation. The tier and the exact cell block go on every evaluation, and
    the seed block plus the design identity go in the run fingerprint."""
    plan = _FakeTierPlan()
    cfg = _small_cfg()
    path = tmp_path / "st.json"
    result = bo_run(
        evaluator=_CountingEvaluator(_sphere_maximiser),
        config=cfg,
        checkpoint_path=path,
        tier_plan=plan,
        search_tier="screen",
    )
    data = json.loads(path.read_text())
    assert data["version"] == CHECKPOINT_VERSION
    e = cfg.n_total_evaluations
    assert len(data["thetas"]) == e
    assert len(data["scores"]) == e
    assert data["eval_tiers"] == ["screen"] * e
    assert len(data["eval_cells"]) == e
    assert all(len(t) == N_PARAMS for t in data["thetas"])
    expected_cells = [list(c) for c in plan.cells_for("screen")]
    for cells in data["eval_cells"]:
        assert cells == expected_cells

    fp = data["fingerprint"]
    assert fp["search_tier"] == "screen"
    assert fp["bo_config"]["n_total_evaluations"] == cfg.n_total_evaluations
    assert fp["bo_config"]["sobol_seed"] == cfg.sobol_seed
    assert fp["bo_config"]["acqf_mc_samples"] == cfg.acqf_mc_samples
    assert fp["tier_plan"]["debtor_type"] == plan.debtor_type
    assert fp["tier_plan"]["screen_seeds"] == list(plan.screen_seeds)
    assert fp["tier_plan"]["confirm_seeds"] == list(plan.confirm_seeds)
    assert fp["tier_plan"]["screen_scenario_ids"] == list(plan.screen_scenario_ids)
    assert fp["tier_plan"]["confirm_scenario_ids"] == list(plan.confirm_scenario_ids)
    assert result.fingerprint == fp
    assert result.eval_tiers == ["screen"] * e


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("stop_after", [3, 5, 6, 8])
def test_resume_reproduces_the_uninterrupted_trajectory(
    tmp_path: Path, stop_after: int
):
    """Interrupt at k evaluations (inside the initial design, on an acquisition
    batch boundary, and mid acquisition batch), resume with the same config,
    and land on exactly the trajectory the uninterrupted run took. Asserting
    only the resumed call count would also pass if the resumed run wandered
    onto a different design, so the full trajectory is checked instead."""
    cfg = _small_cfg()
    plan = _FakeTierPlan()

    # Reference: one uninterrupted run.
    ref_ev = _CountingEvaluator(_sphere_maximiser)
    reference = bo_run(
        evaluator=ref_ev,
        config=cfg,
        checkpoint_path=tmp_path / "reference.json",
        tier_plan=plan,
    )
    assert ref_ev.calls == cfg.n_total_evaluations

    # Interrupted: same config, killed after `stop_after` evaluations.
    path = tmp_path / "resume.json"
    killed = _InterruptingEvaluator(_sphere_maximiser, stop_after=stop_after)
    with pytest.raises(_Interrupt):
        bo_run(
            evaluator=killed,
            config=cfg,
            checkpoint_path=path,
            tier_plan=plan,
        )
    assert killed.calls == stop_after
    on_disk = _read_checkpoint(path)
    assert on_disk is not None
    assert on_disk.n_evaluations() == stop_after

    # Resume with the same config and finish.
    resumed_ev = _CountingEvaluator(_sphere_maximiser)
    resumed = bo_run(
        evaluator=resumed_ev,
        config=cfg,
        checkpoint_path=path,
        tier_plan=plan,
    )

    # Only the missing evaluations were paid for.
    assert resumed_ev.calls == cfg.n_total_evaluations - stop_after
    assert len(resumed.thetas) == cfg.n_total_evaluations
    # The resumed tail is exactly the reference tail, and the head is untouched.
    assert _flat(resumed.thetas) == pytest.approx(_flat(reference.thetas))
    assert resumed.scores == pytest.approx(reference.scores)
    assert _flat(resumed_ev.thetas) == pytest.approx(
        _flat(reference.thetas[stop_after:])
    )
    # No candidate was evaluated twice.
    assert len({tuple(t) for t in resumed.thetas}) == len(resumed.thetas)
    # Provenance stayed complete and aligned across the interrupt.
    assert resumed.eval_tiers == ["screen"] * cfg.n_total_evaluations
    # And the recommendation is the same, so a replicate is truly a replicate.
    assert _flat(resumed.finalists) == pytest.approx(_flat(reference.finalists))


def test_resume_when_checkpoint_already_at_budget_does_no_further_calls(
    tmp_path: Path,
):
    cfg = BOConfig(
        n_initial_sobol=2,
        include_prior_point=False,
        n_total_evaluations=2,
        batch_size=1,
        n_finalists=1,
        acqf_num_restarts=2,
        acqf_raw_samples=32,
        acqf_mc_samples=16,
    )
    path = tmp_path / "done.json"
    ev_a = _CountingEvaluator(_sphere_maximiser)
    bo_run(evaluator=ev_a, config=cfg, checkpoint_path=path)
    assert ev_a.calls == 2

    ev_b = _CountingEvaluator(_sphere_maximiser)
    result = bo_run(evaluator=ev_b, config=cfg, checkpoint_path=path)
    assert ev_b.calls == 0
    assert len(result.thetas) == 2


def test_resume_with_mismatched_config_is_refused(tmp_path: Path):
    """Changing the BOConfig between runs on the same checkpoint would mix two
    designs in one evaluation history. It must raise, not proceed."""
    path = tmp_path / "st.json"
    cfg = _small_cfg()
    killed = _InterruptingEvaluator(_sphere_maximiser, stop_after=3)
    with pytest.raises(_Interrupt):
        bo_run(evaluator=killed, config=cfg, checkpoint_path=path)

    other = _small_cfg(sobol_seed=cfg.sobol_seed + 1)
    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=other,
            checkpoint_path=path,
        )

    # A different initial-design shape is equally refused.
    other2 = _small_cfg(n_initial_sobol=5, n_total_evaluations=10)
    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=other2,
            checkpoint_path=path,
        )


def test_resume_with_mismatched_tier_plan_is_refused(tmp_path: Path):
    """The TierPlan is the run's common-random-number schedule. Resuming under
    a different schedule breaks the pairing every comparison relies on."""
    path = tmp_path / "st.json"
    cfg = _small_cfg()
    plan = _FakeTierPlan()
    killed = _InterruptingEvaluator(_sphere_maximiser, stop_after=3)
    with pytest.raises(_Interrupt):
        bo_run(
            evaluator=killed, config=cfg, checkpoint_path=path, tier_plan=plan
        )

    # Different seed block.
    other_seeds = _FakeTierPlan(screen_seeds=(1, 3), confirm_seeds=(1, 2, 3))
    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=cfg,
            checkpoint_path=path,
            tier_plan=other_seeds,
        )

    # Different scenario membership.
    other_scen = _FakeTierPlan(
        screen_scenario_ids=("s-1", "s-3"),
        confirm_scenario_ids=("s-1", "s-2", "s-3"),
    )
    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=cfg,
            checkpoint_path=path,
            tier_plan=other_scen,
        )

    # Dropping the plan entirely is also a mismatch.
    with pytest.raises(ValueError, match="refusing to resume"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=cfg,
            checkpoint_path=path,
            tier_plan=None,
        )

    # The matching plan still resumes.
    resumed = bo_run(
        evaluator=_CountingEvaluator(_sphere_maximiser),
        config=cfg,
        checkpoint_path=path,
        tier_plan=_FakeTierPlan(),
    )
    assert len(resumed.thetas) == cfg.n_total_evaluations


def test_resume_refuses_a_checkpoint_with_no_fingerprint(tmp_path: Path):
    """A version-2 checkpoint written by something other than bo_run (the
    baseline optimisers reuse BOState as a plain ledger) has no fingerprint and
    cannot be attributed to a BO design."""
    path = tmp_path / "st.json"
    _write_checkpoint(
        BOState(
            thetas=[[0.0] * N_PARAMS],
            scores=[0.0],
            initial_designs_consumed=1,
        ),
        path,
    )
    with pytest.raises(ValueError, match="no run fingerprint"):
        bo_run(
            evaluator=_CountingEvaluator(_sphere_maximiser),
            config=_small_cfg(),
            checkpoint_path=path,
        )


# ---------------------------------------------------------------------------
# Finalist confirmation
# ---------------------------------------------------------------------------

def test_confirm_finalists_picks_argmax():
    finalists = [[0.0] * N_PARAMS, [1.0] * N_PARAMS, [-1.0] * N_PARAMS]

    def evaluator(theta):
        # Prefer the middle one.
        return -abs(sum(theta) - float(N_PARAMS))

    best, scores, best_i = confirm_finalists(finalists, evaluator)
    assert best == finalists[1]
    assert best_i == 1
    assert scores[best_i] == max(scores)
