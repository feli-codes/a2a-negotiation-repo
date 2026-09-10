"""Pre-registered analysis utilities over the completed tuning corpus.

Pure computation. This module never calls an API, never writes to a cache and
never touches the sealed test split. Everything it reports comes either from
the cached negotiation records, which are authoritative for any score, or from
the run reports, which are authoritative for search curves, budgets and
provenance.

Governing text, PREREGISTRATION.md Section 3:

    "interquartile means with 95 per cent stratified bootstrap intervals,
     resampling scenarios within strata and then runs, 10,000 resamples. No
     bare means, no best-of-seeds, no p-values as a decision rule. The unit
     of replication is the independent tuning run; evaluation seeds are
     averaged within a run and never counted as replicates. Results are
     reported unweighted, with a population-weighted secondary row for
     cross-stratum aggregates only."

The conventions that follow from it:

- `interquartile_mean` is the point estimator everywhere; bare means appear
  only as a labelled diagnostic.
- `two_stage_stratified_bootstrap` resamples scenarios within strata first and
  runs second, B=10,000 by default, percentile intervals, seeded.
- A stage-two draw is one independent tuning run, or for a paired comparison
  one shared CRN schedule. Evaluation seeds are averaged inside
  `RunScoring.by_scenario_creditor` and never resampled.
- The stratum is (invoice_size_band, days_overdue_band), the same
  stratification `objective.build_tier_plan` uses to draw the confirm tier.
- `weighting="unweighted"` is primary; `weighting="population"` is the
  secondary row and is meaningful only for cross-stratum aggregates.

Scores are always recomputed from cached records through `reward.score`, never
lifted from a report, which is what checks that the recomputation path is the
one the tuning drivers used.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal, Mapping, Optional, Sequence

import numpy as np

from .br_objective import br_candidate_setup, frozen_creditor_from_theta
from .cache import NegotiationCache
from .config import Weights, with_w_rel
from .objective import _CandidateSetup, _candidate_setup
from .orchestrator import OrchestrationConfig
from .policy import FIXED_DEBTOR_V2_VERSION
from .prompts import ROLE_PROMPT_VERSIONS
from .reward import score as reward_score
from .schemas import CachedRecord, Resolution
from .splits import load_scenarios

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: The pre-registered relationship-weight sweep (PREREGISTRATION Section 2.2).
W_REL_SWEEP: tuple[float, ...] = (0.0, 0.15, 0.30, 0.60)

#: The weight tuning was carried out at. Everything else in the sweep is a
#: re-scoring of the same cached negotiations.
W_REL_TUNED: float = 0.30

#: Default bootstrap resample count, fixed by the pre-registration.
DEFAULT_B: int = 10_000

#: Default bootstrap seed. Fixed so the reported intervals are reproducible.
DEFAULT_BOOTSTRAP_SEED: int = 20260809

#: Stratum key: (invoice_size_band, days_overdue_band).
Stratum = tuple[str, str]

#: Tuning-side creditor states, post-S1-merge (see policy.CREDITOR_STATES).
CREDITOR_STATE_ORDER: tuple[str, ...] = ("S2", "S3", "S4", "S5")

#: The negotiators' round cap, fixed by Phase1 B5.
ROUND_CAP: int = 8


# ===========================================================================
# (a) Interquartile mean
# ===========================================================================

IqmMethod = Literal["interpolated", "trimmed"]


def _iqm_weights(n: int, method: IqmMethod) -> np.ndarray:
    """Normalised weights over the sorted sample that define the IQM.

    Two conventions exist and they disagree at the small replication counts
    this study has (N=2 and N=3 runs), so both are implemented and the choice
    is explicit.

    "interpolated", the default, trims exactly n/4 observations' worth of mass
    from each tail, splitting the boundary observation fractionally. It is the
    literal reading of "the mean over the interquartile range" and degrades to
    a median-weighted average at small n, keeping it consistent with the
    pre-registration's "no bare means".

    "trimmed" drops floor(n/4) whole observations from each end, the convention
    used by `scipy.stats.trim_mean(x, 0.25)` and rliable. At n=3 it trims
    nothing and returns the bare mean, hence it is not the default.

    The two agree whenever n is a multiple of 4.
    """
    if n < 1:
        raise ValueError("interquartile_mean: need at least one value")
    if method == "interpolated":
        lo = n / 4.0
        hi = n - n / 4.0
        w = np.array(
            [max(0.0, min(float(i) + 1.0, hi) - max(float(i), lo)) for i in range(n)],
            dtype=float,
        )
    elif method == "trimmed":
        k = n // 4
        w = np.zeros(n, dtype=float)
        w[k : n - k] = 1.0
    else:  # pragma: no cover - guarded by the Literal
        raise ValueError(f"interquartile_mean: unknown method {method!r}")
    total = w.sum()
    if total <= 0:  # pragma: no cover - unreachable for n >= 1
        raise ValueError("interquartile_mean: degenerate weights")
    return w / total


def interquartile_mean(
    values: Sequence[float], *, method: IqmMethod = "interpolated"
) -> float:
    """Interquartile mean of `values`.

    The point estimator for every reported quantity (PREREGISTRATION Section 3).
    See `_iqm_weights` for the two small-sample conventions.
    """
    arr = np.asarray(list(values), dtype=float)
    if arr.size == 0:
        raise ValueError("interquartile_mean: need at least one value")
    if not np.all(np.isfinite(arr)):
        raise ValueError("interquartile_mean: values must all be finite")
    w = _iqm_weights(arr.size, method)
    return float(np.dot(np.sort(arr), w))


def _iqm_rows(matrix: np.ndarray, method: IqmMethod) -> np.ndarray:
    """Row-wise interquartile mean of a (B, n) matrix. Vectorised."""
    w = _iqm_weights(matrix.shape[1], method)
    return np.sort(matrix, axis=1) @ w


# ===========================================================================
# (b) Two-stage stratified bootstrap
# ===========================================================================

Weighting = Literal["unweighted", "population"]


@dataclass(frozen=True)
class BootstrapUnit:
    """One stage-two resampling unit: an independent tuning run.

    For a paired comparison the unit is one shared CRN schedule and `values`
    holds the per-scenario difference between the two arms. Since both arms ran
    the identical (scenario, seed) schedule, resampling the difference series is
    equivalent to drawing one common scenario resample and applying it to both
    arms, which preserves the pairing.

    `values` maps scenario_id to a value with evaluation seeds already averaged
    (PREREGISTRATION Section 3: seeds are never counted as replicates).
    """

    key: str
    values: Mapping[str, float]
    strata: Mapping[str, Stratum]
    label: str = ""

    def __post_init__(self) -> None:
        if not self.values:
            raise ValueError(f"BootstrapUnit {self.key!r}: no scenario values")
        missing = sorted(set(self.values) - set(self.strata))
        if missing:
            raise ValueError(
                f"BootstrapUnit {self.key!r}: no stratum for scenarios {missing}"
            )
        for v in self.values.values():
            if not math.isfinite(v):
                raise ValueError(f"BootstrapUnit {self.key!r}: non-finite value")


@dataclass(frozen=True)
class BootstrapResult:
    point_estimate: float
    ci_low: float
    ci_high: float
    ci_level: float
    n_units: int
    n_scenarios_by_unit: dict[str, int]
    unit_values: dict[str, float]
    b: int
    seed: int
    statistic: str
    iqm_method: str
    weighting: str
    resampled_scenarios: bool
    resampled_runs: bool
    bootstrap_sd: float
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "point_estimate": self.point_estimate,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "ci_level": self.ci_level,
            "ci_width": self.ci_high - self.ci_low,
            "n_units": self.n_units,
            "n_scenarios_by_unit": dict(self.n_scenarios_by_unit),
            "unit_values": dict(self.unit_values),
            "b": self.b,
            "seed": self.seed,
            "statistic": self.statistic,
            "iqm_method": self.iqm_method,
            "weighting": self.weighting,
            "resampled_scenarios": self.resampled_scenarios,
            "resampled_runs": self.resampled_runs,
            "bootstrap_sd": self.bootstrap_sd,
            "note": self.note,
        }


def _unit_layout(
    unit: BootstrapUnit,
    weighting: Weighting,
    population_weights: Optional[Mapping[Stratum, float]],
) -> tuple[list[np.ndarray], np.ndarray]:
    """Index blocks per stratum plus the stratum weight vector, deterministic.

    Strata are visited in sorted order so the RNG draw sequence is a function
    of the data and the seed alone.
    """
    scenario_ids = sorted(unit.values)
    by_stratum: dict[Stratum, list[int]] = {}
    for i, sid in enumerate(scenario_ids):
        by_stratum.setdefault(tuple(unit.strata[sid]), []).append(i)  # type: ignore[arg-type]
    keys = sorted(by_stratum)
    blocks = [np.asarray(by_stratum[k], dtype=int) for k in keys]

    if weighting == "unweighted":
        # A plain mean over the run's scenarios: stratum weight proportional to
        # the number of scenarios drawn into that stratum.
        raw = np.array([len(b) for b in blocks], dtype=float)
    elif weighting == "population":
        if population_weights is None:
            raise ValueError(
                "two_stage_stratified_bootstrap: weighting='population' needs "
                "population_weights"
            )
        missing = [k for k in keys if k not in population_weights]
        if missing:
            raise ValueError(
                f"two_stage_stratified_bootstrap: no population weight for {missing}"
            )
        raw = np.array([float(population_weights[k]) for k in keys], dtype=float)
        if raw.sum() <= 0:
            raise ValueError(
                "two_stage_stratified_bootstrap: population weights sum to zero "
                "over the strata present in this run"
            )
    else:  # pragma: no cover - guarded by the Literal
        raise ValueError(f"two_stage_stratified_bootstrap: bad weighting {weighting!r}")
    return blocks, raw / raw.sum()


def _unit_point(
    unit: BootstrapUnit,
    weighting: Weighting,
    population_weights: Optional[Mapping[Stratum, float]],
) -> float:
    """The unit's observed value (no resampling)."""
    scenario_ids = sorted(unit.values)
    vals = np.array([unit.values[s] for s in scenario_ids], dtype=float)
    blocks, sw = _unit_layout(unit, weighting, population_weights)
    return float(sum(w * vals[b].mean() for w, b in zip(sw, blocks)))


