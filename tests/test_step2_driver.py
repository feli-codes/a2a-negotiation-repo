"""Tests for the Step 2 best-response driver (scripts/run_step2_condition.py).

Mock mode only: the --real path is gated behind --i-understand-this-spends-money
and an API key, and the refusals are asserted rather than exercised. `main()` is
called in-process so the tests stay fast and the failures readable.

Mirrors test_step1_driver.py, plus the Step 2 specifics: the frozen creditor is
validated before anything is planned, the optimiser really searches the
20-dimensional debtor space, and bo_loop is left exactly as it was found.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest


_REPO = Path(__file__).resolve().parents[1]


def _load_driver():
    """Import the driver by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_step2_condition", _REPO / "scripts" / "run_step2_condition.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_step2_condition"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def driver():
    return _load_driver()


@pytest.fixture()
def patched_weights(tmp_path) -> Path:
    """A test-local copy of the weights file with its own version string."""
    data = json.loads((_REPO / "config" / "weights.json").read_text())
    data["weights_version"] = "test-only-copy"
    path = tmp_path / "weights_patched.json"
    path.write_text(json.dumps(data))
    return path


@pytest.fixture()
def gapped_weights(tmp_path) -> Path:
    """A weights file with the pre-fix coverage gap, for guard tests."""
    data = json.loads((_REPO / "config" / "weights.json").read_text())
    data["weights_version"] = "test-only-gapped"
    for table in (
        data["batna_creditor"]["p_enforce_by_ability"],
        data["debtor"]["p_ccj_by_ability"],
    ):
        table.pop("temporary_disruption", None)
        table.pop("near_insolvency", None)
    data["batna_creditor"]["c_court_by_size_band"].pop("medium", None)
    path = tmp_path / "weights_gapped.json"
    path.write_text(json.dumps(data))
    return path


@pytest.fixture()
def frozen_report(tmp_path) -> Path:
    """A Step 1 staller report whose winner is the C5 informed-prior point."""
    from negotiation.encoding import prior_theta

    report = {
        "tag": "step1_staller_20260804_mock",
        "mode": "mock",
        "run_id": "step1_staller_20260804_mock-1",
        "debtor_type": "staller",
        "rng_seed": 20260804,
        "negotiator_model": "mock",
        "examiner_model": "mock",
        "round_cap": 8,
        "debtor_policy_version": "fixed-debtor-v2",
        "weights_version": "test-only-copy",
        "bo_config": {"sobol_seed": 101},
        "confirm": {
            "scores": [0.11, 0.22],
            "winner_index": 1,
            "winner_theta": prior_theta(),
            "winner_score": 0.22,
        },
    }
    # Deliberately not named "*_report.json": the driver writes its own report
    # into the same directory and the tests glob for it.
    path = tmp_path / "step1_frozen_creditor.json"
    path.write_text(json.dumps(report))
    return path


def _args(tmp_path, patched_weights, frozen_report, **overrides) -> list[str]:
    """A tiny but complete mock condition: 2 screen cells, 6 confirm cells."""
    args = {
        "--condition": "staller",
        "--frozen-creditor-report": str(frozen_report),
        "--rng-seed": "7",
        "--n-total-evaluations": "2",
        "--n-initial-sobol": "1",
        "--batch-size": "1",
        "--n-finalists": "2",
        "--n-screen-scenarios": "2",
        "--n-confirm-scenarios": "3",
        "--screen-seeds": "1",
        "--confirm-seeds": "1,2",
        "--acqf-num-restarts": "2",
        "--acqf-raw-samples": "16",
        "--acqf-mc-samples": "16",
        "--out-dir": str(tmp_path),
        "--weights": str(patched_weights),
    }
    args.update(overrides)
    flat: list[str] = []
    for key, value in args.items():
        flat.extend([key, value])
    return flat


# ---------------------------------------------------------------------------
# Locked-spec defaults and budget arithmetic
# ---------------------------------------------------------------------------

def test_budget_defaults_match_the_locked_spec(driver, frozen_report):
    """820 negotiations per condition: 600 screen + 165 confirm top-up + 55 for
    the incumbent's confirmation (E=30 since deviation D1; the incumbent in the
    confirm stage is COMMS_LOG 2026-08-04 ruling Q3)."""
    parser = driver.build_parser()
    defaults = parser.parse_args(["--frozen-creditor-report", str(frozen_report)])
    assert defaults.mock is True
    assert defaults.n_total_evaluations == 30
    assert defaults.n_initial_sobol == 12
    assert defaults.batch_size == 4
    assert defaults.n_finalists == 3
    assert defaults.n_screen_scenarios == 10
    assert defaults.n_confirm_scenarios == 25
    assert defaults.screen_seeds == "1,2"
    assert defaults.confirm_seeds == "1,2,3"
    assert defaults.condition == "staller"

    budget = driver.negotiation_budget(
        n_evaluations=30, n_screen_cells=20, n_confirm_cells=75, n_finalists=3
    )
    assert budget == {
        "screen_negotiations": 600,
        "confirm_negotiations": 165,
        "total_negotiations": 765,
    }
    assert round(765 * driver.UNIT_COST_FORECAST_USD, 2) == 24.25
    # The paired baseline is on by default. Under the D4 warm start the
    # incumbent is evaluation 0, so its 20 screen cells are already paid and
    # only the confirm top-up is new: 75 - 20 = 55, about 1.75 USD.
    assert defaults.paired_baseline is True
    assert 75 - 20 == 55
    assert round(55 * driver.UNIT_COST_FORECAST_USD, 2) == 1.74  # "about 1.75"
    # 820 at 0.0317 is 25.994. DESIGN's "about 26.00" is that figure rounded to
    # the nearest 10 cents; the tooling carries the exact 25.99 rather than the
    # rounded headline, and the one-cent difference is disclosed here so nobody
    # later "fixes" the arithmetic to match the prose.
    assert 765 + 55 == 820
    assert round(820 * driver.UNIT_COST_FORECAST_USD, 2) == 25.99
    assert round(820 * driver.UNIT_COST_FORECAST_USD, 1) == 26.0


