"""Matched-budget optimiser baselines: CMA-ES and random search.

These are the non-Bayesian comparison arms for the Step 1 tuning loop
(docs/design/F2F3F4_Optimiser_Mechanics.md). Both search the same
14-dimensional softmax logit encoding (encoding.py), are warm-started from the
same informed-prior point BO uses (`encoding.prior_theta()`), and are scored
through the same `objective.evaluate_policy` screen and confirm path as
bo_loop.py. Nothing here draws its own scenarios, seeds or sampling
distribution: the (scenario, seed) schedule is the caller-supplied `TierPlan`
under common random numbers, and the random-search candidate stream reuses
bo_loop's Sobol draw. The evaluation budget is matched to BO's and is carried
by the config dataclasses below.

Finalists are ranked by raw screening score, there being no GP posterior mean
here, but confirmation never selects on screening alone: the reported winner is
the confirm-tier argmax from `bo_loop.confirm_finalists`, which is
optimiser-agnostic and reused as is.

Implementation choices, which the hand-off delegated:

- CMA-ES uses the `cma` package, pinned in requirements.txt.
- sigma0 = 0.4, the mid-point of the suggested 0.3 to 0.5 range in logit space.
- Population size is the library's own default for the problem dimension,
  read off a throwaway `CMAEvolutionStrategy` rather than hard-coded so it
  tracks the installed version.
- A final generation that the budget truncates is asked and scored but never
  told: `cma.tell` rejects an undersized population when `CMA_mirrors` is
  active, and there is no further generation to seed.
- CMA-ES checkpointing is generation-atomic, which is the natural unit of the
  ask/tell contract, since `tell` requires a whole population at once. On
  resume a fresh strategy is rebuilt at the same mean, sigma0, seed and bounds
  and every checkpointed generation is replayed as a discarded `ask()`, which
  `cma` requires between two `tell`s, followed by `tell()` on the checkpointed
  (theta, score) pairs. `tell` consumes only those pairs and the pre-tell
  distribution state, so this reproduces the mean, sigma and covariance
  bit-identically and repeats no already-checkpointed evaluation.
- Random search reuses `bo_loop._sobol_batch` and `_next_initial_theta`
  through a `BOConfig` used purely as a parameter carrier. It is not a new
  sampling distribution, only bo_loop's initial-design draw extended to the
  full budget.
- Checkpoint persistence reuses `bo_loop.BOState` and its read/write helpers
  unchanged. Random search's `initial_designs_consumed` keeps its literal BO
  meaning, the count of drawn candidates; CMA-ES leaves it at `len(thetas)`.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

import cma

from .bo_loop import BOConfig, BOState, _next_initial_theta, _read_checkpoint, _sobol_batch, _write_checkpoint
from .encoding import BOX_HIGH, BOX_LOW, N_PARAMS, prior_theta


# ---------------------------------------------------------------------------
# Shared result payload
# ---------------------------------------------------------------------------

@dataclass
class BaselineResult:
    """The end state of one baseline run: every point, every score, and
    finalists selected by raw screening score, no surrogate posterior mean
    existing for these optimisers."""

    thetas: list[list[float]]
    scores: list[float]
    finalists: list[list[float]]  # n_finalists points, ranked by raw score
    finalist_scores: list[float]
    best_observed_theta: list[float]
    best_observed_score: float


def _select_finalists(
    thetas: Sequence[Sequence[float]], scores: Sequence[float], n_finalists: int
) -> tuple[list[list[float]], list[float]]:
    """Top `n_finalists` observed points by raw screening score.

    These baselines have no surrogate, unlike BO's posterior-mean
    `_rank_finalists`, so best-by-screening-score already includes the
    best-observed point and there is nothing to force in.
    """
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    top = order[:n_finalists]
    return [list(thetas[i]) for i in top], [scores[i] for i in top]


def _best_observed(
    thetas: Sequence[Sequence[float]], scores: Sequence[float]
) -> tuple[list[float], float]:
    best_i = max(range(len(scores)), key=lambda i: scores[i])
    return list(thetas[best_i]), scores[best_i]


# ---------------------------------------------------------------------------
# Random search
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RandomSearchConfig:
    """Random-search config, matched to BOConfig's initial-design draw.

    The candidate stream is bo_loop's initial design, the prior point first and
    then scrambled Sobol points in the same [-4, +4] box, extended to the full
    evaluation budget rather than stopping at the initial design size.
    """

    n_total_evaluations: int = 35
    include_prior_point: bool = True
    sobol_seed: int = 20260730
    n_finalists: int = 3
    box_low: float = BOX_LOW
    box_high: float = BOX_HIGH


def _sampling_bo_config(config: RandomSearchConfig) -> BOConfig:
    """A BOConfig used purely to carry parameters into bo_loop's Sobol sampling
    helpers; no acquisition phase of BOConfig is exercised."""
    n_sobol = config.n_total_evaluations - (1 if config.include_prior_point else 0)
    return BOConfig(
        n_initial_sobol=n_sobol,
        include_prior_point=config.include_prior_point,
        sobol_seed=config.sobol_seed,
        n_total_evaluations=config.n_total_evaluations,
        box_low=config.box_low,
        box_high=config.box_high,
    )


def random_search_run(
    *,
    evaluator: Callable[[list[float]], float],
    config: Optional[RandomSearchConfig] = None,
    checkpoint_path: Optional[Path] = None,
) -> BaselineResult:
    """Run random search (bo_loop's own Sobol/prior draw) to the full budget.

    `evaluator` is expected to be the same screen-tier evaluator bo_run uses
    (`objective.evaluate_policy(..., tier='screen')` closed over a shared
    TierPlan). Resumable: reuses bo_loop's BOState checkpoint mechanism
    directly, so a killed run picks up at the next un-evaluated candidate.
    """
    cfg = config or RandomSearchConfig()
    sampling_cfg = _sampling_bo_config(cfg)

    state = None
    if checkpoint_path is not None:
        state = _read_checkpoint(checkpoint_path)
    if state is None:
        state = BOState()

    sobol_pool = _sobol_batch(sampling_cfg)

    while state.n_evaluations() < cfg.n_total_evaluations:
        theta = _next_initial_theta(sampling_cfg, sobol_pool, state.n_evaluations())
        score = evaluator(theta)
        state.thetas.append(theta)
        state.scores.append(score)
        state.initial_designs_consumed = state.n_evaluations()
        if checkpoint_path is not None:
            _write_checkpoint(state, checkpoint_path)

    finalists, finalist_scores = _select_finalists(
        state.thetas, state.scores, cfg.n_finalists
    )
    best_theta, best_score = _best_observed(state.thetas, state.scores)
    return BaselineResult(
        thetas=state.thetas,
        scores=state.scores,
        finalists=finalists,
        finalist_scores=finalist_scores,
        best_observed_theta=best_theta,
        best_observed_score=best_score,
    )


# ---------------------------------------------------------------------------
# CMA-ES
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CMAESConfig:
    """CMA-ES config. The mean is fixed at `encoding.prior_theta()` per rule 4,
    leaving sigma0, population size and the seed as the free choices."""

    n_total_evaluations: int = 35
    sigma0: float = 0.4
    popsize: Optional[int] = None  # None -> cma's own default for N_PARAMS
    seed: int = 20260730
    n_finalists: int = 3
    box_low: float = BOX_LOW
    box_high: float = BOX_HIGH

    def __post_init__(self) -> None:
        if self.n_total_evaluations < 1:
            raise ValueError("CMAESConfig: n_total_evaluations must be >= 1")
        if not (0.0 < self.sigma0):
            raise ValueError("CMAESConfig: sigma0 must be positive")


def _cma_opts(config: CMAESConfig) -> dict:
    return {
        "bounds": [config.box_low, config.box_high],
        "seed": config.seed,
        "verbose": -9,
        **({"popsize": config.popsize} if config.popsize is not None else {}),
    }


def _default_popsize(config: CMAESConfig) -> int:
    """The `cma` library's own default population size, 4 + floor(3 * ln(N)),
    read off a throwaway strategy object rather than re-derived so it tracks
    the installed library."""
    if config.popsize is not None:
        return config.popsize
    probe = cma.CMAEvolutionStrategy(
        [0.0] * N_PARAMS, config.sigma0, _cma_opts(config)
    )
    return probe.popsize


def _new_es(config: CMAESConfig) -> "cma.CMAEvolutionStrategy":
    return cma.CMAEvolutionStrategy(prior_theta(), config.sigma0, _cma_opts(config))


def cma_es_run(
    *,
    evaluator: Callable[[list[float]], float],
    config: Optional[CMAESConfig] = None,
    checkpoint_path: Optional[Path] = None,
) -> BaselineResult:
    """Run CMA-ES, mean-initialised at the informed prior, to the full budget.

    `evaluator` is the same screen-tier evaluator bo_run and random_search_run
    use. Checkpointing is generation-atomic (see the module docstring), and
    resuming replays `tell()` for every checkpointed generation in order
    against a freshly constructed `CMAEvolutionStrategy`, reconstructing the
    identical mean, sigma and covariance before continuing.
    """
    cfg = config or CMAESConfig()
    popsize = _default_popsize(cfg)
    if popsize > cfg.n_total_evaluations - 1:
        raise ValueError(
            "CMAESConfig: popsize "
            f"({popsize}) leaves no room for the prior-point evaluation "
            f"within the budget ({cfg.n_total_evaluations})"
        )

    state = None
    if checkpoint_path is not None:
        state = _read_checkpoint(checkpoint_path)
    if state is None:
        state = BOState()

    # --- Prior point: evaluation 0, and also the CMA-ES mean. ---
    if state.n_evaluations() == 0:
        theta = prior_theta()
        score = evaluator(theta)
        state.thetas.append(theta)
        state.scores.append(score)
        state.initial_designs_consumed = state.n_evaluations()
        if checkpoint_path is not None:
            _write_checkpoint(state, checkpoint_path)

    es = _new_es(cfg)

    # --- Replay every checkpointed complete generation to reconstruct the
    # CMA-ES internal state (mean, sigma, covariance) before resuming. `cma`
    # requires one ask() per tell(), so each replay step draws and discards a
    # throwaway ask() before telling the checkpointed candidates. `tell`
    # consumes only the (X, f) pairs and the pre-tell distribution parameters,
    # not the discarded draw, so the reconstruction is bit-identical.
    completed_generations = (state.n_evaluations() - 1) // popsize
    for g in range(completed_generations):
        start = 1 + g * popsize
        end = start + popsize
        x_g = [state.thetas[i] for i in range(start, end)]
        f_g = [-state.scores[i] for i in range(start, end)]  # cma minimises
        es.ask(number=popsize)  # discarded; satisfies cma's ask/tell bookkeeping
        es.tell(x_g, f_g)

    # --- Generations: full ones, then one possibly truncated final one. ---
    while state.n_evaluations() < cfg.n_total_evaluations:
        remaining = cfg.n_total_evaluations - state.n_evaluations()
        k = min(popsize, remaining)
        candidates = es.ask(number=k)
        gen_scores: list[float] = []
        for x in candidates:
            theta = [float(v) for v in x]
            score = evaluator(theta)
            state.thetas.append(theta)
            state.scores.append(score)
            gen_scores.append(score)
        state.initial_designs_consumed = state.n_evaluations()
        if k == popsize:
            es.tell(candidates, [-s for s in gen_scores])
        if checkpoint_path is not None:
            _write_checkpoint(state, checkpoint_path)

    finalists, finalist_scores = _select_finalists(
        state.thetas, state.scores, cfg.n_finalists
    )
    best_theta, best_score = _best_observed(state.thetas, state.scores)
    return BaselineResult(
        thetas=state.thetas,
        scores=state.scores,
        finalists=finalists,
        finalist_scores=finalist_scores,
        best_observed_theta=best_theta,
        best_observed_score=best_score,
    )


__all__ = [
    "BaselineResult",
    "RandomSearchConfig",
    "random_search_run",
    "CMAESConfig",
    "cma_es_run",
]