def two_stage_stratified_bootstrap(
    units: Sequence[BootstrapUnit],
    *,
    b: int = DEFAULT_B,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
    ci_level: float = 0.95,
    statistic: Literal["iqm", "mean", "median"] = "iqm",
    iqm_method: IqmMethod = "interpolated",
    weighting: Weighting = "unweighted",
    population_weights: Optional[Mapping[Stratum, float]] = None,
    resample_scenarios: bool = True,
    resample_runs: bool = True,
    note: str = "",
) -> BootstrapResult:
    """The pre-registered two-stage stratified bootstrap.

    Stage one, scenarios within strata: for every unit independently, each
    stratum's scenarios are resampled with replacement to their original
    stratum size, so the stratum composition of the run's schedule is held
    fixed and only within-stratum sampling error is propagated. The unit's
    resampled value is the stratum-weighted mean of the drawn scenario values.

    Stage two, runs: the units are resampled with replacement to their original
    count and the statistic is taken over the draw. The interval is a
    percentile interval, two-sided at `ci_level`.

    `resample_scenarios` and `resample_runs` exist so the two stages can be
    switched off independently in tests, which is how the two-stage structure
    is verified rather than asserted.

    Two properties worth stating. The procedure is conservative: each run drew
    its own confirm schedule from its own rng_seed, so the spread between runs
    already contains scenario-sampling variation and stage one adds more of the
    same on top, giving a wider interval than a pure cluster bootstrap over
    runs. That is the order the pre-registration specifies, and the run-only
    sensitivity is available through `resample_scenarios=False` and reported
    alongside. Second, when stage two draws the same run twice, both copies
    carry the same stage-one resample rather than two independent ones, which
    is the literal reading of "scenarios ... and then runs" and again the wider
    convention.

    With N=2 or N=3 units the interval is wide, and it is never narrowed by
    treating evaluation seeds as replicates.
    """
    if not units:
        raise ValueError("two_stage_stratified_bootstrap: no units")
    if b < 1:
        raise ValueError("two_stage_stratified_bootstrap: b must be positive")
    if not 0.0 < ci_level < 1.0:
        raise ValueError("two_stage_stratified_bootstrap: ci_level must be in (0, 1)")

    keys = [u.key for u in units]
    if len(set(keys)) != len(keys):
        raise ValueError(f"two_stage_stratified_bootstrap: duplicate unit keys {keys}")

    rng = np.random.default_rng(seed)
    n_units = len(units)

    # ---- stage one -------------------------------------------------------
    columns: list[np.ndarray] = []
    for unit in units:
        scenario_ids = sorted(unit.values)
        vals = np.array([unit.values[s] for s in scenario_ids], dtype=float)
        blocks, sw = _unit_layout(unit, weighting, population_weights)
        if resample_scenarios:
            acc = np.zeros(b, dtype=float)
            for w, block in zip(sw, blocks):
                m = block.size
                picks = rng.integers(0, m, size=(b, m))
                acc += w * vals[block][picks].mean(axis=1)
            columns.append(acc)
        else:
            columns.append(
                np.full(b, float(sum(w * vals[bl].mean() for w, bl in zip(sw, blocks))))
            )
    stage_one = np.stack(columns, axis=1)  # (b, n_units)

    # ---- stage two -------------------------------------------------------
    if resample_runs:
        run_picks = rng.integers(0, n_units, size=(b, n_units))
        drawn = np.take_along_axis(stage_one, run_picks, axis=1)
    else:
        drawn = stage_one

    if statistic == "iqm":
        dist = _iqm_rows(drawn, iqm_method)
        point_fn: Callable[[Sequence[float]], float] = lambda v: interquartile_mean(
            v, method=iqm_method
        )
    elif statistic == "mean":
        dist = drawn.mean(axis=1)
        point_fn = lambda v: float(np.mean(v))  # noqa: E731
    elif statistic == "median":
        dist = np.median(drawn, axis=1)
        point_fn = lambda v: float(np.median(v))  # noqa: E731
    else:  # pragma: no cover - guarded by the Literal
        raise ValueError(f"two_stage_stratified_bootstrap: bad statistic {statistic!r}")

    unit_values = {
        u.key: _unit_point(u, weighting, population_weights) for u in units
    }
    point = point_fn(list(unit_values.values()))
    tail = (1.0 - ci_level) / 2.0
    lo, hi = np.percentile(dist, [100.0 * tail, 100.0 * (1.0 - tail)])

    return BootstrapResult(
        point_estimate=float(point),
        ci_low=float(lo),
        ci_high=float(hi),
        ci_level=ci_level,
        n_units=n_units,
        n_scenarios_by_unit={u.key: len(u.values) for u in units},
        unit_values=unit_values,
        b=b,
        seed=seed,
        statistic=statistic,
        iqm_method=iqm_method,
        weighting=weighting,
        resampled_scenarios=resample_scenarios,
        resampled_runs=resample_runs,
        bootstrap_sd=float(np.std(dist, ddof=0)),
        note=note,
    )


