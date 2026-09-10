"""Tests for scripts/run_test_side_analysis.py. All mock, zero cost.

The report this script emits is the source of every test-side figure the
thesis will quote, so the tests target the four places where a wrong number
would look entirely plausible:

1. Matched-cell pairing. A protocol violation on one arm must remove the cell
   from both arms before either is scored. Get this wrong and the two arms are
   averaged over different schedules while still being called paired.
2. The presentation rules. Below three units there is no outer bootstrap
   stage, so the block must carry values and no interval; with a single fixed
   policy per side there is no run dimension at all and the interval covers
   scenario resampling only. Both branches are exercised.
3. The S=2 restriction. The S=2 column is taken by narrowing the three-seed
   rows, which must reproduce the two-seed run exactly.
4. End to end. One full `build_report` at a small B over a synthetic corpus,
   checking the report's shape and its own internal cross-checks.

The synthetic corpus is built by tests/test_test_eval_loader.py and loaded
here by path, the same way tests/test_analysis.py loads the analysis script.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from negotiation import splits as splits_module
from negotiation.analysis import BootstrapUnit, rescore_records
from negotiation.config import load_weights
from negotiation.matching import PREREGISTERED_DROP_RULE, matched_cells


def _load_by_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rtsa(repo_root: Path):
    """The script under test, loaded as a module."""
    return _load_by_path(
        "run_test_side_analysis_under_test",
        repo_root / "scripts" / "run_test_side_analysis.py",
    )


@pytest.fixture(scope="module")
def fixture_module(repo_root: Path):
    return _load_by_path(
        "test_eval_loader_fixtures", repo_root / "tests" / "test_test_eval_loader.py"
    )


@pytest.fixture(scope="module")
def synthetic_dir(tmp_path_factory, repo_root: Path, fixture_module) -> Path:
    dest = tmp_path_factory.mktemp("synthetic_analysis") / "results"
    return fixture_module.SyntheticCorpus(dest, repo_root).write_all()


@pytest.fixture(scope="module")
def corpus(rtsa, synthetic_dir: Path, repo_root: Path):
    return rtsa.TestCorpus(synthetic_dir, load_weights(repo_root / "config" / "weights.json"))


@pytest.fixture(scope="module")
def report(rtsa, corpus, synthetic_dir: Path):
    return rtsa.build_report(corpus, b=64, seed=20260809, results_dir=synthetic_dir)


# ===========================================================================
# 1. Matched-cell pairing
# ===========================================================================

def test_paired_unit_drops_a_violated_cell_from_both_arms(rtsa, corpus, repo_root):
    """The synthetic COOP row carries one violation on distressed; ESC does not."""
    coop, esc = corpus.rows(
        "s3", family="D", condition="distressed", labels=["COOP", "ESC"]
    )
    surviving_coop = corpus.surviving(coop)
    surviving_esc = corpus.surviving(esc)
    assert len(surviving_esc) - len(surviving_coop) == 1

    unit, meta = rtsa._paired_unit(corpus, "coop-esc", coop, esc)
    assert meta["n_matched_cells"] == len(surviving_coop)
    assert meta["n_dropped_a_only"] == 0
    assert meta["n_dropped_b_only"] == 1
    dropped = tuple(meta["dropped_b_only"][0])
    assert (dropped[0], int(dropped[1])) in surviving_esc
    assert (dropped[0], int(dropped[1])) not in surviving_coop

    # The difference series must equal a hand recomputation over exactly the
    # matched cells, with seeds averaged within a scenario first.
    weights = load_weights(repo_root / "config" / "weights.json")
    matched = sorted(surviving_coop & surviving_esc)
    a = rescore_records(corpus.records(coop, cells=matched), weights=weights, w_rel=0.30)
    b = rescore_records(corpus.records(esc, cells=matched), weights=weights, w_rel=0.30)
    expected = {
        sid: a.by_scenario_creditor[sid] - b.by_scenario_creditor[sid]
        for sid in a.by_scenario_creditor
    }
    assert unit.values == pytest.approx(expected)

    # And the ESC-only cell genuinely changes the answer, so the matching is
    # not a no-op dressed up as a safeguard.
    unmatched = a.cell_mean_creditor - corpus.scoring(esc).cell_mean_creditor
    assert unmatched != pytest.approx(meta["cell_mean_difference"], abs=1e-12)


def test_paired_unit_is_antisymmetric(rtsa, corpus):
    coop, esc = corpus.rows(
        "s3", family="D", condition="staller", labels=["COOP", "ESC"]
    )
    forward, _ = rtsa._paired_unit(corpus, "f", coop, esc)
    backward, _ = rtsa._paired_unit(corpus, "b", esc, coop)
    for sid, v in forward.values.items():
        assert backward.values[sid] == pytest.approx(-v)


def test_paired_unit_refuses_arms_with_no_shared_cell(rtsa, corpus):
    """Two arms on different conditions share no scenario and must not pair."""
    staller = corpus.rows("s3", family="D", condition="staller", labels=["COOP"])[0]
    distressed = corpus.rows("s3", family="D", condition="distressed", labels=["ESC"])[0]
    with pytest.raises(Exception, match="share no surviving cell"):
        rtsa._paired_unit(corpus, "bad", staller, distressed)


def test_unit_value_equals_the_bootstrap_unit_value(rtsa, corpus):
    """The plain mean and the unweighted stratified mean must coincide.

    The whole report reports `_unit_value` for blocks that carry no bootstrap.
    If it disagreed with what the bootstrap machinery calls the unit's observed
    value, the interval-carrying and interval-free tables would be in different
    units without saying so.
    """
    row = corpus.rows("s3", family="A", condition="staller", labels=["bo_s1"])[0]
    unit, _ = rtsa._abs_unit(corpus, row, "bo_s1")
    result = rtsa.two_stage_stratified_bootstrap([unit], b=8, seed=1)
    assert result.unit_values["bo_s1"] == pytest.approx(rtsa._unit_value(unit), abs=1e-12)


# ===========================================================================
# 2. Presentation rules
# ===========================================================================

def _synthetic_units(n: int) -> list[BootstrapUnit]:
    strata = {f"s{i}": ("small", "early") for i in range(4)}
    return [
        BootstrapUnit(
            key=f"r{k}",
            values={f"s{i}": 0.1 * k + 0.01 * i for i in range(4)},
            strata=strata,
        )
        for k in range(n)
    ]


@pytest.mark.parametrize("n", [1, 2])
def test_units_block_below_three_carries_no_interval_and_no_median(rtsa, n):
    block = rtsa._units_block(
        _synthetic_units(n), b=32, seed=1, note="x", what="a quantity"
    )
    assert block["interval_reported"] is False
    assert block["n_units"] == n
    assert len(block["unit_values"]) == n
    assert block["point_estimate"] is None
    assert block["ci_low"] is None and block["ci_high"] is None
    assert block["median_over_replicates"] is None
    assert block["median_promoted"] is False
    assert "bootstrap" not in block
    assert "fewer than three" in block["table_note"]


def test_units_block_at_three_carries_the_primary_and_the_sensitivity(rtsa):
    block = rtsa._units_block(
        _synthetic_units(3), b=64, seed=1, note="x", what="a quantity"
    )
    assert block["interval_reported"] is True
    primary = block["bootstrap"]["unweighted_primary"]
    assert primary["resampled_scenarios"] is True
    assert primary["resampled_runs"] is True
    sensitivity = block["bootstrap"]["runs_only_sensitivity"]
    assert sensitivity["resampled_scenarios"] is False
    assert sensitivity["resampled_runs"] is True
    assert "SENSITIVITY ONLY" in sensitivity["note"]
    assert block["point_estimate_iqm"] == pytest.approx(primary["point_estimate"])
    assert set(block["bootstrap"]["iqm_by_convention"]) == {
        "interpolated",
        "trimmed",
        "arithmetic_mean_diagnostic_only",
    }


def test_scenario_stage_block_states_that_only_scenarios_were_resampled(rtsa):
    unit = _synthetic_units(1)[0]
    block = rtsa._scenario_stage_block(unit, b=64, seed=1, note="x")
    assert block["n_policies_per_side"] == 1
    assert block["interval_covers"] == "scenario resampling within strata only"
    assert "N=1 POLICY PER SIDE" in block["table_note"]
    res = block["scenario_stage_only"]
    assert res["n_units"] == 1
    assert res["resampled_scenarios"] is True
    assert res["ci_low"] <= res["point_estimate"] <= res["ci_high"]


def test_random_and_cooperative_blocks_take_the_no_interval_branch(report):
    for seed_label in ("S2", "S3"):
        random_arm = report["rq1"]["by_seed_set"][seed_label]["per_arm_absolute"]["random"]
        assert random_arm["n_units"] == 2
        assert random_arm["interval_reported"] is False
        bo_minus_random = report["rq1"]["by_seed_set"][seed_label]["paired"][
            "bo_minus_random"
        ]
        assert bo_minus_random["n_units"] == 2
        assert bo_minus_random["interval_reported"] is False
        for arm in ("bo", "cmaes"):
            blk = report["rq1"]["by_seed_set"][seed_label]["per_arm_absolute"][arm]
            assert blk["interval_reported"] is True

    coop_row = report["rq2"]["by_seed_set"]["S2"]["matrix"]["cooperative_tuned"]
    for column in ("staller", "distressed", "cooperative"):
        cell = coop_row[column]
        assert cell["available"] is True
        assert cell["n_units"] == 2
        assert cell["interval_reported"] is False
    assert "ASYMMETRIC" in report["rq2"]["cooperative_row_note"]


def test_rq4_promotes_the_median_and_reports_the_maximum(report):
    for seed_label in ("S2", "S3"):
        for condition in ("staller", "distressed"):
            summary = report["rq4"]["by_seed_set"][seed_label]["by_condition"][condition][
                "summary"
            ]
            assert summary["n_replicates"] == 2
            assert summary["interval_reported"] is False
            values = list(summary["creditor_gap_values"].values())
            assert summary["creditor_gap_median_PROMOTED"] == pytest.approx(
                sum(values) / 2.0
            )
            assert summary["creditor_gap_max_tightest_observed_bound"] == max(values)
            deltas = list(summary["delta_d_values"].values())
            assert summary["delta_d_median_PROMOTED"] == pytest.approx(sum(deltas) / 2.0)
    assert "MEDIAN OVER REPLICATES IS PROMOTED" in report["rq4"]["estimator_ruling"]


# ===========================================================================
# 3. The S=2 restriction
# ===========================================================================

def test_s2_restriction_reproduces_the_two_seed_report_exactly(report):
    check = report["cross_check"]["seed_restriction_check"]
    assert check["n_rows"] > 0
    assert check["max_absolute_divergence"] == pytest.approx(0.0, abs=1e-12)


def test_s3_and_s2_columns_use_different_seed_blocks(report):
    s2 = report["rq1"]["by_seed_set"]["S2"]
    s3 = report["rq1"]["by_seed_set"]["S3"]
    assert s2["seeds"] == [1, 2]
    assert s3["seeds"] == [1, 2, 3]
    # More seeds means more cells behind the same scenarios.
    m2 = s2["paired"]["bo_minus_cmaes"]["per_pairing"]["bo_s1-cmaes_s1"]
    m3 = s3["paired"]["bo_minus_cmaes"]["per_pairing"]["bo_s1-cmaes_s1"]
    assert m3["n_matched_cells"] > m2["n_matched_cells"]
    assert m3["n_scenarios"] == m2["n_scenarios"]
    # Seeds are averaged inside the score, never counted as replicates.
    assert s2["paired"]["bo_minus_cmaes"]["n_units"] == 3
    assert s3["paired"]["bo_minus_cmaes"]["n_units"] == 3


def test_the_cooperative_column_is_absent_at_three_seeds(report):
    s3_matrix = report["rq2"]["by_seed_set"]["S3"]["matrix"]
    assert s3_matrix["staller_tuned"]["cooperative"]["available"] is False
    assert s3_matrix["cooperative_tuned"]["staller"]["available"] is False
    s2_matrix = report["rq2"]["by_seed_set"]["S2"]["matrix"]
    assert s2_matrix["staller_tuned"]["cooperative"]["available"] is True
    assert s2_matrix["staller_tuned"]["cooperative"]["seed_set"] == "S2"


# ===========================================================================
# 4. End to end
# ===========================================================================

def test_report_has_every_required_section(report):
    for key in (
        "generated_utc",
        "banner",
        "provenance",
        "decisions",
        "rq1",
        "rq2",
        "rq3",
        "rq4",
        "frontier",
        "robustness",
        "cross_check",
        "record_counts",
    ):
        assert key in report, key
    assert report["provenance"]["b"] == 64
    assert report["provenance"]["iqm_method"] == "interpolated"
    assert report["provenance"]["w_rel"] == 0.30
    assert report["provenance"]["n_test_scenarios"] == 50


def test_cross_check_reproduces_every_stored_mean(report):
    cc = report["cross_check"]
    assert cc["n_rows_checked"] > 0
    assert cc["max_absolute_divergence"] < 1e-9
    assert cc["agrees_to_1e_9"] is True
    assert cc["divergent_rows_above_1e_9"] == []
    assert cc["survival_set_mismatches"] == []
    assert cc["violation_count_mismatches"] == []


def test_rq1_is_staller_only_and_pairs_by_replicate(report):
    assert report["rq1"]["condition"] == "staller"
    assert "no baseline arm at all" in report["rq1"]["why_staller_only"]
    pairings = report["rq1"]["by_seed_set"]["S3"]["paired"]["bo_minus_cmaes"]["pairings"]
    assert pairings == [["bo_s1", "cmaes_s1"], ["bo_s2", "cmaes_s2"], ["bo_s3", "cmaes_s3"]]


def test_rq3_carries_both_seed_counts_and_the_matched_drop(report):
    for seed_label in ("S2", "S3"):
        block = report["rq3"]["by_seed_set"][seed_label]["by_condition"]
        assert set(block) == {"staller", "distressed"}
        for condition, blk in block.items():
            diff = blk["coop_minus_esc"]
            assert "scenario_stage_only" in diff
            assert diff["n_policies_per_side"] == 1
            assert set(blk["absolute"]) == {"COOP", "ESC"}
        # The synthetic COOP violation sits on distressed, so exactly one cell
        # is dropped there and none on staller.
        assert block["distressed"]["coop_minus_esc"]["n_dropped_b_only"] == 1
        assert block["staller"]["coop_minus_esc"]["n_dropped_b_only"] == 0
    recon = report["rq3"]["run_report_reconciliation"]["by_seed_set"]["S3"]["by_condition"]
    assert recon["staller"]["divergence_against_reported"] == pytest.approx(0.0, abs=1e-12)
    # Matching changes the distressed answer, which is the point of the row.
    assert recon["distressed"]["recomputed_matched_cell_mean_difference"] != pytest.approx(
        recon["distressed"]["recomputed_unmatched_cell_mean_difference"], abs=1e-12
    )


def test_frontier_is_four_points_on_the_adversarial_conditions(report):
    fr = report["frontier"]
    assert fr["by_condition"]["staller"]["point_labels"] == ["COOP", "F10", "F20", "F30"]
    assert fr["by_condition"]["staller"]["curve_shape"] == "four-point"
    assert fr["by_condition"]["cooperative"]["point_labels"] == ["F10", "F20", "F30"]
    assert "no m=0 anchor" in fr["by_condition"]["cooperative"]["curve_shape"]
    # COOP is read from block D, which is what makes it the m=0 member.
    assert fr["by_condition"]["staller"]["points"]["COOP"]["source_family"] == "D"
    assert fr["by_condition"]["staller"]["points"]["F10"]["source_family"] == "frontier"
    comparisons = fr["by_condition"]["staller"]["comparisons"]
    assert list(comparisons) == [
        "COOP->F10",
        "F10->F20",
        "F20->F30",
        "SPAN COOP->F30",
    ]
    assert comparisons["SPAN COOP->F30"]["is_span"] is True
    # Later minus earlier, so the span is the sum of the adjacent steps when no
    # cell was dropped between them.
    assert all(c["direction"] == "later point MINUS earlier point" for c in comparisons.values())


def test_robustness_matrix_marks_the_dedicated_cells(report):
    rb = report["robustness"]
    for condition in ("staller", "distressed"):
        blk = rb["by_condition"][condition]
        assert len(blk["cells"]) == 6
        dedicated = [c for c in blk["cells"].values() if c["dedicated_adversary"]]
        assert len(dedicated) == 1
        native_arm = f"{condition}_tuned"
        assert dedicated[0]["creditor_condition"] == condition
        arm = blk["by_arm"][native_arm]
        assert arm["n_cells"] == 3
        assert arm["n_dedicated_cells"] == 1
        assert arm["sensitivity_excluding_dedicated_cell"]["n_cells"] == 2
        other = blk["by_arm"][
            "distressed_tuned" if condition == "staller" else "staller_tuned"
        ]
        assert other["n_dedicated_cells"] == 0
        assert blk["all_six_cells"]["n_cells"] == 6
    assert "NO INTERVALS IN THIS MATRIX" in rb["interval_note"]


def test_record_counts_are_reported_per_family(report):
    rc = report["record_counts"]
    assert rc["distinct_cached_records_read"] > 0
    assert rc["row_cell_loads_total"] >= rc["distinct_cached_records_read"]
    families = set(rc["by_row_family"])
    assert {"A", "B", "C", "D", "frontier", "robustness", "cooperative_cross"} <= families
    assert sum(v["n_violations_excluded"] for v in rc["by_row_family"].values()) > 0


def test_decisions_block_records_the_delegated_choices(report):
    decisions = report["decisions"]
    for key in (
        "seal_discipline",
        "loader_design",
        "records_loaded_over_the_full_grid",
        "estimator",
        "matched_cell_rule",
        "no_weighting_rationale",
        "seed_set_labelling",
        "interval_rules_applied",
    ):
        assert key in decisions
    assert "NO TEST-SPLIT UNLOCK" in decisions["seal_discipline"]
    assert "NO POPULATION WEIGHTING" in decisions["no_weighting_rationale"]


def test_a5_2_reproduces_the_runners_out_of_condition_quantity(report):
    per_policy = report["rq2"]["a5_2_out_of_condition"]["per_policy"]
    assert set(per_policy) == {"coop_20260821", "coop_20260822"}
    for blk in per_policy.values():
        assert blk["divergence_primary"] == pytest.approx(0.0, abs=1e-12)
        assert blk["divergence_cell_pooled"] == pytest.approx(0.0, abs=1e-12)
        assert set(blk["by_condition"]) == {"staller", "distressed"}


def test_markdown_renders_and_honours_the_writing_conventions(rtsa, report):
    text = rtsa.render_markdown(report)
    for heading in (
        "# Test-side analysis",
        "## RQ1",
        "## RQ2",
        "## RQ3",
        "## RQ4",
        "## The escalation-mass frontier",
        "## Robustness",
        "## Cross-check",
        "## Record counts",
    ):
        assert heading in text
    assert "—" not in text, "em-dash used as punctuation"
    assert "–" not in text, "en-dash used as punctuation"
    assert "no interval" in text


def test_cli_writes_both_outputs(rtsa, synthetic_dir: Path, tmp_path, repo_root: Path):
    out_json = tmp_path / "report.json"
    out_md = tmp_path / "summary.md"
    code = rtsa.main(
        [
            "--results-dir",
            str(synthetic_dir),
            "--weights",
            str(repo_root / "config" / "weights.json"),
            "--b",
            "32",
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
            "--quiet",
        ]
    )
    assert code == 0
    payload = json.loads(out_json.read_text())
    assert payload["provenance"]["b"] == 32
    assert out_md.read_text().startswith("# Test-side analysis")


# ===========================================================================
# 5. The shared matching function
# ===========================================================================

def test_paired_unit_takes_its_cell_set_from_the_shared_matcher(rtsa, corpus):
    """`_paired_unit` must agree with `matching.matched_cells`, cell for cell.

    The both-sides drop rule lives in `negotiation.matching`, not here. If the
    two ever diverged, every paired figure in the report would silently change
    cell set, which is the failure this test exists to make impossible.
    """
    coop, esc = corpus.rows(
        "s3", family="D", condition="distressed", labels=["COOP", "ESC"]
    )
    _unit, meta = rtsa._paired_unit(corpus, "coop-esc", coop, esc)
    match = matched_cells(
        corpus.records(coop), corpus.records(esc), drop_rule="both_sides"
    )
    assert meta["n_matched_cells"] == match.n_kept
    assert meta["matched_cells"]["function"] == "negotiation.matching.matched_cells"
    assert meta["matched_cells"]["drop_rule"] == PREREGISTERED_DROP_RULE
    assert meta["matched_cells"]["drop_rule_is_preregistered"] is True


def test_every_paired_comparison_records_its_dropped_cells_with_reasons(report):
    """RQ1, RQ3, RQ4, the frontier and the robustness matrix, all five."""
    blocks = []
    for name in ("bo_minus_cmaes", "bo_minus_random"):
        blocks += list(
            report["rq1"]["by_seed_set"]["S3"]["paired"][name]["per_pairing"].values()
        )
    for condition in ("staller", "distressed"):
        blocks.append(
            report["rq3"]["by_seed_set"]["S3"]["by_condition"][condition][
                "coop_minus_esc"
            ]
        )
        blocks += list(
            report["rq4"]["by_seed_set"]["S3"]["by_condition"][condition][
                "replicates"
            ].values()
        )
        blocks += list(
            report["frontier"]["by_condition"][condition]["comparisons"].values()
        )
        blocks += list(report["robustness"]["by_condition"][condition]["cells"].values())
    assert blocks
    for blk in blocks:
        mc = blk["matched_cells"]
        assert mc["function"] == "negotiation.matching.matched_cells"
        assert mc["drop_rule"] == "both_sides"
        assert mc["n_kept"] == blk["n_matched_cells"]
        assert mc["n_dropped"] == len(mc["dropped"])
        assert sum(mc["n_dropped_by_reason"].values()) == mc["n_dropped"]
        for dropped in mc["dropped"]:
            assert dropped["dropped_because"] in {
                "missing_on_a",
                "missing_on_b",
                "violation_on_a",
                "violation_on_b",
            }
            assert dropped["dropped_from"] == "both"


def test_a_violated_cell_is_recorded_with_its_stored_reason(rtsa, corpus):
    coop, esc = corpus.rows(
        "s3", family="D", condition="distressed", labels=["COOP", "ESC"]
    )
    _unit, meta = rtsa._paired_unit(corpus, "coop-esc", coop, esc)
    violations = [
        d
        for d in meta["matched_cells"]["dropped"]
        if d["dropped_because"].startswith("violation_")
    ]
    assert violations, "the synthetic COOP row carries one distressed violation"
    assert violations[0]["dropped_because"] == "violation_on_a"
    assert violations[0]["violation_reason"]


def test_the_two_disputed_blocks_carry_the_resolved_ruling_note_and_nothing_else(report):
    """The note states the ruling and points at the register.

    Variant 1 was ruled final on 2026-09-02 (DEVIATIONS.md D7) and the ruling
    moved no figure, so the note must say so and must still name the register.
    """
    for seed_label in ("S2", "S3"):
        rq3 = report["rq3"]["by_seed_set"][seed_label]["by_condition"]
        assert "pending_exclusion_ruling" not in rq3["staller"]
        ruled = rq3["distressed"]["pending_exclusion_ruling"]
        assert ruled["see"] == "results/matched_cells_register.json"
        assert ruled["cell"] == ["ukb2b_117", 1]
        assert "VARIANT 1 IS FINAL" in ruled["note"]
        assert "DEVIATIONS.md D7" in ruled["note"]
        assert "MACHINERY FAULT" in ruled["note"]
        assert "NO FIGURE MOVES" in ruled["note"]

        staller = report["rq4"]["by_seed_set"][seed_label]["by_condition"]["staller"]
        assert "pending_exclusion_ruling" in staller["replicates"]["br_s1"]
        assert staller["replicates"]["br_s1"]["pending_exclusion_ruling"]["cell"] == [
            "ukb2b_103",
            2,
        ]
        for lab, blk in staller["replicates"].items():
            if lab != "br_s1":
                assert "pending_exclusion_ruling" not in blk
        distressed = report["rq4"]["by_seed_set"][seed_label]["by_condition"][
            "distressed"
        ]
        for blk in distressed["replicates"].values():
            assert "pending_exclusion_ruling" not in blk


# ===========================================================================
# 6. The RQ2 paired arm contrast
# ===========================================================================

def _flat(values: list[float], n_scenarios: int = 6) -> "np.ndarray":
    """One row per policy, that policy's constant value on every scenario."""
    return np.array([[v] * n_scenarios for v in values], dtype=float)


