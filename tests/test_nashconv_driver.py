"""Tests for the NashConv creditor best-response driver and its machinery.

Covers scripts/run_nashconv_creditor_br.py (Phase B step 4), the FrozenDebtor
loading path in br_objective.py, and the `frozen_debtor` extension of
objective.py's evaluators.

Mock mode only, as for the Step 1 and Step 2 driver tests: the --real path is
gated behind --i-understand-this-spends-money and an API key, and the refusals
are asserted rather than exercised. `main()` is called in-process.

Three properties this module exists to pin down: the default path of
objective.py stays byte-identical with the new `frozen_debtor` parameter
absent (same hashes, cache keys, scores, negotiation-id prefix); a
frozen-debtor cell can never collide with a fixed-debtor cell, since the
frozen debtor's logits enter policy_hash; and the frozen opponent is the
committed one, checked against the manifest's designation, refused loudly on
mismatch, and pinned across resumes by the sidecar guard.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from negotiation.batch_exec import MockWaveBackend
from negotiation.br_objective import (
    frozen_debtor_from_theta,
    frozen_debtor_policy_hash,
    load_frozen_debtor,
)
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.debtor_encoding import (
    N_PARAMS as N_DEBTOR_PARAMS,
)
from negotiation.debtor_encoding import (
    fixed_debtor_v2_theta,
    unpack_to_logits as debtor_unpack_to_logits,
)
from negotiation.encoding import N_PARAMS as N_CREDITOR_PARAMS
from negotiation.encoding import prior_theta
from negotiation.mock_client import MockClient
from negotiation.objective import (
    _candidate_setup,
    _negotiation_id,
    build_tier_plan,
    evaluate_policies_batched,
)
from negotiation.orchestrator import OrchestrationConfig
from negotiation.policy import fixed_debtor_v2_logits
from negotiation.splits import load_scenarios


_REPO = Path(__file__).resolve().parents[1]

#: A frozen-debtor theta that is deliberately not the fixed-debtor-v2
#: pre-image, so separation tests exercise genuinely different parameters.
BR_LIKE_DEBTOR_THETA = [0.5, -1.0, 0.25, 2.0] * 5


def _incumbent_theta() -> list[float]:
    """The synthetic incumbent creditor pi_c_star: in-box and deliberately
    not the informed prior, so the incumbent's cache cells are distinct from
    the search's evaluation 0 and its confirm-only placement is checkable."""
    from negotiation.encoding import clip_to_box

    return clip_to_box([v + 0.35 for v in prior_theta()])


def _load_driver():
    """Import the driver by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_nashconv_creditor_br",
        _REPO / "scripts" / "run_nashconv_creditor_br.py",
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_nashconv_creditor_br"] = module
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


def _step1_report_dict(
    *,
    condition: str = "staller",
    mode: str = "mock",
    winner_theta=None,
    tag: str = "step1_staller_20260805_real",
) -> dict:
    """A synthetic Step 1 report shaped for `load_frozen_creditor`."""
    theta = list(winner_theta if winner_theta is not None else _incumbent_theta())
    return {
        "tag": tag,
        "mode": mode,
        "run_id": f"{tag}-1",
        "debtor_type": condition,
        "rng_seed": 20260805,
        "negotiator_model": "mock",
        "examiner_model": "mock",
        "round_cap": 8,
        "debtor_policy_version": "fixed-debtor-v2",
        "weights_version": "test-only-copy",
        "bo_config": {"sobol_seed": 102},
        "confirm": {
            "scores": [0.5, 0.9],
            "winner_index": 1,
            "winner_theta": theta,
            "winner_score": 0.9,
        },
    }


def _write_step1_report(tmp_path: Path, **overrides) -> Path:
    """The incumbent creditor's source report, at a deterministic path."""
    path = tmp_path / "step1_frozen_creditor.json"
    path.write_text(json.dumps(_step1_report_dict(**overrides)))
    return path


def _step2_report_dict(
    *,
    condition: str = "staller",
    mode: str = "mock",
    winner_theta=None,
    step: str = "step2_best_response",
    frozen_creditor_report: str = "results/step1_staller_20260805_real_report.json",
    frozen_creditor_theta=None,
) -> dict:
    return {
        "tag": f"step2_{condition}_20260904_{mode}",
        "mode": mode,
        "step": step,
        "run_id": f"step2_{condition}_20260904_{mode}-1",
        "condition": condition,
        "debtor_type": condition,
        "tuned_side": "debtor",
        "n_search_dimensions": N_DEBTOR_PARAMS,
        "warm_start": "fixed-debtor-v2",
        "rng_seed": 20260904,
        "negotiator_model": "mock",
        "examiner_model": "mock",
        "round_cap": 8,
        "debtor_policy_version_tag": "fixed-debtor-v2",
        "weights_version": "test-only-copy",
        "frozen_creditor": {
            "theta": list(
                frozen_creditor_theta
                if frozen_creditor_theta is not None
                else _incumbent_theta()
            ),
            "report_path": frozen_creditor_report,
            "tag": "step1_staller_20260805_real",
        },
        "bo_config": {"sobol_seed": 301},
        "confirm": {
            "scores": [0.08, 0.09],
            "winner_index": 1,
            "winner_theta": list(
                winner_theta if winner_theta is not None else BR_LIKE_DEBTOR_THETA
            ),
            "winner_score": 0.09,
        },
    }


@pytest.fixture()
def step1_report(tmp_path) -> Path:
    """The synthetic incumbent source: a Step 1 report whose winner is the
    informed prior."""
    return _write_step1_report(tmp_path)