# ===========================================================================
# Strata
# ===========================================================================

def scenario_strata(
    *, split: str = "train", benchmark_path: str | Path | None = None
) -> dict[str, Stratum]:
    """scenario_id -> (invoice_size_band, days_overdue_band) for one split.

    Development-side only by construction: the default split is "train" and
    this helper never passes an unlock reason, so it cannot reach the sealed
    test scenarios.
    """
    rows = load_scenarios(split, benchmark_path=benchmark_path)  # type: ignore[arg-type]
    return {
        r["scenario_id"]: (r["invoice_size_band"], r["days_overdue_band"]) for r in rows
    }


def stratum_population_weights(
    *,
    debtor_type: str,
    split: str = "train",
    benchmark_path: str | Path | None = None,
) -> dict[Stratum, float]:
    """Population share of each stratum within one debtor type's train pool.

    Used only for the population-weighted secondary row on cross-stratum
    aggregates (PREREGISTRATION Section 3). The confirm tier is already drawn
    proportionally over these strata, so the weighted and unweighted rows
    should agree closely and a divergence is itself informative.
    """
    rows = [
        r
        for r in load_scenarios(split, benchmark_path=benchmark_path)  # type: ignore[arg-type]
        if r["debtor_type"] == debtor_type
    ]
    if not rows:
        raise ValueError(
            f"stratum_population_weights: no {split} scenarios of type {debtor_type!r}"
        )
    counts: dict[Stratum, int] = {}
    for r in rows:
        key = (r["invoice_size_band"], r["days_overdue_band"])
        counts[key] = counts.get(key, 0) + 1
    total = float(sum(counts.values()))
    return {k: v / total for k, v in counts.items()}


