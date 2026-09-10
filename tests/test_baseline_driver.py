"""Tests for the baseline condition driver (scripts/run_baseline_condition.py).

Mirrors tests/test_step1_driver.py: mock mode only, `main()` called in-process,
tier and optimiser sizes overridden down to a few cells. The defaults are the
locked matched-budget spec (E=30, screen 10x2, confirm 25x3, 3 finalists, 765
negotiations) and are asserted separately.

Both optimisers are exercised end to end. The two properties specific to this
driver, on top of everything the BO driver already guarantees, are:

- the cohort prefetch really does feed the optimiser its own candidates
  (`measured.prefetch_exact`), so a run pays for one cohort and not two;
- the resume fingerprint refuses a checkpoint drawn under a different design,
  which `bo_run` does for itself but the baseline runners do not.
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
        "run_baseline_condition", _REPO / "scripts" / "run_baseline_condition.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_baseline_condition"] = module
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
    """A weights file with the pre-fix coverage gap, for the refusal guard."""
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


def _args(tmp_path, patched_weights, optimiser="cmaes", **overrides) -> list[str]:
    """A tiny but complete mock condition: 2 screen cells, 6 confirm cells.

    With --cma-popsize 2 and E=3 the CMA-ES cohort plan is a single [3]:
    the prior point plus one generation of 2.
    """
    args = {
        "--optimiser": optimiser,
        "--debtor-type": "staller",
        "--rng-seed": "7",
        "--n-total-evaluations": "3",
        "--n-finalists": "2",
        "--n-screen-scenarios": "2",
        "--n-confirm-scenarios": "3",
        "--screen-seeds": "1",
        "--confirm-seeds": "1,2",
        "--cma-popsize": "2",
        "--prefetch-chunk": "4",
        "--out-dir": str(tmp_path),
        "--weights": str(patched_weights),
    }
    args.update(overrides)
    flat: list[str] = []
    for key, value in args.items():
        flat.extend([key, value])
    return flat


def _report(out_dir: Path) -> dict:
    return json.loads(next(out_dir.glob("*_report.json")).read_text())


# ---------------------------------------------------------------------------
# Locked-spec defaults and budget arithmetic
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_defaults_match_the_matched_budget_spec(driver, optimiser):
    """765 negotiations per baseline run: 600 screen + 165 confirm top-up.

    Identical to a BO condition by construction (deviation D1: E=30).
    """
    defaults = driver.build_parser().parse_args(["--optimiser", optimiser])
    assert defaults.mock is True  # mock is the default; --real is opt-in
    assert defaults.n_total_evaluations == 30
    assert defaults.n_finalists == 3
    assert defaults.n_screen_scenarios == 10
    assert defaults.n_confirm_scenarios == 25
    assert defaults.screen_seeds == "1,2"
    assert defaults.confirm_seeds == "1,2,3"
    assert defaults.debtor_type == "staller"  # 2026-07-28 STEP B
    assert defaults.run_cap == 30.0
    assert defaults.phase_a_cap is None  # resolved to 500 at run time

    budget = driver.negotiation_budget(
        n_evaluations=30, n_screen_cells=20, n_confirm_cells=75, n_finalists=3
    )
    assert budget == {
        "screen_negotiations": 600,
        "confirm_negotiations": 165,
        "total_negotiations": 765,
    }
    # 30 evaluations x 20 cells + 165 top-up = 765, at about 24.25 USD.
    assert 30 * 20 + 165 == budget["total_negotiations"]
    assert budget["total_negotiations"] * driver.UNIT_COST_MEASURED_USD == pytest.approx(
        24.25, abs=0.01
    )


def test_optimiser_is_a_required_choice(driver):
    with pytest.raises(SystemExit):
        driver.build_parser().parse_args([])


def test_phase_a_cap_default_is_the_corrected_ceiling(driver):
    """500 USD, not the dead 1,000 (COMMS_LOG 2026-08-02 budget correction)."""
    assert driver.DEFAULT_PHASE_A_CAP_USD == 500.0


def test_a_phase_a_cap_above_the_corrected_ceiling_is_flagged(
    driver, tmp_path, patched_weights, capsys
):
    """.env still carries PHASE_A_BUDGET_CAP=1000, and the env wins over the
    default exactly as it does in the BO driver, so the run has to say so."""
    assert (
        driver.main(_args(tmp_path, patched_weights, **{"--phase-a-cap": "1000"})) == 0
    )
    out = capsys.readouterr().out
    assert "above the corrected Phase A ceiling" in out

    assert (
        driver.main(
            _args(
                tmp_path,
                patched_weights,
                **{"--phase-a-cap": "500", "--out-dir": str(tmp_path / "b")},
            )
        )
        == 0
    )
    assert "above the corrected Phase A ceiling" not in capsys.readouterr().out


def test_optimiser_configs_carry_the_locked_parameters(driver):
    args = driver.build_parser().parse_args(["--optimiser", "cmaes"])
    cma = driver.build_optimiser_config(args)
    assert cma.n_total_evaluations == 30
    assert cma.sigma0 == pytest.approx(0.4)  # as committed in baselines.py
    assert cma.popsize is None  # the cma library's own default
    assert cma.n_finalists == 3

    args = driver.build_parser().parse_args(["--optimiser", "random"])
    rs = driver.build_optimiser_config(args)
    assert rs.n_total_evaluations == 30
    assert rs.include_prior_point is True
    assert rs.n_finalists == 3


# ---------------------------------------------------------------------------
# CMA-ES truncation arithmetic at the locked E=30
# ---------------------------------------------------------------------------

def test_cmaes_default_popsize_is_eleven_for_fourteen_dimensions(driver):
    from negotiation.baselines import CMAESConfig, _default_popsize

    assert _default_popsize(CMAESConfig(n_total_evaluations=30)) == 11


def test_cmaes_cohort_plan_at_the_locked_budget(driver):
    """E=30 with popsize 11 lands on 1 prior + 2 full generations + 7."""
    assert driver.cmaes_generation_plan(30, 11) == [12, 11, 7]
    assert sum(driver.cmaes_generation_plan(30, 11)) == 30
    # The first cohort folds the prior point in with generation 1; every later
    # cohort is one generation, the last one truncated.
    assert driver.cmaes_generation_plan(30, 11)[0] == 1 + 11


def test_cmaes_run_lands_exactly_on_thirty_evaluations(tmp_path: Path):
    """The truncated final generation of 7 must be asked and scored without
    being `tell`-ed; at E=30 this simply must not raise."""
    from negotiation.baselines import CMAESConfig, cma_es_run
    from negotiation.encoding import N_PARAMS, prior_theta

    calls: list[list[float]] = []

    def sphere(theta):
        calls.append(list(theta))
        return -sum(t * t for t in theta) / N_PARAMS

    result = cma_es_run(
        evaluator=sphere,
        config=CMAESConfig(n_total_evaluations=30),
        checkpoint_path=tmp_path / "cma.json",
    )
    assert len(calls) == 30
    assert len(result.thetas) == 30
    assert calls[0] == pytest.approx(prior_theta())
    assert all(-4.0 - 1e-9 <= v <= 4.0 + 1e-9 for t in result.thetas for v in t)


# ---------------------------------------------------------------------------
# Shared guards: the BO driver's, not a copy of them
# ---------------------------------------------------------------------------

def test_pre_flight_guards_are_the_bo_drivers_own(driver):
    """A drifted copy of the reward-coverage check or the budget arithmetic
    would break the matched-budget premise silently, so both are imported."""
    assert driver._BO.__file__.endswith("run_step1_condition.py")
    assert driver.negotiation_budget is driver._BO.negotiation_budget
    assert driver.unmapped_reward_keys is driver._BO.unmapped_reward_keys
    assert driver.NEGOTIATOR_MODEL == driver._BO.NEGOTIATOR_MODEL
    assert driver.ROUND_CAP == driver._BO.ROUND_CAP


def test_parser_supplies_every_flag_the_shared_real_builders_read(driver):
    """The real backend and examiner builders are the BO driver's, so they read
    the BO driver's flags off this parser's namespace. That path is
    human-triggered and runs once, so a missing flag has to fail here rather
    than at the first paid call."""
    import inspect
    import re

    namespace = driver.build_parser().parse_args(["--optimiser", "cmaes"])
    for fn in (driver._BO._build_real_backend, driver._BO._build_real_examiner):
        read = sorted(set(re.findall(r"args\.(\w+)", inspect.getsource(fn))))
        assert read, f"{fn.__name__}: no args attributes found; regex went stale"
        for attr in read:
            assert hasattr(namespace, attr), f"{fn.__name__} reads args.{attr}"


# ---------------------------------------------------------------------------
# Real-mode refusals (no spend, no network)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_real_mode_refuses_without_the_spend_flag(
    driver, tmp_path, patched_weights, optimiser
):
    code = driver.main(_args(tmp_path, patched_weights, optimiser) + ["--real"])
    assert code == 2
    assert not list(tmp_path.glob("*_report.json"))


@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_real_mode_refuses_when_the_forecast_exceeds_the_run_cap(
    driver, tmp_path, patched_weights, optimiser, capsys
):
    code = driver.main(
        _args(tmp_path, patched_weights, optimiser, **{"--run-cap": "0.01"})
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code == 2
    assert "exceeds the run cap" in capsys.readouterr().out


@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_real_mode_refuses_on_the_reward_coverage_gap(
    driver, tmp_path, gapped_weights, optimiser, capsys
):
    """Paid work is blocked while the reward cannot score every planned cell."""
    code = driver.main(
        _args(tmp_path, gapped_weights, optimiser)
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REWARD COVERAGE GAP" in out
    assert "not spending money" in out


# ---------------------------------------------------------------------------
# Mock mode end to end
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_mock_run_completes_end_to_end_at_zero_cost(
    driver, tmp_path, patched_weights, optimiser
):
    code = driver.main(_args(tmp_path, patched_weights, optimiser))
    assert code == 0

    report = _report(tmp_path)
    assert report["mode"] == "mock"
    assert report["optimiser"] == optimiser
    assert report["measured"]["total_cost_usd"] == 0.0
    assert report["measured"]["negotiations_paid"] > 0
    assert report["measured"]["unit_cost_usd"] == 0.0
    # Search ran to budget, and confirmation re-scored the finalists at F2.
    assert len(report["search"]["scores"]) == 3
    assert len(report["search"]["finalists"]) == 2
    assert report["search"]["finalist_scores"] == sorted(
        report["search"]["finalist_scores"], reverse=True
    )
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

    # The checkpoint, the fingerprint and the cache are on disk for a resume,
    # and the probe scratch file is not left behind.
    assert (tmp_path / f"baseline_{optimiser}_staller_7_mock_state.json").exists()
    assert (tmp_path / f"baseline_{optimiser}_staller_7_mock_fingerprint.json").exists()
    assert not (tmp_path / f"baseline_{optimiser}_staller_7_mock_probe_state.json").exists()
    assert list((tmp_path / "step1_cache").glob("*/*/*.json"))


@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_prefetched_cohort_is_exactly_what_the_optimiser_evaluates(
    driver, tmp_path, patched_weights, optimiser
):
    """The whole point of the probe: every negotiation generated in a wave is
    one the optimiser then scores, so the run pays for one cohort, not two."""
    assert driver.main(_args(tmp_path, patched_weights, optimiser)) == 0
    report = _report(tmp_path)
    assert report["measured"]["prefetch_exact"] is True
    assert report["measured"]["prefetched_candidates"] == 3


def test_cmaes_report_records_the_cohort_plan(driver, tmp_path, patched_weights):
    assert driver.main(_args(tmp_path, patched_weights, "cmaes")) == 0
    config = _report(tmp_path)["optimiser_config"]
    assert config["optimiser"] == "cmaes"
    assert config["popsize"] == 2
    assert config["generation_plan"] == [3]  # 1 prior + one generation of 2
    assert config["sigma0"] == pytest.approx(0.4)


def test_mock_run_is_reproducible_for_the_same_seeds(driver, tmp_path, patched_weights):
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    for out in (a_dir, b_dir):
        assert (
            driver.main(_args(out, patched_weights, **{"--out-dir": str(out)})) == 0
        )
    a, b = _report(a_dir), _report(b_dir)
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
    a, b = _report(a_dir), _report(b_dir)
    assert a["tier_plan"]["confirm_scenario_ids"] != b["tier_plan"]["confirm_scenario_ids"]


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_mock_run_refuses_to_overwrite_a_checkpoint_without_resume(
    driver, tmp_path, patched_weights, optimiser, capsys
):
    assert driver.main(_args(tmp_path, patched_weights, optimiser)) == 0
    code = driver.main(_args(tmp_path, patched_weights, optimiser))
    assert code == 2
    assert "Pass --resume" in capsys.readouterr().out


@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_resume_repeats_no_evaluation(driver, tmp_path, patched_weights, optimiser):
    """A resumed run repeats no negotiation: every cell is a cache hit."""
    assert driver.main(_args(tmp_path, patched_weights, optimiser)) == 0
    first = _report(tmp_path)

    assert driver.main(_args(tmp_path, patched_weights, optimiser) + ["--resume"]) == 0
    resumed = _report(tmp_path)

    assert resumed["measured"]["cache_hit_fraction"] == 1.0
    assert resumed["measured"]["waves_resolved"] == 0
    assert resumed["measured"]["prefetched_candidates"] == 0
    # Same trajectory and same winner as the uninterrupted run.
    assert resumed["search"]["scores"] == first["search"]["scores"]
    assert resumed["confirm"]["scores"] == first["confirm"]["scores"]
    assert resumed["confirm"]["winner_theta"] == first["confirm"]["winner_theta"]


@pytest.mark.parametrize("optimiser", ["cmaes", "random"])
def test_resume_refuses_a_checkpoint_from_a_different_design(
    driver, tmp_path, patched_weights, optimiser, capsys
):
    """The baseline runners leave BOState.fingerprint null, so the driver holds
    the resume identity itself; a changed optimiser seed is a different run."""
    assert driver.main(_args(tmp_path, patched_weights, optimiser)) == 0
    code = driver.main(
        _args(tmp_path, patched_weights, optimiser, **{"--optimiser-seed": "12345"})
        + ["--resume"]
    )
    assert code == 2
    assert "different fingerprint" in capsys.readouterr().out


def test_resume_refuses_a_checkpoint_whose_fingerprint_file_is_missing(
    driver, tmp_path, patched_weights, capsys
):
    """F1: previously, `if args.resume and fingerprint_path.exists():` meant a
    missing fingerprint file skipped the check entirely rather than refusing.
    A checkpoint with no fingerprint must never be resumed blind, and the
    checkpoint itself must be left untouched by the refusal."""
    assert driver.main(_args(tmp_path, patched_weights, "cmaes")) == 0
    state_path = tmp_path / "baseline_cmaes_staller_7_mock_state.json"
    fingerprint_path = tmp_path / "baseline_cmaes_staller_7_mock_fingerprint.json"
    assert state_path.exists()
    assert fingerprint_path.exists()
    before = state_path.read_bytes()
    fingerprint_path.unlink()

    code = driver.main(
        _args(tmp_path, patched_weights, "cmaes", **{"--optimiser-seed": "999"})
        + ["--resume"]
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "fingerprint" in out.lower()
    assert not fingerprint_path.exists()  # not silently rewritten either
    assert state_path.read_bytes() == before  # the checkpoint is untouched


def test_resume_refuses_a_stale_resolved_popsize_in_the_fingerprint(
    driver, tmp_path, patched_weights
):
    """F2: the fingerprint must carry the resolved popsize, not the raw
    `config.popsize` (which defaults to None). A hand-edited fingerprint
    recorded at a different resolved popsize must refuse a resume: the CMA-ES
    replay partition (`cmaes_generation_plan`) depends on the resolved value,
    so a mismatch would silently mis-partition generations."""
    assert driver.main(_args(tmp_path, patched_weights, "cmaes")) == 0
    fingerprint_path = tmp_path / "baseline_cmaes_staller_7_mock_fingerprint.json"
    data = json.loads(fingerprint_path.read_text())
    assert data["resolved_popsize"] == 2  # --cma-popsize 2, set by _args()
    data["resolved_popsize"] = 5
    fingerprint_path.write_text(json.dumps(data, indent=2, sort_keys=True))

    code = driver.main(_args(tmp_path, patched_weights, "cmaes") + ["--resume"])
    assert code == 2


def test_cmaes_resumes_mid_search_without_repeating_a_cohort(
    driver, tmp_path, patched_weights, monkeypatch
):
    """Interrupt during the second cohort's prefetch, then resume.

    E=5 with popsize 2 is a cohort plan of [3, 2]: the crash lands between two
    generations, which is where a real overnight run dies. The resumed run must
    finish the budget and must not regenerate the first cohort's records.
    """
    real_batched = driver.evaluate_policies_batched
    cohorts = {"seen": 0}

    class _Boom(RuntimeError):
        pass

    def flaky(*, thetas, **kwargs):
        if len(thetas) > 1:
            cohorts["seen"] += 1
            if cohorts["seen"] == 2:
                raise _Boom("simulated crash between generations")
        return real_batched(thetas=thetas, **kwargs)

    argv = _args(
        tmp_path, patched_weights, "cmaes", **{"--n-total-evaluations": "5"}
    )
    monkeypatch.setattr(driver, "evaluate_policies_batched", flaky)
    with pytest.raises(_Boom):
        driver.main(argv)
    monkeypatch.undo()

    state = json.loads((tmp_path / "baseline_cmaes_staller_7_mock_state.json").read_text())
    assert len(state["thetas"]) == 3  # the first cohort only

    assert driver.main(argv + ["--resume"]) == 0
    report = _report(tmp_path)
    assert len(report["search"]["scores"]) == 5
    assert report["measured"]["prefetch_exact"] is True
    # Only the two candidates of the unfinished cohort were generated.
    assert report["measured"]["prefetched_candidates"] == 2


# ---------------------------------------------------------------------------
# F6: a prefetch mismatch is a hard failure in real mode
# ---------------------------------------------------------------------------

class _FakeRealExaminer:
    """Stands in for `_build_real_examiner` so the test never touches Vertex.

    Carries a `cost_logger` and a working `.score()` (returning an unrun
    score) so it satisfies `objective._examiner_model_id`'s real-mode
    contract without any network call or real relationship-damage judgement.
    """

    model_id = "mock"
    cost_logger = object()

    def score(self, transcript):
        from negotiation.schemas import ExaminerScore

        return ExaminerScore(ran=False)


def test_a_prefetch_mismatch_is_a_hard_failure_in_real_mode(
    driver, tmp_path, patched_weights, monkeypatch, capsys
):
    """In mock mode a prefetch mismatch is a warning only (unchanged). In real
    mode it must be a hard, non-zero-exit failure: money was spent on
    negotiations nobody scored, and that must not be exit 0.

    The real backend/examiner builders are replaced with mock-equivalent
    stand-ins so this test spends zero tokens and makes no network call; only
    the `args.mock` branch and the exit-code arithmetic are under test.
    """
    from negotiation.batch_exec import MockWaveBackend
    from negotiation.mock_client import MockClient

    real_run_search = driver.run_search

    def mismatched_run_search(**kwargs):
        result, prefetched, started_at = real_run_search(**kwargs)
        # Force a mismatch: the report must not claim exactness that did not
        # happen. Nothing extra is actually generated; the fake batch that
        # follows would have failed the comparison for real if it existed.
        return result, prefetched + [[0.0] * 14], started_at

    def fake_build_real_examiner(args, out_dir):
        return _FakeRealExaminer()

    def fake_build_real_backend(args, cost_logger, run_id, out_dir):
        return MockWaveBackend(
            creditor_client=MockClient(),
            debtor_client=MockClient(),
            cost_logger=cost_logger,
            run_id=run_id,
        )

    monkeypatch.setattr(driver, "run_search", mismatched_run_search)
    monkeypatch.setattr(driver._BO, "_build_real_examiner", fake_build_real_examiner)
    monkeypatch.setattr(driver._BO, "_build_real_backend", fake_build_real_backend)

    code = driver.main(
        _args(tmp_path, patched_weights, "cmaes")
        + ["--real", "--i-understand-this-spends-money"]
    )
    assert code != 0
    out = capsys.readouterr().out
    assert "ERROR" in out
    report = _report(tmp_path)
    assert report["measured"]["prefetch_exact"] is False


def test_a_prefetch_mismatch_is_only_a_warning_in_mock_mode(
    driver, tmp_path, patched_weights, monkeypatch, capsys
):
    """The mock-mode behaviour must not regress: still a warning, still exit 0."""
    real_run_search = driver.run_search

    def mismatched_run_search(**kwargs):
        result, prefetched, started_at = real_run_search(**kwargs)
        return result, prefetched + [[0.0] * 14], started_at

    monkeypatch.setattr(driver, "run_search", mismatched_run_search)

    code = driver.main(_args(tmp_path, patched_weights, "cmaes"))
    assert code == 0
    out = capsys.readouterr().out
    assert "WARNING" in out
