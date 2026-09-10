"""Tests for the run-level generalisation plot (scripts/run_run_level_generalisation.py).

Zero cost, no API call. The arithmetic is tested on synthetic data so a
failure names the step that broke rather than the whole pipeline; the real
corpus is exercised once, end to end, in the seal test.

The seal is asserted, not assumed: the end-to-end test monkeypatches both
`negotiation.splits._append_test_unlock_ledger` (the only writer of the
ledger) and `negotiation.splits.load_scenarios` (its only caller) to raise,
and compares the real ledger's bytes before and after.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import pytest

from negotiation.config import load_weights


_REPO = Path(__file__).resolve().parents[1]


def _load_script():
    """Import the analysis script by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_run_level_generalisation",
        _REPO / "scripts" / "run_run_level_generalisation.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_run_level_generalisation"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script():
    return _load_script()


@pytest.fixture(scope="module")
def weights(weights_path):
    return load_weights(weights_path)


# ---------------------------------------------------------------------------
# Screen-score extraction
# ---------------------------------------------------------------------------

def _synthetic_run_report(path: Path, scores, *, condition: str = "staller") -> Path:
    """A minimal tuning-run report `analysis.load_run_report` will parse."""
    raw = {
        "tag": f"synthetic_{condition}",
        "run_id": "synthetic",
        "mode": "mock",
        "debtor_type": condition,
        "rng_seed": 7,
        "negotiator_model": "mock-negotiator",
        "examiner_model": "mock-examiner",
        "round_cap": 8,
        "weights_version": "synthetic",
        "bo_config": {"n_total_evaluations": 30},
        "tier_plan": {
            "screen_scenario_ids": ["s1", "s2"],
            "screen_seeds": [1, 2],
            "confirm_scenario_ids": ["s1", "s2", "s3"],
            "confirm_seeds": [1, 2, 3, 4, 5],
        },
        "search": {"scores": list(scores)},
        "confirm": {
            "winner_theta": [0.0] * 20,
            "winner_score": 0.5,
            "winner_index": 0,
            "scores": [0.5],
        },
    }
    path.write_text(json.dumps(raw))
    return path


def test_screen_scores_read_the_search_block(script, tmp_path):
    from negotiation.analysis import load_run_report

    scores = [round(0.5 + i / 100.0, 4) for i in range(30)]
    p = _synthetic_run_report(tmp_path / "synthetic_real_report.json", scores)
    report = load_run_report(p)

    got = script.screen_scores(report)
    assert list(got) == scores, "the screen curve must be search.scores, in order"
    assert script.spread(got) == pytest.approx(0.29)
    assert script.sample_sd(got) == pytest.approx(0.08803408430829505)


def test_screen_scores_refuse_a_different_budget(script, tmp_path):
    """The E=35 pilot must not contribute a spread over a different budget."""
    from negotiation.analysis import load_run_report

    p = _synthetic_run_report(
        tmp_path / "pilot_real_report.json", [0.5] * 35
    )
    report = load_run_report(p)
    with pytest.raises(ValueError, match="found 35"):
        script.screen_scores(report)


def test_screen_scores_accept_an_explicit_expected_length(script, tmp_path):
    from negotiation.analysis import load_run_report

    p = _synthetic_run_report(tmp_path / "short_real_report.json", [0.1, 0.4, 0.2])
    report = load_run_report(p)
    assert script.screen_scores(report, expected=3) == (0.1, 0.4, 0.2)


# ---------------------------------------------------------------------------
# Centring, y_ooc, y_all
# ---------------------------------------------------------------------------

RAW = {
    "a": {"staller": 1.0, "distressed": 2.0, "cooperative": 3.0},
    "b": {"staller": 3.0, "distressed": 6.0, "cooperative": 5.0},
}


def test_condition_centres_are_the_mean_over_the_runs(script):
    centres = script.condition_centres(RAW)
    assert centres == {"staller": 2.0, "distressed": 4.0, "cooperative": 4.0}