# ===========================================================================
# (c) Run reports, and per-run re-scoring from the cached records
# ===========================================================================

#: The E=30 budget every comparable run was given after deviation D1.
POST_D1_EVALUATION_BUDGET: int = 30


@dataclass(frozen=True)
class RunReport:
    """One tuning run's report, parsed into the fields the analysis needs.

    The report is authoritative for the search curve, the budget, the tier plan
    and the provenance, never for a score: every score in the analysis is
    recomputed from the cached records.
    """

    path: Path
    tag: str
    step: Literal["step1", "step2"]
    arm: str  # "bo" | "cmaes" | "random" | "best_response"
    condition: str
    rng_seed: int
    replicate_key: str
    confirm_scenario_ids: tuple[str, ...]
    confirm_seeds: tuple[int, ...]
    screen_scenario_ids: tuple[str, ...]
    screen_seeds: tuple[int, ...]
    winner_theta: tuple[float, ...]
    winner_score_reported: float
    search_scores: tuple[float, ...]
    n_total_evaluations: int
    negotiator_model: str
    examiner_model: str
    round_cap: int
    weights_version: str
    measured: dict
    excluded_from_optimiser_comparison: bool
    exclusion_reason: str
    raw: dict

    @property
    def confirm_cells(self) -> list[tuple[str, int]]:
        return [
            (sid, seed)
            for sid in self.confirm_scenario_ids
            for seed in self.confirm_seeds
        ]

    def to_provenance(self) -> dict:
        return {
            "report": str(self.path.name),
            "tag": self.tag,
            "step": self.step,
            "arm": self.arm,
            "condition": self.condition,
            "rng_seed": self.rng_seed,
            "replicate_key": self.replicate_key,
            "n_total_evaluations": self.n_total_evaluations,
            "negotiator_model": self.negotiator_model,
            "examiner_model": self.examiner_model,
            "weights_version": self.weights_version,
            "winner_score_reported": self.winner_score_reported,
            "excluded_from_optimiser_comparison": (
                self.excluded_from_optimiser_comparison
            ),
            "exclusion_reason": self.exclusion_reason,
        }


def load_run_report(path: str | Path) -> RunReport:
    """Parse one `results/*_real_report.json` into a `RunReport`."""
    p = Path(path)
    raw = json.loads(p.read_text())
    return _parse_run_report(p, raw)


def _is_run_report_shaped(raw: Mapping) -> bool:
    """Structural check: does this JSON look like a tuning-run report?

    `load_run_reports` globs `*_real_report.json`, which also matches files that
    are not tuning-run reports, most notably the sealed test-evaluation finals
    report, which carries neither a `tier_plan` nor a `confirm.winner_theta`.
    Filtering on shape rather than file name keeps the loader correct if the
    finals-report naming convention changes.
    """
    confirm = raw.get("confirm")
    tier = raw.get("tier_plan")
    # A report declaring a `step` this analysis has no handler for is not
    # run-shaped for the Phase A corpus even when it carries tier_plan and
    # confirm blocks. The Phase B step 4 NashConv reports are BO runs with a
    # bo_config and a 14-dimensional confirm winner, so without this guard they
    # would be classified as Step 1 BO runs and pollute the Phase A census.
    if raw.get("step") not in (None, "step2_best_response"):
        return False
    return (
        isinstance(tier, dict)
        and isinstance(confirm, dict)
        and "winner_theta" in confirm
    )