@pytest.fixture()
def br_report(tmp_path, step1_report) -> Path:
    """A synthetic Step 2 staller report whose winner is a br-like 20-vector
    and whose frozen creditor is the synthetic Step 1 report."""
    path = tmp_path / "step2_frozen_debtor.json"
    path.write_text(
        json.dumps(
            _step2_report_dict(frozen_creditor_report=str(step1_report))
        )
    )
    return path


def _manifest_for(
    tmp_path: Path,
    *,
    condition: str,
    label: str,
    report: Path,
    designated: Path | None = None,
) -> Path:
    """A synthetic designation manifest with absolute report paths.

    `designated` is the incumbent creditor's Step 1 report; tests exercising
    a refusal that fires before the incumbent load may omit it.
    """
    block: dict = {"br_debtors": [{"label": label, "report": str(report)}]}
    if designated is not None:
        block["designated_frozen_creditor"] = str(designated)
        # The manifest label the results tables use for the same policy
        # (2026-08-22 DESIGN ANSWER: the incumbent is labelled by this name).
        block["policies"] = [{"label": "bo_s2", "report": str(designated)}]
    manifest = {"conditions": {condition: block}}
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    return path


@pytest.fixture()
def br_manifest(tmp_path, br_report, step1_report) -> Path:
    return _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=br_report,
        designated=step1_report,
    )


def _args(tmp_path, patched_weights, br_report, br_manifest, **overrides) -> list[str]:
    """A tiny but complete mock condition: 2 screen cells, 6 confirm cells."""
    args = {
        "--debtor-type": "staller",
        "--br-debtor-report": str(br_report),
        "--manifest": str(br_manifest),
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
        if value is None:
            continue
        flat.append(key)
        if value != "":
            flat.append(str(value))
    return flat


# ---------------------------------------------------------------------------
# Locked spec and constants
# ---------------------------------------------------------------------------

def test_budget_defaults_match_the_step1_unit(driver, br_report):
    """The mirror claim: same E, Sobol, tiers and finalists as Step 1. The
    search unit is 765 negotiations; the option (b) incumbent baseline adds
    the full confirm block (75, nothing reusable: the warm start is the
    informed prior, not pi_c_star) for 840 at the 0.0264 Step 1 forecast."""
    args = driver.build_parser().parse_args(
        ["--br-debtor-report", str(br_report)]
    )
    assert args.n_total_evaluations == 30
    assert args.n_initial_sobol == 12
    assert args.batch_size == 4
    assert args.n_finalists == 3
    assert args.n_screen_scenarios == 10
    assert args.n_confirm_scenarios == 25
    assert args.screen_seeds == "1,2"
    assert args.confirm_seeds == "1,2,3"
    assert args.incumbent_baseline is True
    budget = driver.negotiation_budget(
        n_evaluations=30, n_screen_cells=20, n_confirm_cells=75, n_finalists=3
    )
    assert budget["screen_negotiations"] == 600
    assert budget["confirm_negotiations"] == 165
    assert budget["total_negotiations"] == 765
    assert driver.UNIT_COST_FORECAST_USD == pytest.approx(0.0264)
    assert budget["total_negotiations"] * driver.UNIT_COST_FORECAST_USD == (
        pytest.approx(20.196)
    )
    # The incumbent row is the whole 25 x 3 confirm block on top.
    assert (765 + 75) * driver.UNIT_COST_FORECAST_USD == pytest.approx(22.176)


def test_shared_guards_are_the_bo_drivers_own(driver):
    """The budget arithmetic and guards are the Step 1 driver's objects, not
    copies, so they cannot drift apart."""
    bo = sys.modules["_step1_driver_shared"]
    assert driver.negotiation_budget is bo.negotiation_budget
    assert driver.unmapped_reward_keys is bo.unmapped_reward_keys
    assert driver._count_negotiations is bo._count_negotiations


def test_the_pinned_labels_are_the_a13_designation(driver):
    assert driver.BR_DEBTOR_LABELS == {"staller": "br_s1", "distressed": "br_d1"}


def test_default_cache_family_is_new_and_forbidden_roots_cover_the_others(driver):
    assert driver.DEFAULT_CACHE_DIRNAME == "nashconv_cache"
    assert driver.DEFAULT_CACHE_DIRNAME not in driver.FORBIDDEN_CACHE_ROOTS
    for root in ("cache", "step1_cache", "step2_cache", "test_eval_cache"):
        assert root in driver.FORBIDDEN_CACHE_ROOTS


def test_forbidden_cache_ancestor_matches_by_resolved_ancestry(driver, tmp_path):
    nested = tmp_path / "step1_cache" / "nested" / "deeper"
    assert driver.forbidden_cache_ancestor(nested).name == "step1_cache"
    assert driver.forbidden_cache_ancestor(tmp_path / "nashconv_cache") is None


# ---------------------------------------------------------------------------
# CLI refusals
# ---------------------------------------------------------------------------

def test_cooperative_debtor_type_is_refused_at_the_parser(driver, br_report):
    """No BR debtor exists for cooperative; section 3.4 funds no run there."""
    with pytest.raises(SystemExit) as exc:
        driver.build_parser().parse_args(
            ["--debtor-type", "cooperative", "--br-debtor-report", str(br_report)]
        )
    assert exc.value.code == 2


def test_br_debtor_report_is_required(driver):
    with pytest.raises(SystemExit) as exc:
        driver.build_parser().parse_args(["--debtor-type", "staller"])
    assert exc.value.code == 2


def test_refuses_a_missing_br_debtor_report(
    driver, tmp_path, patched_weights, capsys
):
    missing = tmp_path / "no_such_report.json"
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s1", report=missing
    )
    rc = driver.main(
        _args(tmp_path, patched_weights, missing, manifest)
    )
    assert rc == 2
    assert "REFUSED" in capsys.readouterr().out