def test_centring_subtracts_the_condition_centre(script):
    centres = script.condition_centres(RAW)
    centred = script.centre_by_condition(RAW, centres)
    assert centred["a"] == {"staller": -1.0, "distressed": -2.0, "cooperative": -1.0}
    assert centred["b"] == {"staller": 1.0, "distressed": 2.0, "cooperative": 1.0}
    # Centring is exactly a shift: it leaves within-condition differences alone.
    for c in script.CONDITIONS:
        assert centred["b"][c] - centred["a"][c] == RAW["b"][c] - RAW["a"][c]


def test_y_ooc_drops_the_training_condition(script):
    centres = script.condition_centres(RAW)
    centred = script.centre_by_condition(RAW, centres)
    # Trained on staller: the average of distressed and cooperative only.
    assert script.out_of_condition_mean(centred["a"], "staller") == pytest.approx(-1.5)
    # Trained on cooperative: the average of staller and distressed.
    assert script.out_of_condition_mean(centred["a"], "cooperative") == pytest.approx(
        -1.5
    )
    assert script.out_of_condition_mean(centred["b"], "distressed") == pytest.approx(1.0)


def test_y_all_is_the_uncentred_mean_over_all_three(script):
    assert script.all_condition_mean(RAW["a"]) == pytest.approx(2.0)
    assert script.all_condition_mean(RAW["b"]) == pytest.approx(14.0 / 3.0)


# ---------------------------------------------------------------------------
# Spearman, ties, leave-one-out
# ---------------------------------------------------------------------------

def test_average_ranks_handles_ties(script):
    assert script.average_ranks([10.0, 20.0, 30.0]) == [1.0, 2.0, 3.0]
    # Two-way tie at the bottom: ranks 1 and 2 average to 1.5.
    assert script.average_ranks([5.0, 5.0, 9.0]) == [1.5, 1.5, 3.0]
    # Three-way tie: ranks 2, 3 and 4 average to 3.
    assert script.average_ranks([1.0, 7.0, 7.0, 7.0]) == [1.0, 3.0, 3.0, 3.0]


def test_spearman_on_monotone_and_reversed_series(script):
    x = [1.0, 2.0, 3.0, 4.0]
    assert script.spearman(x, [10.0, 20.0, 30.0, 40.0]) == pytest.approx(1.0)
    assert script.spearman(x, [40.0, 30.0, 20.0, 10.0]) == pytest.approx(-1.0)
    # Monotone but non-linear: rank correlation is still exactly 1.
    assert script.spearman(x, [1.0, 100.0, 101.0, 1e6]) == pytest.approx(1.0)


def test_spearman_with_ties(script):
    x = [1.0, 2.0, 3.0, 4.0]
    y = [1.0, 2.0, 2.0, 4.0]
    # Ranks are [1,2,3,4] against [1,2.5,2.5,4]; the coefficient follows.
    assert script.spearman(x, y) == pytest.approx(0.9486832980505138)
    scipy_stats = pytest.importorskip("scipy.stats")
    assert script.spearman(x, y) == pytest.approx(
        float(scipy_stats.spearmanr(x, y).statistic)
    )


def test_spearman_is_nan_when_a_series_is_constant(script):
    assert math.isnan(script.spearman([1.0, 2.0, 3.0], [5.0, 5.0, 5.0]))


def test_leave_one_out_recomputes_ranks_inside_each_fold(script):
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [5.0, 1.0, 2.0, 3.0, 4.0]
    loo = script.leave_one_out_spearman(x, y)
    assert len(loo) == len(x)
    # Dropping the point that breaks the monotone run restores a perfect
    # ordering, which slicing the full-sample ranks would not have shown.
    assert loo[0] == pytest.approx(1.0)
    for k in range(len(x)):
        expected = script.spearman(
            [x[i] for i in range(len(x)) if i != k],
            [y[i] for i in range(len(y)) if i != k],
        )
        assert loo[k] == pytest.approx(expected)


# ---------------------------------------------------------------------------
# Within-arm orderings
# ---------------------------------------------------------------------------