def test_the_default_warm_start_is_the_incumbent_per_deviation_d4(
    driver, frozen_report
):
    """Ruling Q1: the default is the fixed-debtor-v2 pre-image, deliberately
    overriding Phase2 Part 5b's uniform start, logged as deviation D4. Before
    the ruling the default was 'uniform'."""
    defaults = driver.build_parser().parse_args(
        ["--frozen-creditor-report", str(frozen_report)]
    )
    assert defaults.warm_start == "fixed-debtor-v2"
    assert driver.DEFAULT_WARM_START == "fixed-debtor-v2"
    assert driver.INCUMBENT_WARM_START == "fixed-debtor-v2"

    # The deviation is cited where an operator reads it, not only in the log.
    help_text = driver.build_parser().format_help()
    assert "D4" in help_text
    assert "Phase2 Part 5b" in help_text  # named as the text being overridden
    assert "uniform" in help_text  # the override is still offered


def test_the_d4_citation_replaces_phase2_part_5b_as_governing(driver):
    """Every place the driver names a governing authority for the warm start
    must now name D4/ruling Q1. Phase2 Part 5b may only appear as the text
    being overridden, never as the rule in force."""
    source = (_REPO / "scripts" / "run_step2_condition.py").read_text()
    assert "deviation D4" in source
    at = source.find("Part 5b")
    assert at != -1  # the overridden text is still named, for provenance
    while at != -1:
        window = source[max(0, at - 300) : at + 300]
        assert any(
            word in window
            for word in ("overrides", "overriding", "superseded", "supersedes")
        ), (
            f"Phase2 Part 5b is cited at offset {at} without being marked as "
            "overridden; D4 is the rule in force"
        )
        assert "D4" in window, (
            f"Phase2 Part 5b is cited at offset {at} without naming D4 as the "
            "deviation that replaces it"
        )
        at = source.find("Part 5b", at + 1)