def _layout(n_scenarios: int = 6):
    """One stratum holding every scenario, so stage one is a plain resample."""
    return [np.arange(n_scenarios)], np.array([1.0])


def test_a_known_arm_difference_is_recovered_exactly(rtsa):
    """Arms flat in both dimensions: every resample must return the same number."""
    blocks, weights = _layout()
    res = rtsa._arm_contrast_bootstrap(
        _flat([0.80, 0.80, 0.80]),
        _flat([0.50, 0.50, 0.50]),
        blocks,
        weights,
        b=500,
        seed=20260809,
        resample_runs=True,
    )
    assert res["point_estimate"] == pytest.approx(0.30)
    assert res["ci_low"] == pytest.approx(0.30)
    assert res["ci_high"] == pytest.approx(0.30)
    assert res["bootstrap_sd"] == pytest.approx(0.0, abs=1e-12)
    assert res["excludes_zero"] is True


def test_the_one_stage_form_holds_the_policies_fixed(rtsa):
    """Policies fixed and scenarios flat leaves nothing to resample at all."""
    blocks, weights = _layout()
    mat_a, mat_b = _flat([0.90, 0.70, 0.80]), _flat([0.60, 0.50, 0.40])
    one = rtsa._arm_contrast_bootstrap(
        mat_a, mat_b, blocks, weights, b=500, seed=1, resample_runs=False
    )
    two = rtsa._arm_contrast_bootstrap(
        mat_a, mat_b, blocks, weights, b=500, seed=1, resample_runs=True
    )
    assert one["resampled_runs"] is False
    assert one["bootstrap_sd"] == pytest.approx(0.0, abs=1e-12)
    assert one["ci_low"] == pytest.approx(one["ci_high"])
    assert two["resampled_runs"] is True
    assert two["bootstrap_sd"] > 0.0
    assert two["ci_high"] - two["ci_low"] > one["ci_high"] - one["ci_low"]
    assert one["point_estimate"] == pytest.approx(two["point_estimate"])


