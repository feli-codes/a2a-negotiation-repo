"""BoTorch Bayesian-optimisation loop for one tuning run.

Implements docs/design/F2F3F4_Optimiser_Mechanics.md Section 1 and the
2026-07-29 DESIGN ANSWER that fixed the configuration:

- Search space: 14 unconstrained softmax logits in the box [-4, +4] (per
  encoding.py: 12 transition + 2 opener).
- Surrogate: `SingleTaskGP` with the default Matern-5/2 ARD kernel and the
  dimension-scaled log-normal length-scale prior (Hvarfner et al. 2024,
  BoTorch default); Normalize input to unit cube, Standardize outputs;
  inferred homoskedastic Gaussian noise.
- Acquisition: `qLogNoisyExpectedImprovement`, sequential-greedy optimisation
  with a seeded `SobolQMCNormalSampler`.
- Initial design: scrambled Sobol points plus one informed-prior point.
- Recommendation: top M observed points by GP posterior mean, best-observed
  always included, confirmed at F2.

Batch size, budget and the other numeric settings are the `BOConfig` defaults
below rather than being restated here.

Two invariants the code cannot show on its own:

Raw-space acquisition baseline. The GP owns a `Normalize` input transform, so
in eval mode `gp.train_inputs[0]` is already in the unit cube. Passing it to
`qLogNoisyExpectedImprovement` as `X_baseline` would normalise it twice and
collapse the observed set towards the centre of the box, so the raw design
matrix is threaded explicitly into `_propose_batch` instead.

Trajectory reproducibility. The pre-registered replicate design requires that
the same seed, BOConfig and TierPlan reproduce the same candidate sequence,
and that a resumed run continues on the uninterrupted trajectory. Both the
marginal-likelihood fit and the acquisition optimisation are therefore seeded
from the run seed and the number of observations in hand, a quantity a resume
reconstructs exactly.

The loop is resumable: every evaluation writes a JSON checkpoint before the
next call and each acquisition batch is written as soon as it is proposed, so
an interrupt anywhere (not only on a batch boundary) resumes cleanly. The
checkpoint carries a run fingerprint (BOConfig, search tier, TierPlan
identity) plus the tier and cell identity of every evaluation, and a resume
whose fingerprint does not match is refused rather than silently mixing two
designs. Negotiations inside the objective are cached at the record level (see
objective.py), so a mid-batch crash keeps the completed cells.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import torch
from botorch.acquisition.logei import qLogNoisyExpectedImprovement
from botorch.fit import fit_gpytorch_mll
from botorch.models import SingleTaskGP
from botorch.models.transforms.input import Normalize
from botorch.models.transforms.outcome import Standardize
from botorch.optim import optimize_acqf
from botorch.sampling.normal import SobolQMCNormalSampler
from botorch.utils.sampling import draw_sobol_samples
from gpytorch.mlls import ExactMarginalLogLikelihood

from .encoding import BOX_HIGH, BOX_LOW, N_PARAMS, prior_theta


# Checkpoint payload version, bumped when the on-disk shape changes in a way a
# resume cannot safely reinterpret. Version 1 carried no run fingerprint and no
# per-evaluation tier, so it is rejected rather than guessed at.
CHECKPOINT_VERSION: int = 2

_SEED_MODULUS: int = 2**31 - 1


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BOConfig:
    """Fixed BO configuration for a Step 1 tuning run."""

    # Initial design
    n_initial_sobol: int = 12
    include_prior_point: bool = True
    # Master seed for the run: the Sobol scramble and, via `_seed_for`, the
    # marginal-likelihood fit and the acquisition optimisation.
    sobol_seed: int = 20260730

    # Total budget
    n_total_evaluations: int = 30
    batch_size: int = 4

    # Recommendation and confirmation
    n_finalists: int = 3
    always_include_best_observed: bool = True

    # Acquisition optimisation
    acqf_num_restarts: int = 10
    acqf_raw_samples: int = 512
    acqf_mc_samples: int = 128

    # Box (mirrors encoding.py; kept here so the whole optimiser config is
    # inspectable in one place).
    box_low: float = BOX_LOW
    box_high: float = BOX_HIGH

    def __post_init__(self) -> None:
        n_init = self.n_initial_sobol + (1 if self.include_prior_point else 0)
        if n_init > self.n_total_evaluations:
            raise ValueError(
                f"BOConfig: initial design ({n_init}) exceeds total budget "
                f"({self.n_total_evaluations})"
            )
        if self.batch_size < 1:
            raise ValueError("BOConfig: batch_size must be >= 1")
        if self.acqf_mc_samples < 1:
            raise ValueError("BOConfig: acqf_mc_samples must be >= 1")


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------

def _seed_for(config: BOConfig, n_observed: int, purpose: int) -> int:
    """A deterministic torch seed for one step of the run.

    Derived from the run seed, the number of observations already in hand, and
    a purpose tag (0 = GP fit, 1 = acquisition optimisation). `n_observed` is
    used rather than a loop counter because a resumed run reconstructs it
    exactly from the checkpoint, so the resumed trajectory matches the
    uninterrupted one, as the replicate design requires.
    """
    return (
        config.sobol_seed * 1_000_003 + n_observed * 101 + purpose
    ) % _SEED_MODULUS


# ---------------------------------------------------------------------------
# Run fingerprint (resume safety)
# ---------------------------------------------------------------------------

def _serialise_tier_plan(plan: Optional[Any]) -> Optional[dict]:
    """Serialise a `objective.TierPlan` from its public fields only.

    Duck-typed so that bo_loop need not import objective.py. Any further
    identity-bearing field added to TierPlan must be added here too, or the
    fingerprint stops distinguishing two designs.
    """
    if plan is None:
        return None
    return {
        "debtor_type": str(plan.debtor_type),
        "screen_scenario_ids": [str(s) for s in plan.screen_scenario_ids],
        "confirm_scenario_ids": [str(s) for s in plan.confirm_scenario_ids],
        "screen_seeds": [int(s) for s in plan.screen_seeds],
        "confirm_seeds": [int(s) for s in plan.confirm_seeds],
    }


def _run_fingerprint(
    config: BOConfig, search_tier: str, tier_plan: Optional[Any]
) -> dict:
    """The identity of a run: everything a resume must agree with."""
    return _normalise(
        {
            "version": CHECKPOINT_VERSION,
            "bo_config": asdict(config),
            "search_tier": str(search_tier),
            "tier_plan": _serialise_tier_plan(tier_plan),
        }
    )


def _normalise(obj: Any) -> Any:
    """Round-trip through JSON so tuples, ints and floats compare as they will
    once they have been through the checkpoint file."""
    return json.loads(json.dumps(obj, sort_keys=True))


def _assert_fingerprint_match(stored: Optional[dict], expected: dict) -> None:
    if stored is None:
        raise ValueError(
            "bo_run: this checkpoint carries no run fingerprint, so it cannot "
            "be resumed safely (it was written by an older bo_loop, or by a "
            "baseline optimiser). Delete it and start a fresh run; no real "
            "evaluations are lost because a fingerprint-less checkpoint cannot "
            "be attributed to a design."
        )
    stored_n = _normalise(stored)
    if stored_n == expected:
        return
    keys = sorted(set(stored_n) | set(expected))
    diffs = [
        f"  {k}: checkpoint={stored_n.get(k)!r} != run={expected.get(k)!r}"
        for k in keys
        if stored_n.get(k) != expected.get(k)
    ]
    raise ValueError(
        "bo_run: refusing to resume. The checkpoint was written by a run with "
        "a different fingerprint, and mixing two designs in one evaluation "
        "history would invalidate the run. Mismatching fields:\n"
        + "\n".join(diffs)
    )


# ---------------------------------------------------------------------------
# Checkpointable state
# ---------------------------------------------------------------------------

@dataclass
class BOState:
    """Checkpointable optimiser state.

    Serialised as JSON; the fields are the minimum needed to resume the loop
    deterministically and to audit what was paid for. The Sobol stream is
    reproducible from `sobol_seed` and `initial_designs_consumed`, so the next
    Sobol point is always uniquely determined.

    `eval_tiers` and `eval_cells` are parallel to `thetas` and `scores` and
    give the fidelity tier and the (scenario_id, seed) cell block behind every
    score, per the spec's "persist logits, fidelity, seed block, score" rule.
    The baseline optimisers in baselines.py reuse this dataclass as a plain
    (theta, score) ledger and leave them empty.
    """

    thetas: list[list[float]] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)
    # How many of the initial-design slots (Sobol + prior) have been filled.
    initial_designs_consumed: int = 0
    # Per-evaluation provenance, parallel to `thetas`.
    eval_tiers: list[str] = field(default_factory=list)
    eval_cells: list[list[tuple[str, int]]] = field(default_factory=list)
    # Candidates proposed by the last acquisition batch but not yet evaluated.
    # Persisting them is what lets a mid-batch interrupt resume on the
    # uninterrupted trajectory instead of refitting and proposing afresh.
    pending_batch: list[list[float]] = field(default_factory=list)
    # Identity of the run that owns this checkpoint (see `_run_fingerprint`).
    fingerprint: Optional[dict] = None

    def n_evaluations(self) -> int:
        return len(self.thetas)

    def record_evaluation(
        self,
        theta: Sequence[float],
        score: float,
        tier: str,
        cells: Sequence[tuple[str, int]],
    ) -> None:
        """Append one evaluation with its full provenance."""
        self.thetas.append([float(t) for t in theta])
        self.scores.append(float(score))
        self.eval_tiers.append(str(tier))
        self.eval_cells.append([(str(sid), int(seed)) for sid, seed in cells])


# ---------------------------------------------------------------------------
# Result payload
# ---------------------------------------------------------------------------

@dataclass
class BOResult:
    """The end state of one BO run: every point, every score, and finalists."""

    thetas: list[list[float]]
    scores: list[float]
    finalists: list[list[float]]  # M points, ranked by GP posterior mean
    finalist_posterior_means: list[float]
    best_observed_theta: list[float]
    best_observed_score: float
    eval_tiers: list[str] = field(default_factory=list)
    fingerprint: Optional[dict] = None


# ---------------------------------------------------------------------------
# Checkpoint I/O
# ---------------------------------------------------------------------------

def _write_checkpoint(state: BOState, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(
            {
                "version": CHECKPOINT_VERSION,
                "thetas": state.thetas,
                "scores": state.scores,
                "initial_designs_consumed": state.initial_designs_consumed,
                "eval_tiers": state.eval_tiers,
                "eval_cells": [
                    [[sid, seed] for sid, seed in cells] for cells in state.eval_cells
                ],
                "pending_batch": state.pending_batch,
                "fingerprint": state.fingerprint,
            },
            indent=2,
        )
    )
    tmp.replace(path)


def _read_checkpoint(path: Path) -> Optional[BOState]:
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    version = int(data.get("version", 1))
    if version != CHECKPOINT_VERSION:
        raise ValueError(
            f"_read_checkpoint: {path} is a version-{version} checkpoint but this "
            f"bo_loop writes version {CHECKPOINT_VERSION}. Version-1 checkpoints "
            "carry no run fingerprint and no per-evaluation tier, so they cannot "
            "be resumed safely. Delete the file and start a fresh run."
        )
    return BOState(
        thetas=[list(t) for t in data["thetas"]],
        scores=list(data["scores"]),
        initial_designs_consumed=int(data["initial_designs_consumed"]),
        eval_tiers=[str(t) for t in data.get("eval_tiers", [])],
        eval_cells=[
            [(str(sid), int(seed)) for sid, seed in cells]
            for cells in data.get("eval_cells", [])
        ],
        pending_batch=[list(t) for t in data.get("pending_batch", [])],
        fingerprint=data.get("fingerprint"),
    )


# ---------------------------------------------------------------------------
# Initial design
# ---------------------------------------------------------------------------

def _sobol_batch(config: BOConfig) -> torch.Tensor:
    """Draw the full Sobol batch upfront; the loop indexes into it as needed."""
    bounds = torch.tensor(
        [[config.box_low] * N_PARAMS, [config.box_high] * N_PARAMS],
        dtype=torch.double,
    )
    # `draw_sobol_samples` returns shape (n, q, d); q=1 gives independent points.
    samples = draw_sobol_samples(
        bounds=bounds,
        n=config.n_initial_sobol,
        q=1,
        seed=config.sobol_seed,
    )
    return samples.squeeze(1)  # (n, d)


def _next_initial_theta(
    config: BOConfig, sobol_pool: torch.Tensor, k: int
) -> list[float]:
    """The k-th initial-design point.

    Order: the informed-prior point first if included, then the Sobol points in
    Sobol order, so the warm start is in the GP data from evaluation zero.
    """
    if config.include_prior_point:
        if k == 0:
            return prior_theta()
        return [float(x) for x in sobol_pool[k - 1].tolist()]
    return [float(x) for x in sobol_pool[k].tolist()]


# ---------------------------------------------------------------------------
# GP fit + acquisition
# ---------------------------------------------------------------------------

def _box_bounds(config: BOConfig) -> torch.Tensor:
    return torch.tensor(
        [[config.box_low] * N_PARAMS, [config.box_high] * N_PARAMS],
        dtype=torch.double,
    )


def _design_matrix(thetas: Sequence[Sequence[float]]) -> torch.Tensor:
    """The raw (untransformed) design matrix, in the [-4, +4] logit space."""
    return torch.tensor([list(t) for t in thetas], dtype=torch.double)


def _fit_gp(
    thetas: Sequence[Sequence[float]],
    scores: Sequence[float],
    config: BOConfig,
    *,
    seed: Optional[int] = None,
) -> SingleTaskGP:
    """Fit a SingleTaskGP: Matern-5/2 ARD kernel with the dimension-scaled
    log-normal length-scale prior, input Normalize, output Standardize,
    inferred homoskedastic noise.

    `seed` seeds the marginal-likelihood fit, which can fall back on randomly
    sampled restart points, so the trajectory stays reproducible.
    """
    if seed is not None:
        torch.manual_seed(seed)
    x = _design_matrix(thetas)
    y = torch.tensor(list(scores), dtype=torch.double).unsqueeze(-1)
    gp = SingleTaskGP(
        train_X=x,
        train_Y=y,
        input_transform=Normalize(d=N_PARAMS, bounds=_box_bounds(config)),
        outcome_transform=Standardize(m=1),
    )
    mll = ExactMarginalLogLikelihood(gp.likelihood, gp)
    fit_gpytorch_mll(mll)
    return gp


def _propose_batch(
    gp: SingleTaskGP,
    config: BOConfig,
    q: int,
    *,
    train_X_raw: torch.Tensor,
    seed: Optional[int] = None,
) -> list[list[float]]:
    """Optimise qLogNEI to propose the next q candidates.

    `train_X_raw` MUST be the raw design matrix in the [-4, +4] box, never
    `gp.train_inputs[0]`, which the model's `Normalize` transform has already
    mapped to the unit cube.

    `seed` seeds the acquisition initial conditions, the baseline pruning and
    the QMC base samples, so the proposed batch is a deterministic function of
    the data in hand, as the replicate design requires.
    """
    if seed is not None:
        torch.manual_seed(seed)
    sampler = SobolQMCNormalSampler(
        sample_shape=torch.Size([config.acqf_mc_samples]), seed=seed
    )
    acqf = qLogNoisyExpectedImprovement(
        model=gp,
        X_baseline=train_X_raw,
        sampler=sampler,
        prune_baseline=True,
    )
    candidates, _ = optimize_acqf(
        acq_function=acqf,
        bounds=_box_bounds(config),
        q=q,
        num_restarts=config.acqf_num_restarts,
        raw_samples=config.acqf_raw_samples,
        sequential=True,
    )
    return [[float(x) for x in row] for row in candidates.tolist()]


# ---------------------------------------------------------------------------
# Finalist selection
# ---------------------------------------------------------------------------

def _rank_finalists(
    gp: SingleTaskGP,
    thetas: Sequence[Sequence[float]],
    scores: Sequence[float],
    config: BOConfig,
) -> tuple[list[list[float]], list[float]]:
    """Rank observed points by GP posterior mean (Letham et al. 2019).

    Takes the already fitted search GP rather than fitting a second, separately
    seeded model, which would make the recommendation depend on fit noise no
    replicate can reproduce. `bo_run` guarantees the model passed in was fitted
    on the complete evaluation set.

    The best-observed point is always included if the posterior-mean ranking
    excludes it, per the F2 spec.
    """
    x = _design_matrix(thetas)
    with torch.no_grad():
        pm = gp.posterior(x).mean.squeeze(-1).cpu().tolist()
    order = sorted(range(len(pm)), key=lambda i: pm[i], reverse=True)
    top = order[: config.n_finalists]
    if config.always_include_best_observed:
        best_obs = max(range(len(scores)), key=lambda i: scores[i])
        if best_obs not in top:
            top = top[: max(config.n_finalists - 1, 0)] + [best_obs]
    finalists = [list(thetas[i]) for i in top]
    finalist_pm = [pm[i] for i in top]
    return finalists, finalist_pm


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def bo_run(
    *,
    evaluator: Callable[[list[float]], float],
    config: Optional[BOConfig] = None,
    checkpoint_path: Optional[Path] = None,
    tier_plan: Optional[Any] = None,
    search_tier: str = "screen",
    batch_prefetch: Optional[Callable[[list[list[float]]], None]] = None,
) -> BOResult:
    """Run one BO loop end-to-end.

    `evaluator` is a callable that takes a 14-vector theta and returns the
    F1 mean creditor reward (a scalar); it is expected to be the tuning-tier
    entry into `objective.evaluate_policy(..., tier='screen')` with the
    per-tuning-run TierPlan and objects already closed over. Each call is
    logged to `checkpoint_path` before the next call, so a mid-run crash
    resumes from the last written state.

    `tier_plan` is that same TierPlan, read for its public fields only. It lets
    the checkpoint record the seed block and per-evaluation cell identity the
    spec requires, and lets a resume refuse a checkpoint drawn under a
    different CRN schedule. `search_tier` names the fidelity `evaluator` scores
    at, which is 'screen' for the Step 1 search.

    `batch_prefetch`, when given, is called with the list of thetas about to be
    evaluated (the remaining initial design, then each acquisition batch)
    before the per-theta `evaluator` calls. Every tuning call must go through
    the Batch API and batching is only possible across negotiations, so the
    prefetch generates and caches a whole cohort in wide waves and leaves each
    `evaluator(theta)` call a pure cache read. It changes nothing about the
    trajectory, the evaluation order or the checkpoint.
    """
    cfg = config or BOConfig()
    fingerprint = _run_fingerprint(cfg, search_tier, tier_plan)
    cells = list(tier_plan.cells_for(search_tier)) if tier_plan is not None else []

    state = None
    if checkpoint_path is not None:
        state = _read_checkpoint(checkpoint_path)
    if state is None:
        state = BOState(fingerprint=fingerprint)
    else:
        _assert_fingerprint_match(state.fingerprint, fingerprint)
        if (
            len(state.eval_tiers) != state.n_evaluations()
            or len(state.eval_cells) != state.n_evaluations()
        ):
            raise ValueError(
                "bo_run: checkpoint is internally inconsistent (per-evaluation "
                f"provenance has {len(state.eval_tiers)} tiers / "
                f"{len(state.eval_cells)} cell blocks for "
                f"{state.n_evaluations()} evaluations). Refusing to resume."
            )
        state.fingerprint = fingerprint

    sobol_pool = _sobol_batch(cfg)
    n_initial = cfg.n_initial_sobol + (1 if cfg.include_prior_point else 0)

    # --- Initial design phase ---
    # The remaining initial design is known upfront, so it can be prefetched in
    # one go; a resume prefetches only what it has not reached.
    if batch_prefetch is not None and state.initial_designs_consumed < n_initial:
        batch_prefetch(
            [
                _next_initial_theta(cfg, sobol_pool, k)
                for k in range(state.initial_designs_consumed, n_initial)
            ]
        )
    while state.initial_designs_consumed < n_initial:
        theta = _next_initial_theta(
            cfg, sobol_pool, state.initial_designs_consumed
        )
        score = evaluator(theta)
        state.record_evaluation(theta, score, search_tier, cells)
        state.initial_designs_consumed += 1
        if checkpoint_path is not None:
            _write_checkpoint(state, checkpoint_path)

    # --- Acquisition phase ---
    # `gp` is refitted exactly once per distinct data set; `gp_fitted_on` is the
    # number of observations behind the current fit.
    gp: Optional[SingleTaskGP] = None
    gp_fitted_on = -1
    while state.n_evaluations() < cfg.n_total_evaluations:
        # Propose only when nothing is pending: a resumed run finishes the batch
        # already on disk before it fits anything new.
        if not state.pending_batch:
            remaining = cfg.n_total_evaluations - state.n_evaluations()
            q = min(cfg.batch_size, remaining)
            n_obs = state.n_evaluations()
            if gp_fitted_on != n_obs:
                gp = _fit_gp(
                    state.thetas,
                    state.scores,
                    cfg,
                    seed=_seed_for(cfg, n_obs, 0),
                )
                gp_fitted_on = n_obs
            assert gp is not None
            state.pending_batch = _propose_batch(
                gp,
                cfg,
                q,
                train_X_raw=_design_matrix(state.thetas),
                seed=_seed_for(cfg, n_obs, 1),
            )
            if checkpoint_path is not None:
                _write_checkpoint(state, checkpoint_path)
        # Prefetch the pending batch, whether just proposed or recovered from a
        # checkpoint, as one cohort. Already-cached candidates cost nothing.
        if batch_prefetch is not None and state.pending_batch:
            batch_prefetch([list(t) for t in state.pending_batch])
        while state.pending_batch and state.n_evaluations() < cfg.n_total_evaluations:
            theta = state.pending_batch.pop(0)
            score = evaluator(theta)
            state.record_evaluation(theta, score, search_tier, cells)
            if checkpoint_path is not None:
                _write_checkpoint(state, checkpoint_path)
        # Any candidate left over once the budget is spent is dropped (a trimmed
        # final batch), and the drop is persisted so the checkpoint is clean.
        if state.pending_batch:
            state.pending_batch = []
            if checkpoint_path is not None:
                _write_checkpoint(state, checkpoint_path)

    # --- Finalist ranking ---
    # Reuse the search GP if it already covers every observation, otherwise fit
    # once more on the complete set. Either way exactly one model scores the
    # recommendation and its seed is a function of the data.
    n_obs = state.n_evaluations()
    if gp is None or gp_fitted_on != n_obs:
        gp = _fit_gp(
            state.thetas, state.scores, cfg, seed=_seed_for(cfg, n_obs, 0)
        )
        gp_fitted_on = n_obs
    finalists, finalist_pm = _rank_finalists(gp, state.thetas, state.scores, cfg)
    best_i = max(range(len(state.scores)), key=lambda i: state.scores[i])
    return BOResult(
        thetas=state.thetas,
        scores=state.scores,
        finalists=finalists,
        finalist_posterior_means=finalist_pm,
        best_observed_theta=list(state.thetas[best_i]),
        best_observed_score=state.scores[best_i],
        eval_tiers=list(state.eval_tiers),
        fingerprint=fingerprint,
    )


def confirm_finalists(
    finalists: Sequence[Sequence[float]],
    confirm_evaluator: Callable[[list[float]], float],
) -> tuple[list[float], list[float], int]:
    """Score each finalist at F2 (confirm) and return the argmax.

    Returns (argmax_theta, confirm_scores, argmax_index). `confirm_evaluator`
    is expected to be the tuning-tier entry into
    `objective.evaluate_policy(..., tier='confirm')`.
    """
    scores = [confirm_evaluator(list(t)) for t in finalists]
    best_i = max(range(len(scores)), key=lambda i: scores[i])
    return list(finalists[best_i]), scores, best_i


__all__ = [
    "CHECKPOINT_VERSION",
    "BOConfig",
    "BOState",
    "BOResult",
    "bo_run",
    "confirm_finalists",
]