def _parse_run_report(p: Path, raw: dict) -> RunReport:
    confirm = raw.get("confirm")
    tier = raw.get("tier_plan")
    if not isinstance(confirm, dict) or "winner_theta" not in confirm:
        raise ValueError(f"load_run_report: {p} has no confirm.winner_theta")
    if not isinstance(tier, dict):
        raise ValueError(f"load_run_report: {p} has no tier_plan")

    if raw.get("step") not in (None, "step2_best_response"):
        # The corpus loader has already skipped these; on the single-file path a
        # NashConv or other Phase B report must not be classified as a Step 1
        # run just because it carries a bo_config.
        raise ValueError(
            f"load_run_report: {p} declares step={raw.get('step')!r}, which "
            "this Phase A analysis has no handler for; refusing rather than "
            "misclassifying it as a Step 1 run"
        )
    if raw.get("step") == "step2_best_response":
        step: Literal["step1", "step2"] = "step2"
        arm = "best_response"
        cfg = raw.get("bo_config") or {}
    elif "optimiser" in raw:
        step = "step1"
        arm = str(raw["optimiser"])
        cfg = raw.get("optimiser_config") or {}
    elif isinstance(raw.get("bo_config"), dict):
        step = "step1"
        arm = "bo"
        cfg = raw["bo_config"]
    else:
        raise ValueError(
            f"load_run_report: cannot classify {p}; no step, optimiser or bo_config"
        )

    n_evals = int(cfg.get("n_total_evaluations", 0))
    excluded = step == "step1" and n_evals != POST_D1_EVALUATION_BUDGET
    reason = (
        f"budget E={n_evals} differs from the post-D1 matched budget "
        f"E={POST_D1_EVALUATION_BUDGET}; DEVIATIONS.md D1 excludes it from the "
        "optimiser comparison to preserve the matched-budget premise"
        if excluded
        else ""
    )

    rng_seed = int(raw["rng_seed"])
    return RunReport(
        path=p,
        tag=str(raw["tag"]),
        step=step,
        arm=arm,
        condition=str(raw.get("debtor_type") or raw.get("condition")),
        rng_seed=rng_seed,
        replicate_key=str(rng_seed),
        confirm_scenario_ids=tuple(tier["confirm_scenario_ids"]),
        confirm_seeds=tuple(int(s) for s in tier["confirm_seeds"]),
        screen_scenario_ids=tuple(tier["screen_scenario_ids"]),
        screen_seeds=tuple(int(s) for s in tier["screen_seeds"]),
        winner_theta=tuple(float(t) for t in confirm["winner_theta"]),
        winner_score_reported=float(confirm["winner_score"]),
        search_scores=tuple(float(s) for s in (raw.get("search") or {}).get("scores", ())),
        n_total_evaluations=n_evals,
        negotiator_model=str(raw["negotiator_model"]),
        examiner_model=str(raw["examiner_model"]),
        round_cap=int(raw.get("round_cap", ROUND_CAP)),
        weights_version=str(raw.get("weights_version", "")),
        measured=dict(raw.get("measured") or {}),
        excluded_from_optimiser_comparison=excluded,
        exclusion_reason=reason,
        raw=raw,
    )


def load_run_reports(results_dir: str | Path) -> list[RunReport]:
    """Every tuning-run `*_real_report.json` in `results_dir`, by file name.

    Files matching the glob that are not shaped like a tuning-run report (see
    `_is_run_report_shaped`) are skipped rather than raised on, so a future
    `test_eval_real_report.json` finals report sitting alongside the tuning
    corpus cannot abort the loader.
    """
    d = Path(results_dir)
    reports = []
    for p in sorted(d.glob("*_real_report.json")):
        raw = json.loads(p.read_text())
        if not _is_run_report_shaped(raw):
            continue
        reports.append(_parse_run_report(p, raw))
    return reports


def _orchestration_base(report: RunReport) -> OrchestrationConfig:
    """Rebuild the orchestration config the run used.

    Must stay byte-identical to `scripts/run_step1_condition._orch_base` and
    its Step 2 twin, or the config_hash will not resolve to the run's cache
    namespace and every read misses.
    """
    return OrchestrationConfig(
        max_rounds=report.round_cap,
        examiner_enabled=False,
        negotiator_model_id=report.negotiator_model,
        examiner_model_id=report.examiner_model,
        reasoning_mode="off",
        prompt_versions=dict(ROLE_PROMPT_VERSIONS),
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
    )


def winner_candidate_setup(report: RunReport) -> _CandidateSetup:
    """The cache identity of the run's confirmed winner policy.

    Built through `objective._candidate_setup` (Step 1 and the baselines) or
    `br_objective.br_candidate_setup` (Step 2) rather than re-derived here, so
    the analysis reads exactly the records the run paid for.
    """
    base = _orchestration_base(report)
    if report.step == "step2":
        frozen = frozen_creditor_from_theta(report.raw["frozen_creditor"]["theta"])
        return br_candidate_setup(
            debtor_theta=list(report.winner_theta),
            frozen_creditor=frozen,
            orch_config_base=base,
            examiner_model_id=report.examiner_model,
            is_mock=False,
        )
    return _candidate_setup(
        theta=list(report.winner_theta),
        orch_config_base=base,
        examiner_model_id=report.examiner_model,
        is_mock=False,
    )


def load_confirm_records(
    report: RunReport,
    *,
    cache_root: str | Path,
    setup: Optional[_CandidateSetup] = None,
    policy_hash: Optional[str] = None,
    config_hash: Optional[str] = None,
    cells: Optional[Sequence[tuple[str, int]]] = None,
) -> dict[tuple[str, int], CachedRecord]:
    """Read one policy's confirm-tier records out of the cache.

    `setup` defaults to the run's confirmed winner. Passing `policy_hash` and
    `config_hash` directly is how the Step 2 paired baseline, the frozen
    creditor against fixed-debtor-v2, is read, since that policy is no run's
    winner theta.
    """
    if policy_hash is None or config_hash is None:
        s = setup or winner_candidate_setup(report)
        policy_hash, config_hash = s.policy_hash, s.config_hash
    cache = NegotiationCache(cache_root)
    wanted = list(cells) if cells is not None else report.confirm_cells
    out: dict[tuple[str, int], CachedRecord] = {}
    for scenario_id, seed in wanted:
        record = cache.read(config_hash, policy_hash, scenario_id, int(seed))
        if record is None:
            raise RuntimeError(
                f"load_confirm_records: {report.tag}: cell "
                f"({scenario_id}, seed {seed}) is missing from {cache_root} under "
                f"policy {policy_hash[:12]}; refusing to analyse an incomplete tier"
            )
        out[(scenario_id, int(seed))] = record
    return out


