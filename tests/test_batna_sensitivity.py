"""Tests for `config.with_overrides` and scripts/run_batna_sensitivity.py.

All mock, zero cost. Nothing here runs a negotiation against an API, and the
two artefacts this analysis must never damage are asserted intact:

1. `with_overrides` is the only new production code, and the ways it can be
   silently wrong are all covered: an override that lands nowhere, an override
   that mutates the caller's weights, a nested dict replaced rather than
   merged.
2. The perturbation arithmetic. Every group at both factors must produce
   exactly the stated values, the court-day integers included, because the
   whole report is a claim about specific perturbations.
3. The mechanism. A perturbation must move a non-settled record's creditor
   reward in the predicted direction and leave a settled one bit-identical;
   otherwise the sensitivity would be measuring nothing.
4. The frozen file and the seal. config/weights.json must be byte-identical
   before and after a full report build, and the report path must never reach
   `splits._append_test_unlock_ledger`.

The synthetic corpus is built by tests/test_test_eval_loader.py and loaded here
by path, the same way tests/test_test_side_analysis.py loads it.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from negotiation import splits as splits_module
from negotiation.config import Weights, load_weights, with_overrides, with_w_rel
from negotiation.reward import score
from negotiation.schemas import Resolution


def _load_by_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rbs(repo_root: Path):
    """The script under test, loaded as a module."""
    return _load_by_path(
        "run_batna_sensitivity_under_test",
        repo_root / "scripts" / "run_batna_sensitivity.py",
    )


@pytest.fixture(scope="module")
def fixture_module(repo_root: Path):
    return _load_by_path(
        "test_eval_loader_fixtures_for_batna",
        repo_root / "tests" / "test_test_eval_loader.py",
    )


@pytest.fixture(scope="module")
def synthetic_dir(tmp_path_factory, repo_root: Path, fixture_module) -> Path:
    dest = tmp_path_factory.mktemp("synthetic_batna") / "results"
    return fixture_module.SyntheticCorpus(dest, repo_root).write_all()


@pytest.fixture
def weights(weights_path: Path) -> Weights:
    return load_weights(weights_path)


# ===========================================================================
# 1. with_overrides
# ===========================================================================

def test_with_overrides_applies_a_scalar_by_dotted_path(weights):
    out = with_overrides(weights, {"batna_creditor.delta_court": 1.2})
    assert out.batna_creditor.delta_court == 1.2


def test_with_overrides_applies_several_paths_at_once(weights):
    out = with_overrides(
        weights,
        {
            "batna_creditor.delta_court": 0.4,
            "debtor.b_c": 0.25,
            "horizon.d_max_days": 400,
        },
    )
    assert out.batna_creditor.delta_court == 0.4
    assert out.debtor.b_c == 0.25
    assert out.horizon.d_max_days == 400


def test_with_overrides_replaces_a_nested_dict_wholesale(weights):
    replacement = {
        "healthy": 0.9,
        "temporary_disruption": 0.8,
        "serious_strain": 0.7,
        "near_insolvency": 0.6,
    }
    out = with_overrides(weights, {"batna_creditor.p_enforce_by_ability": replacement})
    assert out.batna_creditor.p_enforce_by_ability == replacement
    # Wholesale replacement, not a merge: no baseline key survives with its
    # baseline value.
    assert out.batna_creditor.p_enforce_by_ability["healthy"] != 0.65


def test_with_overrides_replaces_a_top_level_dict(weights):
    out = with_overrides(
        weights,
        {"batna_court_days": {"cooperative": 23, "staller": 75, "distressed": 135}},
    )
    assert out.batna_court_days == {
        "cooperative": 23,
        "staller": 75,
        "distressed": 135,
    }


def test_with_overrides_leaves_the_input_untouched(weights):
    before = weights.model_dump_json()
    out = with_overrides(
        weights,
        {
            "batna_creditor.delta_court": 1.2,
            "batna_creditor.p_enforce_by_ability": {
                "healthy": 0.1,
                "temporary_disruption": 0.1,
                "serious_strain": 0.1,
                "near_insolvency": 0.1,
            },
        },
    )
    assert weights.model_dump_json() == before
    assert weights.batna_creditor.delta_court == 0.80
    assert weights.batna_creditor.p_enforce_by_ability["healthy"] == 0.65
    # The copy is deep: mutating the returned object's nested dict cannot
    # reach back into the caller's.
    out.batna_creditor.p_enforce_by_ability["healthy"] = 0.999
    assert weights.batna_creditor.p_enforce_by_ability["healthy"] == 0.65


def test_with_overrides_does_not_share_nested_objects_with_the_input(weights):
    out = with_overrides(weights, {"debtor.b_c": 0.5})
    assert out.batna_creditor is not weights.batna_creditor
    assert out.creditor is not weights.creditor
    out.batna_court_days["staller"] = 999
    assert weights.batna_court_days["staller"] == 150


@pytest.mark.parametrize(
    "path",
    [
        "batna_creditor.delta_courts",
        "batna_creditor.nope",
        "nope",
        "nope.delta_court",
        "batna_creditor.p_enforce_by_ability.healthy",
        "creditor.a_t_by_size.micro",
    ],
)
def test_with_overrides_raises_on_an_unknown_path(weights, path):
    with pytest.raises(ValueError) as excinfo:
        with_overrides(weights, {path: 1.0})
    assert "with_overrides" in str(excinfo.value)
    assert path in str(excinfo.value)


def test_with_overrides_refuses_a_fractional_court_day(weights):
    """batna_court_days is dict[str, int]; a fractional value must not pass."""
    with pytest.raises(Exception):
        with_overrides(
            weights,
            {"batna_court_days": {"cooperative": 22.5, "staller": 75, "distressed": 135}},
        )


def test_with_overrides_composes_with_with_w_rel(weights):
    out = with_w_rel(with_overrides(weights, {"batna_creditor.delta_court": 0.4}), 0.6)
    assert out.batna_creditor.delta_court == 0.4
    assert out.creditor.w_rel == 0.6
    assert weights.creditor.w_rel is None


def test_with_overrides_of_nothing_is_a_faithful_copy(weights):
    out = with_overrides(weights, {})
    assert out is not weights
    assert out.model_dump() == weights.model_dump()


# ===========================================================================
# 2. The perturbation arithmetic
# ===========================================================================

EXPECTED_SCALED = {
    ("p_enforce", 0.5): {
        "healthy": 0.325,
        "temporary_disruption": 0.20,
        "serious_strain": 0.10,
        "near_insolvency": 0.05,
    },
    ("p_enforce", 1.5): {
        "healthy": 0.975,
        "temporary_disruption": 0.60,
        "serious_strain": 0.30,
        "near_insolvency": 0.15,
    },
    ("p_ccj", 0.5): {
        "healthy": 0.15,
        "temporary_disruption": 0.10,
        "serious_strain": 0.05,
        "near_insolvency": 0.025,
    },
    ("p_ccj", 1.5): {
        "healthy": 0.45,
        "temporary_disruption": 0.30,
        "serious_strain": 0.15,
        "near_insolvency": 0.075,
    },
    ("delta_court", 0.5): 0.40,
    ("delta_court", 1.5): 1.20,
    ("c_court", 0.5): {"small": 0.025, "medium": 0.015, "large": 0.010},
    ("c_court", 1.5): {"small": 0.075, "medium": 0.045, "large": 0.030},
    # int(x + 0.5), half away from zero: 22.5 -> 23 and 67.5 -> 68.
    ("court_days", 0.5): {"cooperative": 23, "staller": 75, "distressed": 135},
    ("court_days", 1.5): {"cooperative": 68, "staller": 225, "distressed": 405},
}


@pytest.mark.parametrize("key", sorted(EXPECTED_SCALED, key=str))
def test_scale_group_produces_exactly_the_expected_values(rbs, weights, key):
    group, factor = key
    _path, value = rbs.scale_group(weights, group, factor)
    expected = EXPECTED_SCALED[key]
    if isinstance(expected, dict):
        assert set(value) == set(expected)
        for k, v in expected.items():
            assert value[k] == pytest.approx(v, abs=1e-12)
        if group == "court_days":
            assert all(isinstance(v, int) for v in value.values())
            assert value == expected
    else:
        assert value == pytest.approx(expected, abs=1e-12)


def test_court_day_rounding_is_half_away_from_zero(rbs):
    assert rbs._round_half_away_from_zero(22.5) == 23
    assert rbs._round_half_away_from_zero(67.5) == 68
    assert rbs._round_half_away_from_zero(225.0) == 225
    # Python's built-in round() disagrees on both halves, which is the reason
    # this helper exists at all.
    assert round(22.5) == 22
    assert round(67.5) == 68


def test_the_scaled_weights_actually_reach_the_weights_object(rbs, weights):
    overrides = rbs.build_overrides(weights, {"p_enforce": 1.5, "court_days": 0.5})
    out = with_overrides(weights, overrides)
    assert out.batna_creditor.p_enforce_by_ability["healthy"] == pytest.approx(0.975)
    assert out.batna_court_days == {"cooperative": 23, "staller": 75, "distressed": 135}
    # Untouched groups keep their frozen values.
    assert out.batna_creditor.delta_court == 0.80
    assert out.debtor.p_ccj_by_ability["healthy"] == 0.30


def test_the_grid_is_baseline_plus_ten_singles_plus_thirty_two_corners(rbs):
    settings = rbs.build_settings()
    assert len(settings) == 43
    kinds = [s["kind"] for s in settings]
    assert kinds.count("baseline") == 1
    assert kinds.count("single") == 10
    assert kinds.count("corner") == 32
    assert settings[0]["factors"] == {}
    corners = [s["factors"] for s in settings if s["kind"] == "corner"]
    # Every corner perturbs all five groups, and no two corners coincide.
    assert all(len(f) == 5 for f in corners)
    assert len({tuple(sorted(f.items())) for f in corners}) == 32
    ids = [s["id"] for s in settings]
    assert len(set(ids)) == len(ids)


def test_every_perturbed_probability_stays_inside_the_unit_interval(rbs, weights):
    out = rbs.assert_probabilities_in_range(weights)
    assert out["all_within_unit_interval"] is True
    assert out["max_probability_reached"] == pytest.approx(0.975)
    assert all(0.0 <= v <= 1.0 for v in out["values"].values())


def test_the_range_assertion_would_actually_fire(rbs, weights):
    """Guard on the guard: a probability above 1 must raise, not be clipped."""
    hot = with_overrides(
        weights,
        {
            "batna_creditor.p_enforce_by_ability": {
                "healthy": 0.9,
                "temporary_disruption": 0.4,
                "serious_strain": 0.2,
                "near_insolvency": 0.1,
            }
        },
    )
    with pytest.raises(ValueError, match="outside"):
        rbs.assert_probabilities_in_range(hot)


# ===========================================================================
# 3. The mechanism: which records the perturbation can move
# ===========================================================================

def _settled_and_timeout(fixture_module, repo_root: Path):
    """One settled record and one timeout record, same scenario and seed."""
    scenario = fixture_module._scenarios_by_type(repo_root)["staller"][0]
    settled = fixture_module.run_mock_negotiation(
        scenario=scenario,
        seed=7,
        policy_hash=fixture_module._h("batna-mechanism"),
        config_hash=fixture_module.CONFIG_HASH,
    )
    assert settled.derived_outcomes.resolution == Resolution.SETTLED
    timeout = settled.model_copy(deep=True)
    timeout.derived_outcomes.resolution = Resolution.TIMEOUT
    timeout.derived_outcomes.agreed_days = None
    timeout.derived_outcomes.conceded_fraction = 0.0
    return settled, timeout


def test_a_perturbation_moves_a_timeout_record_and_not_a_settled_one(
    rbs, fixture_module, repo_root, weights
):
    settled, timeout = _settled_and_timeout(fixture_module, repo_root)
    base = with_w_rel(weights, 0.30)

    # Every one of the five groups, at both factors, applied one at a time.
    for group in rbs.GROUP_ORDER:
        for factor in rbs.FACTORS:
            perturbed = with_w_rel(
                with_overrides(weights, rbs.build_overrides(weights, {group: factor})),
                0.30,
            )
            # A settled record is BATNA-invariant, always and exactly.
            assert score(settled, perturbed).creditor == score(settled, base).creditor
            moved = score(timeout, perturbed).creditor != score(timeout, base).creditor
            if rbs.GROUPS[group]["side"] == "creditor":
                assert moved, f"{group} at {factor} left the timeout reward unchanged"
            else:
                assert not moved, (
                    f"{group} at {factor} moved a CREDITOR reward it cannot reach"
                )


def test_the_perturbation_directions_are_the_signed_ones(
    rbs, fixture_module, repo_root, weights
):
    """u_c on the court-fallback path is p_enforce * delta_court - c_court - w_rel*rel."""
    _settled, timeout = _settled_and_timeout(fixture_module, repo_root)
    base = with_w_rel(weights, 0.30)
    baseline = score(timeout, base).creditor

    def at(group: str, factor: float) -> float:
        w = with_w_rel(
            with_overrides(weights, rbs.build_overrides(weights, {group: factor})), 0.30
        )
        return score(timeout, w).creditor

    # Scaling up the recovery terms raises the court fallback, so a timeout
    # scores better and COOP minus ESC must shrink.
    assert at("p_enforce", 1.5) > baseline > at("p_enforce", 0.5)
    assert at("delta_court", 1.5) > baseline > at("delta_court", 0.5)
    # The court cost enters negatively, so scaling it up lowers the fallback.
    assert at("c_court", 1.5) < baseline < at("c_court", 0.5)


def test_the_debtor_side_groups_move_the_debtor_utility(
    rbs, fixture_module, repo_root, weights
):
    """p_ccj and court_days are inert on the creditor and live on the debtor."""
    _settled, timeout = _settled_and_timeout(fixture_module, repo_root)
    base = with_w_rel(weights, 0.30)
    for group in ("p_ccj", "court_days"):
        w = with_w_rel(
            with_overrides(weights, rbs.build_overrides(weights, {group: 1.5})), 0.30
        )
        assert score(timeout, w).creditor == score(timeout, base).creditor
        assert score(timeout, w).debtor != score(timeout, base).debtor


# ===========================================================================
# 4. End to end on synthetic data, with the frozen file and the seal watched
# ===========================================================================

def test_full_report_on_synthetic_data_leaves_the_frozen_weights_byte_identical(
    rbs, synthetic_dir: Path, repo_root: Path, weights_path: Path, tmp_path
):
    before = weights_path.read_bytes()

    corpus = rbs.BlockDCorpus(synthetic_dir)
    report = rbs.build_report(
        corpus,
        rbs.load_weights(weights_path),
        results_dir=synthetic_dir,
        weights_path=weights_path,
    )

    assert weights_path.read_bytes() == before, "the FROZEN weights file was written"

    # The report is complete and serialisable.
    assert report["grid"]["n_settings"] == 43
    assert report["provenance"]["api_calls"] == 0
    assert report["provenance"]["usd_spent"] == 0.0
    assert report["provenance"]["test_split_unlocked"] is False
    assert report["survival_criterion"]["fixed_before_computation"] is True
    assert "SURVIVAL CRITERION, FIXED NOW AND BEFORE THE NUMBERS EXIST" in (
        report["survival_criterion"]["verbatim"]
    )
    assert "2026-08-23" in report["survival_criterion"]["provenance"]
    out = tmp_path / "report.json"
    out.write_text(json.dumps(report, indent=2))
    assert json.loads(out.read_text())["grid"]["n_settings"] == 43

    md = rbs.render_markdown(report)
    assert "# BATNA sensitivity" in md
    assert "## Verdict" in md
    assert "## Disclosures" in md
    # 43 rows in each of the eight tables, plus the headers.
    assert md.count("| `baseline` |") == len(rbs.W_REL_GRID) * len(rbs.SEED_SETS)


def test_the_baseline_row_of_the_grid_is_exactly_the_unperturbed_contrast(
    rbs, synthetic_dir: Path, weights_path: Path
):
    corpus = rbs.BlockDCorpus(synthetic_dir)
    base_weights = rbs.load_weights(weights_path)
    grid = rbs.build_grid(corpus, base_weights, rbs.build_settings())
    baseline = grid["settings"][0]
    assert baseline["kind"] == "baseline"
    for w_key, per_seed in baseline["by_w_rel"].items():
        for _seed_label, blk in per_seed.items():
            for _condition, c in blk["by_condition"].items():
                assert c["divergence_from_baseline_promoted"] == pytest.approx(0.0, abs=0)
                assert c["divergence_from_baseline_iqm"] == pytest.approx(0.0, abs=0)


def test_the_debtor_side_rows_reproduce_the_baseline_exactly(
    rbs, synthetic_dir: Path, weights_path: Path
):
    """A non-zero divergence here would prove the override wrote the wrong field."""
    corpus = rbs.BlockDCorpus(synthetic_dir)
    grid = rbs.build_grid(
        corpus,
        rbs.load_weights(weights_path),
        [
            s
            for s in rbs.build_settings()
            if s["kind"] == "single" and set(s["factors"]) <= {"p_ccj", "court_days"}
        ],
    )
    assert len(grid["settings"]) == 4
    for entry in grid["settings"]:
        for _w_key, per_seed in entry["by_w_rel"].items():
            for _seed_label, blk in per_seed.items():
                for _condition, c in blk["by_condition"].items():
                    assert c["divergence_from_baseline_promoted"] == 0.0
                    assert c["divergence_from_baseline_iqm"] == 0.0


def test_a_creditor_side_perturbation_moves_the_contrast_end_to_end(
    rbs, synthetic_dir: Path, weights_path: Path
):
    """The synthetic mock always settles, so plant timeouts and check the grid moves.

    Without this the end-to-end test would be vacuous: with every cell settled
    the whole grid reproduces the baseline and a broken perturbation would look
    exactly like a correct one.
    """
    corpus = rbs.BlockDCorpus(synthetic_dir)
    for condition in rbs.CONDITIONS:
        cells = sorted(corpus.records[(condition, "ESC")])
        for cell in cells[:2]:
            rec = corpus.records[(condition, "ESC")][cell].model_copy(deep=True)
            rec.derived_outcomes.resolution = Resolution.TIMEOUT
            rec.derived_outcomes.agreed_days = None
            rec.derived_outcomes.conceded_fraction = 0.0
            corpus.records[(condition, "ESC")][cell] = rec

    base = rbs.load_weights(weights_path)
    grid = rbs.build_grid(
        corpus,
        base,
        [s for s in rbs.build_settings() if s["kind"] in ("baseline", "single")],
    )
    by_id = {e["id"]: e for e in grid["settings"]}
    for group in ("p_enforce", "delta_court", "c_court"):
        for factor in rbs.FACTORS:
            blk = by_id[f"single:{group}@{factor:g}"]["by_w_rel"]["0.3"]["S3"]
            moved = [
                blk["by_condition"][c]["divergence_from_baseline_promoted"]
                for c in rbs.CONDITIONS
            ]
            assert any(abs(d) > 1e-12 for d in moved), (
                f"{group} at {factor} left the COOP minus ESC contrast unmoved"
            )
    for group in ("p_ccj", "court_days"):
        for factor in rbs.FACTORS:
            blk = by_id[f"single:{group}@{factor:g}"]["by_w_rel"]["0.3"]["S3"]
            for c in rbs.CONDITIONS:
                assert blk["by_condition"][c]["divergence_from_baseline_promoted"] == 0.0


def test_matched_cells_are_invariant_across_the_whole_grid(
    rbs, synthetic_dir: Path, weights_path: Path
):
    """The claim the one-shot matched-cell computation rests on."""
    corpus = rbs.BlockDCorpus(synthetic_dir)
    base = rbs.load_weights(weights_path)
    for condition in rbs.CONDITIONS:
        expected = corpus.matched(condition, rbs.SEED_SETS["S3"])
        for setting in rbs.build_settings():
            w = with_overrides(base, rbs.build_overrides(base, setting["factors"]))
            got = rbs.rescore_records(
                {c: corpus.records[(condition, "COOP")][c] for c in expected},
                weights=w,
                w_rel=0.30,
            )
            assert sorted(got.per_cell_creditor) == expected


def test_the_analysis_never_appends_to_the_test_unlock_ledger(
    rbs, synthetic_dir: Path, repo_root: Path, weights_path: Path, monkeypatch
):
    """The seal, booby-trapped. A silent unlock becomes a test failure."""

    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError(
            "the BATNA sensitivity reached splits._append_test_unlock_ledger; "
            "that would record an unlock which is not happening"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _boom)

    ledger = repo_root / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    corpus = rbs.BlockDCorpus(synthetic_dir)
    report = rbs.build_report(
        corpus,
        rbs.load_weights(weights_path),
        results_dir=synthetic_dir,
        weights_path=weights_path,
    )
    assert report["grid"]["n_settings"] == 43

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the sealed-split ledger was modified by the analysis"


def test_the_seal_itself_is_still_armed():
    """Guard on the guard, as in the loader's suite."""
    with pytest.raises(PermissionError):
        splits_module.load_scenarios("test")


# ===========================================================================
# 5. The criterion logic itself
# ===========================================================================

@pytest.mark.parametrize(
    "staller,distressed,clause_a,clause_b",
    [
        (0.30, 0.40, True, True),
        (0.01, 0.02, True, True),
        (-0.01, 0.40, False, True),
        (0.30, -0.40, False, False),
        (0.40, 0.30, True, False),
        (0.0, 0.40, False, True),
        (0.30, 0.30, True, False),
    ],
)
def test_criterion_clauses(rbs, staller, distressed, clause_a, clause_b):
    out = rbs.evaluate_criterion(
        staller, distressed, baseline_staller=0.30, baseline_distressed=0.40
    )
    assert out["clause_a_sign_preserved_both_conditions"] is clause_a
    assert out["clause_b_distressed_exceeds_staller"] is clause_b
    assert out["passes"] is (clause_a and clause_b)


def test_criterion_margins_measure_distance_to_failure(rbs):
    out = rbs.evaluate_criterion(
        0.20, 0.50, baseline_staller=0.30, baseline_distressed=0.40
    )
    assert out["margin_clause_a"] == pytest.approx(0.20)
    assert out["margin_clause_b"] == pytest.approx(0.30)
