"""Tests for the pre-registered analysis utilities.

Four blocks, matching the four things that can silently be wrong here:

1. The interquartile mean, against hand-computed values including the edge
   cases the study actually hits (N=2 and N=3 runs).
2. The two-stage stratified bootstrap: reproducibility under a fixed seed, and
   the two-stage structure, verified on synthetic data where scenario-stratum
   variance and run variance are separately identifiable rather than merely
   asserted.
3. Re-scoring: that the analysis path returns exactly what `reward.score`
   returns applied directly, at two w_rel values.
4. An end-to-end run of `scripts/run_analysis.py` against the real results
   directory, validating the report schema.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from negotiation.analysis import (
    W_REL_SWEEP,
    BootstrapUnit,
    RunScoring,
    interquartile_mean,
    learning_curve,
    load_confirm_records,
    load_run_report,
    load_run_reports,
    paired_units,
    rescore_records,
    rescore_sweep,
    scenario_strata,
    state_usage,
    stratum_population_weights,
    two_stage_stratified_bootstrap,
    units_from_scorings,
    winner_candidate_setup,
)
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights, with_w_rel
from negotiation.hashing import config_hash, policy_hash
from negotiation.mock_client import run_mock_negotiation
from negotiation.reward import score as reward_score
from negotiation.schemas import Resolution


# ===========================================================================
# 1. Interquartile mean
# ===========================================================================

def test_iqm_n4_is_the_mean_of_the_middle_two_on_both_conventions():
    # n=4: both conventions trim exactly one whole observation per tail.
    values = [1.0, 2.0, 10.0, 100.0]
    assert interquartile_mean(values, method="interpolated") == pytest.approx(6.0)
    assert interquartile_mean(values, method="trimmed") == pytest.approx(6.0)


def test_iqm_n8_is_the_mean_of_the_middle_four():
    values = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 100.0]
    # Middle four of the sorted sample are 2, 3, 4, 5 -> 3.5.
    assert interquartile_mean(values, method="interpolated") == pytest.approx(3.5)
    assert interquartile_mean(values, method="trimmed") == pytest.approx(3.5)


def test_iqm_n3_interpolated_hand_computed():
    # n=3: lo = 0.75, hi = 2.25, so the weights over the sorted sample are
    # 0.25, 1.00, 0.25 summing to 1.5.
    # (0.25*1 + 1*2 + 0.25*9) / 1.5 = (0.25 + 2 + 2.25) / 1.5 = 4.5 / 1.5 = 3.0
    assert interquartile_mean([9.0, 1.0, 2.0], method="interpolated") == pytest.approx(
        3.0
    )


def test_iqm_n3_trimmed_degenerates_to_the_bare_mean():
    # floor(3/4) = 0, so the trimmed convention trims nothing. This is exactly
    # why it is not the default: PREREGISTRATION Section 3 forbids bare means.
    values = [9.0, 1.0, 2.0]
    assert interquartile_mean(values, method="trimmed") == pytest.approx(4.0)
    assert interquartile_mean(values, method="trimmed") == pytest.approx(
        sum(values) / 3
    )


def test_iqm_n2_and_n1_edge_cases():
    # n=2: lo = 0.5, hi = 1.5, weights 0.5 / 0.5 -> the mean of the pair.
    assert interquartile_mean([2.0, 4.0], method="interpolated") == pytest.approx(3.0)
    # n=1: the single value, on both conventions.
    assert interquartile_mean([7.0], method="interpolated") == pytest.approx(7.0)
    assert interquartile_mean([7.0], method="trimmed") == pytest.approx(7.0)


def test_iqm_is_order_invariant_and_resists_a_tail_outlier():
    base = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
    outlier = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 10_000.0]
    assert interquartile_mean(base) == pytest.approx(
        interquartile_mean(list(reversed(base)))
    )
    # The IQM is unmoved by an arbitrarily large top-tail value; the mean is not.
    assert interquartile_mean(base) == pytest.approx(interquartile_mean(outlier))
    assert sum(base) / 8 != pytest.approx(sum(outlier) / 8)


def test_iqm_rejects_empty_and_non_finite():
    with pytest.raises(ValueError):
        interquartile_mean([])
    with pytest.raises(ValueError):
        interquartile_mean([1.0, float("nan")])


# ===========================================================================
# 2. Two-stage stratified bootstrap
# ===========================================================================

def _unit(key: str, values: dict[str, float], strata: dict[str, tuple]) -> BootstrapUnit:
    return BootstrapUnit(key=key, values=values, strata=strata)


def _synthetic(
    *,
    n_runs: int,
    run_offsets: list[float],
    stratum_levels: dict[str, float],
    scenarios_per_stratum: int,
    within_stratum_spread: float,
):
    """Synthetic corpus with separately identifiable variance components.

    Scenario-stratum variance is controlled by `within_stratum_spread` (the
    spread of scenario values inside a stratum, which is exactly what stage one
    resamples). Run variance is controlled by `run_offsets` (a constant shift
    applied to a whole run, which is exactly what stage two resamples). Setting
    one to zero switches that component off, so each stage's contribution to
    the interval can be read off directly.
    """
    strata: dict[str, tuple] = {}
    scenario_ids: list[str] = []
    base: dict[str, float] = {}
    for h, (name, level) in enumerate(sorted(stratum_levels.items())):
        for i in range(scenarios_per_stratum):
            sid = f"s{h}_{i}"
            scenario_ids.append(sid)
            strata[sid] = (name, "band")
            # Deterministic symmetric spread inside the stratum, mean = level.
            offset = within_stratum_spread * (
                (i - (scenarios_per_stratum - 1) / 2) / max(scenarios_per_stratum - 1, 1)
            )
            base[sid] = level + offset
    units = [
        _unit(f"run{r}", {sid: base[sid] + run_offsets[r] for sid in scenario_ids}, strata)
        for r in range(n_runs)
    ]
    return units


def test_bootstrap_is_reproducible_under_a_fixed_seed():
    units = _synthetic(
        n_runs=3,
        run_offsets=[-0.02, 0.0, 0.02],
        stratum_levels={"a": 0.5, "b": 0.9},
        scenarios_per_stratum=6,
        within_stratum_spread=0.2,
    )
    a = two_stage_stratified_bootstrap(units, b=2000, seed=4242)
    b = two_stage_stratified_bootstrap(units, b=2000, seed=4242)
    assert (a.ci_low, a.ci_high, a.point_estimate) == (
        b.ci_low,
        b.ci_high,
        b.point_estimate,
    )
    c = two_stage_stratified_bootstrap(units, b=2000, seed=4243)
    assert (c.ci_low, c.ci_high) != (a.ci_low, a.ci_high)
    # The point estimate is a property of the data, never of the seed.
    assert c.point_estimate == pytest.approx(a.point_estimate)


def test_bootstrap_point_estimate_is_the_iqm_of_the_unit_values():
    units = _synthetic(
        n_runs=3,
        run_offsets=[0.0, 0.1, 0.2],
        stratum_levels={"a": 1.0},
        scenarios_per_stratum=4,
        within_stratum_spread=0.0,
    )
    res = two_stage_stratified_bootstrap(units, b=200, seed=1)
    assert res.unit_values == pytest.approx({"run0": 1.0, "run1": 1.1, "run2": 1.2})
    assert res.point_estimate == pytest.approx(
        interquartile_mean([1.0, 1.1, 1.2])
    )


def test_stage_one_only_responds_to_scenario_variance():
    """Scenario variance on, run variance off: stage one must carry the width."""
    units = _synthetic(
        n_runs=3,
        run_offsets=[0.0, 0.0, 0.0],
        stratum_levels={"a": 0.5, "b": 0.9},
        scenarios_per_stratum=8,
        within_stratum_spread=0.4,
    )
    scen_only = two_stage_stratified_bootstrap(
        units, b=4000, seed=7, resample_scenarios=True, resample_runs=False
    )
    runs_only = two_stage_stratified_bootstrap(
        units, b=4000, seed=7, resample_scenarios=False, resample_runs=True
    )
    scen_width = scen_only.ci_high - scen_only.ci_low
    runs_width = runs_only.ci_high - runs_only.ci_low
    # Identical runs: resampling runs alone can produce no variation at all.
    assert runs_width == pytest.approx(0.0, abs=1e-12)
    assert scen_width > 0.02


def test_stage_two_only_responds_to_run_variance():
    """Run variance on, scenario variance off: stage two must carry the width."""
    units = _synthetic(
        n_runs=4,
        run_offsets=[-0.3, -0.1, 0.1, 0.3],
        stratum_levels={"a": 0.5, "b": 0.9},
        scenarios_per_stratum=8,
        within_stratum_spread=0.0,
    )
    scen_only = two_stage_stratified_bootstrap(
        units, b=4000, seed=7, resample_scenarios=True, resample_runs=False
    )
    runs_only = two_stage_stratified_bootstrap(
        units, b=4000, seed=7, resample_scenarios=False, resample_runs=True
    )
    # Constant values inside each stratum: resampling scenarios changes nothing.
    assert scen_only.ci_high - scen_only.ci_low == pytest.approx(0.0, abs=1e-12)
    assert runs_only.ci_high - runs_only.ci_low > 0.05


def test_interval_widens_when_run_variance_dominates():
    """The headline structural assertion.

    Two corpora with the same total dispersion of unit values but the variance
    sitting in different places. When it sits between runs, the full two-stage
    interval must be wider than when it sits within strata, because stage two
    resamples only 3 units while stage one resamples 16 scenarios per unit and
    therefore averages most of its noise away.
    """
    scenario_dominated = _synthetic(
        n_runs=3,
        run_offsets=[0.0, 0.0, 0.0],
        stratum_levels={"a": 0.7, "b": 0.7},
        scenarios_per_stratum=8,
        within_stratum_spread=0.6,
    )
    run_dominated = _synthetic(
        n_runs=3,
        run_offsets=[-0.3, 0.0, 0.3],
        stratum_levels={"a": 0.7, "b": 0.7},
        scenarios_per_stratum=8,
        within_stratum_spread=0.0,
    )
    a = two_stage_stratified_bootstrap(scenario_dominated, b=6000, seed=11)
    b = two_stage_stratified_bootstrap(run_dominated, b=6000, seed=11)
    assert (b.ci_high - b.ci_low) > (a.ci_high - a.ci_low)
    # And adding run variance on top of the scenario variance widens further.
    both = _synthetic(
        n_runs=3,
        run_offsets=[-0.3, 0.0, 0.3],
        stratum_levels={"a": 0.7, "b": 0.7},
        scenarios_per_stratum=8,
        within_stratum_spread=0.6,
    )
    c = two_stage_stratified_bootstrap(both, b=6000, seed=11)
    assert (c.ci_high - c.ci_low) > (a.ci_high - a.ci_low)


def test_stage_one_resamples_WITHIN_strata_and_never_across_them():
    """Stratified, not plain, resampling.

    Each stratum here is internally constant but the strata differ sharply. A
    within-stratum resample cannot change any stratum's mean, so the stage-one
    interval must have zero width. A resample that leaked across strata would
    reshuffle the mix and produce a wide interval, so this discriminates.
    """
    units = _synthetic(
        n_runs=2,
        run_offsets=[0.0, 0.0],
        stratum_levels={"low": 0.0, "high": 1.0},
        scenarios_per_stratum=5,
        within_stratum_spread=0.0,
    )
    res = two_stage_stratified_bootstrap(
        units, b=3000, seed=5, resample_scenarios=True, resample_runs=False
    )
    assert res.ci_high - res.ci_low == pytest.approx(0.0, abs=1e-12)
    assert res.point_estimate == pytest.approx(0.5)


def test_population_weighting_changes_a_cross_stratum_aggregate():
    units = _synthetic(
        n_runs=2,
        run_offsets=[0.0, 0.0],
        stratum_levels={"low": 0.0, "high": 1.0},
        scenarios_per_stratum=5,
        within_stratum_spread=0.0,
    )
    unweighted = two_stage_stratified_bootstrap(units, b=200, seed=3)
    weighted = two_stage_stratified_bootstrap(
        units,
        b=200,
        seed=3,
        weighting="population",
        population_weights={("low", "band"): 0.25, ("high", "band"): 0.75},
    )
    assert unweighted.point_estimate == pytest.approx(0.5)
    assert weighted.point_estimate == pytest.approx(0.75)


def test_paired_differences_of_identical_arms_are_exactly_zero():
    strata = {f"s{i}": ("a", "band") for i in range(6)}
    values = {f"s{i}": 0.5 + 0.1 * i for i in range(6)}
    unit = _unit("r1", {k: 0.0 for k in values}, strata)
    res = two_stage_stratified_bootstrap([unit], b=500, seed=2)
    assert res.point_estimate == pytest.approx(0.0)
    assert res.ci_low == pytest.approx(0.0)
    assert res.ci_high == pytest.approx(0.0)


def test_bootstrap_default_b_is_the_preregistered_ten_thousand():
    from negotiation.analysis import DEFAULT_B

    assert DEFAULT_B == 10_000


def test_bootstrap_rejects_bad_input():
    strata = {"s0": ("a", "band")}
    u = _unit("r", {"s0": 1.0}, strata)
    with pytest.raises(ValueError):
        two_stage_stratified_bootstrap([])
    with pytest.raises(ValueError):
        two_stage_stratified_bootstrap([u, u])  # duplicate keys
    with pytest.raises(ValueError):
        two_stage_stratified_bootstrap([u], weighting="population")
    with pytest.raises(ValueError):
        BootstrapUnit(key="x", values={"s9": 1.0}, strata=strata)  # no stratum


def test_default_iqm_convention_is_pinned_to_interpolated():
    """F5 regression: a silent flip of the default convention must fail.

    PREREGISTRATION fixes the interquartile mean as the estimator but not its
    small-sample convention; this repo's own choice of 'interpolated' as the
    primary (run_analysis.IQM_METHOD_NOTE, analysis_config.iqm_method_primary)
    is pinned here structurally rather than only in prose, so a default flip
    in `two_stage_stratified_bootstrap` fails the suite instead of silently
    changing every reported headline.
    """
    units = _synthetic(
        n_runs=3,
        run_offsets=[0.0, 0.1, 0.2],
        stratum_levels={"a": 1.0},
        scenarios_per_stratum=4,
        within_stratum_spread=0.0,
    )
    result = two_stage_stratified_bootstrap(units, b=50, seed=1)
    assert result.iqm_method == "interpolated"


def _scoring(by_scenario: dict[str, float]) -> RunScoring:
    """A minimal RunScoring for exercising `paired_units` without a cache."""
    m = sum(by_scenario.values()) / len(by_scenario)
    return RunScoring(
        w_rel=0.30,
        per_cell_creditor={},
        per_cell_debtor={},
        excluded_violation_cells=(),
        by_scenario_creditor=dict(by_scenario),
        by_scenario_debtor=dict(by_scenario),
        cell_mean_creditor=m,
        cell_mean_debtor=m,
        scenario_mean_creditor=m,
        scenario_mean_debtor=m,
        n_cells=len(by_scenario),
    )


def test_paired_units_raises_on_mismatched_crn_schedules():
    """F4/F5 regression: the CRN premise must be asserted, not assumed.

    PREREGISTRATION Section 2.8 requires both arms of a paired comparison to
    have run the identical (scenario, seed) schedule. Before the fix,
    `paired_units` silently intersected the two arms' scenario sets whenever
    they only partially overlapped (full disjointness already raised "shares
    no scenario"), which would mask exactly the kind of bug where one arm's
    report quietly drew a different confirm schedule from the other's.
    """
    strata = {
        "s1": ("small", "early"),
        "s2": ("small", "early"),
        "s3": ("small", "early"),
    }
    a = {"run0": _scoring({"s1": 1.0, "s2": 2.0})}
    b = {"run0": _scoring({"s1": 1.5, "s3": 2.5})}  # s2 vs s3: partial overlap
    with pytest.raises(ValueError, match="scenario schedules differ"):
        paired_units(a, b, strata, side="creditor")


def test_paired_units_accepts_identical_schedules():
    """The common case, an identical schedule in both arms, must still work."""
    strata = {"s1": ("small", "early"), "s2": ("small", "early")}
    a = {"run0": _scoring({"s1": 1.0, "s2": 2.0})}
    b = {"run0": _scoring({"s1": 1.5, "s2": 2.5})}
    units = paired_units(a, b, strata, side="creditor")
    assert units[0].values == pytest.approx({"s1": -0.5, "s2": -0.5})


# ===========================================================================
# 3. Re-scoring against reward.score applied directly
# ===========================================================================

_PH = policy_hash([[0.1] * 5] * 5, "frag-v1-analysis-test")
_CH = config_hash(
    negotiator_model_id="mock",
    examiner_model_id="mock",
    prompt_versions={"creditor": "0", "debtor": "0", "examiner": "0"},
    round_limit=6,
    reasoning_mode="off",
    debtor_policy_version="uniform",
    client_kind="mock",
)


@pytest.fixture()
def mock_records(benchmark_scenarios):
    scenarios = benchmark_scenarios[:4]
    records = {}
    for scenario in scenarios:
        for seed in (1, 2):
            rec = run_mock_negotiation(
                scenario=scenario, seed=seed, policy_hash=_PH, config_hash=_CH
            )
            records[(scenario["scenario_id"], seed)] = rec
    return records


def test_rescoring_matches_reward_score_applied_directly_at_two_w_rel(
    mock_records, weights_path
):
    weights = load_weights(weights_path)
    for w_rel in (0.0, 0.6):
        scoring = rescore_records(mock_records, weights=weights, w_rel=w_rel)
        direct_w = with_w_rel(weights, w_rel)
        for cell, record in mock_records.items():
            if record.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION:
                assert cell not in scoring.per_cell_creditor
                continue
            expected = reward_score(record, direct_w)
            assert scoring.per_cell_creditor[cell] == pytest.approx(expected.creditor)
            assert scoring.per_cell_debtor[cell] == pytest.approx(expected.debtor)
        # The block mean is the mean of exactly those cells, nothing else.
        assert scoring.cell_mean_creditor == pytest.approx(
            sum(scoring.per_cell_creditor.values())
            / len(scoring.per_cell_creditor)
        )


def test_rescoring_seed_averaging_precedes_the_scenario_mean(mock_records, weights_path):
    """PREREGISTRATION Section 3: seeds are averaged within a run, never counted
    as replicates. The per-scenario value must be the mean over that scenario's
    surviving seeds."""
    weights = load_weights(weights_path)
    scoring = rescore_records(mock_records, weights=weights, w_rel=0.3)
    for sid, value in scoring.by_scenario_creditor.items():
        seeds = [
            v for (s, _seed), v in scoring.per_cell_creditor.items() if s == sid
        ]
        assert value == pytest.approx(sum(seeds) / len(seeds))
    assert scoring.scenario_mean_creditor == pytest.approx(
        sum(scoring.by_scenario_creditor.values())
        / len(scoring.by_scenario_creditor)
    )


def test_rescoring_leaves_the_records_untouched(mock_records, weights_path):
    weights = load_weights(weights_path)
    before = {k: v.model_dump_json() for k, v in mock_records.items()}
    rescore_sweep(mock_records, weights=weights)
    after = {k: v.model_dump_json() for k, v in mock_records.items()}
    assert before == after


def test_rescoring_sweep_covers_the_preregistered_four_points(
    mock_records, weights_path
):
    weights = load_weights(weights_path)
    sweep = rescore_sweep(mock_records, weights=weights)
    assert sorted(sweep) == sorted(float(w) for w in W_REL_SWEEP)
    assert list(W_REL_SWEEP) == [0.0, 0.15, 0.30, 0.60]
    # The debtor's utility carries no relationship term, so it is invariant.
    debtor = {w: s.cell_mean_debtor for w, s in sweep.items()}
    assert len(set(round(v, 12) for v in debtor.values())) == 1
    # The creditor's score is non-increasing in w_rel (the penalty is >= 0).
    creditor = [sweep[w].cell_mean_creditor for w in sorted(sweep)]
    assert creditor == sorted(creditor, reverse=True)


def test_best_so_far_is_the_running_maximum():
    from negotiation.analysis import best_so_far

    assert best_so_far([0.1, 0.3, 0.2, 0.5, 0.4]) == [0.1, 0.3, 0.3, 0.5, 0.5]
    assert best_so_far([]) == []


def test_state_usage_reads_realised_creditor_states(mock_records):
    usage = state_usage(mock_records, states=("S1", "S2", "S3", "S4", "S5"))
    assert usage.n_negotiations >= 1
    assert usage.n_creditor_turns >= usage.n_negotiations
    assert sum(usage.turn_share_by_state.values()) == pytest.approx(1.0)
    assert sum(usage.opening_share_by_state.values()) == pytest.approx(1.0)
    for shares in usage.by_scenario_turn_share.values():
        assert sum(shares.values()) == pytest.approx(1.0)


# ===========================================================================
# 4. End to end against the real results directory
# ===========================================================================

def _load_run_analysis(repo_root: Path):
    spec = importlib.util.spec_from_file_location(
        "run_analysis_under_test", repo_root / "scripts" / "run_analysis.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def repo_root_module() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def results_dir(repo_root_module: Path) -> Path:
    d = repo_root_module / "results"
    if not list(d.glob("*_real_report.json")):
        pytest.skip("no real run reports in results/; nothing to analyse")
    return d


@pytest.fixture(scope="module")
def a_bo_staller_report(results_dir: Path):
    """Any completed BO staller run, so the tests do not pin a file name."""
    candidates = [
        r
        for r in load_run_reports(results_dir)
        if r.arm == "bo"
        and r.condition == "staller"
        and not r.excluded_from_optimiser_comparison
    ]
    if not candidates:
        pytest.skip("no comparable BO staller run report")
    return candidates[0]


def test_load_run_reports_skips_a_file_that_only_matches_the_glob(
    results_dir, tmp_path
):
    """F3 regression: a future finals report must not crash the loader.

    `results/test_eval_real_report.json` will exist once the sealed test
    evaluation runs, and it matches the `*_real_report.json` glob without
    being a tuning-run report (no `tier_plan`, no `confirm.winner_theta`).
    Before the fix, `load_run_reports` called `load_run_report` on every glob
    match unconditionally and raised ValueError on the first non-run-shaped
    file it hit.
    """
    real_reports = sorted(results_dir.glob("*_real_report.json"))
    assert real_reports, "need at least one real report to copy for this test"
    for p in real_reports:
        shutil.copy(p, tmp_path / p.name)

    fake_finals = tmp_path / "test_eval_real_report.json"
    fake_finals.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "report": "test_evaluation_finals",
                "test_split_touched": True,
                # Deliberately no tier_plan, no confirm block: this is the
                # shape that crashed the pre-fix loader.
            }
        )
    )

    reports = load_run_reports(tmp_path)
    loaded_names = {r.path.name for r in reports}
    # The real results/ directory now legitimately contains committed
    # evaluation reports that are not tuning runs and that the loader skips
    # by design: the test-evaluation finals family, the Phase B steps 1-2
    # frontier/robustness report (2026-08-21), and the Phase B step 4
    # NashConv reports (step="nashconv_creditor_br", 2026-08-23). They are
    # copied into tmp_path by the glob above but must not be expected back.
    assert loaded_names == {
        p.name
        for p in real_reports
        if not p.name.startswith(("test_eval_", "phase_b_", "nashconv_"))
    }
    assert "test_eval_real_report.json" not in loaded_names

    # load_run_report itself is unchanged and still rejects the bad shape
    # outright; it is only the corpus-wide loader that now skips it.
    with pytest.raises(ValueError, match="no confirm.winner_theta"):
        load_run_report(fake_finals)


def test_every_reported_confirmed_score_reproduces_from_the_cache(
    repo_root_module, results_dir, weights_path
):
    """The load-bearing provenance check.

    If any run's confirmed score fails to reproduce from the cached records,
    the analysis is reading a different policy from the one the run selected
    and every number downstream is wrong.
    """
    weights = load_weights(weights_path)
    reports = load_run_reports(results_dir)
    assert reports, "expected real run reports"
    for report in reports:
        setup = winner_candidate_setup(report)
        cache_root = results_dir / (
            "step2_cache" if report.step == "step2" else "step1_cache"
        )
        records = load_confirm_records(report, cache_root=cache_root, setup=setup)
        assert len(records) == len(report.confirm_cells)
        scoring = rescore_records(records, weights=weights, w_rel=0.30)
        recomputed = (
            scoring.cell_mean_debtor
            if report.step == "step2"
            else scoring.cell_mean_creditor
        )
        assert recomputed == pytest.approx(
            report.winner_score_reported, abs=1e-12
        ), f"{report.tag} does not reproduce from cache"


def test_the_d1_excluded_run_is_flagged(results_dir):
    reports = {r.tag: r for r in load_run_reports(results_dir)}
    excluded = [r for r in reports.values() if r.excluded_from_optimiser_comparison]
    assert excluded, "expected the E=35 cost-checkpoint run to be excluded"
    for r in excluded:
        assert r.n_total_evaluations != 30
        assert "D1" in r.exclusion_reason


def test_cache_records_never_come_from_the_mock(results_dir, a_bo_staller_report):
    records = load_confirm_records(
        a_bo_staller_report, cache_root=results_dir / "step1_cache"
    )
    assert records
    assert all(not r.is_mock for r in records.values())


def test_strata_are_invoice_band_by_overdue_band_and_cover_the_train_pool(results_dir):
    strata = scenario_strata(split="train")
    assert strata
    assert all(len(v) == 2 for v in strata.values())
    reports = load_run_reports(results_dir)
    for report in reports:
        missing = [s for s in report.confirm_scenario_ids if s not in strata]
        assert not missing, f"{report.tag}: confirm scenarios outside the train pool"
    weights_by_type = stratum_population_weights(debtor_type="staller", split="train")
    assert sum(weights_by_type.values()) == pytest.approx(1.0)


def test_learning_curve_is_screen_tier_and_monotone(a_bo_staller_report):
    report = a_bo_staller_report
    curve = learning_curve(report)
    assert curve["tier"] == "screen"
    assert curve["n_evaluations"] == len(report.search_scores)
    best = curve["best_so_far"]
    assert best == sorted(best)
    assert best[-1] == pytest.approx(max(report.search_scores))


@pytest.fixture(scope="module")
def end_to_end_report(repo_root_module, results_dir, tmp_path_factory):
    """One real end-to-end run of scripts/run_analysis.py, B kept small."""
    module = _load_run_analysis(repo_root_module)
    out = tmp_path_factory.mktemp("analysis")
    rc = module.main(
        [
            "--results-dir",
            str(results_dir),
            "--weights",
            str(repo_root_module / "config" / "weights.json"),
            "--b",
            "300",
            "--seed",
            "20260809",
            "--out-json",
            str(out / "analysis_report.json"),
            "--out-md",
            str(out / "analysis_summary.md"),
            "--quiet",
        ]
    )
    assert rc == 0
    return (
        json.loads((out / "analysis_report.json").read_text()),
        (out / "analysis_summary.md").read_text(),
    )


def test_end_to_end_report_schema(end_to_end_report):
    report, _md = end_to_end_report
    for key in (
        "schema_version",
        "generated_utc",
        "DEVELOPMENT_SIDE_ONLY",
        "analysis_config",
        "provenance",
        "rq1",
        "rq2",
        "rq3",
        "rq4",
        "w_rel_rescoring_sweep",
        "run_quality",
        "open_questions",
    ):
        assert key in report, f"missing top-level key {key!r}"

    assert report["cost_usd"] == 0.0
    assert report["api_calls"] == 0
    assert report["test_split_touched"] is False
    assert "SEALED" in report["DEVELOPMENT_SIDE_ONLY"]

    cfg = report["analysis_config"]
    assert cfg["estimator"] == "interquartile mean"
    assert cfg["ci_level"] == 0.95
    assert cfg["interval_type"] == "percentile"
    assert cfg["w_rel_sweep"] == [0.0, 0.15, 0.30, 0.60]
    assert cfg["w_rel_tuned"] == 0.30
    # F5: the primary small-sample IQM convention is pinned, not left to
    # whatever the bootstrap default happens to be this week.
    assert cfg["iqm_method_primary"] == "interpolated"

    # Provenance: every confirmed score reproduced exactly.
    assert report["provenance"]["max_recompute_difference"] == pytest.approx(0.0)
    assert report["provenance"]["n_run_reports"] == len(
        report["provenance"]["runs"]
    )


def test_end_to_end_rq1_block(end_to_end_report):
    report, _md = end_to_end_report
    rq1 = report["rq1"]
    assert rq1["condition"] == "staller"
    assert set(rq1["per_arm"]) == {"bo", "cmaes", "random"}
    assert rq1["per_arm"]["bo"]["n_runs"] == 3
    assert rq1["per_arm"]["cmaes"]["n_runs"] == 3
    assert rq1["per_arm"]["random"]["n_runs"] == 2

    for arm, blk in rq1["per_arm"].items():
        p = blk["bootstrap"]["unweighted_primary"]
        assert p["ci_low"] <= p["point_estimate"] <= p["ci_high"]
        assert p["n_units"] == blk["n_runs"]
        assert "population_weighted_secondary" in blk["bootstrap"]
        assert len(blk["learning_curves"]) == blk["n_runs"]
        for curve in blk["learning_curves"]:
            assert curve["tier"] == "screen"

    paired = rq1["paired"]
    assert set(paired) == {"bo_minus_cmaes", "bo_minus_random", "cmaes_minus_random"}
    assert paired["bo_minus_cmaes"]["n_paired_replicates"] == 3
    assert paired["bo_minus_random"]["n_paired_replicates"] == 2
    # Every paired BO comparison favours BO, on identical CRN schedules.
    assert paired["bo_minus_cmaes"]["all_replicates_favour"] == "bo"
    assert paired["bo_minus_random"]["all_replicates_favour"] == "bo"
    for name in ("bo_minus_cmaes", "bo_minus_random"):
        blk = paired[name]
        assert all(v > 0 for v in blk["per_replicate_difference"].values())
        p = blk["bootstrap_of_differences"]["unweighted_primary"]
        assert p["ci_low"] <= p["point_estimate"] <= p["ci_high"]
        assert "bootstrap_of_differences_matched_cells" in blk

    # The pre-registration's own N is respected: no seed is a replicate.
    for blk in rq1["per_arm"].values():
        assert blk["bootstrap"]["unweighted_primary"]["n_units"] <= 3


def test_every_bootstrap_block_carries_the_runs_only_sensitivity(end_to_end_report):
    """The pre-registered two-stage interval is conservative by construction.

    It must never be reported alone: the pure cluster bootstrap over runs sits
    beside it in every block so the conservatism is visible, and it must be the
    narrower of the two.
    """
    report, _md = end_to_end_report

    def _walk(node):
        if isinstance(node, dict):
            if "unweighted_primary" in node and "runs_only_sensitivity" in node:
                primary = node["unweighted_primary"]
                sens = node["runs_only_sensitivity"]
                assert primary["resampled_scenarios"] is True
                assert primary["resampled_runs"] is True
                assert sens["resampled_scenarios"] is False
                assert sens["resampled_runs"] is True
                assert sens["point_estimate"] == pytest.approx(
                    primary["point_estimate"]
                )
                assert sens["ci_width"] <= primary["ci_width"] + 1e-12
                yield node
            for v in node.values():
                yield from _walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from _walk(v)

    blocks = list(_walk(report))
    assert len(blocks) >= 10, "expected bootstrap blocks throughout the report"


def test_end_to_end_rq2_block(end_to_end_report):
    report, _md = end_to_end_report
    rq2 = report["rq2"]
    # The six Phase A BO winners must all be present; Phase B cooperative
    # tuning runs (2026-08-21 onwards) land in the same results/ directory
    # and may appear alongside them, so the check filters rather than pins.
    phase_a_winners = [
        t for t in rq2["six_bo_winners"] if not t.startswith("step1_cooperative_")
    ]
    assert len(phase_a_winners) == 6
    assert "awaits" in rq2["what_is_not_here"] or "not been run" in (
        rq2["what_is_not_here"]
    )
    assert {"staller", "distressed"} <= set(rq2["by_condition"])
    for cond in ("staller", "distressed"):
        blk = rq2["by_condition"][cond]
        assert blk["n_runs"] == 3
        shares = blk["turn_share_by_state"]
        assert set(shares) == {"S2", "S3", "S4", "S5"}
        total = sum(
            shares[s]["unweighted_primary"]["point_estimate"] for s in shares
        )
        # The four state shares are a distribution over creditor turns; the IQM
        # of a partition need not sum to exactly one at N=3, but it must be close.
        assert total == pytest.approx(1.0, abs=0.05)
    assert rq2["observed_cross_condition_difference"] is not None


def test_end_to_end_rq4_block(end_to_end_report):
    report, _md = end_to_end_report
    rq4 = report["rq4"]
    assert "PENDING DESIGN RULING" in rq4["estimator_status"]
    assert len(rq4["runs"]) == 4
    assert set(rq4["by_condition"]) == {"staller", "distressed"}
    for cond, blk in rq4["by_condition"].items():
        assert blk["n_replicates"] == 2
        assert blk["NEITHER_ESTIMATOR_IS_PROMOTED"] is True
        assert blk["delta_d_max_over_replicates"] == max(blk["delta_d_values"])
        assert blk["delta_d_median_over_replicates"] == pytest.approx(
            sum(blk["delta_d_values"]) / 2
        )
    for row in rq4["runs"]:
        # The report's delta_d and the matched-cell recomputation must agree to
        # within the one cell that differs between the two policies' exclusions.
        assert row["delta_d_matched_cells"] == pytest.approx(
            row["delta_d_reported"], abs=5e-3
        )
        assert row["search_curve"]["tier"] == "screen"
        assert row["warm_start_is_deviation_d4"] is True
    # H4's ability-conditional pattern, train-side and not promoted.
    assert (
        rq4["by_condition"]["distressed"]["delta_d_max_over_replicates"]
        > rq4["by_condition"]["staller"]["delta_d_max_over_replicates"]
    )


def test_end_to_end_w_rel_sweep_block(end_to_end_report):
    report, _md = end_to_end_report
    sw = report["w_rel_rescoring_sweep"]
    assert sw["sweep_values"] == [0.0, 0.15, 0.30, 0.60]
    assert "NO claim" in sw["claim_discipline"]
    assert set(sw["ranking_stability_staller"]) == {"0.0", "0.15", "0.3", "0.6"}
    for w, blk in sw["ranking_stability_staller"].items():
        assert set(blk["iqm_by_arm"]) == {"bo", "cmaes", "random"}
        assert isinstance(blk["bo_leads_both_baselines"], bool)
    # At least the eleven Phase A runs are swept: six BO winners plus five
    # baselines. Phase B tuning runs (the cooperative arm, launched
    # 2026-08-21) land their reports in the same results/ directory, so the
    # census is a floor, not an exact pin; the Phase A eleven are asserted
    # by name below through the by_run keys.
    assert len(sw["by_run"]) >= 11
    phase_a_tags = {
        t for t in sw["by_run"] if not t.startswith("step1_cooperative_")
    }
    assert len(phase_a_tags) == 11
    for tag, blk in sw["by_run"].items():
        assert set(blk["scenario_mean_creditor_by_w_rel"]) == {
            "0.0",
            "0.15",
            "0.3",
            "0.6",
        }
        vals = [
            blk["cell_mean_creditor_by_w_rel"][k] for k in ("0.0", "0.15", "0.3", "0.6")
        ]
        assert vals == sorted(vals, reverse=True), f"{tag}: not monotone in w_rel"


def test_end_to_end_run_quality_block(end_to_end_report):
    report, _md = end_to_end_report
    q = report["run_quality"]
    # The two Phase A tuned conditions must be present; cooperative appears
    # too once the Phase B cooperative arm's reports land in results/
    # (2026-08-21 onwards), so this is a superset check rather than equality.
    assert {"staller", "distressed"} <= set(q["by_condition"])
    for cond, blk in q["by_condition"].items():
        assert blk["total_cells_requested"] > 0
        assert 0.0 <= blk["pooled_violation_rate"] < 0.05
        assert "2 percent" in blk["d6_band"]
    for tag, blk in q["by_run"].items():
        assert blk["winner_confirm_tier_cells"] == 75
        assert blk["winner_confirm_tier_violations_excluded"] == len(
            blk["winner_confirm_tier_excluded_cells"]
        )


def test_end_to_end_markdown_summary(end_to_end_report):
    _report, md = end_to_end_report
    assert md.startswith("# Phase A development-side analysis")
    for heading in (
        "## RQ1",
        "## RQ2",
        "## RQ3",
        "## RQ4",
        "## Relationship-weight re-scoring sweep",
        "## Run quality",
        "## Open questions for DESIGN",
    ):
        assert heading in md
    assert "SEALED" in md
    assert "NEITHER" in md


def test_analysis_module_never_unlocks_the_test_split():
    """A structural guard: the analysis must not be able to reach the seal."""
    source = (
        Path(__file__).resolve().parents[1] / "src" / "negotiation" / "analysis.py"
    ).read_text()
    script = (
        Path(__file__).resolve().parents[1] / "scripts" / "run_analysis.py"
    ).read_text()
    for text in (source, script):
        assert "UNLOCK_TEST_SET" not in text
        assert "unlock_reason" not in text
        assert 'split="test"' not in text
