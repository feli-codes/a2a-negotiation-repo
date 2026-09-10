"""Tests for the Step 1 condition driver (scripts/run_step1_condition.py).

Mock mode only: the driver's --real path is gated behind an explicit
--i-understand-this-spends-money flag and an API key, and both refusals are
asserted here rather than exercised. `main()` is called in-process (not through
a subprocess) so the tests stay fast and the failures readable.

The tier and optimiser sizes are overridden down to a few cells; the defaults
are the locked spec (E=35, screen 10x2, confirm 25x3, 3 finalists) and are
asserted separately in test_budget_defaults_match_the_locked_spec.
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
        "run_step1_condition", _REPO / "scripts" / "run_step1_condition.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_step1_condition"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def driver():
    return _load_driver()


@pytest.fixture()
def patched_weights(tmp_path) -> Path:
    """A test-local copy of the weights file with its own version string.

    config/weights.json now covers the benchmark's canonical ability and
    size-band vocabulary (2026-07-30 DESIGN ANSWER approving the coverage
    fix), so this is a plain copy; keeping the tests on a tmp copy insulates
    them from the pre-registration stamping of the live file.
    """
    data = json.loads((_REPO / "config" / "weights.json").read_text())
    data["weights_version"] = "test-only-copy"
    path = tmp_path / "weights_patched.json"
    path.write_text(json.dumps(data))
    return path


@pytest.fixture()
def gapped_weights(tmp_path) -> Path:
    """A weights file with the pre-fix coverage gap, for guard tests.

    Reproduces the state the 2026-07-30 pre-flight refusal caught: ability
    tables missing temporary_disruption and near_insolvency, and the court
    cost table missing the medium band.
    """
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


def _args(tmp_path, patched_weights, **overrides) -> list[str]:
    """A tiny but complete mock condition: 2 screen cells, 6 confirm cells."""
    args = {
        "--debtor-type": "staller",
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

def test_budget_defaults_match_the_locked_spec(driver):
    """765 negotiations per condition: 600 screen + 165 confirm top-up.

    E=30 since deviation D1 (was 865 at E=35). The confirm figure is a top-up
    because the screen cells are a subset of the confirm cells (seed
    superset), so a finalist's 20 screen records already count towards its 75.
    """
    parser = driver.build_parser()
    defaults = parser.parse_args([])
    assert defaults.mock is True  # mock is the default; --real is opt-in
    # E=30 / Sobol 12 since deviation D1 (2026-08-03 DESIGN RULING 1).
    assert defaults.n_total_evaluations == 30
    assert defaults.n_initial_sobol == 12
    assert defaults.batch_size == 4
    assert defaults.n_finalists == 3
    assert defaults.n_screen_scenarios == 10
    assert defaults.n_confirm_scenarios == 25
    assert defaults.screen_seeds == "1,2"
    assert defaults.confirm_seeds == "1,2,3"

    budget = driver.negotiation_budget(
        n_evaluations=30, n_screen_cells=20, n_confirm_cells=75, n_finalists=3
    )
    assert budget == {
        "screen_negotiations": 600,
        "confirm_negotiations": 165,
        "total_negotiations": 765,
    }


def test_unmapped_reward_keys_flags_a_gapped_table(driver, gapped_weights):
    """The pre-flight check must see a weights/benchmark mismatch."""
    from negotiation.config import load_weights
    from negotiation.splits import load_scenarios

    weights = load_weights(gapped_weights)
    missing = driver.unmapped_reward_keys(load_scenarios("train"), weights)
    assert "p_enforce_by_ability" in missing
    assert set(missing["p_enforce_by_ability"]) == {
        "near_insolvency",
        "temporary_disruption",
    }


def test_live_weights_file_covers_the_benchmark(driver):
    """Regression guard for the 2026-07-30 coverage fix: the live weights
    file must score every train scenario (canonical ability vocabulary,
    medium band present)."""
    from negotiation.config import load_weights
    from negotiation.splits import load_scenarios

    weights = load_weights(_REPO / "config" / "weights.json")
    assert driver.unmapped_reward_keys(load_scenarios("train"), weights) == {}


def test_unmapped_reward_keys_is_empty_for_a_covering_table(driver, patched_weights):
    from negotiation.config import load_weights
    from negotiation.splits import load_scenarios

    weights = load_weights(patched_weights)
    assert driver.unmapped_reward_keys(load_scenarios("train"), weights) == {}


# ---------------------------------------------------------------------------
# Real-mode refusals (no spend, no network)
# ---------------------------------------------------------------------------

def test_real_mode_refuses_without_the_spend_flag(driver, tmp_path, patched_weights):
    code = driver.main(_args(tmp_path, patched_weights) + ["--real"])
    assert code == 2
    assert not list(tmp_path.glob("*_report.json"))


def test_real_mode_refuses_when_the_forecast_exceeds_the_run_cap(
    driver, tmp_path, patched_weights, capsys
):
    code = driver.main(
        _args(tmp_path, patched_weights, **{"--run-cap": "0.01"})
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code == 2
    assert "exceeds the run cap" in capsys.readouterr().out


def test_real_mode_refuses_on_the_reward_coverage_gap(
    driver, tmp_path, gapped_weights, capsys
):
    """Paid work is blocked while the reward cannot score every planned cell."""
    code = driver.main(
        _args(tmp_path, gapped_weights)
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REWARD COVERAGE GAP" in out
    assert "not spending money" in out


# ---------------------------------------------------------------------------
# Mock mode end to end, and resume
# ---------------------------------------------------------------------------

def test_mock_run_completes_end_to_end_at_zero_cost(driver, tmp_path, patched_weights):
    code = driver.main(_args(tmp_path, patched_weights))
    assert code == 0

    reports = list(tmp_path.glob("*_report.json"))
    assert len(reports) == 1
    report = json.loads(reports[0].read_text())

    assert report["mode"] == "mock"
    assert report["measured"]["total_cost_usd"] == 0.0
    assert report["measured"]["negotiations_paid"] > 0
    assert report["measured"]["unit_cost_usd"] == 0.0
    # Search ran to budget, and confirmation re-scored the finalists at F2.
    assert len(report["search"]["scores"]) == 2
    assert len(report["confirm"]["scores"]) == 2
    assert report["confirm"]["winner_score"] == max(report["confirm"]["scores"])
    # The winner is the confirm-tier argmax, never the screen-tier one alone.
    assert report["confirm"]["winner_theta"] == report["search"]["finalists"][
        report["confirm"]["winner_index"]
    ]
    # Waves were formed, i.e. the run really went through the batch executor.
    assert report["measured"]["waves_resolved"] > 0
    assert report["measured"]["wave_sizes"]
    # Confirmation reused the screen records rather than regenerating them.
    assert 0.0 < report["measured"]["cache_hit_fraction"] < 1.0

    # The checkpoint and the cache are both on disk for a resume.
    assert (tmp_path / "step1_staller_7_mock_bo_state.json").exists()
    assert list((tmp_path / "step1_cache").glob("*/*/*.json"))


def test_mock_run_refuses_to_overwrite_a_checkpoint_without_resume(
    driver, tmp_path, patched_weights, capsys
):
    assert driver.main(_args(tmp_path, patched_weights)) == 0
    code = driver.main(_args(tmp_path, patched_weights))
    assert code == 2
    assert "Pass --resume" in capsys.readouterr().out


def test_mock_run_resumes_from_its_checkpoint_without_regenerating(
    driver, tmp_path, patched_weights
):
    """A resumed run repeats no negotiation: every cell is a cache hit.

    This is the property that makes an interrupted paid run cheap to finish:
    cached records are the source of truth, the optimiser checkpoint replays the
    same trajectory, and nothing already generated is paid for twice.
    """
    assert driver.main(_args(tmp_path, patched_weights)) == 0
    first = json.loads(next(tmp_path.glob("*_report.json")).read_text())

    assert driver.main(_args(tmp_path, patched_weights) + ["--resume"]) == 0
    resumed = json.loads(next(tmp_path.glob("*_report.json")).read_text())

    assert resumed["measured"]["cache_hit_fraction"] == 1.0
    assert resumed["measured"]["waves_resolved"] == 0
    # Same trajectory and same winner as the uninterrupted run.
    assert resumed["search"]["scores"] == first["search"]["scores"]
    assert resumed["confirm"]["scores"] == first["confirm"]["scores"]
    assert resumed["confirm"]["winner_theta"] == first["confirm"]["winner_theta"]


def test_mock_run_is_reproducible_for_the_same_seeds(driver, tmp_path, patched_weights):
    """Same rng_seed and same config reproduce the same run (replicate design)."""
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    assert driver.main(_args(a_dir, patched_weights, **{"--out-dir": str(a_dir)})) == 0
    assert driver.main(_args(b_dir, patched_weights, **{"--out-dir": str(b_dir)})) == 0
    a = json.loads(next(a_dir.glob("*_report.json")).read_text())
    b = json.loads(next(b_dir.glob("*_report.json")).read_text())
    assert a["tier_plan"] == b["tier_plan"]
    assert a["search"]["scores"] == b["search"]["scores"]
    assert a["confirm"]["winner_theta"] == b["confirm"]["winner_theta"]


def test_different_rng_seeds_draw_different_crn_schedules(
    driver, tmp_path, patched_weights
):
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    assert driver.main(_args(a_dir, patched_weights, **{"--out-dir": str(a_dir)})) == 0
    assert (
        driver.main(
            _args(
                b_dir,
                patched_weights,
                **{"--out-dir": str(b_dir), "--rng-seed": "99"},
            )
        )
        == 0
    )
    a = json.loads(next(a_dir.glob("*_report.json")).read_text())
    b = json.loads(next(b_dir.glob("*_report.json")).read_text())
    assert a["tier_plan"]["confirm_scenario_ids"] != b["tier_plan"]["confirm_scenario_ids"]


def test_binomial_alarm_thresholds_match_the_ruling(driver):
    """Deviation D6 (2026-08-04 DESIGN ANSWER): the run-level alarm trips on
    the one-sided 95 percent Clopper-Pearson lower bound exceeding 2 percent.
    DESIGN independently verified these trip thresholds; pin them exactly."""
    trip = driver.violation_alarm_should_trip
    # The trip that motivated the ruling must not trip under the new rule.
    assert not trip(2, 80)
    # DESIGN's verified thresholds: first tripping count at each n.
    for n, k_trip in ((20, 3), (80, 5), (300, 11), (1850, 48)):
        assert trip(k_trip, n), f"expected trip at {k_trip}/{n}"
        assert not trip(k_trip - 1, n), f"expected no trip at {k_trip - 1}/{n}"
    # Degenerate inputs never trip.
    assert not trip(0, 80)
    assert not trip(0, 0)