def test_refuses_a_non_pinned_label(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    rc = driver.main(
        _args(
            tmp_path,
            patched_weights,
            br_report,
            br_manifest,
            **{"--br-debtor-label": "br_s2"},
        )
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out
    assert "br_s1" in out and "3.4" in out


def test_refuses_a_label_report_mismatch_against_the_manifest(
    driver, tmp_path, patched_weights, br_report, capsys
):
    other = tmp_path / "some_other_report.json"
    other.write_text(json.dumps(_step2_report_dict()))
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s1", report=other
    )
    rc = driver.main(_args(tmp_path, patched_weights, br_report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "designated" in out


def test_refuses_a_manifest_without_the_label(
    driver, tmp_path, patched_weights, br_report, capsys
):
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s2", report=br_report
    )
    rc = driver.main(_args(tmp_path, patched_weights, br_report, manifest))
    assert rc == 2
    assert "REFUSED" in capsys.readouterr().out


def test_refuses_a_missing_manifest(
    driver, tmp_path, patched_weights, br_report, capsys
):
    manifest = tmp_path / "no_manifest.json"
    rc = driver.main(_args(tmp_path, patched_weights, br_report, manifest))
    assert rc == 2
    assert "REFUSED" in capsys.readouterr().out


def test_the_default_manifest_is_the_committed_designation(driver):
    assert driver.DEFAULT_MANIFEST == _REPO / "results" / "test_eval_manifest.json"


def test_refuses_a_frozen_debtor_from_the_wrong_condition(
    driver, tmp_path, patched_weights, capsys
):
    report = tmp_path / "step2_wrong_condition.json"
    report.write_text(json.dumps(_step2_report_dict(condition="distressed")))
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s1", report=report
    )
    rc = driver.main(_args(tmp_path, patched_weights, report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "distressed" in out


def test_refuses_a_step1_shaped_report_as_frozen_debtor(
    driver, tmp_path, patched_weights, capsys
):
    """A report without step=step2_best_response cannot supply the opponent."""
    data = _step2_report_dict()
    del data["step"]
    data["confirm"]["winner_theta"] = prior_theta()  # 14-dim creditor
    report = tmp_path / "step1_shaped.json"
    report.write_text(json.dumps(data))
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s1", report=report
    )
    rc = driver.main(_args(tmp_path, patched_weights, report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "not a Step 2" in out


def test_cache_dir_inside_a_tuning_or_test_cache_is_refused(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    for bad in ("step1_cache", "step2_cache", "test_eval_cache", "cache"):
        rc = driver.main(
            _args(
                tmp_path,
                patched_weights,
                br_report,
                br_manifest,
                **{"--cache-dir": str(tmp_path / bad / "nested")},
            )
        )
        assert rc == 2
        out = capsys.readouterr().out
        assert "REFUSED" in out and bad in out


def test_real_mode_refuses_a_mock_frozen_debtor(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    rc = driver.main(
        _args(tmp_path, patched_weights, br_report, br_manifest, **{"--real": ""})
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "MOCK Step 2 report" in out


def test_frozen_debtor_permits_real_run_treats_a_missing_mode_as_mock(driver):
    assert driver._frozen_debtor_permits_real_run("real", False)
    assert not driver._frozen_debtor_permits_real_run("mock", False)
    assert not driver._frozen_debtor_permits_real_run(None, False)
    assert driver._frozen_debtor_permits_real_run(None, True)


def _real_chain(tmp_path) -> tuple[Path, Path]:
    """A real-mode Step 2 report with a real-mode incumbent chain, so that
    real-mode refusals downstream of the incumbent load can be exercised."""
    step1 = _write_step1_report(tmp_path, mode="real")
    report = tmp_path / "step2_real.json"
    report.write_text(
        json.dumps(
            _step2_report_dict(mode="real", frozen_creditor_report=str(step1))
        )
    )
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=report,
        designated=step1,
    )
    return report, manifest


def test_real_mode_refuses_without_the_spend_flag(
    driver, tmp_path, patched_weights, capsys
):
    report, manifest = _real_chain(tmp_path)
    rc = driver.main(
        _args(tmp_path, patched_weights, report, manifest, **{"--real": ""})
    )
    assert rc == 2
    assert "--i-understand-this-spends-money" in capsys.readouterr().out


def test_real_mode_refuses_when_the_forecast_exceeds_the_run_cap(
    driver, tmp_path, patched_weights, capsys
):
    report, manifest = _real_chain(tmp_path)
    rc = driver.main(
        _args(
            tmp_path,
            patched_weights,
            report,
            manifest,
            **{
                "--real": "",
                "--i-understand-this-spends-money": "",
                "--run-cap": "0.01",
            },
        )
    )
    assert rc == 2
    assert "exceeds the run cap" in capsys.readouterr().out


def test_real_mode_refuses_a_mock_incumbent_creditor(
    driver, tmp_path, patched_weights, capsys
):
    """A real run may not subtract a mock-tuned baseline: the incumbent's
    source mode is checked exactly as the frozen debtor's is."""
    step1 = _write_step1_report(tmp_path, mode="mock")
    report = tmp_path / "step2_real.json"
    report.write_text(
        json.dumps(
            _step2_report_dict(mode="real", frozen_creditor_report=str(step1))
        )
    )
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=report,
        designated=step1,
    )
    rc = driver.main(
        _args(tmp_path, patched_weights, report, manifest, **{"--real": ""})
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "incumbent creditor comes from a MOCK" in out


# ---------------------------------------------------------------------------
# Frozen-debtor loading (br_objective.py)
# ---------------------------------------------------------------------------

def test_load_frozen_debtor_round_trips_the_winner_theta(br_report):
    frozen = load_frozen_debtor(br_report)
    assert list(frozen.theta) == BR_LIKE_DEBTOR_THETA
    assert frozen.logits_as_lists() == debtor_unpack_to_logits(BR_LIKE_DEBTOR_THETA)
    prov = frozen.provenance
    assert prov["tag"] == "step2_staller_20260904_mock"
    assert prov["mode"] == "mock"
    assert prov["condition"] == "staller"
    assert prov["winner_debtor_utility"] == pytest.approx(0.09)
    assert prov["best_responded_to_tag"] == "step1_staller_20260805_real"
    assert prov["report_path"] == str(br_report)


def test_load_frozen_debtor_refuses_a_non_step2_report(tmp_path):
    data = _step2_report_dict(step="step1")
    path = tmp_path / "not_step2.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="not a Step 2"):
        load_frozen_debtor(path)


def test_load_frozen_debtor_refuses_a_report_without_mode(tmp_path):
    data = _step2_report_dict()
    del data["mode"]
    path = tmp_path / "no_mode.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="mode"):
        load_frozen_debtor(path)


def test_load_frozen_debtor_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_frozen_debtor(tmp_path / "nope.json")


def test_frozen_debtor_from_theta_refuses_wrong_dimension_and_box_escape():
    with pytest.raises(ValueError, match="dimensional"):
        frozen_debtor_from_theta([0.0] * N_CREDITOR_PARAMS)
    bad = [0.0] * N_DEBTOR_PARAMS
    bad[3] = 4.5
    with pytest.raises(ValueError, match="escapes the design box"):
        frozen_debtor_from_theta(bad)


def test_frozen_debtor_from_theta_tolerates_boundary_round_trip():
    edge = [4.0 + 5e-7] + [0.0] * (N_DEBTOR_PARAMS - 1)
    frozen = frozen_debtor_from_theta(edge)
    assert len(frozen.theta) == N_DEBTOR_PARAMS


# ---------------------------------------------------------------------------
# objective.py extension: the default path is byte-identical
# ---------------------------------------------------------------------------

def _orch_base() -> OrchestrationConfig:
    return OrchestrationConfig(max_rounds=8)


def test_candidate_setup_default_path_is_unchanged():
    """With `frozen_debtor` absent (and with it None) the setup is exactly the
    historical construction: fixed-debtor-v2 logits, same hashes."""
    theta = prior_theta()
    legacy = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
    )
    explicit_none = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
        frozen_debtor=None,
    )
    assert legacy.debtor_logits == fixed_debtor_v2_logits()
    assert legacy.policy_hash == explicit_none.policy_hash
    assert legacy.config_hash == explicit_none.config_hash
    assert legacy.creditor_logits == explicit_none.creditor_logits


def test_negotiation_id_default_prefix_is_bo():
    theta = prior_theta()
    setup = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
    )
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=load_scenarios("train"),
        rng_seed=1,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    nid = _negotiation_id(plan, setup, "ukb2b_001", 1)
    assert nid.startswith("bo-staller-")


def test_frozen_debtor_cells_never_collide_with_fixed_debtor_cells():
    """Same creditor theta, different opponent: policy_hash differs, so the
    cache keys can never coincide; config_hash (the Q2 family tag) is shared."""
    theta = prior_theta()
    frozen = frozen_debtor_from_theta(BR_LIKE_DEBTOR_THETA)
    fixed = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
    )
    against_frozen = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
        frozen_debtor=frozen,
    )
    assert against_frozen.debtor_logits == frozen.logits_as_lists()
    assert against_frozen.policy_hash != fixed.policy_hash
    assert against_frozen.config_hash == fixed.config_hash


def test_identical_debtor_parameters_share_the_cache_key():
    """The separation is parametric, not nominal: freezing the debtor at the
    fixed-debtor-v2 pre-image IS the fixed debtor, and sharing its records is
    correct rather than a collision."""
    theta = prior_theta()
    frozen_at_incumbent = frozen_debtor_from_theta(fixed_debtor_v2_theta())
    fixed = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
    )
    same = _candidate_setup(
        theta=theta,
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
        frozen_debtor=frozen_at_incumbent,
    )
    assert same.policy_hash == fixed.policy_hash