def test_the_run_resampling_moves_both_arms_independently(rtsa):
    """Each arm alone contributes variance, and the two add as independent draws.

    Holding the matrix shapes fixed keeps the random draw sequence identical
    across the three calls, so the only thing that changes is which arm has
    spread to resample.
    """
    blocks, weights = _layout()
    spread_a, spread_b = _flat([0.90, 0.70, 0.80]), _flat([0.60, 0.50, 0.40])
    flat_a, flat_b = _flat([0.80, 0.80, 0.80]), _flat([0.50, 0.50, 0.50])

    def sd(mat_a, mat_b):
        return rtsa._arm_contrast_bootstrap(
            mat_a, mat_b, blocks, weights, b=20000, seed=20260809, resample_runs=True
        )["bootstrap_sd"]

    sd_a_only = sd(spread_a, flat_b)
    sd_b_only = sd(flat_a, spread_b)
    sd_both = sd(spread_a, spread_b)
    assert sd_a_only > 0.0, "arm A is not being resampled"
    assert sd_b_only > 0.0, "arm B is not being resampled"
    assert sd_both > max(sd_a_only, sd_b_only)
    assert sd_both**2 == pytest.approx(sd_a_only**2 + sd_b_only**2, rel=0.05)


def test_the_scenario_draw_is_shared_so_identical_arms_cancel(rtsa):
    """The arms are paired at scenario level under common random numbers.

    Two arms with identical per-scenario values must difference to exactly zero
    under the one-stage form. They would not if each arm drew its own scenario
    resample.
    """
    rng = np.random.default_rng(7)
    mat = rng.normal(size=(3, 12))
    blocks, weights = _layout(12)
    res = rtsa._arm_contrast_bootstrap(
        mat, mat.copy(), blocks, weights, b=400, seed=5, resample_runs=False
    )
    assert res["ci_low"] == pytest.approx(0.0, abs=1e-12)
    assert res["ci_high"] == pytest.approx(0.0, abs=1e-12)
    assert res["resampled_scenarios_shared_between_arms"] is True