@dataclass(frozen=True)
class RunScoring:
    """One run's winner policy re-scored from cached records at one w_rel."""

    w_rel: float
    per_cell_creditor: dict[tuple[str, int], float]
    per_cell_debtor: dict[tuple[str, int], float]
    excluded_violation_cells: tuple[tuple[str, int], ...]
    by_scenario_creditor: dict[str, float]
    by_scenario_debtor: dict[str, float]
    cell_mean_creditor: float
    cell_mean_debtor: float
    scenario_mean_creditor: float
    scenario_mean_debtor: float
    n_cells: int

    @property
    def n_excluded(self) -> int:
        return len(self.excluded_violation_cells)

    @property
    def violation_rate(self) -> float:
        return self.n_excluded / self.n_cells if self.n_cells else 0.0

    def to_dict(self) -> dict:
        return {
            "w_rel": self.w_rel,
            # cell_mean_* is the quantity the tuning drivers report and select
            # on: the mean over surviving cells.
            "cell_mean_creditor": self.cell_mean_creditor,
            "cell_mean_debtor": self.cell_mean_debtor,
            # scenario_mean_* averages evaluation seeds within a scenario first
            # (PREREGISTRATION Section 3) and is what the bootstrap resamples.
            # The two differ only when a violation drops one seed of one
            # scenario, unbalancing the cell mean.
            "scenario_mean_creditor": self.scenario_mean_creditor,
            "scenario_mean_debtor": self.scenario_mean_debtor,
            "n_cells": self.n_cells,
            "n_excluded": self.n_excluded,
            "violation_rate": self.violation_rate,
            "excluded_cells": [list(c) for c in self.excluded_violation_cells],
        }


def rescore_records(
    records: Mapping[tuple[str, int], CachedRecord],
    *,
    weights: Weights,
    w_rel: float,
) -> RunScoring:
    """Re-score a block of cached records at `w_rel`, purely.

    Exclusion of protocol violations follows `objective._score_from_cache`
    (2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5): violations leave the
    reward mean and every outcome statistic and feed the run-quality metric.
    """
    scoring_weights = with_w_rel(weights, w_rel)
    per_cell_c: dict[tuple[str, int], float] = {}
    per_cell_d: dict[tuple[str, int], float] = {}
    excluded: list[tuple[str, int]] = []
    for cell in sorted(records):
        record = records[cell]
        if record.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION:
            excluded.append(cell)
            continue
        s = reward_score(record, scoring_weights)
        per_cell_c[cell] = s.creditor
        per_cell_d[cell] = s.debtor
    if not per_cell_c:
        raise RuntimeError(
            "rescore_records: every cell was a protocol violation; nothing to score"
        )

    by_scen_c: dict[str, list[float]] = {}
    by_scen_d: dict[str, list[float]] = {}
    for (sid, _seed), v in per_cell_c.items():
        by_scen_c.setdefault(sid, []).append(v)
    for (sid, _seed), v in per_cell_d.items():
        by_scen_d.setdefault(sid, []).append(v)
    scen_c = {k: sum(v) / len(v) for k, v in sorted(by_scen_c.items())}
    scen_d = {k: sum(v) / len(v) for k, v in sorted(by_scen_d.items())}

    return RunScoring(
        w_rel=w_rel,
        per_cell_creditor=per_cell_c,
        per_cell_debtor=per_cell_d,
        excluded_violation_cells=tuple(excluded),
        by_scenario_creditor=scen_c,
        by_scenario_debtor=scen_d,
        cell_mean_creditor=sum(per_cell_c.values()) / len(per_cell_c),
        cell_mean_debtor=sum(per_cell_d.values()) / len(per_cell_d),
        scenario_mean_creditor=sum(scen_c.values()) / len(scen_c),
        scenario_mean_debtor=sum(scen_d.values()) / len(scen_d),
        n_cells=len(records),
    )


def rescore_sweep(
    records: Mapping[tuple[str, int], CachedRecord],
    *,
    weights: Weights,
    w_rel_values: Sequence[float] = W_REL_SWEEP,
) -> dict[float, RunScoring]:
    """The four-point w_rel re-scoring sweep over one block of cached records.

    Runs no negotiations and costs nothing, since PREREGISTRATION Section 2.2
    separates scoring from running. Re-scoring is sensitivity of the metric,
    never of the optimum.
    """
    return {
        float(w): rescore_records(records, weights=weights, w_rel=float(w))
        for w in w_rel_values
    }


# ===========================================================================
# (d) State usage from realised state sequences
# ===========================================================================

@dataclass(frozen=True)
class StateUsage:
    n_negotiations: int
    n_creditor_turns: int
    turn_share_by_state: dict[str, float]
    opening_share_by_state: dict[str, float]
    ever_visited_share_by_state: dict[str, float]
    mean_creditor_turns: float
    by_scenario_turn_share: dict[str, dict[str, float]]

    def to_dict(self) -> dict:
        return {
            "n_negotiations": self.n_negotiations,
            "n_creditor_turns": self.n_creditor_turns,
            "turn_share_by_state": self.turn_share_by_state,
            "opening_share_by_state": self.opening_share_by_state,
            "ever_visited_share_by_state": self.ever_visited_share_by_state,
            "mean_creditor_turns": self.mean_creditor_turns,
        }


def creditor_state_sequence(record: CachedRecord) -> list[str]:
    """The realised creditor tactical-state sequence of one negotiation."""
    return [
        t.state
        for t in record.transcript
        if t.role == "creditor" and t.state is not None
    ]