def test_arm_ordering_matches_when_the_permutation_is_identical(script):
    got = script.arm_ordering(["r1", "r2", "r3"], [0.3, 0.2, 0.1], [9.0, 8.0, 7.0])
    assert got["spread_order"] == ["r1", "r2", "r3"]
    assert got["generalisation_order"] == ["r1", "r2", "r3"]
    assert got["verdict_strict_permutation"] == "matches"
    assert got["verdict_sign_of_within_arm_rank_correlation"] == "matches"
    assert got["triple"] == (
        "r1 > r2 > r3 on spread; r1 > r2 > r3 on generalisation"
    )


def test_arm_ordering_reversed_and_mixed_are_distinguished(script):
    rev = script.arm_ordering(["r1", "r2", "r3"], [0.3, 0.2, 0.1], [7.0, 8.0, 9.0])
    assert rev["verdict_strict_permutation"] == "reversed"
    assert rev["verdict_sign_of_within_arm_rank_correlation"] == "reversed"

    # r1 > r3 > r2 is neither the spread ordering nor its exact reverse: the
    # strict reading calls it mixed while the sign reading still calls it
    # reversed, which is exactly the disagreement the report carries.
    mixed = script.arm_ordering(["r1", "r2", "r3"], [0.1, 0.2, 0.3], [9.0, 7.0, 8.0])
    assert mixed["spread_order"] == ["r3", "r2", "r1"]
    assert mixed["generalisation_order"] == ["r1", "r3", "r2"]
    assert mixed["verdict_strict_permutation"] == "mixed"
    assert mixed["verdict_sign_of_within_arm_rank_correlation"] == "reversed"
    assert mixed["within_arm_spearman"] == pytest.approx(-0.5)


def test_arm_ordering_calls_a_tie_flat(script):
    flat = script.arm_ordering(["r1", "r2", "r3"], [0.2, 0.2, 0.1], [9.0, 8.0, 7.0])
    assert flat["verdict_strict_permutation"] == "flat"
    assert flat["verdict_sign_of_within_arm_rank_correlation"] == "flat"


# ---------------------------------------------------------------------------
# The classification rule, all three branches
# ---------------------------------------------------------------------------

def test_classification_mechanism_branch(script):
    got = script.classify(0.6, [0.4, 0.5, 0.6, 0.7], ["matches", "mixed"])
    assert got["category"] == "MECHANISM"
    assert got["clauses"]["spearman_positive"] is True
    assert got["clauses"]["every_leave_one_out_positive"] is True
    assert got["clauses"]["at_least_one_three_run_arm_matches"] is True
    assert got["clauses"]["the_other_three_run_arm_not_reversed"] is True


def test_classification_mechanism_needs_every_leave_one_out_positive(script):
    """A single leave-one-out coefficient at zero forfeits MECHANISM."""
    got = script.classify(0.6, [0.4, 0.0, 0.6, 0.7], ["matches", "mixed"])
    assert got["category"] == "CANDIDATE"
    assert got["clauses"]["every_leave_one_out_positive"] is False


def test_classification_mechanism_forfeited_when_the_other_arm_is_reversed(script):
    got = script.classify(0.6, [0.4, 0.5], ["matches", "reversed"])
    assert got["category"] == "CANDIDATE"
    assert got["clauses"]["the_other_three_run_arm_not_reversed"] is False


def test_classification_candidate_branch(script):
    got = script.classify(0.33, [0.1, 0.2, 0.5], ["mixed", "flat"])
    assert got["category"] == "CANDIDATE"


def test_classification_contradicted_on_a_non_positive_coefficient(script):
    assert script.classify(-0.2, [0.1, 0.2], ["matches", "matches"])["category"] == (
        "CONTRADICTED"
    )
    assert script.classify(0.0, [0.1, 0.2], ["matches", "matches"])["category"] == (
        "CONTRADICTED"
    )