def test_the_arm_contrast_averages_policies_then_differences_the_arms(rtsa, corpus):
    contrast = rtsa._arm_contrast(
        corpus,
        condition="staller",
        arm_a="distressed_tuned",
        arm_b="staller_tuned",
        seeds=(1, 2, 3),
        b=64,
        seed=20260809,
    )
    assert contrast is not None
    a = contrast["arm_a_block"]
    b = contrast["arm_b_block"]
    expected = sum(a["per_policy_scenario_mean"].values()) / 3 - sum(
        b["per_policy_scenario_mean"].values()
    ) / 3
    assert contrast["observed_difference"] == pytest.approx(expected)
    assert contrast["two_stage_PREREGISTERED_PRIMARY"][
        "point_estimate"
    ] == pytest.approx(expected)
    assert a["run_spread_max_minus_min"] == pytest.approx(
        max(a["per_policy_scenario_mean"].values())
        - min(a["per_policy_scenario_mean"].values())
    )


def test_the_arm_contrast_matches_cells_across_all_six_policies(rtsa, corpus):
    """A cell flagged on any of the six policies leaves the comparison."""
    contrast = rtsa._arm_contrast(
        corpus,
        condition="staller",
        arm_a="distressed_tuned",
        arm_b="staller_tuned",
        seeds=(1, 2, 3),
        b=32,
        seed=20260809,
    )
    rows = rtsa._rq2_rows(corpus, "distressed_tuned", "staller", (1, 2, 3)) + rtsa._rq2_rows(
        corpus, "staller_tuned", "staller", (1, 2, 3)
    )
    six_way = set.intersection(*[corpus.surviving(r) for r in rows])
    assert contrast["n_matched_cells"] == len(six_way)
    assert contrast["matched_cells"]["drop_rule"] == "both_sides"