def state_usage(
    records: Mapping[tuple[str, int], CachedRecord],
    *,
    states: Sequence[str] = CREDITOR_STATE_ORDER,
    exclude_violations: bool = True,
) -> StateUsage:
    """Realised state usage for one policy, from the cached transcripts.

    RQ2's state-usage comparison (PREREGISTRATION Section 3). Realised rather
    than nominal: it reads the states the creditor actually occupied turn by
    turn, which is what the transition matrix plus the sampled opener produced,
    not the stationary distribution of the tuned matrix.

    Protocol violations are excluded by default on the same ground the reward
    excludes them: a truncated transcript is not a sample of the policy's
    behaviour.
    """
    turn_counts = {s: 0 for s in states}
    open_counts = {s: 0 for s in states}
    ever_counts = {s: 0 for s in states}
    per_scenario: dict[str, list[dict[str, float]]] = {}
    n_neg = 0
    n_turns = 0

    for (scenario_id, _seed), record in sorted(records.items()):
        if (
            exclude_violations
            and record.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION
        ):
            continue
        seq = creditor_state_sequence(record)
        if not seq:
            continue
        n_neg += 1
        n_turns += len(seq)
        for s in seq:
            if s in turn_counts:
                turn_counts[s] += 1
        if seq[0] in open_counts:
            open_counts[seq[0]] += 1
        for s in set(seq):
            if s in ever_counts:
                ever_counts[s] += 1
        local = {s: seq.count(s) / len(seq) for s in states}
        per_scenario.setdefault(scenario_id, []).append(local)

    if n_neg == 0:
        raise RuntimeError("state_usage: no scoreable negotiations with state labels")

    by_scenario = {
        sid: {s: sum(d[s] for d in ds) / len(ds) for s in states}
        for sid, ds in sorted(per_scenario.items())
    }
    return StateUsage(
        n_negotiations=n_neg,
        n_creditor_turns=n_turns,
        turn_share_by_state={s: turn_counts[s] / n_turns for s in states},
        opening_share_by_state={s: open_counts[s] / n_neg for s in states},
        ever_visited_share_by_state={s: ever_counts[s] / n_neg for s in states},
        mean_creditor_turns=n_turns / n_neg,
        by_scenario_turn_share=by_scenario,
    )


# ===========================================================================
# Outcome descriptors (secondary, PREREGISTRATION Section 3)
# ===========================================================================

def outcome_descriptors(
    records: Mapping[tuple[str, int], CachedRecord],
    *,
    exclude_violations: bool = True,
) -> dict:
    """Settlement, escalation, agreed delay and relationship damage."""
    kept = [
        r
        for r in records.values()
        if not (
            exclude_violations
            and r.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION
        )
    ]
    if not kept:
        raise RuntimeError("outcome_descriptors: nothing to describe")
    n = len(kept)
    settled = [r for r in kept if r.derived_outcomes.resolution == Resolution.SETTLED]
    damages = [
        r.examiner.relationship_damage
        for r in kept
        if r.examiner.relationship_damage is not None
    ]
    escalation: dict[str, int] = {}
    for r in kept:
        k = r.derived_outcomes.legal_escalation.value
        escalation[k] = escalation.get(k, 0) + 1
    return {
        "n_scored": n,
        "settlement_rate": len(settled) / n,
        "non_settlement_rate": 1.0 - len(settled) / n,
        "mean_agreed_days_if_settled": (
            sum(r.derived_outcomes.agreed_days or 0 for r in settled) / len(settled)
            if settled
            else None
        ),
        "mean_relationship_damage": (
            sum(damages) / len(damages) if damages else None
        ),
        "n_relationship_scored": len(damages),
        "legal_escalation_share": {k: v / n for k, v in sorted(escalation.items())},
    }


# ===========================================================================
# (e) Learning curves
# ===========================================================================

def best_so_far(scores: Sequence[float]) -> list[float]:
    """Best-observed-so-far (running maximum) over the evaluation sequence."""
    out: list[float] = []
    best = -math.inf
    for s in scores:
        best = max(best, float(s))
        out.append(best)
    return out


def learning_curve(report: RunReport) -> dict:
    """Screen-tier learning curve for one run.

    The curve is over `search.scores`, which the optimiser drivers record at
    the screen tier in evaluation order. It is not a confirmed-score
    trajectory: selection is always made on the confirm tier (PREREGISTRATION
    Section 2.8, "selection always made on confirmed rather than screening
    scores").

    Framing, per the same section: at this budget and dimensionality the
    optimiser performs local refinement from an informed prior rather than
    global search, so a flat curve is evidence about the neighbourhood, not
    about the optimiser's ceiling.

    `score_side` labels whose reward the values are. Step 1 searches the
    creditor's tactical policy against the fixed debtor, so its scores are
    creditor-side; Step 2 searches the debtor's best response against the
    frozen creditor, so its scores are debtor-side and must not be read as a
    creditor-reward curve.
    """
    scores = list(report.search_scores)
    score_side = "debtor" if report.step == "step2" else "creditor"
    return {
        "run": report.tag,
        "arm": report.arm,
        "condition": report.condition,
        "replicate_key": report.replicate_key,
        "tier": "screen",
        "tier_note": (
            "screen-tier scores in evaluation order; selection is made on the "
            "confirm tier, never on these"
        ),
        "framing": (
            "local refinement from an informed prior, not global search "
            "(PREREGISTRATION Section 2.8)"
        ),
        "score_side": score_side,
        "score_side_note": (
            f"these are {score_side.upper()}-SIDE scores (report.step="
            f"{report.step!r}); Step 2 curves are the debtor's best-response "
            "utility, not the creditor reward"
        ),
        "n_evaluations": len(scores),
        "evaluation_index": list(range(1, len(scores) + 1)),
        "observed": scores,
        "best_so_far": best_so_far(scores),
        "final_best_observed": best_so_far(scores)[-1] if scores else None,
        "confirmed_winner_score_w_rel_0.30": report.winner_score_reported,
    }