def test_batched_default_path_scores_and_records_are_byte_identical(
    tmp_path, weights_path
):
    """End-to-end regression: evaluate_policies_batched with the parameter
    absent and with frozen_debtor=None produces identical results and lands
    records on identical cache paths."""
    train = load_scenarios("train")
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=train,
        rng_seed=20260730,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights = load_weights(weights_path)
    theta = prior_theta()

    def run(cache_dir: Path, **kwargs):
        backend = MockWaveBackend(
            creditor_client=MockClient(), debtor_client=MockClient()
        )
        cache = NegotiationCache(cache_dir)
        results = evaluate_policies_batched(
            thetas=[theta],
            tier="screen",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=_orch_base(),
            backend=backend,
            **kwargs,
        )
        files = sorted(
            p.relative_to(cache_dir) for p in cache_dir.rglob("*.json")
        )
        return results[0], files

    legacy, legacy_files = run(tmp_path / "cache_legacy")
    none_, none_files = run(tmp_path / "cache_none", frozen_debtor=None)
    assert legacy.mean_creditor_reward == none_.mean_creditor_reward
    assert legacy.per_cell_rewards == none_.per_cell_rewards
    assert legacy.policy_hash == none_.policy_hash
    assert legacy.config_hash == none_.config_hash
    assert legacy_files == none_files
    # Byte-identical record content, not just identical paths.
    for rel in legacy_files:
        assert (tmp_path / "cache_legacy" / rel).read_bytes() == (
            tmp_path / "cache_none" / rel
        ).read_bytes()