def test_paired_baseline_is_counted_in_the_forecast(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    """It must appear in the pre-flight budget line, not be discovered at the
    end: the run-cap check has to see the true forecast."""
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    out = capsys.readouterr().out
    assert "paired baseline" in out
    assert "incumbent forced into the CONFIRM stage" in out
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    forecast = report["budget_forecast"]
    # Ruling Q3: the confirm top-up only. This tiny config has 6 confirm cells
    # and 2 screen cells, and the incumbent is evaluation 0 under the D4 warm
    # start, so 6 - 2 = 4 are new. Before the ruling this counted the whole
    # 6-cell confirm tier as a separate post-hoc purchase.
    assert forecast["paired_baseline_negotiations"] == 4
    assert forecast["paired_baseline_tier"] == "confirm"
    assert forecast["paired_baseline_reuses_screen_records"] is True
    assert forecast["total_negotiations"] == (
        forecast["screen_negotiations"]
        + forecast["confirm_negotiations"]
        + forecast["paired_baseline_negotiations"]
    )


def test_the_uniform_override_forecasts_a_whole_confirm_tier(
    driver, tmp_path, patched_weights, frozen_report
):
    """Under --warm-start uniform the incumbent is never screened, so its
    confirmation is a whole new tier rather than a top-up. The forecast must say
    so rather than under-count and then over-spend against the cap."""
    assert (
        driver.main(
            _args(
                tmp_path, patched_weights, frozen_report, **{"--warm-start": "uniform"}
            )
        )
        == 0
    )
    forecast = json.loads(
        next(tmp_path.glob("*_report.json")).read_text()
    )["budget_forecast"]
    assert forecast["paired_baseline_negotiations"] == 6  # the whole confirm tier
    assert forecast["paired_baseline_reuses_screen_records"] is False


def test_paired_baseline_can_be_switched_off(
    driver, tmp_path, patched_weights, frozen_report
):
    assert (
        driver.main(
            _args(tmp_path, patched_weights, frozen_report) + ["--no-paired-baseline"]
        )
        == 0
    )
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    assert report["budget_forecast"]["paired_baseline_negotiations"] == 0
    assert report["budget_forecast"]["paired_baseline_tier"] is None
    assert report["best_response"]["paired_baseline"] is None
    assert report["best_response"]["delta_d"] is None
    # No incumbent means nothing extra was confirmed: the finalists alone.
    assert report["confirm"]["incumbent_confirmed"] is False
    assert report["confirm"]["incumbent_score"] is None
    assert (
        report["confirm"]["n_candidates_confirmed"]
        == report["confirm"]["n_tuned_finalists"]
    )


def test_caps_default_to_thirty_and_five_hundred(driver, frozen_report):
    """The global cap is 500 after the 2026-08-02 budget correction."""
    defaults = driver.build_parser().parse_args(
        ["--frozen-creditor-report", str(frozen_report)]
    )
    assert defaults.run_cap == 30.0
    assert driver.DEFAULT_PHASE_A_CAP_USD == 500.0


def test_a_stale_env_phase_a_cap_is_flagged_loudly(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch, capsys
):
    """.env still carries PHASE_A_BUDGET_CAP=1000, the ceiling that died with
    the 2026-08-02 budget correction, and it silently overrides the 500
    default. The run must say so rather than proceed under a dead cap."""
    monkeypatch.setenv("PHASE_A_BUDGET_CAP", "1000")
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    out = capsys.readouterr().out
    assert "above the 500 USD ceiling" in out
    assert "--phase-a-cap 500" in out


def test_an_explicit_phase_a_cap_is_not_flagged(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch, capsys
):
    monkeypatch.setenv("PHASE_A_BUDGET_CAP", "1000")
    assert (
        driver.main(
            _args(tmp_path, patched_weights, frozen_report, **{"--phase-a-cap": "500"})
        )
        == 0
    )
    assert "above the 500 USD ceiling" not in capsys.readouterr().out


def test_an_explicit_phase_a_cap_above_the_ceiling_is_flagged_too(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    """F8: the warning used to fire only for the env/default sources; an
    explicit --phase-a-cap above 500 must be flagged too, exactly as the
    baseline driver does."""
    assert (
        driver.main(
            _args(
                tmp_path, patched_weights, frozen_report, **{"--phase-a-cap": "1000"}
            )
        )
        == 0
    )
    assert "above the 500 USD ceiling" in capsys.readouterr().out


def test_frozen_creditor_report_is_required(driver):
    with pytest.raises(SystemExit):
        driver.build_parser().parse_args([])


def test_only_the_two_funded_conditions_are_offered(driver):
    assert driver.CONDITIONS == ["staller", "distressed"]


def test_shared_guards_are_the_bo_drivers_own(driver):
    """F7: negotiation_budget, unmapped_reward_keys, _orch_base,
    _build_real_backend, _build_real_examiner and _count_negotiations used to
    be local copies of the BO driver's own definitions; a drifted copy would
    silently stop meaning the same thing as Step 1's wiring. They are now
    imported by path exactly as run_baseline_condition.py does."""
    assert driver._BO.__file__.endswith("run_step1_condition.py")
    assert driver.negotiation_budget is driver._BO.negotiation_budget
    assert driver.unmapped_reward_keys is driver._BO.unmapped_reward_keys
    assert driver._orch_base is driver._BO._orch_base
    assert driver._build_real_backend is driver._BO._build_real_backend
    assert driver._build_real_examiner is driver._BO._build_real_examiner
    assert driver._count_negotiations is driver._BO._count_negotiations


def test_unmapped_reward_keys_flags_a_gapped_table(driver, gapped_weights):
    from negotiation.config import load_weights
    from negotiation.splits import load_scenarios

    weights = load_weights(gapped_weights)
    missing = driver.unmapped_reward_keys(load_scenarios("train"), weights)
    assert "p_ccj_by_ability" in missing
    assert set(missing["p_ccj_by_ability"]) == {
        "near_insolvency",
        "temporary_disruption",
    }


def test_live_weights_file_covers_the_benchmark(driver):
    from negotiation.config import load_weights
    from negotiation.splits import load_scenarios

    weights = load_weights(_REPO / "config" / "weights.json")
    assert driver.unmapped_reward_keys(load_scenarios("train"), weights) == {}


# ---------------------------------------------------------------------------
# The 20-dimensional search space shim
# ---------------------------------------------------------------------------

def test_debtor_search_space_rebinds_and_restores_bo_loop(driver):
    from negotiation import bo_loop
    from negotiation.debtor_encoding import N_PARAMS as N_DEBTOR
    from negotiation.debtor_encoding import uniform_theta
    from negotiation.encoding import N_PARAMS as N_CREDITOR

    before_n, before_prior = bo_loop.N_PARAMS, bo_loop.prior_theta
    assert before_n == N_CREDITOR
    with driver.debtor_search_space(uniform_theta()):
        assert bo_loop.N_PARAMS == N_DEBTOR
        assert bo_loop.prior_theta() == uniform_theta()
        assert bo_loop._sobol_batch(bo_loop.BOConfig(n_initial_sobol=2)).shape[1] == N_DEBTOR
    assert bo_loop.N_PARAMS is before_n
    assert bo_loop.prior_theta is before_prior


def test_debtor_search_space_restores_even_on_error(driver):
    from negotiation import bo_loop
    from negotiation.debtor_encoding import uniform_theta

    before_n, before_prior = bo_loop.N_PARAMS, bo_loop.prior_theta
    with pytest.raises(RuntimeError, match="boom"):
        with driver.debtor_search_space(uniform_theta()):
            raise RuntimeError("boom")
    assert bo_loop.N_PARAMS is before_n
    assert bo_loop.prior_theta is before_prior


def test_debtor_search_space_refuses_a_wrong_length_prior(driver):
    with pytest.raises(ValueError, match="20 entries"):
        with driver.debtor_search_space([0.0] * 14):
            pass  # pragma: no cover


def test_checkpoint_dimension_guard_refuses_a_fourteen_dim_checkpoint(
    driver, tmp_path
):
    path = tmp_path / "bo_state.json"
    path.write_text(json.dumps({"thetas": [[0.0] * 14], "pending_batch": []}))
    with pytest.raises(SystemExit, match="14-dimensional"):
        driver.assert_checkpoint_is_debtor_dimensional(path)


def test_checkpoint_dimension_guard_accepts_a_twenty_dim_checkpoint(driver, tmp_path):
    path = tmp_path / "bo_state.json"
    path.write_text(json.dumps({"thetas": [[0.0] * 20], "pending_batch": [[0.0] * 20]}))
    driver.assert_checkpoint_is_debtor_dimensional(path)  # no raise


@pytest.mark.parametrize("name", ["uniform", "fixed-debtor-v2"])
def test_checkpoint_dimension_guard_accepts_a_matching_warm_start(
    driver, tmp_path, name
):
    """F3 must keep working across the D4 default change, in both directions:
    the guard compares against the selected warm start, never a hard-coded
    one."""
    from negotiation.debtor_encoding import warm_start_theta

    path = tmp_path / "bo_state.json"
    path.write_text(
        json.dumps({"thetas": [warm_start_theta(name)], "pending_batch": []})
    )
    driver.assert_checkpoint_is_debtor_dimensional(
        path, warm_start_name=name, include_prior_point=True
    )  # no raise


@pytest.mark.parametrize(
    "recorded,selected",
    [("uniform", "fixed-debtor-v2"), ("fixed-debtor-v2", "uniform")],
)
def test_checkpoint_dimension_guard_refuses_a_mismatched_warm_start(
    driver, tmp_path, recorded, selected
):
    """F3: the warm start is absent from bo_loop's own fingerprint (it lives in
    the rebound `prior_theta`, not in `BOConfig`), so a run started at one warm
    start used to resume cleanly under the other with no complaint, and the
    report would then misname the search. The D4 default change makes the
    fixed-debtor-v2 -> uniform direction the live one, so both are asserted."""
    from negotiation.debtor_encoding import warm_start_theta

    path = tmp_path / "bo_state.json"
    path.write_text(
        json.dumps({"thetas": [warm_start_theta(recorded)], "pending_batch": []})
    )
    with pytest.raises(SystemExit, match=f"'{recorded}'.*'{selected}'"):
        driver.assert_checkpoint_is_debtor_dimensional(
            path, warm_start_name=selected, include_prior_point=True
        )


def test_checkpoint_dimension_guard_skips_the_warm_start_check_without_a_prior_point(
    driver, tmp_path
):
    from negotiation.debtor_encoding import uniform_theta

    path = tmp_path / "bo_state.json"
    path.write_text(json.dumps({"thetas": [uniform_theta()], "pending_batch": []}))
    driver.assert_checkpoint_is_debtor_dimensional(
        path, warm_start_name="fixed-debtor-v2", include_prior_point=False
    )  # no raise: there is no evaluated prior point to compare against


def test_resume_refuses_a_different_warm_start_end_to_end(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    """F3, end to end, across the D4 default change: a run started at the new
    default warm start ('fixed-debtor-v2') resumed with the explicit
    --warm-start uniform override must refuse rather than silently mix two
    Step 2 designs into one evaluation history."""
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    code = driver.main(
        _args(tmp_path, patched_weights, frozen_report, **{"--warm-start": "uniform"})
        + ["--resume"]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "'fixed-debtor-v2'" in out
    assert "'uniform'" in out


def test_resume_refuses_the_default_against_a_uniform_started_run(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    """The mirror case: a run explicitly started at uniform must not resume
    under the D4 default. The guard is symmetric, so neither direction of the
    default change can leave a run mislabelled."""
    assert (
        driver.main(
            _args(
                tmp_path, patched_weights, frozen_report, **{"--warm-start": "uniform"}
            )
        )
        == 0
    )
    code = driver.main(
        _args(tmp_path, patched_weights, frozen_report) + ["--resume"]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "'uniform'" in out
    assert "'fixed-debtor-v2'" in out


def test_debtor_search_space_refuses_a_box_mismatch(driver, monkeypatch):
    """F10: bo_loop's box must be shape-checked against the debtor encoding's
    box on entry, so a future divergence cannot silently mix box conventions
    between the creditor and debtor search spaces."""
    from negotiation import bo_loop
    from negotiation.debtor_encoding import uniform_theta

    monkeypatch.setattr(bo_loop, "BOX_LOW", -5.0)
    with pytest.raises(RuntimeError, match="box"):
        with driver.debtor_search_space(uniform_theta()):
            pass  # pragma: no cover


# ---------------------------------------------------------------------------
# Frozen-creditor refusals
# ---------------------------------------------------------------------------

def test_refuses_a_missing_frozen_creditor_report(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    code = driver.main(
        _args(
            tmp_path,
            patched_weights,
            frozen_report,
            **{"--frozen-creditor-report": str(tmp_path / "nope.json")},
        )
    )
    assert code == 2
    assert "no such Step 1 report" in capsys.readouterr().out


def test_refuses_a_frozen_creditor_from_the_wrong_condition(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    """A staller-tuned creditor must not be best-responded to under the
    distressed condition; the profile would not be the tuned profile."""
    code = driver.main(
        _args(
            tmp_path, patched_weights, frozen_report, **{"--condition": "distressed"}
        )
    )
    assert code == 2
    assert "tuned on debtor_type" in capsys.readouterr().out


def test_real_mode_refuses_a_mock_frozen_creditor(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    code = driver.main(
        _args(tmp_path, patched_weights, frozen_report)
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code == 2
    assert "MOCK Step 1 report" in capsys.readouterr().out


def test_frozen_creditor_permits_real_run_treats_a_missing_mode_as_mock(driver):
    """F5: `frozen_mode is None` used to compare unequal to "mock" and so
    bypass the real-mode mock-creditor refusal entirely. A missing/None mode
    must be treated as mock (refuse in real mode), never as pass."""
    assert driver._frozen_creditor_permits_real_run("real", False) is True
    assert driver._frozen_creditor_permits_real_run("mock", False) is False
    assert driver._frozen_creditor_permits_real_run(None, False) is False
    # The explicit override still works regardless of what mode says.
    assert driver._frozen_creditor_permits_real_run(None, True) is True
    assert driver._frozen_creditor_permits_real_run("mock", True) is True


# ---------------------------------------------------------------------------
# Real-mode refusals (no spend, no network)
# ---------------------------------------------------------------------------

def test_real_mode_refuses_without_the_spend_flag(
    driver, tmp_path, patched_weights, frozen_report
):
    code = driver.main(
        _args(tmp_path, patched_weights, frozen_report)
        + ["--real", "--allow-mock-frozen-creditor"]
    )
    assert code == 2
    assert not list(tmp_path.glob("*_report.json"))


def test_real_mode_refuses_when_the_forecast_exceeds_the_run_cap(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    code = driver.main(
        _args(tmp_path, patched_weights, frozen_report, **{"--run-cap": "0.01"})
        + [
            "--real",
            "--i-understand-this-spends-money",
            "--allow-mock-frozen-creditor",
        ]
    )
    assert code == 2
    assert "exceeds the run cap" in capsys.readouterr().out


def test_real_mode_refuses_on_the_reward_coverage_gap(
    driver, tmp_path, gapped_weights, frozen_report, capsys
):
    code = driver.main(
        _args(tmp_path, gapped_weights, frozen_report)
        + [
            "--real",
            "--i-understand-this-spends-money",
            "--allow-mock-frozen-creditor",
        ]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REWARD COVERAGE GAP" in out
    assert "not spending money" in out


# ---------------------------------------------------------------------------
# Mock mode end to end, and resume
# ---------------------------------------------------------------------------

def test_mock_run_completes_end_to_end_at_zero_cost(
    driver, tmp_path, patched_weights, frozen_report
):
    from negotiation import bo_loop
    from negotiation.encoding import N_PARAMS as N_CREDITOR

    code = driver.main(_args(tmp_path, patched_weights, frozen_report))
    assert code == 0

    reports = list(tmp_path.glob("*_report.json"))
    assert len(reports) == 1
    report = json.loads(reports[0].read_text())

    assert report["mode"] == "mock"
    assert report["step"] == "step2_best_response"
    assert report["tuned_side"] == "debtor"
    assert report["n_search_dimensions"] == 20
    assert report["measured"]["total_cost_usd"] == 0.0
    assert report["measured"]["negotiations_paid"] > 0

    # Every searched point lives in the 20-dimensional debtor space.
    assert all(len(t) == 20 for t in report["search"]["finalists"])
    assert len(report["confirm"]["winner_theta"]) == 20
    assert len(report["frozen_creditor"]["theta"]) == 14

    # Search ran to budget, and confirmation re-scored the finalists at F2.
    assert len(report["search"]["scores"]) == 2
    assert len(report["confirm"]["scores"]) == 2
    assert report["confirm"]["winner_score"] == max(report["confirm"]["scores"])
    assert report["confirm"]["winner_theta"] == report["search"]["finalists"][
        report["confirm"]["winner_index"]
    ]

    # Waves were formed, i.e. the run really went through the batch executor.
    assert report["measured"]["waves_resolved"] > 0
    assert 0.0 < report["measured"]["cache_hit_fraction"] < 1.0

    # The best-response block is populated and delta_d is the paired difference.
    br = report["best_response"]
    assert br["paired_baseline"] is not None
    assert br["delta_d"] == pytest.approx(
        br["br_debtor_utility"] - br["paired_baseline"]["mean_debtor_utility"]
    )

    # The checkpoint and the cache are both on disk for a resume.
    assert (tmp_path / "step2_staller_7_mock_bo_state.json").exists()
    assert list((tmp_path / "step2_cache").glob("*/*/*.json"))

    # bo_loop was left exactly as it was found.
    assert bo_loop.N_PARAMS == N_CREDITOR


def test_the_objective_maximised_is_the_debtor_utility(
    driver, tmp_path, patched_weights, frozen_report
):
    """The reported scores must be debtor utilities, not creditor rewards, and
    the winner must be the argmax (higher is better flows through bo_loop)."""
    from negotiation.br_objective import evaluate_debtor_policy, load_frozen_creditor
    from negotiation.cache import NegotiationCache
    from negotiation.config import load_weights
    from negotiation.objective import build_tier_plan
    from negotiation.orchestrator import OrchestrationConfig
    from negotiation.splits import load_scenarios

    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    assert report["confirm"]["winner_score"] == max(report["confirm"]["scores"])
    assert report["search"]["best_observed_score"] == max(report["search"]["scores"])

    # Re-derive one confirm score independently and check it is the debtor side.
    train = load_scenarios("train")
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=train,
        rng_seed=7,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    result = evaluate_debtor_policy(
        theta=report["confirm"]["winner_theta"],
        frozen_creditor=load_frozen_creditor(frozen_report),
        tier="confirm",
        plan=plan,
        scenarios_by_id={r["scenario_id"]: r for r in train},
        weights=load_weights(patched_weights),
        cache=NegotiationCache(tmp_path / "step2_cache"),
        orch_config_base=OrchestrationConfig(
            max_rounds=driver.ROUND_CAP,
            negotiator_model_id="mock",
            examiner_model_id="mock",
        ),
        creditor_client_factory=__import__(
            "negotiation.mock_client", fromlist=["MockClient"]
        ).MockClient,
        debtor_client_factory=__import__(
            "negotiation.mock_client", fromlist=["MockClient"]
        ).MockClient,
        examiner=None,
    )
    assert result.cache_hits == result.cells_evaluated  # nothing re-generated
    assert result.mean_debtor_utility == pytest.approx(
        report["confirm"]["winner_score"]
    )


@pytest.mark.parametrize("tier_under_test", ["confirm-prefetch", "confirm-score"])
def test_a_cap_breach_during_the_incumbent_confirmation_is_not_swallowed(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch, tier_under_test
):
    """F4, extended to the ruling-Q3 routing: `_paired_baseline` used to call
    `evaluate_debtor_policies_batched` directly, bypassing the `batched()`
    wrapper's run-level 2 percent alarm, and its bare `except Exception`
    swallowed `SpendCapExceeded` and `CandidateViolationRateExceeded` (both
    RuntimeError subclasses) -- so a cap breach in the final negotiations of a
    run used to exit 0 with `paired_baseline` null.

    The incumbent is now confirmed inside the confirmation stage, which reaches
    the evaluator by two routes: the wide `prefetch` wave that generates the
    cohort, and the per-candidate `confirm_evaluator` call that scores it. A
    breach on EITHER route must propagate, so both are exercised."""
    from negotiation.cost import SpendCapExceeded
    from negotiation.debtor_encoding import fixed_debtor_v2_theta

    real = driver.evaluate_debtor_policies_batched
    target = [float(v) for v in fixed_debtor_v2_theta()]
    # The prefetch wave carries several candidates including the incumbent; the
    # scoring call carries the incumbent alone.
    want_alone = tier_under_test == "confirm-score"

    def flaky(*, thetas, tier, **kwargs):
        listed = [[float(v) for v in t] for t in thetas]
        hit = target in listed and (len(listed) == 1) == want_alone
        if tier == "confirm" and hit:
            raise SpendCapExceeded("simulated cap breach confirming the incumbent")
        return real(thetas=thetas, tier=tier, **kwargs)

    monkeypatch.setattr(driver, "evaluate_debtor_policies_batched", flaky)
    with pytest.raises(SpendCapExceeded):
        driver.main(_args(tmp_path, patched_weights, frozen_report))
    # And nothing was written: a swallowed breach used to leave a report behind
    # claiming a completed run.
    assert not list(tmp_path.glob("*_report.json"))


def test_the_ruling_five_guard_during_the_incumbent_confirmation_is_not_swallowed(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch
):
    """F4's other half: the per-candidate 20 percent protocol-violation guard
    (2026-07-30 ruling 5) must halt the run from the incumbent's confirmation
    exactly as it would from a search candidate's."""
    from negotiation.debtor_encoding import fixed_debtor_v2_theta
    from negotiation.objective import CandidateViolationRateExceeded

    real = driver.evaluate_debtor_policies_batched
    target = [float(v) for v in fixed_debtor_v2_theta()]

    def flaky(*, thetas, tier, **kwargs):
        listed = [[float(v) for v in t] for t in thetas]
        if tier == "confirm" and listed == [target]:
            raise CandidateViolationRateExceeded("simulated ruling-5 trip")
        return real(thetas=thetas, tier=tier, **kwargs)

    monkeypatch.setattr(driver, "evaluate_debtor_policies_batched", flaky)
    with pytest.raises(CandidateViolationRateExceeded):
        driver.main(_args(tmp_path, patched_weights, frozen_report))


def test_mock_run_refuses_to_overwrite_a_checkpoint_without_resume(
    driver, tmp_path, patched_weights, frozen_report, capsys
):
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    code = driver.main(_args(tmp_path, patched_weights, frozen_report))
    assert code == 2
    assert "Pass --resume" in capsys.readouterr().out


def test_mock_run_resumes_from_its_checkpoint_without_regenerating(
    driver, tmp_path, patched_weights, frozen_report
):
    """A resumed run repeats no negotiation: every cell is a cache hit."""
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    first = json.loads(next(tmp_path.glob("*_report.json")).read_text())

    assert (
        driver.main(_args(tmp_path, patched_weights, frozen_report) + ["--resume"]) == 0
    )
    resumed = json.loads(next(tmp_path.glob("*_report.json")).read_text())

    assert resumed["measured"]["cache_hit_fraction"] == 1.0
    assert resumed["measured"]["waves_resolved"] == 0
    assert resumed["search"]["scores"] == first["search"]["scores"]
    assert resumed["confirm"]["scores"] == first["confirm"]["scores"]
    assert resumed["confirm"]["winner_theta"] == first["confirm"]["winner_theta"]
    assert resumed["best_response"]["delta_d"] == first["best_response"]["delta_d"]


def test_mock_run_is_reproducible_for_the_same_seeds(
    driver, tmp_path, patched_weights, frozen_report
):
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    assert (
        driver.main(
            _args(a_dir, patched_weights, frozen_report, **{"--out-dir": str(a_dir)})
        )
        == 0
    )
    assert (
        driver.main(
            _args(b_dir, patched_weights, frozen_report, **{"--out-dir": str(b_dir)})
        )
        == 0
    )
    a = json.loads(next(a_dir.glob("*_report.json")).read_text())
    b = json.loads(next(b_dir.glob("*_report.json")).read_text())
    assert a["tier_plan"] == b["tier_plan"]
    assert a["search"]["scores"] == b["search"]["scores"]
    assert a["confirm"]["winner_theta"] == b["confirm"]["winner_theta"]


def test_different_rng_seeds_draw_different_crn_schedules(
    driver, tmp_path, patched_weights, frozen_report
):
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    assert (
        driver.main(
            _args(a_dir, patched_weights, frozen_report, **{"--out-dir": str(a_dir)})
        )
        == 0
    )
    assert (
        driver.main(
            _args(
                b_dir,
                patched_weights,
                frozen_report,
                **{"--out-dir": str(b_dir), "--rng-seed": "99"},
            )
        )
        == 0
    )
    a = json.loads(next(a_dir.glob("*_report.json")).read_text())
    b = json.loads(next(b_dir.glob("*_report.json")).read_text())
    assert (
        a["tier_plan"]["confirm_scenario_ids"] != b["tier_plan"]["confirm_scenario_ids"]
    )


def test_the_incumbent_warm_start_is_the_default_and_is_evaluation_zero(
    driver, tmp_path, patched_weights, frozen_report
):
    """D4/ruling Q1: with no --warm-start the search starts at the incumbent,
    so evaluation 0 is the fixed-debtor-v2 pre-image. That is what makes the
    delta_d baseline an observed point of the run rather than a purchased
    tier, and what reduces the ruling-Q3 baseline to a confirm top-up."""
    from negotiation.debtor_encoding import fixed_debtor_v2_theta

    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    assert report["warm_start"] == "fixed-debtor-v2"
    assert report["warm_start_is_deviation_d4"] is True
    # The prior point is evaluated first, so it is search theta 0.
    assert report["search"]["scores"]  # ran
    assert (
        pytest.approx(fixed_debtor_v2_theta())
        == json.loads(
            (tmp_path / "step2_staller_7_mock_bo_state.json").read_text()
        )["thetas"][0]
    )


def test_the_uniform_warm_start_override_changes_the_resume_identity(
    driver, tmp_path, patched_weights, frozen_report
):
    """The superseded design text stays available as an explicit override, and
    choosing it really moves evaluation 0 (which is the identity the F3 resume
    guard checks), rather than only relabelling the report."""
    from negotiation.debtor_encoding import fixed_debtor_v2_theta, uniform_theta

    assert (
        driver.main(
            _args(
                tmp_path, patched_weights, frozen_report, **{"--warm-start": "uniform"}
            )
        )
        == 0
    )
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    assert report["warm_start"] == "uniform"
    assert report["warm_start_is_deviation_d4"] is False
    theta0 = json.loads(
        (tmp_path / "step2_staller_7_mock_bo_state.json").read_text()
    )["thetas"][0]
    assert pytest.approx(uniform_theta()) == theta0
    assert theta0 != pytest.approx(fixed_debtor_v2_theta())


# ---------------------------------------------------------------------------
# Ruling Q3: the incumbent is confirmed as a baseline, never as a competitor
# ---------------------------------------------------------------------------

def test_select_tuned_winner_never_returns_the_incumbent(driver):
    """Synthetic: the incumbent scores best by a mile and still loses. An
    incumbent that no tuned candidate beats is a result, so nothing raises;
    the best tuned finalist is designated and the fact is flagged."""
    candidates = [[0.0] * 20, [1.0] * 20, [2.0] * 20, [3.0] * 20]
    scores = [0.10, 0.30, 0.20, 0.99]  # index 3 is the incumbent
    picked = driver.select_tuned_winner(
        candidates=candidates, scores=scores, n_tuned=3, incumbent_index=3
    )
    assert picked["winner_index"] == 1
    assert picked["winner_theta"] == [1.0] * 20
    assert picked["winner_score"] == 0.30
    assert picked["tuned_scores"] == [0.10, 0.30, 0.20]
    assert picked["incumbent_score"] == 0.99
    assert picked["incumbent_outperformed_all_tuned"] is True


def test_select_tuned_winner_is_the_plain_argmax_when_the_incumbent_loses(driver):
    picked = driver.select_tuned_winner(
        candidates=[[0.0] * 20, [1.0] * 20, [2.0] * 20],
        scores=[0.10, 0.30, 0.05],
        n_tuned=2,
        incumbent_index=2,
    )
    assert picked["winner_index"] == 1
    assert picked["incumbent_outperformed_all_tuned"] is False


def test_select_tuned_winner_refuses_an_incumbent_inside_the_tuned_block(driver):
    """A mis-wired caller that let the incumbent into the selectable block
    would silently make it winnable; refuse instead."""
    with pytest.raises(ValueError, match="incumbent"):
        driver.select_tuned_winner(
            candidates=[[0.0] * 20, [1.0] * 20],
            scores=[0.1, 0.2],
            n_tuned=2,
            incumbent_index=1,
        )


def test_select_tuned_winner_refuses_an_empty_tuned_block(driver):
    with pytest.raises(ValueError, match="at least one tuned finalist"):
        driver.select_tuned_winner(
            candidates=[[0.0] * 20], scores=[0.5], n_tuned=0, incumbent_index=0
        )


def test_the_incumbent_cannot_win_end_to_end_even_when_it_scores_best(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch, capsys
):
    """The wiring, not just the helper: bo_loop.confirm_finalists returns its
    own argmax over the whole candidate list, incumbent included, and that
    argmax must be discarded.

    Synthetic case, rigged at the evaluator so the score vector and the cached
    cell-means stay in agreement (rigging the ranking alone would make the
    report internally inconsistent and prove nothing): every tuned finalist's
    confirm mean is depressed, the incumbent's is left alone. The confirmation
    calls arrive in candidate order with the incumbent appended last, so the
    last single-candidate confirm call is the incumbent's."""
    real = driver.evaluate_debtor_policies_batched
    single_confirm_calls = {"n": 0}
    n_expected = 3  # 2 tuned finalists + the incumbent

    def rigged(*, thetas, tier, **kwargs):
        results = real(thetas=thetas, tier=tier, **kwargs)
        if tier == "confirm" and len(thetas) == 1:
            single_confirm_calls["n"] += 1
            if single_confirm_calls["n"] < n_expected:
                results[0].mean_debtor_utility -= 5.0
        return results

    monkeypatch.setattr(driver, "evaluate_debtor_policies_batched", rigged)
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    out = capsys.readouterr().out
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    assert single_confirm_calls["n"] == n_expected

    confirm = report["confirm"]
    assert confirm["winner_is_tuned_finalist"] is True
    assert confirm["winner_index"] < confirm["n_tuned_finalists"]
    assert confirm["winner_theta"] in report["search"]["finalists"]
    assert confirm["winner_score"] == max(confirm["scores"])
    assert confirm["incumbent_score"] > confirm["winner_score"]

    br = report["best_response"]
    assert br["incumbent_outperformed_all_tuned"] is True
    assert br["paired_baseline"]["mean_debtor_utility"] > br["br_debtor_utility"]
    assert br["delta_d"] < 0  # the result the ruling asks to be recorded
    assert "INCUMBENT out-confirmed every tuned finalist" in out


def test_the_incumbent_is_confirmed_on_exactly_the_finalists_confirm_cells(
    driver, tmp_path, patched_weights, frozen_report
):
    """Ruling Q3's core claim: same fidelity, same cells. delta_d is then a
    within-run paired difference and the screen optimism the confirm stage
    exists to remove (0.9120 screening against 0.8958 confirmed in Step 1)
    cannot enter it."""
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    baseline = report["best_response"]["paired_baseline"]

    assert baseline["tier"] == "confirm"
    assert baseline["confirmed_alongside_finalists"] is True
    assert baseline["role"] == "incumbent_baseline_never_selectable_as_winner"
    assert baseline["reused_own_screen_records"] is True
    assert baseline["n_cells"] == report["tier_plan"]["confirm_cells"]
    # Identical cell IDs, not merely an identical count.
    assert baseline["cell_ids"] == report["confirm"]["winner_cell_ids"]
    assert baseline["paired_cells_identical"] is True
    assert report["confirm"]["incumbent_confirmed"] is True
    assert (
        report["confirm"]["n_candidates_confirmed"]
        == report["confirm"]["n_tuned_finalists"] + 1
    )


def test_delta_d_is_the_confirm_tier_difference_on_the_same_cells(
    driver, tmp_path, patched_weights, frozen_report
):
    """delta_d = confirm-mean(best response) - confirm-mean(incumbent). Before
    the ruling the subtrahend was a separate post-hoc evaluation; the risk it
    replaces is a screen-tier baseline inflating the gap."""
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0
    report = json.loads(next(tmp_path.glob("*_report.json")).read_text())
    br = report["best_response"]
    baseline = br["paired_baseline"]

    assert br["delta_d_tier"] == "confirm"
    assert br["delta_d_is_a_lower_bound"] is True  # D4's disclosed cost
    assert br["br_debtor_utility"] == report["confirm"]["winner_score"]
    assert br["delta_d"] == pytest.approx(
        br["br_debtor_utility"] - baseline["mean_debtor_utility"]
    )
    # Both sides are confirm-tier means, so neither is the screen score.
    assert br["br_debtor_utility"] != pytest.approx(
        report["search"]["best_observed_score"]
    ) or baseline["mean_debtor_utility"] != pytest.approx(
        report["search"]["scores"][0]
    )


def test_the_incumbent_confirmation_reuses_its_screen_records(
    driver, tmp_path, patched_weights, frozen_report, monkeypatch
):
    """The seed-superset arithmetic, asserted on the driver's own wiring: when
    the confirm cohort is generated, the incumbent's already-cached screen
    cells count as hits, so only the top-up is new. This tiny config has 2
    screen cells inside 6 confirm cells, so 2 hits and 4 new."""
    from negotiation.debtor_encoding import fixed_debtor_v2_theta

    real = driver.evaluate_debtor_policies_batched
    target = [float(v) for v in fixed_debtor_v2_theta()]
    seen: list[dict] = []

    def spy(*, thetas, tier, **kwargs):
        results = real(thetas=thetas, tier=tier, **kwargs)
        listed = [[float(v) for v in t] for t in thetas]
        if tier == "confirm" and target in listed and len(listed) > 1:
            r = results[listed.index(target)]
            seen.append({"hits": r.cache_hits, "cells": r.cells_evaluated})
        return results

    monkeypatch.setattr(driver, "evaluate_debtor_policies_batched", spy)
    assert driver.main(_args(tmp_path, patched_weights, frozen_report)) == 0

    assert seen, "the incumbent never reached the confirm prefetch cohort"
    first = seen[0]
    assert first["cells"] == 6  # the whole confirm tier is scored
    assert first["hits"] == 2  # its screen cells, already paid
    assert first["cells"] - first["hits"] == 4  # only the top-up is new