# ===========================================================================
# Assembling bootstrap units
# ===========================================================================

def units_from_scorings(
    scorings: Mapping[str, RunScoring],
    strata: Mapping[str, Stratum],
    *,
    side: Literal["creditor", "debtor"] = "creditor",
) -> list[BootstrapUnit]:
    """One BootstrapUnit per run, values = per-scenario seed-averaged score."""
    units: list[BootstrapUnit] = []
    for key in sorted(scorings):
        s = scorings[key]
        values = (
            s.by_scenario_creditor if side == "creditor" else s.by_scenario_debtor
        )
        units.append(
            BootstrapUnit(
                key=key,
                values=dict(values),
                strata={sid: strata[sid] for sid in values},
                label=side,
            )
        )
    return units


def paired_units(
    a: Mapping[str, RunScoring],
    b_: Mapping[str, RunScoring],
    strata: Mapping[str, Stratum],
    *,
    side: Literal["creditor", "debtor"] = "creditor",
    matched_cells_only: bool = False,
    a_records: Optional[Mapping[str, Mapping[tuple[str, int], CachedRecord]]] = None,
    b_records: Optional[Mapping[str, Mapping[tuple[str, int], CachedRecord]]] = None,
    weights: Optional[Weights] = None,
    w_rel: Optional[float] = None,
) -> list[BootstrapUnit]:
    """Per-replicate paired differences (arm A minus arm B) by scenario.

    The two arms ran the identical (scenario, seed) schedule under common
    random numbers (PREREGISTRATION Section 2.8), so the difference is taken
    within a replicate, scenario by scenario, and only the difference series is
    bootstrapped.

    `matched_cells_only` restricts both arms to the cells that survived the
    protocol-violation exclusion in both, so a violation on one side cannot
    shift the other side's seed average. It needs the raw records and the
    weights, and is a robustness row rather than the headline, since the
    headline must match the score each run was selected on.
    """
    shared = sorted(set(a) & set(b_))
    if not shared:
        raise ValueError("paired_units: the two arms share no replicate")
    units: list[BootstrapUnit] = []
    for key in shared:
        if matched_cells_only:
            if a_records is None or b_records is None or weights is None or w_rel is None:
                raise ValueError(
                    "paired_units: matched_cells_only needs a_records, b_records, "
                    "weights and w_rel"
                )
            keep = {
                c
                for c in set(a_records[key]) & set(b_records[key])
                if a_records[key][c].derived_outcomes.resolution
                != Resolution.PROTOCOL_VIOLATION
                and b_records[key][c].derived_outcomes.resolution
                != Resolution.PROTOCOL_VIOLATION
            }
            sa = rescore_records(
                {c: a_records[key][c] for c in keep}, weights=weights, w_rel=w_rel
            )
            sb = rescore_records(
                {c: b_records[key][c] for c in keep}, weights=weights, w_rel=w_rel
            )
        else:
            sa, sb = a[key], b_[key]
        va = sa.by_scenario_creditor if side == "creditor" else sa.by_scenario_debtor
        vb = sb.by_scenario_creditor if side == "creditor" else sb.by_scenario_debtor
        if not matched_cells_only and set(va) != set(vb):
            raise ValueError(
                f"paired_units: replicate {key!r} scenario schedules differ "
                f"between arm A and arm B ({sorted(set(va) ^ set(vb))} not "
                "shared by both); the paired design (PREREGISTRATION Section "
                "2.8) requires common random numbers, i.e. an IDENTICAL "
                "(scenario, seed) schedule in both arms for a given "
                "replicate. Pass matched_cells_only=True if the intended "
                "comparison is the protocol-violation-exclusion robustness "
                "row, which is the only sanctioned way to narrow the schedule."
            )
        common = sorted(set(va) & set(vb))
        if not common:
            raise ValueError(f"paired_units: replicate {key} shares no scenario")
        diff = {sid: va[sid] - vb[sid] for sid in common}
        units.append(
            BootstrapUnit(
                key=key,
                values=diff,
                strata={sid: strata[sid] for sid in common},
                label=f"paired-{side}",
            )
        )
    return units


__all__ = [
    "W_REL_SWEEP",
    "W_REL_TUNED",
    "DEFAULT_B",
    "DEFAULT_BOOTSTRAP_SEED",
    "CREDITOR_STATE_ORDER",
    "POST_D1_EVALUATION_BUDGET",
    "Stratum",
    "interquartile_mean",
    "BootstrapUnit",
    "BootstrapResult",
    "two_stage_stratified_bootstrap",
    "scenario_strata",
    "stratum_population_weights",
    "RunReport",
    "load_run_report",
    "load_run_reports",
    "winner_candidate_setup",
    "load_confirm_records",
    "RunScoring",
    "rescore_records",
    "rescore_sweep",
    "StateUsage",
    "creditor_state_sequence",
    "state_usage",
    "outcome_descriptors",
    "best_so_far",
    "learning_curve",
    "units_from_scorings",
    "paired_units",
]