def test_batched_frozen_debtor_uses_the_nc_ledger_prefix(tmp_path, weights_path):
    """The frozen-debtor path bills under "nc-" so NashConv spend is separable
    in the cost ledger, mirroring Step 2's "br-"; the default stays "bo-"."""
    from negotiation.cost import CostLogger

    train = load_scenarios("train")
    plan = build_tier_plan(
        debtor_type="staller",
        train_pool=train,
        rng_seed=20260730,
        n_screen_scenarios=2,
        n_confirm_scenarios=3,
        screen_seeds=(1,),
        confirm_seeds=(1, 2),
    )
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights = load_weights(weights_path)
    frozen = frozen_debtor_from_theta(BR_LIKE_DEBTOR_THETA)

    def run(name: str, **kwargs) -> set[str]:
        ledger = tmp_path / f"{name}_ledger.jsonl"
        logger = CostLogger(
            ledger_path=ledger, totals_path=tmp_path / f"{name}_totals.json"
        )
        backend = MockWaveBackend(
            creditor_client=MockClient(),
            debtor_client=MockClient(),
            cost_logger=logger,
        )
        evaluate_policies_batched(
            thetas=[prior_theta()],
            tier="screen",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=NegotiationCache(tmp_path / f"{name}_cache"),
            orch_config_base=_orch_base(),
            backend=backend,
            **kwargs,
        )
        return {
            json.loads(line)["negotiation_id"]
            for line in ledger.read_text().splitlines()
            if line.strip()
        }

    default_ids = run("default")
    frozen_ids = run("frozen", frozen_debtor=frozen)
    assert default_ids and all(i.startswith("bo-") for i in default_ids)
    assert frozen_ids and all(i.startswith("nc-") for i in frozen_ids)


# ---------------------------------------------------------------------------
# End-to-end mock runs
# ---------------------------------------------------------------------------

def _report_of(tmp_path: Path) -> dict:
    reports = sorted(tmp_path.glob("nashconv_*_report.json"))
    assert len(reports) == 1
    return json.loads(reports[0].read_text())