def test_classification_contradicted_when_both_arms_reverse(script):
    got = script.classify(0.4, [0.1, 0.2], ["reversed", "reversed"])
    assert got["category"] == "CONTRADICTED"
    assert got["clauses"]["both_three_run_arms_reversed"] is True


# ---------------------------------------------------------------------------
# Where each cell is read from
# ---------------------------------------------------------------------------

def test_cell_source_routes_each_run_and_condition(script):
    by_label = {s.label: s for s in script.RUN_SPECS}
    # A staller-tuned run: block A on its own condition, block B on the other
    # Phase A condition, and the optional cooperative block on cooperative.
    assert script.cell_source(by_label["bo_s1"], "staller") == ("two_seed", "A")
    assert script.cell_source(by_label["bo_s1"], "distressed") == ("two_seed", "B")
    assert script.cell_source(by_label["bo_s1"], "cooperative") == (
        "s3",
        "optional_cooperative",
    )
    assert script.cell_source(by_label["bo_d2"], "distressed") == ("two_seed", "A")
    assert script.cell_source(by_label["bo_d2"], "staller") == ("two_seed", "B")
    # The cooperative pair comes wholly from the cross-evaluation report.
    for condition in script.CONDITIONS:
        assert script.cell_source(by_label["coop_20260822"], condition) == (
            "coop_cross",
            "cooperative_cross",
        )


def test_cell_source_rejects_an_unknown_condition(script):
    with pytest.raises(ValueError, match="unknown evaluation condition"):
        script.cell_source(script.RUN_SPECS[0], "not_a_condition")


# ---------------------------------------------------------------------------
# The figure
# ---------------------------------------------------------------------------

SYNTHETIC_ROWS = [
    {
        "label": "run_one",
        "marker": "circle",
        "x_range": 0.20,
        "x_sd": 0.05,
        "y_ooc": 0.01,
        "own_condition_confirmation_score": 0.90,
    },
    {
        "label": "run_two",
        "marker": "square",
        "x_range": 0.40,
        "x_sd": 0.11,
        "y_ooc": -0.02,
        "own_condition_confirmation_score": 0.88,
    },
    {
        "label": "run_three",
        "marker": "triangle",
        "x_range": 0.60,
        "x_sd": 0.15,
        "y_ooc": 0.03,
        "own_condition_confirmation_score": 0.93,
    },
]


def test_build_svg_carries_every_point_and_all_three_panels(script):
    svg = script.build_svg(SYNTHETIC_ROWS, subtitle="synthetic")
    assert svg.startswith("<svg")
    assert svg.rstrip().endswith("</svg>")
    for row in SYNTHETIC_ROWS:
        # Once per panel: the label is drawn beside the point in all three.
        assert svg.count(f">{row['label']}<") == 3
    assert "(i) spread against out-of-condition generalisation" in svg
    assert "(ii) spread against own-condition winner quality" in svg
    assert "(iii) sensitivity: standard deviation in place of spread" in svg
    # Shape encoding, not colour: one legend entry per training condition.
    for condition in script.CONDITIONS:
        assert f"tuned on {condition}" in svg
    assert "<polygon" in svg and "<rect" in svg and "<circle" in svg
    assert "x_sd: standard deviation of the 30 screen-tier scores" in svg


def test_label_placement_separates_two_coincident_points(script):
    """Two points on top of each other must not get one label on the other."""
    rows = [dict(SYNTHETIC_ROWS[0]), dict(SYNTHETIC_ROWS[0])]
    rows[1]["label"] = "run_two"
    rows[1]["marker"] = "square"
    svg = script.build_svg(rows, subtitle="synthetic")
    assert ">run_one<" in svg and ">run_two<" in svg