def test_the_arm_contrast_reports_both_directions_at_both_seed_counts(report):
    pac = report["rq2"]["paired_arm_contrast"]
    for seed_label in ("S2", "S3"):
        contrasts = pac["by_seed_set"][seed_label]["contrasts"]
        assert set(contrasts) == {
            "distressed_tuned_minus_staller_tuned_on_staller",
            "staller_tuned_minus_distressed_tuned_on_distressed",
        }
        for c in contrasts.values():
            assert c["available"] is True
            assert c["two_stage_PREREGISTERED_PRIMARY"]["resampled_runs"] is True
            assert (
                c["one_stage_scenarios_only_SENSITIVITY"]["resampled_runs"] is False
            )
            assert c["two_stage_PREREGISTERED_PRIMARY"]["b"] == 64
            assert set(c["arm_a_block"]["per_policy_scenario_mean"]) & set(
                c["arm_b_block"]["per_policy_scenario_mean"]
            ) == set()
            v = c["verdict"]
            assert v["governing_form"] == "two_stage_PREREGISTERED_PRIMARY"
            assert v["verdict_differs_between_forms"] == (
                v["two_stage_excludes_zero"] != v["one_stage_excludes_zero"]
            )
            assert "SENSITIVITY" in c["one_stage_scenarios_only_SENSITIVITY"]["note"]
    assert "statement" in pac["headline_verdict"]
    assert "run_spread_status" in pac


def test_the_whole_pass_never_touches_the_sealed_split_ledger(
    rtsa, synthetic_dir: Path, repo_root: Path, monkeypatch
):
    """The seal, end to end through build_report rather than the loader alone."""

    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError(
            "run_test_side_analysis reached splits._append_test_unlock_ledger"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _boom)
    ledger = repo_root / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    corpus = rtsa.TestCorpus(
        synthetic_dir, load_weights(repo_root / "config" / "weights.json")
    )
    built = rtsa.build_report(corpus, b=16, seed=1, results_dir=synthetic_dir)
    assert built["cross_check"]["max_absolute_divergence"] < 1e-9

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the sealed-split ledger was modified by the analysis"