def test_mock_run_completes_end_to_end_at_zero_cost(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    report = _report_of(tmp_path)
    assert report["step"] == "nashconv_creditor_br"
    assert report["mode"] == "mock"
    assert report["tuned_side"] == "creditor"
    assert report["n_search_dimensions"] == N_CREDITOR_PARAMS
    assert report["debtor_type"] == "staller"
    # The winner is a confirm-tier creditor theta in the Step 1 box.
    assert len(report["confirm"]["winner_theta"]) == N_CREDITOR_PARAMS
    assert report["confirm"]["winner_score"] == max(report["confirm"]["scores"])
    # The frozen opponent is fully pinned: label, source, hash and theta.
    fd = report["frozen_debtor"]
    assert fd["label"] == "br_s1"
    assert fd["report_path"] == str(br_report)
    assert fd["theta"] == BR_LIKE_DEBTOR_THETA
    frozen = load_frozen_debtor(br_report)
    assert fd["policy_hash"] == frozen_debtor_policy_hash(
        frozen, OrchestrationConfig(max_rounds=8).fragment_set_version
    )
    assert fd["best_responded_to_tag"] == "step1_staller_20260805_real"
    # The quantity statement, per Amendment 3: the driver records the search
    # and the analysis layer computes the gain.
    nc = report["nashconv"]
    assert nc["quantity_fed"] == "delta_c(P1)"
    assert "Amendment 3" in nc["authority"]
    assert "analysis layer" in nc["computed_here"]
    assert nc["br_creditor_reward"] == report["confirm"]["winner_score"]
    # Zero cost, and the records went to the new cache family.
    assert report["measured"]["total_cost_usd"] == 0.0
    assert (tmp_path / "nashconv_cache").is_dir()
    # The sidecar pins the opponent for any later resume.
    sidecar = json.loads(
        (tmp_path / "nashconv_staller_7_mock_frozen_debtor.json").read_text()
    )
    assert sidecar["frozen_debtor_policy_hash"] == fd["policy_hash"]


def test_default_tag_names_the_run_mode_and_seed(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    assert (tmp_path / "nashconv_staller_7_mock_report.json").exists()


def test_mock_run_refuses_to_overwrite_a_checkpoint_without_resume(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    assert driver.main(_args(tmp_path, patched_weights, br_report, br_manifest)) == 0
    capsys.readouterr()
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 2
    assert "Pass --resume" in capsys.readouterr().out


def test_mock_run_resumes_from_its_checkpoint_without_regenerating(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    assert driver.main(_args(tmp_path, patched_weights, br_report, br_manifest)) == 0
    first = _report_of(tmp_path)
    rc = driver.main(
        _args(tmp_path, patched_weights, br_report, br_manifest, **{"--resume": ""})
    )
    assert rc == 0
    second = _report_of(tmp_path)
    assert second["confirm"]["winner_theta"] == first["confirm"]["winner_theta"]
    # Everything the resumed run needed was already cached.
    assert second["measured"]["cache_hits"] == second["measured"]["cells_requested"]


def test_resume_refuses_a_different_frozen_debtor(
    driver, tmp_path, patched_weights, br_report, br_manifest, step1_report, capsys
):
    """The sidecar guard: a paid evaluation history may never silently mix
    scores against two different opponents."""
    assert driver.main(_args(tmp_path, patched_weights, br_report, br_manifest)) == 0
    other_theta = [t * -0.5 for t in BR_LIKE_DEBTOR_THETA]
    other = tmp_path / "other_frozen_debtor.json"
    other.write_text(
        json.dumps(
            _step2_report_dict(
                winner_theta=other_theta,
                frozen_creditor_report=str(step1_report),
            )
        )
    )
    other_manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=other,
        designated=step1_report,
    )
    capsys.readouterr()
    rc = driver.main(
        _args(tmp_path, patched_weights, other, other_manifest, **{"--resume": ""})
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "two different opponents" in out


def test_resume_without_a_sidecar_is_refused(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    assert driver.main(_args(tmp_path, patched_weights, br_report, br_manifest)) == 0
    (tmp_path / "nashconv_staller_7_mock_frozen_debtor.json").unlink()
    capsys.readouterr()
    rc = driver.main(
        _args(tmp_path, patched_weights, br_report, br_manifest, **{"--resume": ""})
    )
    assert rc == 2
    assert "cannot be confirmed" in capsys.readouterr().out


def test_a_nashconv_report_never_enters_the_phase_a_analysis_census(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    """The real NashConv reports will land in results/ next to the tuning
    corpus and match the analysis loader's `*_real_report.json` glob while
    carrying a bo_config and a 14-dimensional confirm winner. The loader must
    skip them (corpus path) and refuse them by name (single-file path), never
    classify them as Step 1 BO runs."""
    from negotiation.analysis import load_run_report, load_run_reports

    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    produced = tmp_path / "nashconv_staller_7_mock_report.json"
    # Rename into the real-report glob shape the results/ directory would see.
    corpus_dir = tmp_path / "fake_results"
    corpus_dir.mkdir()
    target = corpus_dir / "nashconv_staller_7_real_report.json"
    target.write_text(produced.read_text())
    assert load_run_reports(corpus_dir) == []
    with pytest.raises(ValueError, match="no handler"):
        load_run_report(target)


def test_checkpoint_dimension_guard_refuses_a_twenty_dim_checkpoint(
    driver, tmp_path
):
    checkpoint = tmp_path / "nashconv_staller_7_mock_bo_state.json"
    checkpoint.write_text(
        json.dumps({"thetas": [[0.0] * N_DEBTOR_PARAMS], "pending_batch": []})
    )
    with pytest.raises(SystemExit, match="creditor search space"):
        driver.assert_checkpoint_is_creditor_dimensional(checkpoint)


def test_the_run_searches_a_different_objective_than_the_fixed_debtor_run(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    """Sanity: the frozen opponent actually reaches the negotiations. The
    same driver arguments against a frozen debtor at the fixed-v2 pre-image
    reproduce the fixed-debtor policy hash; against the br-like debtor the
    cached records carry a different policy hash for evaluation 0."""
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    frozen = frozen_debtor_from_theta(BR_LIKE_DEBTOR_THETA)
    against_frozen = _candidate_setup(
        theta=prior_theta(),
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
        frozen_debtor=frozen,
    )
    fixed = _candidate_setup(
        theta=prior_theta(),
        orch_config_base=_orch_base(),
        examiner_model_id="mock",
        is_mock=True,
    )
    cache_root = tmp_path / "nashconv_cache"
    hashes = {p.parent.parent.name for p in cache_root.rglob("*.json")}
    del hashes  # layout is cache-internal; assert via the cache API instead
    cache = NegotiationCache(cache_root)
    plan_cells_scenario = _report_of(tmp_path)["tier_plan"]["screen_scenario_ids"][0]
    assert cache.exists(
        against_frozen.config_hash,
        against_frozen.policy_hash,
        plan_cells_scenario,
        1,
    )
    assert not cache.exists(
        fixed.config_hash, fixed.policy_hash, plan_cells_scenario, 1
    )


# ---------------------------------------------------------------------------
# The option (b) incumbent baseline (2026-08-22 DESIGN ANSWER)
# ---------------------------------------------------------------------------

def test_select_tuned_winner_is_the_step2_drivers_own(driver):
    """The never-selectable rule is the Step 2 driver's function by import,
    not a copy that could drift."""
    s2 = sys.modules["_step2_driver_shared"]
    assert driver.select_tuned_winner is s2.select_tuned_winner


def test_incumbent_refused_without_a_designated_creditor_in_the_manifest(
    driver, tmp_path, patched_weights, br_report, capsys
):
    manifest = _manifest_for(
        tmp_path, condition="staller", label="br_s1", report=br_report
    )
    rc = driver.main(_args(tmp_path, patched_weights, br_report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "designated_frozen_creditor" in out


def test_incumbent_refused_when_the_debtor_responded_to_a_non_designated_creditor(
    driver, tmp_path, patched_weights, br_report, step1_report, capsys
):
    """A frozen debtor tuned against a creditor other than the manifest's
    designated one would put the wrong subtrahend under delta_c(P1)."""
    other_step1 = tmp_path / "step1_other.json"
    other_step1.write_text(json.dumps(_step1_report_dict()))
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=br_report,
        designated=other_step1,
    )
    rc = driver.main(_args(tmp_path, patched_weights, br_report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "designates" in out and "wrong subtrahend" in out


def test_incumbent_refused_on_a_theta_mismatch_with_the_step2_record(
    driver, tmp_path, patched_weights, step1_report, capsys
):
    """If the Step 1 report on disk no longer designates the theta the Step 2
    report froze, the incumbent row would measure the wrong policy."""
    drifted = [v * 0.5 for v in _incumbent_theta()]
    report = tmp_path / "step2_drifted.json"
    report.write_text(
        json.dumps(
            _step2_report_dict(
                frozen_creditor_report=str(step1_report),
                frozen_creditor_theta=drifted,
            )
        )
    )
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=report,
        designated=step1_report,
    )
    rc = driver.main(_args(tmp_path, patched_weights, report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "does NOT equal" in out


def test_incumbent_refused_when_the_step2_report_names_no_frozen_creditor(
    driver, tmp_path, patched_weights, step1_report, capsys
):
    data = _step2_report_dict(frozen_creditor_report=str(step1_report))
    del data["frozen_creditor"]
    report = tmp_path / "step2_no_frozen_creditor.json"
    report.write_text(json.dumps(data))
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=report,
        designated=step1_report,
    )
    rc = driver.main(_args(tmp_path, patched_weights, report, manifest))
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "cannot be identified" in out


def test_incumbent_enters_the_confirm_stage_only_and_never_wins(
    driver, tmp_path, patched_weights, br_report, br_manifest, step1_report
):
    """The DESIGN ANSWER's placement, end to end: the incumbent's cells are
    exactly the confirm block (never a screen cell), it is confirmed alongside
    the finalists, and the designated winner is a tuned finalist."""
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    report = _report_of(tmp_path)
    inc = report["incumbent_creditor"]
    assert inc is not None
    assert inc["role"] == "incumbent_baseline_never_selectable_as_winner"
    assert inc["theta"] == _incumbent_theta()
    assert inc["source_report"] == str(step1_report)
    assert inc["tier"] == "confirm"
    assert inc["confirmed_alongside_finalists"] is True
    # Its cells are the full confirm block: 3 scenarios x 2 seeds in the tiny
    # config, and nothing else.
    plan = report["tier_plan"]
    confirm_cells = {
        (sid, seed)
        for sid in plan["confirm_scenario_ids"]
        for seed in plan["confirm_seeds"]
    }
    inc_cells = {(sid, seed) for sid, seed in inc["per_cell_ids"]}
    assert inc_cells == confirm_cells
    assert inc["n_cells"] == plan["confirm_cells"]
    # Confirm-only in the cache too: the incumbent's policy hash holds records
    # for confirm cells and for no screen-only cell.
    frozen = load_frozen_debtor(br_report)
    setup = _candidate_setup(
        theta=_incumbent_theta(),
        orch_config_base=OrchestrationConfig(max_rounds=8),
        examiner_model_id="mock",
        is_mock=True,
        frozen_debtor=frozen,
    )
    cache = NegotiationCache(tmp_path / "nashconv_cache")
    screen_only = [
        (sid, seed)
        for sid in plan["screen_scenario_ids"]
        for seed in plan["screen_seeds"]
        if (sid, seed) not in confirm_cells
    ]
    for sid, seed in inc["per_cell_ids"]:
        assert cache.exists(setup.config_hash, setup.policy_hash, sid, seed)
    for sid, seed in screen_only:
        assert not cache.exists(setup.config_hash, setup.policy_hash, sid, seed)
    # Never the winner, never in the finalist ranking.
    confirm = report["confirm"]
    assert confirm["winner_is_tuned_finalist"] is True
    assert confirm["n_candidates_confirmed"] == confirm["n_tuned_finalists"] + 1
    assert confirm["incumbent_confirmed"] is True
    assert confirm["winner_index"] < confirm["n_tuned_finalists"]
    assert len(confirm["scores"]) == confirm["n_tuned_finalists"]
    finalists = [list(t) for t in report["search"]["finalists"]]
    assert _incumbent_theta() not in finalists
    # Budget arithmetic and banner counted the row.
    budget = report["budget_forecast"]
    assert budget["incumbent_baseline_negotiations"] == plan["confirm_cells"]
    assert budget["incumbent_baseline_tier"] == "confirm"
    assert budget["total_negotiations"] == (
        budget["screen_negotiations"]
        + budget["confirm_negotiations"]
        + budget["incumbent_baseline_negotiations"]
    )


def test_delta_c_p1_is_the_matched_cell_within_run_difference(
    driver, tmp_path, patched_weights, br_report, br_manifest
):
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    report = _report_of(tmp_path)
    delta = report["nashconv"]["delta_c_p1"]
    assert delta is not None
    inc = report["incumbent_creditor"]
    n_confirm = report["tier_plan"]["confirm_cells"]
    assert delta["n_shared_cells"] == n_confirm  # no violations in mock
    assert delta["winner_minus_incumbent"] == pytest.approx(
        delta["mean_winner_on_shared"] - delta["mean_incumbent_on_shared"]
    )
    assert delta["mean_incumbent_on_shared"] == pytest.approx(
        inc["mean_creditor_reward"]
    )
    assert delta["n_dropped_winner_only"] == 0
    assert delta["n_dropped_incumbent_only"] == 0
    assert "paired_gap" in delta["computed_rule"]
    assert "2026-08-22 DESIGN ANSWER" in delta["statement"]
    assert "MATCHED-CELL WITHIN-RUN" in delta["statement"]
    # The shared cells are the confirm block, cell for cell.
    assert sorted(map(tuple, delta["shared_cell_ids"])) == sorted(
        map(tuple, inc["per_cell_ids"])
    )
    assert report["confirm"]["incumbent_score"] == pytest.approx(
        inc["mean_creditor_reward"]
    )


def test_finalists_and_winner_are_invariant_to_the_baseline_row(
    driver, tmp_path, patched_weights
):
    """The DESIGN ANSWER's non-perturbation requirement: with and without the
    incumbent row, the finalists, their confirm scores and the winner are
    identical."""
    reports = {}
    for name, extra in (
        ("with", {}),
        ("without", {"--no-incumbent-baseline": ""}),
    ):
        run_dir = tmp_path / name
        run_dir.mkdir()
        step1 = _write_step1_report(run_dir)
        br = run_dir / "step2_frozen_debtor.json"
        br.write_text(
            json.dumps(_step2_report_dict(frozen_creditor_report=str(step1)))
        )
        manifest = _manifest_for(
            run_dir,
            condition="staller",
            label="br_s1",
            report=br,
            designated=step1,
        )
        rc = driver.main(_args(run_dir, patched_weights, br, manifest, **extra))
        assert rc == 0
        reports[name] = _report_of(run_dir)
    with_, without = reports["with"], reports["without"]
    assert with_["search"]["finalists"] == without["search"]["finalists"]
    assert with_["confirm"]["scores"] == without["confirm"]["scores"]
    assert with_["confirm"]["winner_index"] == without["confirm"]["winner_index"]
    assert with_["confirm"]["winner_theta"] == without["confirm"]["winner_theta"]
    assert with_["confirm"]["winner_score"] == without["confirm"]["winner_score"]
    # The without-run carries no incumbent artefacts and the smaller budget.
    assert without["incumbent_creditor"] is None
    assert without["nashconv"]["delta_c_p1"] is None
    assert without["confirm"]["incumbent_confirmed"] is False
    assert without["budget_forecast"]["incumbent_baseline_negotiations"] == 0
    assert with_["budget_forecast"]["incumbent_baseline_negotiations"] > 0
    assert with_["budget_forecast"]["total_negotiations"] == (
        without["budget_forecast"]["total_negotiations"]
        + with_["budget_forecast"]["incumbent_baseline_negotiations"]
    )


def test_winner_minus_incumbent_gap_mirrors_the_block_c_paired_gap(driver):
    """The DESIGN ANSWER pins the construction to run_test_evaluation's
    paired_gap; this holds the two implementations to the same arithmetic on
    the creditor side (paired_gap's creditor_gap is fixed-minus-br, so with
    the incumbent as the fixed row it is minus winner_minus_incumbent)."""
    import importlib.util as _ilu

    spec = _ilu.spec_from_file_location(
        "run_test_evaluation_for_gap", _REPO / "scripts" / "run_test_evaluation.py"
    )
    test_eval = _ilu.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_test_evaluation_for_gap"] = test_eval
    spec.loader.exec_module(test_eval)

    class Row:
        def __init__(self, ids, rewards):
            self.per_cell_ids = ids
            self.per_cell_creditor_rewards = list(rewards)
            self.per_cell_rewards = list(rewards)
            self.per_cell_debtor_utilities = [0.0] * len(rewards)

    # Deliberately non-identical surviving sets: one cell each side dropped.
    winner = Row(
        [("s1", 1), ("s1", 2), ("s2", 1), ("s3", 1)], [0.9, 0.8, 0.7, 0.6]
    )
    incumbent = Row(
        [("s1", 1), ("s1", 2), ("s2", 1), ("s4", 1)], [0.5, 0.6, 0.9, 0.1]
    )
    gap = driver.winner_minus_incumbent_gap(winner, incumbent)
    pg = test_eval.paired_gap(incumbent, winner)  # fixed row = incumbent
    assert gap["n_shared_cells"] == pg["n_paired_cells"] == 3
    assert gap["winner_minus_incumbent"] == pytest.approx(-pg["creditor_gap"])
    assert gap["mean_winner_on_shared"] == pytest.approx(
        pg["mean_creditor_vs_br"]
    )
    assert gap["mean_incumbent_on_shared"] == pytest.approx(
        pg["mean_creditor_vs_fixed"]
    )
    assert sorted(map(tuple, gap["shared_cell_ids"])) == sorted(
        map(tuple, pg["paired_cell_ids"])
    )
    assert gap["n_dropped_winner_only"] == 1
    assert gap["n_dropped_incumbent_only"] == 1
    with pytest.raises(RuntimeError, match="share no surviving"):
        driver.winner_minus_incumbent_gap(
            Row([("s1", 1)], [0.5]), Row([("s2", 1)], [0.5])
        )


def test_resume_refuses_a_different_incumbent(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    """The sidecar pins the incumbent too: resuming under a different
    pi_c_star would silently change the subtrahend of delta_c(P1)."""
    assert driver.main(_args(tmp_path, patched_weights, br_report, br_manifest)) == 0
    other_theta = [v * -0.5 for v in _incumbent_theta()]
    other_step1 = tmp_path / "step1_other_incumbent.json"
    other_step1.write_text(
        json.dumps(_step1_report_dict(winner_theta=other_theta))
    )
    # The same frozen debtor (same winner theta, same policy hash) now claims
    # to have best-responded to a different creditor.
    other_br = tmp_path / "step2_other_incumbent.json"
    other_br.write_text(
        json.dumps(
            _step2_report_dict(
                frozen_creditor_report=str(other_step1),
                frozen_creditor_theta=other_theta,
            )
        )
    )
    manifest = _manifest_for(
        tmp_path,
        condition="staller",
        label="br_s1",
        report=other_br,
        designated=other_step1,
    )
    capsys.readouterr()
    rc = driver.main(
        _args(tmp_path, patched_weights, other_br, manifest, **{"--resume": ""})
    )
    assert rc == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "different incumbent" in out


def test_the_banner_names_the_incumbent_and_counts_its_row(
    driver, tmp_path, patched_weights, br_report, br_manifest, capsys
):
    rc = driver.main(_args(tmp_path, patched_weights, br_report, br_manifest))
    assert rc == 0
    out = capsys.readouterr().out
    assert "incumbent pi_c*" in out
    assert "NEVER selectable (2026-08-22 DESIGN ANSWER, OPTION (b))" in out
    assert "incumbent baseline =" in out
    assert "confirm baseline (incumbent pi_c*)" in out