def test_write_outputs_writes_three_non_empty_files(script, tmp_path):
    report = {
        "generated_utc": "2026-01-01T00:00:00+00:00",
        "banner": script.BANNER,
        "cost_usd": 0.0,
        "api_calls": 0,
        "question": "does it?",
        "provenance": {
            "cell_register": "register",
            "seed_set": [1, 2],
            "seed_note": "two seeds",
            "w_rel": 0.30,
            "weights_version": "synthetic",
            "estimator": "plain mean over scenarios",
            "intervals": "none",
            "violations": "excluded",
            "training_signal": "search.scores",
            "own_condition_confirmation_score": "confirm.winner_score",
            "excluded_runs": "the pilot",
            "source_reports": {"two_seed": "x.json"},
            "figure_backend": script.FIGURE_BACKEND,
        },
        "runs": [
            dict(
                r,
                training_condition="staller",
                y_all=0.9,
                test_scores_by_condition={c: 0.9 for c in script.CONDITIONS},
                cells={
                    c: {
                        "n_excluded_protocol_violations": 0,
                        "n_cells_grid": 30,
                    }
                    for c in script.CONDITIONS
                },
            )
            for r in SYNTHETIC_ROWS
        ],
        "condition_centres": {c: 0.9 for c in script.CONDITIONS},
        "correlations": {
            "note": "no p-values",
            "panel_i_x_range_vs_y_ooc": {
                "spearman": 0.5,
                "n": 3,
                "leave_one_out": [{"dropped": "run_one", "spearman": 0.5}],
                "leave_one_out_min": 0.5,
                "leave_one_out_max": 0.5,
            },
            "panel_iii_x_sd_vs_y_ooc": {
                "spearman": 0.5,
                "leave_one_out_min": 0.5,
                "leave_one_out_max": 0.5,
            },
            "panel_ii_x_range_vs_own_confirmation_diagnostic": {
                "spearman": 0.5,
                "n": 3,
                "note": "diagnostic",
            },
        },
        "within_arm_orderings": {
            "staller_arm": script.arm_ordering(
                ["r1", "r2", "r3"], [0.3, 0.2, 0.1], [9.0, 8.0, 7.0]
            )
        },
        "classification": {
            "rule": script.CLASSIFICATION_RULE,
            "note": "the rule's output",
            "reading_note": "two readings",
            "primary_reading_strict_permutation": script.classify(
                0.5, [0.5], ["matches"]
            ),
            "alternative_reading_sign_of_within_arm_correlation": script.classify(
                0.5, [0.5], ["matches"]
            ),
        },
        "known_in_advance": {
            "claim": "known in advance",
            "spreads": {"coop_20260821": 0.3190},
            "out_of_condition_means_as_asserted": {"coop_20260821": 0.8706},
            "out_of_condition_means_recomputed_cell_mean": {"coop_20260821": 0.8706},
            "out_of_condition_means_recomputed_scenario_mean": {
                "coop_20260821": 0.8699
            },
            "reconciliation_note": "cell mean against scenario mean",
        },
        "secondary_panel_cmaes_and_random": {
            "requested": "a panel",
            "condition_for_drawing": "out-of-condition cells",
            "condition_met": False,
            "drawn": False,
            "reason_if_not_drawn": "staller only",
            "per_label": {
                label: {"rows_found": ["r:A:staller"]}
                for label in script.BASELINE_LABELS
            },
        },
        "checks": {
            "known_cooperative_spreads": {
                "all_reproduced": True,
                "rows": [
                    {
                        "run": "coop_20260821",
                        "expected": 0.3190,
                        "computed_rounded_4dp": 0.3190,
                    }
                ],
                "policy": "reported, never adjusted to",
            },
            "staller_screen_curves": {
                "available": True,
                "source": "analysis_report.json",
                "curves_identical": True,
                "spread_order_agrees": True,
                "spread_order_here": ["a", "b"],
            },
            "block_a_b_hash_agreement": {
                "rows_checked": 4,
                "agreed": True,
                "note": "hashes agree",
            },
            "split_membership": {
                "n_scenario_ids": 50,
                "all_in_test_split": True,
                "ledger_written": False,
                "how": "load_split_assignment only",
            },
        },
    }
    out_json = tmp_path / "r.json"
    out_svg = tmp_path / "figures" / "r.svg"
    out_md = tmp_path / "r.md"
    script.write_outputs(report, out_json=out_json, out_svg=out_svg, out_md=out_md)

    for p in (out_json, out_svg, out_md):
        assert p.exists(), p
        assert p.stat().st_size > 0, p
    assert out_svg.read_text().startswith("<svg")
    assert json.loads(out_json.read_text())["provenance"]["w_rel"] == 0.30
    md = out_md.read_text()
    assert "Cell register: register." in md
    assert "no p-values" in md
    assert "Plain means are DESCRIPTIVE" in md


# ---------------------------------------------------------------------------
# End to end on the real corpus, with the seal booby-trapped
# ---------------------------------------------------------------------------

def test_real_corpus_end_to_end_never_touches_the_seal(script, weights, monkeypatch):
    """The whole pipeline, with the only two paths to the ledger trapped.

    `splits._append_test_unlock_ledger` is the only writer of
    results/test_set_ledger.md and `splits.load_scenarios` is its only caller.
    Both raise here, and the ledger's bytes are compared before and after.
    """
    import negotiation.splits as splits

    ledger = _REPO / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("the test unlock ledger was written to")

    def _boom_load(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("load_scenarios was called")

    monkeypatch.setattr(splits, "_append_test_unlock_ledger", _boom)
    monkeypatch.setattr(splits, "load_scenarios", _boom_load)

    report = script.build_report(_REPO / "results", weights)

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the unlock ledger changed"
    assert report["checks"]["split_membership"]["ledger_written"] is False

    assert len(report["runs"]) == 8
    assert report["cost_usd"] == 0.0 and report["api_calls"] == 0
    assert report["test_split_touched"] is False
    for row in report["runs"]:
        assert row["n_screen_scores"] == script.EXPECTED_N_SCREEN
        assert set(row["test_scores_by_condition"]) == set(script.CONDITIONS)
        for condition in script.CONDITIONS:
            assert row["cells"][condition]["seeds"] == list(script.SEEDS)

    checks = report["checks"]
    assert checks["known_cooperative_spreads"]["all_reproduced"] is True
    assert checks["block_a_b_hash_agreement"]["agreed"] is True
    assert checks["split_membership"]["all_in_test_split"] is True
    if checks["staller_screen_curves"].get("available"):
        assert checks["staller_screen_curves"]["curves_identical"] is True

    # The five non-BO runs have no out-of-condition cell, so the secondary
    # panel is stated as excluded with its reason rather than omitted.
    secondary = report["secondary_panel_cmaes_and_random"]
    assert secondary["condition_met"] is False
    assert secondary["drawn"] is False
    assert "staller" in secondary["reason_if_not_drawn"]
    for label in script.BASELINE_LABELS:
        assert secondary["per_label"][label]["has_non_training_cell"] is False

    categories = {"MECHANISM", "CANDIDATE", "CONTRADICTED"}
    cls = report["classification"]
    assert cls["primary_reading_strict_permutation"]["category"] in categories
    assert (
        cls["alternative_reading_sign_of_within_arm_correlation"]["category"]
        in categories
    )


def test_real_corpus_centring_is_internally_consistent(script, weights):
    """Every centred score is its raw score minus its condition's centre."""
    report = script.build_report(_REPO / "results", weights)
    centres = report["condition_centres"]
    for condition in script.CONDITIONS:
        raw = [r["test_scores_by_condition"][condition] for r in report["runs"]]
        assert centres[condition] == pytest.approx(sum(raw) / len(raw))
        centred = [r["centred_scores_by_condition"][condition] for r in report["runs"]]
        assert sum(centred) == pytest.approx(0.0, abs=1e-12)
    for row in report["runs"]:
        others = [c for c in script.CONDITIONS if c != row["training_condition"]]
        assert row["out_of_condition_columns"] == others
        assert row["y_ooc"] == pytest.approx(
            sum(row["centred_scores_by_condition"][c] for c in others) / 2.0
        )
        assert row["y_all"] == pytest.approx(
            sum(row["test_scores_by_condition"][c] for c in script.CONDITIONS) / 3.0
        )
