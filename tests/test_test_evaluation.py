"""Tests for the final test-set evaluation runner (scripts/run_test_evaluation.py).

Mock mode only, zero tokens, zero cost. The --real path is gated behind
--i-understand-this-spends-money and an API key, and its refusals are asserted
rather than exercised.

The sealed split is the thing under test as much as the grid is. Every test
that touches test data goes through the runner's own unlock path with a
temporary ledger in tmp_path, so the tests exercise the ledger mechanism
without writing to results/test_set_ledger.md. Two safety nets, not one: the
mock invocations pass --ledger-path explicitly, and an autouse fixture
redirects the runner's REAL_LEDGER_PATH into tmp_path as well, so even a test
that forgets (or a future refusal that stops firing) cannot append a line to
the pre-registered appendix. The in-process unlock latch is reset between
tests; the ledger latch is per-file and each test has its own tmp ledger.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest


_REPO = Path(__file__).resolve().parents[1]


def _load_driver():
    """Import the runner by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_test_evaluation", _REPO / "scripts" / "run_test_evaluation.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_test_evaluation"] = module
    spec.loader.exec_module(module)
    return module


_DRIVER = _load_driver()

#: The environment every manifest report must record and match (the F6
#: cross-check). Read off the runner and the weights file rather than retyped,
#: so a legitimate environment change moves the fixtures with it.
ENV_MODEL = _DRIVER.NEGOTIATOR_MODEL
ENV_ROUND_CAP = _DRIVER.ROUND_CAP
ENV_DEBTOR_POLICY = _DRIVER.FIXED_DEBTOR_V2_VERSION


def _weights_version() -> str:
    from negotiation.config import load_weights

    return load_weights(_REPO / "config" / "weights.json").weights_version


ENV_WEIGHTS_VERSION = _weights_version()


def _environment_block() -> dict:
    return {
        "negotiator_model": ENV_MODEL,
        "examiner_model": "gemini-2.5-flash",
        "round_cap": ENV_ROUND_CAP,
        "debtor_policy_version": ENV_DEBTOR_POLICY,
        "weights_version": ENV_WEIGHTS_VERSION,
    }


@pytest.fixture(scope="module")
def driver():
    return _DRIVER


@pytest.fixture(autouse=True)
def _reset_unlock_latch(driver):
    """One unlock per process is the production rule; one per test here."""
    driver._UNLOCK_COUNT = 0
    yield
    driver._UNLOCK_COUNT = 0
    os.environ.pop("UNLOCK_TEST_SET", None)


@pytest.fixture(autouse=True)
def _no_credentials_reach_a_real_backend(monkeypatch):
    """No test in this module may ever reach a paid API call. Autouse.

    Written after it happened. While verifying that the real-mode refusals
    fail against pre-fix code, one guard was reverted in a scratch copy and the
    real-mode test it protects ran to completion: it unlocked the sealed split
    for real and submitted four live batches before it was killed, about 0.51
    USD of unbudgeted spend. Every real-mode test here asserts a refusal that
    fires before any client is constructed, so neutralising the credentials
    changes nothing any of them assert; what it changes is the consequence of a
    refusal that stops firing. With no usable key the run dies on SystemExit
    inside the driver's own credential check instead of spending money.

    python-dotenv does not override an existing variable, so these survive the
    runner's own `load_dotenv(.env)` call.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key-tests-must-never-spend")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "")
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    yield


@pytest.fixture(autouse=True)
def _never_write_the_real_appendix(driver, tmp_path, monkeypatch):
    """No test may append to results/test_set_ledger.md, ever.

    The runner refuses --ledger-path in real mode, so the real-mode tests have
    to run against the default ledger path. Redirecting the module constant
    keeps them honest (the resolution, the latch and the append all still run)
    while making it impossible for a test to touch the pre-registered appendix.
    """
    monkeypatch.setattr(driver, "REAL_LEDGER_PATH", tmp_path / "default_ledger.md")
    yield


# ---------------------------------------------------------------------------
# Report and manifest fixtures
# ---------------------------------------------------------------------------

def _creditor_theta(offset: float = 0.0) -> list[float]:
    from negotiation.encoding import clip_to_box, prior_theta

    return clip_to_box([v + offset for v in prior_theta()])


def _bo_report(path: Path, *, condition: str, theta: list[float], tag: str) -> Path:
    path.write_text(
        json.dumps(
            {
                "tag": tag,
                "mode": "real",
                "run_id": f"{tag}-1",
                "debtor_type": condition,
                "rng_seed": 20260804,
                **_environment_block(),
                "bo_config": {"sobol_seed": 101, "n_total_evaluations": 30},
                "confirm": {
                    "scores": [0.5, 0.9],
                    "winner_index": 1,
                    "winner_theta": theta,
                    "winner_score": 0.9,
                },
            }
        )
    )
    return path


def _baseline_report(path: Path, *, condition: str, theta: list[float], tag: str) -> Path:
    path.write_text(
        json.dumps(
            {
                "tag": tag,
                "mode": "real",
                "run_id": f"{tag}-1",
                "debtor_type": condition,
                **_environment_block(),
                "optimiser_config": {"optimiser": "cmaes", "sigma0": 0.4},
                "confirm": {
                    "scores": [0.4],
                    "winner_index": 0,
                    "winner_theta": theta,
                    "winner_score": 0.4,
                },
            }
        )
    )
    return path


def _step2_report(
    path: Path,
    *,
    condition: str,
    theta: list[float],
    frozen: Path,
    tag: str,
    winner_score: float = 0.2,
) -> Path:
    env = _environment_block()
    # The Step 2 driver writes the debtor policy tag under a different key;
    # the manifest loader accepts either, and the fixture mirrors the driver.
    env["debtor_policy_version_tag"] = env.pop("debtor_policy_version")
    path.write_text(
        json.dumps(
            {
                "tag": tag,
                "mode": "real",
                "run_id": f"{tag}-1",
                "step": "step2_best_response",
                "condition": condition,
                "debtor_type": condition,
                "warm_start": "uniform",
                **env,
                "frozen_creditor": {"report_path": str(frozen)},
                "confirm": {
                    "scores": [winner_score],
                    "winner_index": 0,
                    "winner_theta": theta,
                    "winner_score": winner_score,
                },
            }
        )
    )
    return path


@pytest.fixture()
def grid(tmp_path) -> dict:
    """A complete, valid two-condition manifest with its source reports."""
    from negotiation.debtor_encoding import clip_to_box as debtor_clip
    from negotiation.debtor_encoding import uniform_theta

    reports = tmp_path / "reports"
    reports.mkdir()
    st_bo = _bo_report(
        reports / "s_bo.json",
        condition="staller",
        theta=_creditor_theta(0.0),
        tag="step1_staller_bo",
    )
    st_cma = _baseline_report(
        reports / "s_cma.json",
        condition="staller",
        theta=_creditor_theta(0.3),
        tag="baseline_cmaes_staller",
    )
    di_bo = _bo_report(
        reports / "d_bo.json",
        condition="distressed",
        theta=_creditor_theta(-0.3),
        tag="step1_distressed_bo",
    )
    st_br = _step2_report(
        reports / "s_br.json",
        condition="staller",
        theta=uniform_theta(),
        frozen=st_bo,
        tag="step2_staller",
    )
    di_br = _step2_report(
        reports / "d_br.json",
        condition="distressed",
        theta=debtor_clip([v + 0.2 for v in uniform_theta()]),
        frozen=di_bo,
        tag="step2_distressed",
    )
    manifest = {
        "conditions": {
            "staller": {
                "policies": [
                    {"label": "s-bo-r1", "arm": "bo", "report": str(st_bo)},
                    {"label": "s-cma-r1", "arm": "cmaes", "report": str(st_cma)},
                ],
                "designated_frozen_creditor": str(st_bo),
                "br_debtors": [{"label": "s-br-r1", "report": str(st_br)}],
            },
            "distressed": {
                "policies": [{"label": "d-bo-r1", "arm": "bo", "report": str(di_bo)}],
                "designated_frozen_creditor": str(di_bo),
                "br_debtors": [{"label": "d-br-r1", "report": str(di_br)}],
            },
        }
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    return {
        "manifest_path": manifest_path,
        "manifest": manifest,
        "reports": reports,
        "st_bo": st_bo,
        "st_cma": st_cma,
        "di_bo": di_bo,
        "st_br": st_br,
        "di_br": di_br,
    }


def _write_manifest(tmp_path: Path, data: dict, name: str = "manifest.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data))
    return path


def _run(driver, grid, tmp_path, *extra: str) -> int:
    argv = [
        "--manifest",
        str(grid["manifest_path"]),
        "--out-dir",
        str(tmp_path / "out"),
        "--ledger-path",
        str(tmp_path / "ledger.md"),
        "--max-scenarios-per-condition",
        "2",
        "--seeds",
        "1",
        *extra,
    ]
    return driver.main(argv)


def _run_real(driver, grid, tmp_path, *extra: str) -> int:
    """A real-mode invocation. No --ledger-path: real mode refuses it.

    The default ledger is redirected into tmp_path by the autouse fixture, so
    an unexpected unlock lands there and is asserted against, never in the
    pre-registered appendix.
    """
    argv = [
        "--manifest",
        str(grid["manifest_path"]),
        "--out-dir",
        str(tmp_path / "out"),
        "--real",
        "--seeds",
        "1",
        *extra,
    ]
    return driver.main(argv)


def _default_ledger(tmp_path: Path) -> Path:
    return tmp_path / "default_ledger.md"


def _assert_sealed(driver, tmp_path):
    """Nothing was unlocked: no ledger anywhere, no in-process unlock."""
    assert not (tmp_path / "ledger.md").exists()
    assert not _default_ledger(tmp_path).exists()
    assert driver._UNLOCK_COUNT == 0


# ---------------------------------------------------------------------------
# 1. Manifest validation: refusals, all before any unlock
# ---------------------------------------------------------------------------

def test_manifest_accepts_a_complete_grid(driver, grid):
    manifest = driver.load_manifest(grid["manifest_path"])
    assert set(manifest.conditions) == {"staller", "distressed"}
    staller = manifest.conditions["staller"]
    assert [p.label for p in staller.policies] == ["s-bo-r1", "s-cma-r1"]
    assert [p.label for p in staller.bo_policies] == ["s-bo-r1"]
    assert staller.designated.label == "s-bo-r1"
    assert len(staller.frozen.theta) == 14


def test_manifest_refuses_a_missing_report_path(driver, tmp_path, grid):
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["policies"][0]["report"] = str(tmp_path / "nope.json")
    path = _write_manifest(tmp_path, data, "bad_path.json")
    with pytest.raises(driver.ManifestError, match="no such report file"):
        driver.load_manifest(path)


def test_manifest_refuses_a_designated_creditor_outside_block_a(driver, tmp_path, grid):
    """The vs-fixed side of block C must be a block A cell, or it is paid twice."""
    other = _bo_report(
        grid["reports"] / "s_bo_other.json",
        condition="staller",
        theta=_creditor_theta(0.5),
        tag="step1_staller_bo_other",
    )
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["designated_frozen_creditor"] = str(other)
    path = _write_manifest(tmp_path, data, "designated_outside.json")
    with pytest.raises(driver.ManifestError, match="not among that condition's policies"):
        driver.load_manifest(path)


def test_manifest_refuses_a_baseline_arm_as_the_designated_creditor(
    driver, tmp_path, grid
):
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["designated_frozen_creditor"] = str(grid["st_cma"])
    data["conditions"]["staller"]["br_debtors"][0] = {
        "label": "s-br-r1",
        "report": str(
            _step2_report(
                grid["reports"] / "s_br_cma.json",
                condition="staller",
                theta=[0.0] * 20,
                frozen=grid["st_cma"],
                tag="step2_staller_cma",
            )
        ),
    }
    path = _write_manifest(tmp_path, data, "designated_baseline.json")
    with pytest.raises(driver.ManifestError, match="arm 'cmaes'"):
        driver.load_manifest(path)


def test_manifest_refuses_a_br_debtor_trained_against_another_creditor(
    driver, tmp_path, grid
):
    stray = _step2_report(
        grid["reports"] / "s_br_stray.json",
        condition="staller",
        theta=[0.0] * 20,
        frozen=grid["di_bo"],  # best-responded to the distressed creditor
        tag="step2_staller_stray",
    )
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["br_debtors"] = [
        {"label": "s-br-stray", "report": str(stray)}
    ]
    path = _write_manifest(tmp_path, data, "stray_br.json")
    with pytest.raises(driver.ManifestError, match="designated frozen creditor"):
        driver.load_manifest(path)


def test_manifest_refuses_an_incomplete_condition(driver, tmp_path, grid):
    data = json.loads(grid["manifest_path"].read_text())
    del data["conditions"]["staller"]["br_debtors"]
    path = _write_manifest(tmp_path, data, "no_br.json")
    with pytest.raises(driver.ManifestError, match="br_debtors"):
        driver.load_manifest(path)

    data = json.loads(grid["manifest_path"].read_text())
    del data["conditions"]["distressed"]["designated_frozen_creditor"]
    path = _write_manifest(tmp_path, data, "no_designated.json")
    with pytest.raises(driver.ManifestError, match="designated_frozen_creditor"):
        driver.load_manifest(path)


def test_manifest_refuses_a_mislabelled_arm(driver, tmp_path, grid):
    """Block B is BO-only, so a mislabelled arm silently changes the grid."""
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["policies"][1]["arm"] = "bo"
    path = _write_manifest(tmp_path, data, "bad_arm.json")
    with pytest.raises(driver.ManifestError, match="no bo_config block"):
        driver.load_manifest(path)


def test_manifest_refuses_a_wrong_dimension_or_out_of_box_theta(driver, tmp_path, grid):
    data = json.loads(grid["manifest_path"].read_text())
    _bo_report(
        grid["reports"] / "s_bo_20d.json",
        condition="staller",
        theta=[0.0] * 20,
        tag="step1_staller_20d",
    )
    data["conditions"]["staller"]["policies"][0]["report"] = str(
        grid["reports"] / "s_bo_20d.json"
    )
    path = _write_manifest(tmp_path, data, "wrong_dim.json")
    with pytest.raises(driver.ManifestError, match="14-dimensional"):
        driver.load_manifest(path)

    data = json.loads(grid["manifest_path"].read_text())
    _bo_report(
        grid["reports"] / "s_bo_escaped.json",
        condition="staller",
        theta=[9.0] * 14,
        tag="step1_staller_escaped",
    )
    data["conditions"]["staller"]["policies"][0]["report"] = str(
        grid["reports"] / "s_bo_escaped.json"
    )
    path = _write_manifest(tmp_path, data, "escaped.json")
    with pytest.raises(driver.ManifestError, match="escapes the design box"):
        driver.load_manifest(path)


def test_manifest_refuses_a_report_with_no_mode(driver, tmp_path, grid):
    data = json.loads(grid["st_bo"].read_text())
    del data["mode"]
    (grid["reports"] / "s_bo_modeless.json").write_text(json.dumps(data))
    manifest = json.loads(grid["manifest_path"].read_text())
    manifest["conditions"]["staller"]["policies"][0]["report"] = str(
        grid["reports"] / "s_bo_modeless.json"
    )
    manifest["conditions"]["staller"]["designated_frozen_creditor"] = str(
        grid["reports"] / "s_bo_modeless.json"
    )
    path = _write_manifest(tmp_path, manifest, "modeless.json")
    with pytest.raises(driver.ManifestError, match='no "mode" field'):
        driver.load_manifest(path)


def test_manifest_refuses_a_creditor_report_with_no_condition_field(
    driver, tmp_path, grid
):
    """F13. An absent debtor_type used to pass: `not in (None, condition)`.

    A report that never recorded which condition it was tuned on could be
    filed under either one and scored on the wrong pool, with no complaint.
    """
    data = json.loads(grid["st_bo"].read_text())
    del data["debtor_type"]
    (grid["reports"] / "s_bo_typeless.json").write_text(json.dumps(data))
    manifest = json.loads(grid["manifest_path"].read_text())
    manifest["conditions"]["staller"]["policies"][0]["report"] = str(
        grid["reports"] / "s_bo_typeless.json"
    )
    manifest["conditions"]["staller"]["designated_frozen_creditor"] = str(
        grid["reports"] / "s_bo_typeless.json"
    )
    manifest["conditions"]["staller"]["br_debtors"] = [
        {
            "label": "s-br-typeless",
            "report": str(
                _step2_report(
                    grid["reports"] / "s_br_typeless.json",
                    condition="staller",
                    theta=[0.0] * 20,
                    frozen=grid["reports"] / "s_bo_typeless.json",
                    tag="step2_staller_typeless",
                )
            ),
        }
    ]
    path = _write_manifest(tmp_path, manifest, "typeless.json")
    with pytest.raises(driver.ManifestError, match='records no "debtor_type"'):
        driver.load_manifest(path)


def test_manifest_refuses_a_br_debtor_with_no_condition_field(driver, tmp_path, grid):
    """F13, debtor side: `condition` and `debtor_type` both absent."""
    data = json.loads(grid["st_br"].read_text())
    del data["condition"]
    del data["debtor_type"]
    (grid["reports"] / "s_br_typeless2.json").write_text(json.dumps(data))
    manifest = json.loads(grid["manifest_path"].read_text())
    manifest["conditions"]["staller"]["br_debtors"] = [
        {"label": "s-br-typeless2", "report": str(grid["reports"] / "s_br_typeless2.json")}
    ]
    path = _write_manifest(tmp_path, manifest, "br_typeless.json")
    with pytest.raises(driver.ManifestError, match="records neither"):
        driver.load_manifest(path)


def test_an_invalid_manifest_never_unlocks_the_test_set(driver, tmp_path, grid):
    """The seal is not broken to discover the manifest was wrong."""
    data = json.loads(grid["manifest_path"].read_text())
    del data["conditions"]["staller"]["br_debtors"]
    bad = _write_manifest(tmp_path, data, "incomplete.json")
    ledger = tmp_path / "ledger.md"
    code = driver.main(
        [
            "--manifest",
            str(bad),
            "--out-dir",
            str(tmp_path / "out"),
            "--ledger-path",
            str(ledger),
            "--unlock-test-set",
            "--unlock-reason",
            "would have run",
        ]
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


# ---------------------------------------------------------------------------
# 2. The unlock discipline
# ---------------------------------------------------------------------------

def test_runner_refuses_without_the_unlock_flag(driver, grid, tmp_path):
    code = _run(driver, grid, tmp_path)
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_runner_refuses_an_unlock_without_a_reason(driver, grid, tmp_path):
    code = _run(driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "  ")
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_unlock_requires_the_environment_gate_and_restores_it(driver, tmp_path):
    """splits.py's own mechanism is used, and the env gate does not leak."""
    ledger = tmp_path / "ledger.md"
    os.environ.pop("UNLOCK_TEST_SET", None)
    with driver.test_split_unlock(
        unlock=True, reason="unit test", mode="mock", ledger_path=ledger
    ) as scenarios:
        assert len(scenarios) == 50
        assert all("split" not in row for row in scenarios)
    assert "UNLOCK_TEST_SET" not in os.environ
    assert "unit test" in ledger.read_text()


def test_direct_test_split_load_is_still_sealed(driver, tmp_path):
    """The runner does not weaken splits.py for anyone else."""
    from negotiation.splits import load_scenarios

    os.environ.pop("UNLOCK_TEST_SET", None)
    with pytest.raises(PermissionError):
        load_scenarios("test", unlock_reason="no env gate", ledger_path=tmp_path / "l.md")


def test_second_unlock_in_one_process_is_refused_then_allowed(driver, tmp_path):
    ledger = tmp_path / "ledger.md"
    with driver.test_split_unlock(
        unlock=True, reason="first", mode="mock", ledger_path=ledger
    ):
        pass
    with pytest.raises(driver.TestSetUnlockRefused, match="already records 1 unlock"):
        with driver.test_split_unlock(
            unlock=True, reason="second", mode="mock", ledger_path=ledger
        ):
            pass
    with driver.test_split_unlock(
        unlock=True,
        reason="second",
        mode="mock",
        ledger_path=ledger,
        second_unlock=True,
    ):
        pass
    lines = [ln for ln in ledger.read_text().splitlines() if ln.strip()]
    assert len(lines) == 2
    assert "MOCK REHEARSAL: first" in lines[0]
    assert "MOCK REHEARSAL: SECOND UNLOCK (explicitly authorised): second" in lines[1]


def test_the_single_unlock_latch_is_the_ledger_not_the_report(driver, grid, tmp_path):
    """F1 REGRESSION. A second invocation under a different --tag is refused.

    The pre-fix latch was the report file: `--tag two` writes a different
    report path, so the completed-report check saw nothing and the seal opened
    a second time, silently, with only the ledger (which nobody was reading) to
    show for it. The latch is now the ledger itself, counted under a lock.

    The in-process counter is reset between the two invocations on purpose, so
    that what is under test is the ledger latch and not the process latch.
    """
    ledger = tmp_path / "ledger.md"
    first = _run(
        driver,
        grid,
        tmp_path,
        "--tag",
        "one",
        "--unlock-test-set",
        "--unlock-reason",
        "the single planned unlock",
    )
    assert first == 0
    assert len([ln for ln in ledger.read_text().splitlines() if ln.strip()]) == 1

    driver._UNLOCK_COUNT = 0  # a fresh process would start here
    second = _run(
        driver,
        grid,
        tmp_path,
        "--tag",
        "two",
        "--unlock-test-set",
        "--unlock-reason",
        "sneaking a second one in under a new tag",
    )
    assert second == 2
    lines = [ln for ln in ledger.read_text().splitlines() if ln.strip()]
    assert len(lines) == 1, "the refused second unlock must not append a line"
    assert not (tmp_path / "out" / "two_report.json").exists()


def test_the_ledger_latch_opens_for_an_acknowledged_second_unlock(
    driver, grid, tmp_path
):
    ledger = tmp_path / "ledger.md"
    assert (
        _run(
            driver,
            grid,
            tmp_path,
            "--tag",
            "one",
            "--unlock-test-set",
            "--unlock-reason",
            "first",
        )
        == 0
    )
    driver._UNLOCK_COUNT = 0
    assert (
        _run(
            driver,
            grid,
            tmp_path,
            "--tag",
            "two",
            "--unlock-test-set",
            "--unlock-reason",
            "third seed top-up",
            "--i-understand-this-is-a-second-unlock",
        )
        == 0
    )
    lines = [ln for ln in ledger.read_text().splitlines() if ln.strip()]
    assert len(lines) == 2
    assert "SECOND UNLOCK (explicitly authorised): third seed top-up" in lines[1]


def test_ledger_unlock_counting_ignores_prose(driver, tmp_path):
    """The latch counts splits.py's marker, not every line in the appendix."""
    ledger = tmp_path / "ledger.md"
    ledger.write_text("# Test set ledger\n\nAn appendix heading and a note.\n")
    assert driver.count_ledger_unlocks(ledger) == 0
    with driver.test_split_unlock(
        unlock=True, reason="only one", mode="real", ledger_path=ledger
    ):
        pass
    assert driver.count_ledger_unlocks(ledger) == 1


def test_ledger_lines_are_prefixed_with_the_run_mode(driver, grid, tmp_path):
    """F2 REGRESSION. A rehearsal line must never read as the real unlock."""
    assert (
        _run(
            driver,
            grid,
            tmp_path,
            "--unlock-test-set",
            "--unlock-reason",
            "mock rehearsal of the final evaluation",
        )
        == 0
    )
    line = (tmp_path / "ledger.md").read_text().strip()
    assert "MOCK REHEARSAL: mock rehearsal of the final evaluation" in line
    report = json.loads((tmp_path / "out" / "test_eval_mock_report.json").read_text())
    assert report["unlock"]["ledger_line"].startswith("- ")
    assert "MOCK REHEARSAL:" in report["unlock"]["ledger_line"]


def test_real_mode_refuses_a_redirected_ledger(driver, grid, tmp_path):
    """F2 REGRESSION. The appendix is results/test_set_ledger.md, or nothing."""
    code = driver.main(
        [
            "--manifest",
            str(grid["manifest_path"]),
            "--out-dir",
            str(tmp_path / "out"),
            "--real",
            "--i-understand-this-spends-money",
            "--ledger-path",
            str(tmp_path / "elsewhere.md"),
            "--unlock-test-set",
            "--unlock-reason",
            "would have hidden the unlock",
        ]
    )
    assert code == 2
    assert not (tmp_path / "elsewhere.md").exists()
    _assert_sealed(driver, tmp_path)


def test_completed_report_refuses_a_second_run_without_the_flag(
    driver, grid, tmp_path
):
    report = tmp_path / "out" / "test_eval_mock_report.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"status": "complete", "generated_utc": "then"}))
    code = _run(
        driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "again"
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_an_aborted_report_also_counts_as_a_prior_unlock(driver, grid, tmp_path):
    report = tmp_path / "out" / "test_eval_mock_report.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"status": "aborted", "generated_utc": "then"}))
    code = _run(
        driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "finishing off"
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_completed_report_may_be_rerun_with_the_second_unlock_flag(
    driver, grid, tmp_path
):
    report = tmp_path / "out" / "test_eval_mock_report.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps({"status": "complete", "generated_utc": "then"}))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "third seed top-up",
        "--i-understand-this-is-a-second-unlock",
    )
    assert code == 0
    line = (tmp_path / "ledger.md").read_text()
    assert "SECOND UNLOCK (explicitly authorised): third seed top-up" in line
    written = json.loads(report.read_text())
    assert written["unlock"]["second_unlock"] is True


# ---------------------------------------------------------------------------
# 3. Mock end-to-end over all four blocks
# ---------------------------------------------------------------------------

@pytest.fixture()
def mock_run(driver, grid, tmp_path) -> dict:
    code = _run(
        driver,
        grid,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "mock rehearsal of the final evaluation",
    )
    assert code == 0
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    return {"report": report, "tmp_path": tmp_path}


def test_mock_end_to_end_runs_all_four_blocks(mock_run):
    report = mock_run["report"]
    assert report["status"] == "complete"
    assert report["mode"] == "mock"
    assert set(report["blocks"]) == {"A", "B", "C", "D"}
    # Block A: every policy on its own condition.
    assert [p["label"] for p in report["blocks"]["A"]["staller"]["policies"]] == [
        "s-bo-r1",
        "s-cma-r1",
    ]
    assert [p["label"] for p in report["blocks"]["A"]["distressed"]["policies"]] == [
        "d-bo-r1"
    ]
    # Block B: BO policies of the other condition, and no baseline arms.
    assert [p["label"] for p in report["blocks"]["B"]["staller"]["policies"]] == [
        "d-bo-r1"
    ]
    assert [p["label"] for p in report["blocks"]["B"]["distressed"]["policies"]] == [
        "s-bo-r1"
    ]
    # Block C: the best-response rows plus the shared vs-fixed row.
    kinds = [r["kind"] for r in report["blocks"]["C"]["staller"]["rows"]]
    assert kinds == ["best_response", "fixed"]


def test_mock_end_to_end_reports_means_ids_and_zero_cost(mock_run):
    report = mock_run["report"]
    for cond, block in report["blocks"]["A"].items():
        for row in block["policies"]:
            assert isinstance(row["mean_creditor_reward"], float)
            assert row["per_cell_ids"], f"{cond}/{row['label']} has no cell ids"
            assert len(row["per_cell_ids"]) == len(row["per_cell_creditor_rewards"])
            assert row["n_cells"] == 2  # 2 scenarios x 1 seed
    assert report["measured"]["total_cost_usd"] == 0.0
    # The mock backend still writes one ledger line per negotiation, at zero
    # cost, so the billed-id count is a second witness on the new-cell count.
    assert (
        report["measured"]["negotiations_paid"] == report["measured"]["new_cells"]
    )
    assert report["measured"]["protocol_violations_excluded"] == 0
    assert report["blocks"]["C"]["staller"]["rows"][0]["mean_debtor_utility"] is not None


def test_mock_end_to_end_ledgers_the_unlock(mock_run):
    report = mock_run["report"]
    ledger = Path(report["unlock"]["ledger_path"])
    lines = [ln for ln in ledger.read_text().splitlines() if ln.strip()]
    assert len(lines) == 1
    assert "mock rehearsal of the final evaluation" in lines[0]
    assert report["unlock"]["ledger_line"] == lines[0]
    assert report["unlock"]["unlocks_this_process"] == 1


def test_exploitability_gap_is_the_paired_difference_per_condition(mock_run):
    report = mock_run["report"]
    for cond in ("staller", "distressed"):
        gap = report["exploitability"][cond]
        assert gap["n_paired_cells"] == 2
        rep = gap["replicates"][0]
        # The creditor gap is the fall from the fixed opponent to the
        # best-responder; delta_d is the debtor's mirror gain.
        assert rep["creditor_gap"] == pytest.approx(
            rep["mean_creditor_vs_fixed"] - rep["mean_creditor_vs_br"]
        )
        assert rep["debtor_gain_delta_d"] == pytest.approx(
            rep["mean_debtor_vs_br"] - rep["mean_debtor_vs_fixed"]
        )
        assert len(rep["paired_cell_ids"]) == 2


def test_records_land_in_the_test_cache_only(mock_run):
    tmp_path = mock_run["tmp_path"]
    cache = tmp_path / "out" / "test_eval_cache"
    assert cache.exists()
    assert list(cache.rglob("*.json"))
    assert not (tmp_path / "out" / "step1_cache").exists()
    assert not (tmp_path / "out" / "step2_cache").exists()


def test_tuning_cache_directory_is_refused(driver, grid, tmp_path):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--cache-dir",
        str(tmp_path / "out" / "step1_cache"),
        "--unlock-test-set",
        "--unlock-reason",
        "would have run",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_a_nested_path_under_a_tuning_cache_is_refused(driver, grid, tmp_path):
    """F4 REGRESSION. The check is ancestry, not basename.

    `results/step1_cache/test_eval_cache` has an innocent basename and used to
    be accepted, which would have written held-out cells into the tuning cache
    that every analysis reads as selected-on.
    """
    nested = tmp_path / "out" / "step1_cache" / "nested" / "test_eval_cache"
    code = _run(
        driver,
        grid,
        tmp_path,
        "--cache-dir",
        str(nested),
        "--unlock-test-set",
        "--unlock-reason",
        "would have contaminated the tuning cache",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)
    assert not nested.exists()


@pytest.mark.parametrize(
    "root", ["calibration", "c6_frozen_prefixes", "differential_cache", "f2_rerun"]
)
def test_every_tuning_root_is_refused(driver, grid, tmp_path, root):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--cache-dir",
        str(tmp_path / "out" / root / "sub"),
        "--unlock-test-set",
        "--unlock-reason",
        "would have run",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


# ---------------------------------------------------------------------------
# 4. Cache sharing between blocks A and C
# ---------------------------------------------------------------------------

def test_block_c_fixed_row_is_served_entirely_from_block_a(mock_run):
    """The shared cells are computed once: the vs-fixed row is all hits."""
    report = mock_run["report"]
    for cond in ("staller", "distressed"):
        fixed_row = report["blocks"]["C"][cond]["rows"][-1]
        assert fixed_row["kind"] == "fixed"
        assert fixed_row["n_cells"] == 2
        assert fixed_row["cache_hits"] == fixed_row["n_cells"]
        assert fixed_row["new_cells"] == 0
        # ... and it is literally the designated creditor's block A row.
        designated = report["decisions"]["designated_frozen_creditor"][cond]["label"]
        block_a_row = next(
            r
            for r in report["blocks"]["A"][cond]["policies"]
            if r["label"] == designated
        )
        assert fixed_row["policy_hash"] == block_a_row["policy_hash"]
        assert fixed_row["config_hash"] == block_a_row["config_hash"]
        assert fixed_row["mean_creditor_reward"] == pytest.approx(
            block_a_row["mean_creditor_reward"]
        )


def test_total_new_cells_excludes_the_shared_rows(mock_run):
    """Nothing is generated twice across the whole grid."""
    report = mock_run["report"]
    measured = report["measured"]
    # 2 scenarios x 1 seed per condition. A: (2+1) policies x 2 = 6.
    # B: 1 cross policy per condition x 2 = 4. C: 1 BR debtor per condition
    # x 2 = 4, plus two vs-fixed rows that are shared with A and cost nothing.
    # D: 2 ablation policies x 2 scenarios x 2 conditions = 8, all new (a
    # hand-set policy shares no cell with a tuned one).
    assert measured["new_cells"] == 22
    assert measured["cells_requested"] == 26
    assert measured["cache_hits"] == 4
    cache_files = list(
        (Path(report["environment"]["cache_dir"])).rglob("*.json")
    )
    assert len(cache_files) == measured["new_cells"]


def test_the_shared_cell_identity_is_exact(driver, grid):
    """The A/C sharing rests on one hash identity; assert it directly."""
    from negotiation.debtor_encoding import fixed_debtor_v2_theta, unpack_to_logits
    from negotiation.policy import fixed_debtor_v2_logits

    assert unpack_to_logits(fixed_debtor_v2_theta()) == fixed_debtor_v2_logits()


# ---------------------------------------------------------------------------
# 5. Block D: the RQ3 ablation (2026-08-03 DESIGN ANSWER, ruling 4)
# ---------------------------------------------------------------------------

def test_ablation_policies_are_the_differential_probe_policies(driver):
    """F3 REGRESSION. COOP and ESC are imported, never retyped.

    A transcription slip in one matrix cell would make the test-pool ablation a
    different experiment from the train-pool probe it is supposed to extend,
    and nothing downstream would notice.
    """
    from negotiation.encoding import transition_theta_to_logits, unpack
    from negotiation.policy import matrix_to_logits

    probe = sys.modules["_differential_probe_policies"]
    assert [label for label, _ in driver.ABLATION_POLICIES] == ["COOP", "ESC"]
    assert driver.N_ABLATION_POLICIES == 2
    for label, theta in driver.ABLATION_POLICIES:
        matrix, opener = probe.POLICIES[label]
        assert len(theta) == 14
        # The 12 transition logits are the probe's own, cell for cell, which
        # also pins the row-major diagonal-skipped layout to encoding.py's.
        assert transition_theta_to_logits(list(theta)[:12]) == matrix_to_logits(
            [list(r) for r in matrix]
        )
        # ... and the recovered policy reproduces the source to three decimals
        # (the DESIGN identifiability criterion), zeros included.
        recovered_matrix, recovered_opener = unpack(list(theta))
        for i in range(4):
            for j in range(4):
                assert recovered_matrix[i][j] == pytest.approx(
                    matrix[i][j], abs=5e-4
                )
        for k in range(4):
            assert recovered_opener[k] == pytest.approx(opener[k], abs=5e-4)


def test_ablation_thetas_are_outside_the_design_box_by_construction(driver):
    """Hard zeros have no finite logit; that is why `pack` cannot be used."""
    from negotiation.encoding import theta_in_box

    coop = dict(driver.ABLATION_POLICIES)["COOP"]
    assert not theta_in_box(list(coop))


def test_block_d_scores_both_ablation_policies_on_both_conditions(mock_run):
    """F3 REGRESSION. Ruling 4 puts the ablation inside this unlock."""
    report = mock_run["report"]
    block_d = report["blocks"]["D"]
    assert set(block_d) == {"staller", "distressed"}
    for cond, block in block_d.items():
        labels = [row["label"] for row in block["policies"]]
        assert labels == ["COOP", "ESC"]
        for row in block["policies"]:
            assert row["kind"] == "fixed_untuned_ablation"
            assert row["n_cells"] == 2  # 2 scenarios x 1 seed
            assert row["new_cells"] == 2  # never shared with a tuned policy
            assert len(row["per_cell_ids"]) == 2
            assert len(row["per_cell_creditor_rewards"]) == 2
    # Per-condition means are reported alongside blocks A to C.
    for cond in ("staller", "distressed"):
        means = report["ablation"][cond]["mean_creditor_reward_by_policy"]
        assert set(means) == {"COOP", "ESC"}
        assert report["ablation"][cond]["coop_minus_esc"] == pytest.approx(
            means["COOP"] - means["ESC"]
        )
    assert report["decisions"]["ablation_policies"] == ["COOP", "ESC"]
    assert "ruling 4" in report["ablation_note"]


def test_block_d_is_in_the_default_blocks_and_the_forecast(driver):
    assert driver.BLOCKS == ("A", "B", "C", "D")
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition={"staller": 18, "distressed": 15},
    )
    assert "D" in cells
    assert cells["D"] == {"staller": 36, "distressed": 30}


# ---------------------------------------------------------------------------
# 6. Budget arithmetic
# ---------------------------------------------------------------------------

#: Superseded sizes. Kept only as a shape check on the arithmetic.
SYNTHETIC_GRID = dict(
    policies_by_condition={"staller": 8, "distressed": 3},
    bo_policies_by_condition={"staller": 3, "distressed": 3},
    br_debtors_by_condition={"staller": 2, "distressed": 2},
    scenarios_by_condition={"staller": 21, "distressed": 13},
)

#: The authoritative test split (COMMS_LOG 2026-08-04 costing correction, from
#: data/splits.json). Literals, not a derivation: this is the pinned grid.
AUTHORITATIVE_SCENARIOS = {"staller": 18, "distressed": 15}
AUTHORITATIVE_COOPERATIVE_SCENARIOS = 17


def test_synthetic_grid_arithmetic_shape(driver):
    """Superseded. Synthetic sizes only, not the project's grid.

    The 21 staller / 13 distressed figures are the deprecated `split` column
    embedded in benchmark.json, which the 2026-08-04 costing correction
    replaced with 18 / 15 / 17 from the authoritative data/splits.json. The
    377-cell, 35.85 USD and 23.90 USD numbers below are therefore dead as
    project figures and are retained only because they exercise the block
    arithmetic on a second set of sizes. The authoritative pins live in
    `test_authoritative_grid_is_pinned_by_literal_numbers`.
    """
    cells = driver.grid_cells(**SYNTHETIC_GRID, blocks=("A", "B", "C"))
    assert cells["A"] == {"staller": 168, "distressed": 39}
    assert cells["B"] == {"staller": 63, "distressed": 39}
    assert cells["C"] == {"staller": 42, "distressed": 26}
    assert sum(sum(v.values()) for v in cells.values()) == 377

    at_three = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 3, "distressed": 3}
    )
    assert at_three["total_negotiations"] == 1131

    at_two = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 2, "distressed": 2}
    )
    assert at_two["total_negotiations"] == 754


def test_synthetic_optional_row_arithmetic_shape(driver):
    """Superseded. See `test_synthetic_grid_arithmetic_shape`.

    The cooperative row at 16 scenarios and the distressed top-up at 13 are
    both sized from the deprecated split column; only the shape of the
    arithmetic (extra seeds multiply exactly the cells of that condition) is
    still being asserted here.
    """
    with_coop = driver.grid_cells(
        **SYNTHETIC_GRID,
        blocks=("A", "B", "C"),
        include_cooperative_row=True,
        cooperative_scenarios=16,
    )
    assert with_coop["optional_cooperative"] == {"cooperative": 96}  # 6 BO x 16
    coop_only = driver.budget_forecast(
        {"optional_cooperative": with_coop["optional_cooperative"]},
        seeds_by_condition={"cooperative": 3},
    )
    assert coop_only["total_negotiations"] == 288

    cells = driver.grid_cells(**SYNTHETIC_GRID, blocks=("A", "B", "C"))
    base = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 3, "distressed": 3}
    )
    topped = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 3, "distressed": 5}
    )
    # 8 distressed policy slots x 13 scenarios x 2 extra seeds.
    assert topped["total_negotiations"] - base["total_negotiations"] == 208


def test_authoritative_grid_is_pinned_by_literal_numbers(driver):
    """F8. The grid, pinned by the numbers DESIGN is planning against.

    Literals throughout, deliberately: a test that re-derives the figures from
    the same helper it is testing proves only that the helper is consistent
    with itself. These are the numbers in COMMS_LOG (2026-08-04 costing
    correction and the 2026-08-03 rulings), and if the code stops producing
    them, the code has moved away from the plan.

    Blocks A+B+C: 189 + 99 + 66 = 354 cells.
      S=2 -> 708 negotiations = 22.44 USD (the planned run, ruling 1)
      S=3 -> 1,062 negotiations = 33.67 USD (the seed top-up)
    Block D (RQ3 ablation, ruling 4): 2 fixed policies x (18 + 15) = 66 cells.
      S=2 -> 132 negotiations = 4.18 USD.
      DESIGN's 4.30 USD was the same row on the deprecated sizes: 2 x (21 +
      13) x 2 = 136 negotiations = 4.31. The difference is the split
      correction, not a change of design.
    Whole default grid at S=2: 420 cells, 840 negotiations = 26.63 USD, inside
    the 45 USD run cap; at S=3 it is 1,260 negotiations = 39.94 USD, still
    inside it. (The per-block figures rounded separately sum to 26.62 and
    39.95; the runner rounds once, at the end, which is the 26.63 and 39.94
    asserted here.)
    """
    assert driver.UNIT_COST_FORECAST_USD == 0.0317
    counts = driver.test_scenario_counts_by_type()
    assert counts["staller"] == 18
    assert counts["distressed"] == 15
    assert counts["cooperative"] == 17
    assert sum(counts.values()) == 50

    abc = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        blocks=("A", "B", "C"),
    )
    # Block B is the other condition's BO policies, so the staller column is
    # 3 distressed policies x 18 staller scenarios, and vice versa.
    assert abc["A"] == {"staller": 144, "distressed": 45}
    assert abc["B"] == {"staller": 54, "distressed": 45}
    assert abc["C"] == {"staller": 36, "distressed": 30}
    assert sum(sum(v.values()) for v in abc.values()) == 354

    at_two = driver.budget_forecast(
        abc, seeds_by_condition={"staller": 2, "distressed": 2}
    )
    assert at_two["total_negotiations"] == 708
    assert at_two["forecast_cost_usd"] == pytest.approx(22.44, abs=0.01)

    at_three = driver.budget_forecast(
        abc, seeds_by_condition={"staller": 3, "distressed": 3}
    )
    assert at_three["total_negotiations"] == 1062
    assert at_three["forecast_cost_usd"] == pytest.approx(33.67, abs=0.01)

    # Block D on its own.
    only_d = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        blocks=("D",),
    )
    assert only_d["D"] == {"staller": 36, "distressed": 30}
    assert sum(only_d["D"].values()) == 66
    d_at_two = driver.budget_forecast(
        only_d, seeds_by_condition={"staller": 2, "distressed": 2}
    )
    assert d_at_two["total_negotiations"] == 132
    assert d_at_two["forecast_cost_usd"] == pytest.approx(4.18, abs=0.01)
    # DESIGN's 4.30 figure, reconstructed on the deprecated sizes.
    assert round(136 * driver.UNIT_COST_FORECAST_USD, 2) == pytest.approx(
        4.31, abs=0.01
    )

    # The whole default grid, blocks A to D.
    full = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
    )
    assert sum(sum(v.values()) for v in full.values()) == 420
    full_at_two = driver.budget_forecast(
        full, seeds_by_condition={"staller": 2, "distressed": 2}
    )
    assert full_at_two["total_negotiations"] == 840
    assert full_at_two["forecast_cost_usd"] == pytest.approx(26.63, abs=0.01)
    assert full_at_two["forecast_cost_usd"] < driver.DEFAULT_RUN_CAP_USD
    full_at_three = driver.budget_forecast(
        full, seeds_by_condition={"staller": 3, "distressed": 3}
    )
    assert full_at_three["total_negotiations"] == 1260
    assert full_at_three["forecast_cost_usd"] == pytest.approx(39.94, abs=0.01)
    assert full_at_three["forecast_cost_usd"] < driver.DEFAULT_RUN_CAP_USD

    # The optional cooperative row at the authoritative 17 scenarios.
    with_coop = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        include_cooperative_row=True,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
    )
    assert with_coop["optional_cooperative"] == {"cooperative": 102}  # 6 BO x 17
    coop_only = driver.budget_forecast(
        {"optional_cooperative": with_coop["optional_cooperative"]},
        seeds_by_condition={"cooperative": 3},
    )
    assert coop_only["total_negotiations"] == 306
    assert coop_only["forecast_cost_usd"] == pytest.approx(9.70, abs=0.01)


def test_budget_uses_the_authoritative_split_composition(driver):
    """splits.json, not the deprecated benchmark column, sizes the real grid."""
    counts = driver.test_scenario_counts_by_type()
    assert sum(counts.values()) == 50
    cells = driver.grid_cells(
        policies_by_condition=SYNTHETIC_GRID["policies_by_condition"],
        bo_policies_by_condition=SYNTHETIC_GRID["bo_policies_by_condition"],
        br_debtors_by_condition=SYNTHETIC_GRID["br_debtors_by_condition"],
        scenarios_by_condition={
            "staller": counts["staller"],
            "distressed": counts["distressed"],
        },
        blocks=("A", "B", "C"),
    )
    total = sum(sum(v.values()) for v in cells.values())
    expected = (
        (8 + 3 + 2) * counts["staller"] + (3 + 3 + 2) * counts["distressed"]
    )
    assert total == expected


def test_split_composition_is_public_api_on_splits(driver):
    """F12 REGRESSION. No private access into the sealed module remains."""
    from negotiation import splits

    assert splits.test_split_composition() == driver.test_scenario_counts_by_type()
    source = (_REPO / "scripts" / "run_test_evaluation.py").read_text()
    # No private attribute of the sealed module is touched anywhere in the
    # runner (the pre-fix code called `_splits._load_benchmark_stripped`).
    assert "_splits._" not in source
    assert "_splits.test_split_composition" in source
    assert "_splits.load_scenarios" in source


def test_budget_scales_with_cli_overridable_sizes(driver):
    cells = driver.grid_cells(
        policies_by_condition={"staller": 2, "distressed": 1},
        bo_policies_by_condition={"staller": 1, "distressed": 1},
        br_debtors_by_condition={"staller": 1, "distressed": 1},
        scenarios_by_condition={"staller": 2, "distressed": 2},
    )
    forecast = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 1, "distressed": 1}
    )
    # The same 22 new cells the mock end-to-end run generates (block C's
    # vs-fixed rows are shared with block A and are not counted).
    assert forecast["total_negotiations"] == 22


def test_budget_blocks_can_be_restricted(driver):
    cells = driver.grid_cells(**SYNTHETIC_GRID, blocks=("A",))
    assert set(cells) == {"A"}


# ---------------------------------------------------------------------------
# 7. The parameterised decisions, and the real-mode gates
# ---------------------------------------------------------------------------

def test_the_default_seed_block_is_the_ruled_two(driver):
    """F5. RULING 1 of the 2026-08-03 DESIGN ANSWER: S=2 planned."""
    assert driver.DEFAULT_TEST_SEEDS == (1, 2)
    assert driver.RULED_TEST_SEED_COUNT == 2
    parsed = driver.build_parser().parse_args(["--manifest", "x"])
    assert parsed.seeds == "1,2"


def test_a_seed_count_other_than_the_ruling_is_announced_as_a_ruling(
    driver, grid, tmp_path, capsys
):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--seeds",
        "1,2,3",
        "--unlock-test-set",
        "--unlock-reason",
        "seed top-up rehearsal",
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "RULING of S=2" in out
    assert "ruling 1 RULES S=2" in out


def test_duplicate_seeds_are_refused(driver, grid, tmp_path):
    """F15. A repeated seed is a cache hit, not a bigger sample."""
    code = _run(
        driver,
        grid,
        tmp_path,
        "--seeds",
        "1,1,2",
        "--unlock-test-set",
        "--unlock-reason",
        "would have double-counted",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)

    code = _run(
        driver,
        grid,
        tmp_path,
        "--seeds",
        "1",
        "--seeds-distressed",
        "1,2,2",
        "--unlock-test-set",
        "--unlock-reason",
        "would have double-counted",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_seed_block_is_parameterised_and_must_be_a_superset(driver, grid, tmp_path):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--seeds-distressed",
        "7",
        "--unlock-test-set",
        "--unlock-reason",
        "seed mismatch",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_distressed_seed_topup_is_recorded_and_applied(driver, grid, tmp_path):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--seeds-distressed",
        "1,2",
        "--unlock-test-set",
        "--unlock-reason",
        "top-up row",
    )
    assert code == 0
    report = json.loads((tmp_path / "out" / "test_eval_mock_report.json").read_text())
    assert report["decisions"]["seeds_by_condition"]["staller"] == [1]
    assert report["decisions"]["seeds_by_condition"]["distressed"] == [1, 2]
    assert report["blocks"]["A"]["distressed"]["policies"][0]["n_cells"] == 4


def test_reasoning_mode_reaches_the_cache_namespace(driver, grid, tmp_path):
    """Reasoning is part of config_hash, so on is a different namespace."""
    off = driver.orchestration_base(
        model_id="mock", examiner_model_id="mock", reasoning_mode="off"
    )
    on = driver.orchestration_base(
        model_id="mock", examiner_model_id="mock", reasoning_mode="on"
    )
    assert off.reasoning_mode == "off" and on.reasoning_mode == "on"
    assert off.max_rounds == on.max_rounds == driver.ROUND_CAP
    assert off.prompt_versions == on.prompt_versions

    from negotiation.hashing import config_hash

    def _hash(cfg):
        return config_hash(
            negotiator_model_id=cfg.negotiator_model_id,
            examiner_model_id=cfg.examiner_model_id,
            prompt_versions=cfg.prompt_versions,
            round_limit=cfg.max_rounds,
            reasoning_mode=cfg.reasoning_mode,
            debtor_policy_version=cfg.debtor_policy_version,
            client_kind="mock",
        )

    assert _hash(off) != _hash(on)


def test_reasoning_off_is_cited_as_deviation_d3(driver, grid, tmp_path, mock_run):
    """F10. D3 is the authority for reasoning off at test."""
    report = mock_run["report"]
    assert report["decisions"]["reasoning_mode"] == "off"
    assert "D3" in report["decisions"]["reasoning_mode_note"]
    help_text = driver.build_parser().format_help()
    assert "D3" in help_text
    assert "D3" in (_REPO / "DEVIATIONS.md").read_text()


def test_reasoning_on_warns_and_cites_d3(driver, grid, tmp_path, capsys):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--reasoning-mode",
        "on",
        "--unlock-test-set",
        "--unlock-reason",
        "illustrative sample rehearsal",
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "DEVIATION D3" in out


def test_cooperative_row_is_off_by_default_and_optional(driver, grid, tmp_path):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-cooperative-row",
        "--unlock-test-set",
        "--unlock-reason",
        "descriptive row",
    )
    assert code == 0
    report = json.loads((tmp_path / "out" / "test_eval_mock_report.json").read_text())
    row = report["blocks"]["optional_cooperative"]["cooperative"]
    assert row["descriptive_only"] is True
    assert [p["label"] for p in row["policies"]] == ["s-bo-r1", "d-bo-r1"]


def test_real_mode_refuses_without_the_spend_flag_and_never_unlocks(
    driver, grid, tmp_path
):
    code = _run_real(driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "x")
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_real_mode_refuses_a_truncated_test_pool(driver, grid, tmp_path):
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--i-understand-this-spends-money",
        "--max-scenarios-per-condition",
        "2",
        "--unlock-test-set",
        "--unlock-reason",
        "would have spent",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_real_mode_refuses_mock_sourced_policies(driver, tmp_path, grid):
    data = json.loads(grid["st_bo"].read_text())
    data["mode"] = "mock"
    grid["st_bo"].write_text(json.dumps(data))
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--i-understand-this-spends-money",
        "--unlock-test-set",
        "--unlock-reason",
        "would have spent",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_real_mode_refuses_a_forecast_over_the_run_cap(driver, grid, tmp_path):
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--i-understand-this-spends-money",
        "--run-cap",
        "0.01",
        "--unlock-test-set",
        "--unlock-reason",
        "would have spent",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_real_mode_block_subset_needs_the_split_acknowledgement(
    driver, grid, tmp_path, capsys
):
    """F14 REGRESSION. Dropping a block splits the single unlock."""
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--i-understand-this-spends-money",
        "--blocks",
        "A,B,C",
        "--unlock-test-set",
        "--unlock-reason",
        "would have split the unlock",
    )
    assert code == 2
    assert "--i-understand-this-splits-the-unlock" in capsys.readouterr().out
    _assert_sealed(driver, tmp_path)


def test_real_mode_block_subset_with_the_acknowledgement_warns_about_the_second_unlock(
    driver, grid, tmp_path, capsys
):
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--blocks",
        "A,B,C",
        "--i-understand-this-splits-the-unlock",
        "--unlock-test-set",
        "--unlock-reason",
        "deliberately split",
    )
    # Refused later, at the spend flag; what matters is the warning was printed
    # and the seal is still closed.
    assert code == 2
    out = capsys.readouterr().out
    assert "SPLITTING THE UNLOCK" in out
    assert "SECOND unlock" in out
    _assert_sealed(driver, tmp_path)


def test_mock_mode_may_run_a_block_subset_without_the_acknowledgement(
    driver, grid, tmp_path
):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--blocks",
        "A",
        "--unlock-test-set",
        "--unlock-reason",
        "block A smoke test",
    )
    assert code == 0
    report = json.loads((tmp_path / "out" / "test_eval_mock_report.json").read_text())
    assert set(report["blocks"]) == {"A"}
    assert report["decisions"]["blocks_omitted"] == ["B", "C", "D"]


def test_run_level_violation_alarm_matches_the_other_drivers(driver):
    """The D6 binomial rule, across the whole evaluation, not per block:
    trips when the one-sided 95 percent lower bound exceeds 2 percent
    (DESIGN-verified thresholds: 11 of 300 trips; 2 of 80 does not)."""

    class _Row:
        def __init__(self, cells, violations):
            self.cells_evaluated = cells
            self.cache_hits = 0
            self.excluded_violation_ids = [("s", i) for i in range(violations)]

    stats = driver._RunStats()
    stats.absorb([_Row(80, 2)])  # the historic 2.5 percent trip: no halt now
    assert stats.violations == 2
    with pytest.raises(RuntimeError, match="run-level protocol-violation alarm"):
        stats.absorb([_Row(220, 9)])  # 11 of 300 across the run: trips


# ---------------------------------------------------------------------------
# 8. The environment cross-check (F6)
# ---------------------------------------------------------------------------

def test_environment_mismatch_is_refused_before_the_unlock(driver, grid, tmp_path):
    """F6 REGRESSION. A policy scored outside its tuning environment.

    Nothing about the run would look wrong: every cell runs, every mean
    prints. The only witness is the provenance the reports carry.
    """
    data = json.loads(grid["di_bo"].read_text())
    data["round_cap"] = 12
    grid["di_bo"].write_text(json.dumps(data))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "would have scored a cap-12 policy at cap 8",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


@pytest.mark.parametrize(
    "field,value",
    [
        ("weights_version", "some-other-weights"),
        ("negotiator_model", "claude-sonnet-4-6"),
        ("debtor_policy_version", "fixed-debtor-v1"),
    ],
)
def test_every_cross_checked_field_refuses_on_mismatch(
    driver, grid, tmp_path, field, value
):
    data = json.loads(grid["st_cma"].read_text())
    data[field] = value
    grid["st_cma"].write_text(json.dumps(data))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "would have mixed environments",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_a_report_that_records_no_environment_is_refused(driver, grid, tmp_path):
    data = json.loads(grid["st_bo"].read_text())
    del data["weights_version"]
    grid["st_bo"].write_text(json.dumps(data))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "would have run unverified",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_the_cross_check_names_the_offending_field(driver, grid, capsys, tmp_path):
    data = json.loads(grid["st_bo"].read_text())
    data["weights_version"] = "drifted"
    grid["st_bo"].write_text(json.dumps(data))
    code = _run(
        driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "mismatch"
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "weights_version" in out
    assert "s-bo-r1" in out


def test_the_unverifiable_fragment_set_is_reported_not_hidden(mock_run):
    env = mock_run["report"]["environment"]
    assert env["fragment_set_version"]
    assert env["cross_checked_against_manifest_reports"] == [
        "negotiator_model",
        "round_cap",
        "debtor_policy_version",
        "weights_version",
    ]
    assert any("fragment_set_version" in note for note in env["cross_check_unverifiable"])


# ---------------------------------------------------------------------------
# 9. Exploitability estimator (F7)
# ---------------------------------------------------------------------------

@pytest.fixture()
def grid_two_br(grid, tmp_path) -> dict:
    """The same grid with two best-response replicates for staller."""
    from negotiation.debtor_encoding import clip_to_box as debtor_clip
    from negotiation.debtor_encoding import uniform_theta

    second = _step2_report(
        grid["reports"] / "s_br2.json",
        condition="staller",
        theta=debtor_clip([v + 0.5 for v in uniform_theta()]),
        frozen=grid["st_bo"],
        tag="step2_staller_r2",
        winner_score=0.25,
    )
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["br_debtors"].append(
        {"label": "s-br-r2", "report": str(second)}
    )
    path = _write_manifest(tmp_path, data, "manifest_two_br.json")
    return {**grid, "manifest_path": path}


def test_exploitability_reports_max_and_median_over_replicates(
    driver, grid_two_br, tmp_path
):
    """F7 REGRESSION. The headline used to be a single unlabelled `creditor_gap`.

    It silently took the replicate with the highest debtor utility, which is
    one estimator among several and is not registered anywhere. Both the
    maximum and the median are now reported, named for what they are, with the
    choice left open for DESIGN.
    """
    import statistics

    code = _run(
        driver,
        grid_two_br,
        tmp_path,
        "--unlock-test-set",
        "--unlock-reason",
        "two best-response replicates",
    )
    assert code == 0
    report = json.loads((tmp_path / "out" / "test_eval_mock_report.json").read_text())
    gap = report["exploitability"]["staller"]
    assert "creditor_gap" not in gap
    assert gap["n_replicates"] == 2
    replicate_gaps = [r["creditor_gap"] for r in gap["replicates"]]
    assert len(replicate_gaps) == 2
    assert gap["creditor_gap_max_replicate"] == pytest.approx(max(replicate_gaps))
    assert gap["creditor_gap_median_replicate"] == pytest.approx(
        statistics.median(replicate_gaps)
    )
    deltas = [r["debtor_gain_delta_d"] for r in gap["replicates"]]
    assert gap["debtor_gain_delta_d_max_replicate"] == pytest.approx(max(deltas))
    assert gap["debtor_gain_delta_d_median_replicate"] == pytest.approx(
        statistics.median(deltas)
    )
    assert gap["strongest_adversary_by_debtor_utility"]["label"] in (
        "s-br-r1",
        "s-br-r2",
    )
    assert "OPEN QUESTION" in gap["rule"]
    assert "OPEN QUESTION" in driver.paired_gap.__doc__


# ---------------------------------------------------------------------------
# 10. Failure after the unlock (F11)
# ---------------------------------------------------------------------------

def _abort_with(driver, monkeypatch, exc: Exception):
    def _boom(**kwargs):
        raise exc

    monkeypatch.setattr(driver, "_evaluate", _boom)


def test_a_spend_cap_abort_writes_an_aborted_report_and_re_raises(
    driver, grid, tmp_path, monkeypatch
):
    """F11 REGRESSION. The seal is broken; the failure must leave a record."""
    from negotiation.cost import SpendCapExceeded

    _abort_with(driver, monkeypatch, SpendCapExceeded("cap 45.00 would be exceeded"))
    with pytest.raises(SpendCapExceeded):
        _run(
            driver,
            grid,
            tmp_path,
            "--unlock-test-set",
            "--unlock-reason",
            "aborted rehearsal",
        )
    report_path = tmp_path / "out" / "test_eval_mock_report.json"
    assert report_path.exists()
    report = json.loads(report_path.read_text())
    assert report["status"] == "aborted"
    assert report["aborted"]["error_type"] == "SpendCapExceeded"
    assert "cap 45.00" in report["aborted"]["error"]
    assert report["unlock"]["ledger_line"]
    # The ledger line stands, which is what the latch will see next time.
    assert driver.count_ledger_unlocks(tmp_path / "ledger.md") == 1


def test_a_violation_alarm_abort_writes_an_aborted_report_and_re_raises(
    driver, grid, tmp_path, monkeypatch
):
    _abort_with(
        driver,
        monkeypatch,
        RuntimeError("run-level protocol-violation alarm: 9 of 100 cells"),
    )
    with pytest.raises(RuntimeError, match="protocol-violation alarm"):
        _run(
            driver,
            grid,
            tmp_path,
            "--unlock-test-set",
            "--unlock-reason",
            "aborted rehearsal",
        )
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    assert report["status"] == "aborted"
    assert report["aborted"]["error_type"] == "RuntimeError"


def test_an_aborted_run_blocks_the_next_invocation(driver, grid, tmp_path, monkeypatch):
    from negotiation.cost import SpendCapExceeded

    _abort_with(driver, monkeypatch, SpendCapExceeded("cap"))
    with pytest.raises(SpendCapExceeded):
        _run(driver, grid, tmp_path, "--unlock-test-set", "--unlock-reason", "boom")
    monkeypatch.undo()
    driver._UNLOCK_COUNT = 0
    code = _run(
        driver,
        grid,
        tmp_path,
        "--tag",
        "completion",
        "--unlock-test-set",
        "--unlock-reason",
        "finishing what was started",
    )
    assert code == 2
    assert driver.count_ledger_unlocks(tmp_path / "ledger.md") == 1


# ---------------------------------------------------------------------------
# 11. The examiner mode gap
# ---------------------------------------------------------------------------

def test_examiner_has_no_full_evidence_quoting_mode(driver):
    """Phase9 Section 5 item 8 asks for full mode; examiner.py has brief only."""
    assert driver.examiner_full_mode_symbol() is None
    from negotiation import examiner as examiner_mod

    assert examiner_mod.GEMINI_REL_DAMAGE_RUBRIC_VERSION == "examiner-rel-v2"


def test_report_records_the_examiner_mode_gap(mock_run):
    examiner = mock_run["report"]["examiner"]
    assert examiner["mode"] == "brief"
    assert examiner["full_mode_available"] is False
    assert "does not exist in the" in examiner["note"]


def test_a_mock_rehearsal_never_defaults_onto_the_real_appendix(tmp_path, monkeypatch):
    """Re-review residual hazard: a mock run omitting --ledger-path must land
    its unlock line in a run-scoped rehearsal ledger, never the pre-registered
    appendix, or the genuine first real unlock would count as the second."""
    import run_test_evaluation as rte

    parser = rte.build_parser()
    args = parser.parse_args(["--manifest", "unused.json", "--out-dir", str(tmp_path)])
    assert args.mock
    # Reproduce main()'s ledger defaulting without running an evaluation.
    if args.tag is None:
        args.tag = "test_eval_mock"
    if args.mock and not args.ledger_path:
        from pathlib import Path as _P

        args.ledger_path = str(_P(args.out_dir) / f"{args.tag}_mock_rehearsal_ledger.md")
    resolved = rte.resolved_ledger_path(args.ledger_path)
    assert resolved != rte.REAL_LEDGER_PATH
    assert str(tmp_path) in str(resolved)


def test_the_finals_violation_alarm_is_the_d6_binomial_rule():
    """Deviation D6 applies to the sealed-split runner too, and with priority:
    a raw 2 percent trip on the distressed finals cells would halt the single
    unlock mid-batch. 2-of-80 must not halt; 5-of-80 must."""
    import run_test_evaluation as rte

    class _R:
        def __init__(self, cells, viol):
            self.cells_evaluated = cells
            self.cache_hits = 0
            self.excluded_violation_ids = [("s", i) for i in range(viol)]

    stats = rte._RunStats()
    stats.absorb([_R(80, 2)])  # the historic trip: must not halt now
    import pytest as _pt

    stats2 = rte._RunStats()
    with _pt.raises(RuntimeError, match="alarm"):
        stats2.absorb([_R(80, 5)])


def test_cached_cell_credit_counts_only_matching_seed_files(driver, tmp_path):
    """The net-forecast credit counts record files whose seed is in the run's
    seed union, ignores foreign seeds and non-record files, and is zero for a
    missing cache. Added with the 2026-08-19 net-forecast fix: gating on the
    gross figure refused every crash-resume of a part-complete run once
    accrued spend pushed headroom below gross, although the resume's true
    marginal cost was a fraction of it (257 observed refusals)."""
    cache = tmp_path / "cache"
    assert driver.cached_cell_credit(cache, {1, 2, 3}) == 0

    pol = cache / "cfg12345" / "pol12345"
    pol.mkdir(parents=True)
    (pol / "ukb2b_001_seed1.json").write_text("{}")
    (pol / "ukb2b_001_seed2.json").write_text("{}")
    (pol / "ukb2b_001_seed3.json").write_text("{}")
    (pol / "ukb2b_001_seed7.json").write_text("{}")  # foreign seed
    (pol / "notes.json").write_text("{}")  # not a record file
    other = cache / "cfg12345" / "pol67890"
    other.mkdir(parents=True)
    (other / "ukb2b_002_seed2.json").write_text("{}")

    assert driver.cached_cell_credit(cache, {1, 2, 3}) == 4
    assert driver.cached_cell_credit(cache, {2}) == 2


# ---------------------------------------------------------------------------
# 12. Phase B: block F (fixed-policy frontier) and block R (robustness matrix)
# ---------------------------------------------------------------------------

@pytest.fixture()
def grid_phase_b(grid, tmp_path) -> dict:
    """The standard grid with the BR debtors carrying the A1.3 labels.

    PREREGISTRATION_PHASE_B.md A1.3 fixes the common adversaries by label
    (br_s1 staller, br_d1 distressed); the robustness matrix refuses any
    manifest that cannot supply exactly those labels.
    """
    data = json.loads(grid["manifest_path"].read_text())
    data["conditions"]["staller"]["br_debtors"][0]["label"] = "br_s1"
    data["conditions"]["distressed"]["br_debtors"][0]["label"] = "br_d1"
    path = _write_manifest(tmp_path, data, "manifest_phase_b.json")
    return {**grid, "manifest_path": path}


@pytest.fixture()
def phase_b_run(driver, grid_phase_b, tmp_path) -> dict:
    code = _run(
        driver,
        grid_phase_b,
        tmp_path,
        "--include-frontier",
        "--include-robustness",
        "--unlock-test-set",
        "--unlock-reason",
        "phase B mock rehearsal",
    )
    assert code == 0
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    return {"report": report, "tmp_path": tmp_path}


def test_frontier_policies_are_imported_and_round_trip(driver):
    """The committed F10/F20/F30 matrices are imported, never retyped, and the
    theta conversion round-trips them to the DESIGN identifiability criterion
    (three decimals), exactly as the block D ablation conversion does."""
    from negotiation.encoding import transition_theta_to_logits, unpack
    from negotiation.frontier_policies import FRONTIER_POLICIES
    from negotiation.policy import matrix_to_logits

    assert [label for label, _ in driver.FRONTIER_POLICY_THETAS] == [
        "F10",
        "F20",
        "F30",
    ]
    assert driver.N_FRONTIER_POLICIES == 3
    for label, theta in driver.FRONTIER_POLICY_THETAS:
        matrix, opener = FRONTIER_POLICIES[label]
        assert len(theta) == 14
        # The same conversion block D uses, applied to the committed matrices.
        assert list(theta) == driver.ablation_theta(matrix, opener)
        # The 12 transition logits are the committed matrix's own pre-image.
        assert transition_theta_to_logits(list(theta)[:12]) == matrix_to_logits(
            [list(r) for r in matrix]
        )
        # ... and the recovered policy reproduces the commitment to three
        # decimals, the opener's hard zeros landing at the 1e-9 floor.
        recovered_matrix, recovered_opener = unpack(list(theta))
        for i in range(4):
            for j in range(4):
                assert recovered_matrix[i][j] == pytest.approx(
                    matrix[i][j], abs=5e-4
                )
        for k in range(4):
            assert recovered_opener[k] == pytest.approx(opener[k], abs=5e-4)


def test_phase_b_flags_are_off_by_default_and_change_nothing(driver):
    """REGRESSION. Without the flags, the grid, the forecast and the report
    shape are exactly what they were before Phase B existed."""
    parsed = driver.build_parser().parse_args(["--manifest", "x"])
    assert parsed.include_frontier is False
    assert parsed.include_robustness is False

    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
    )
    assert set(cells) == {"A", "B", "C", "D"}
    assert sum(sum(v.values()) for v in cells.values()) == 420
    forecast = driver.budget_forecast(
        cells, seeds_by_condition={"staller": 2, "distressed": 2}
    )
    assert forecast["total_negotiations"] == 840
    assert forecast["forecast_cost_usd"] == pytest.approx(26.63, abs=0.01)
    assert "seed_overrides_by_block" not in forecast


def test_default_mock_report_carries_no_phase_b_sections(mock_run):
    """REGRESSION. A flag-less run's report is free of the new sections."""
    report = mock_run["report"]
    assert "frontier" not in report
    assert "robustness" not in report
    assert report["decisions"]["include_frontier"] is False
    assert report["decisions"]["include_robustness"] is False


def test_frontier_and_robustness_pinned_cell_counts(driver):
    """THE Phase B grid, pinned by the numbers DESIGN released against.

    Frontier (3.1): 3 policies x (18 + 15 + 17) = 150 cells; S=2 -> 300
    negotiations. Robustness (A1.3): 6 BO creditors x (18 + 15) = 198 cells;
    S=2 -> 396 negotiations, of which the designated creditors' own-condition
    cells (2 x 18 + 2 x 15 at S=2 = 66 negotiations) duplicate block C cells
    and are cache hits at execution, so about 330 are new, which is A1.3's own
    figure. The gross forecast counts all 396 deliberately: the net forecast
    (gross minus cached_cell_credit) recovers the truth wherever the cache
    already holds the block C cells.
    """
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
        include_frontier=True,
        include_robustness=True,
    )
    assert cells["frontier"] == {
        "staller": 54,
        "distressed": 45,
        "cooperative": 51,
    }
    assert sum(cells["frontier"].values()) == 150
    assert cells["robustness"] == {"staller": 108, "distressed": 90}
    assert sum(cells["robustness"].values()) == 198
    # The default blocks are untouched by the flags.
    assert sum(sum(v.values()) for k, v in cells.items() if k in "ABCD") == 420

    forecast = driver.budget_forecast(
        cells,
        seeds_by_condition={"staller": 2, "distressed": 2, "cooperative": 2},
        seed_overrides_by_block={"frontier": 2, "robustness": 2},
    )
    assert forecast["per_block"]["frontier"]["negotiations"] == 300
    assert forecast["per_block"]["robustness"]["negotiations"] == 396
    assert forecast["total_cells"] == 768
    assert forecast["total_negotiations"] == 1536
    assert forecast["forecast_cost_usd"] == pytest.approx(48.69, abs=0.01)
    assert forecast["seed_overrides_by_block"] == {"frontier": 2, "robustness": 2}


def test_phase_b_blocks_ignore_per_condition_seed_topups_in_the_forecast(driver):
    """Blocks F and R run at the base --seeds block on every condition, so a
    distressed or cooperative top-up scales blocks A to D but not them."""
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
        include_frontier=True,
        include_robustness=True,
    )
    topped = driver.budget_forecast(
        cells,
        seeds_by_condition={"staller": 2, "distressed": 3, "cooperative": 2},
        seed_overrides_by_block={"frontier": 2, "robustness": 2},
    )
    assert topped["per_block"]["frontier"]["negotiations"] == 300
    assert topped["per_block"]["robustness"]["negotiations"] == 396
    # ... while a per-condition block does scale with the top-up.
    assert topped["per_block"]["A"]["negotiations"] == 144 * 2 + 45 * 3


def test_robustness_refuses_a_manifest_missing_the_fixed_adversary_labels(
    driver, grid, tmp_path
):
    """A1.3 fixes br_s1 and br_d1 by name; anything else fails loudly."""
    manifest = driver.load_manifest(grid["manifest_path"])  # labels s-br-r1 etc.
    with pytest.raises(driver.ManifestError, match="br_s1"):
        driver.robustness_common_adversaries(manifest)

    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-robustness",
        "--unlock-test-set",
        "--unlock-reason",
        "would have run without the registered adversary",
    )
    assert code == 2
    _assert_sealed(driver, tmp_path)


def test_robustness_accepts_the_registered_labels(driver, grid_phase_b):
    manifest = driver.load_manifest(grid_phase_b["manifest_path"])
    adversaries = driver.robustness_common_adversaries(manifest)
    assert {c: a.label for c, a in adversaries.items()} == {
        "staller": "br_s1",
        "distressed": "br_d1",
    }


def test_frontier_rows_cover_all_three_conditions(phase_b_run):
    report = phase_b_run["report"]
    frontier = report["frontier"]
    assert frontier["policy_labels"] == ["F10", "F20", "F30"]
    assert frontier["source"] == "src/negotiation/frontier_policies.py"
    assert set(frontier["conditions"]) == {"staller", "distressed", "cooperative"}
    for cond, block in frontier["conditions"].items():
        labels = [row["label"] for row in block["policies"]]
        assert labels == ["F10", "F20", "F30"]
        for row in block["policies"]:
            assert row["kind"] == "fixed_untuned_frontier"
            assert row["source"] == "src/negotiation/frontier_policies.py"
            assert row["n_cells"] == 2  # 2 scenarios x 1 seed
            assert row["new_cells"] == 2  # never shared with a tuned policy
            assert len(row["per_cell_ids"]) == 2
            assert len(row["per_cell_creditor_rewards"]) == 2
    # The A4.3 disclosure travels with the section, verbatim in substance.
    assert "one-dimensional slice" in frontier["disclosure"]
    assert "ESC does not lie on the line" in frontier["disclosure"]
    assert "not be reported as a path from COOP to ESC" in frontier["disclosure"]
    assert report["decisions"]["include_frontier"] is True


def test_robustness_matrix_cells_pairing_and_dedicated_marking(phase_b_run):
    report = phase_b_run["report"]
    robustness = report["robustness"]
    assert robustness["common_adversaries"] == {
        "staller": "br_s1",
        "distressed": "br_d1",
    }
    # Both fixed disclosures are present: A4.5 and A3.5.
    assert "upward-biased" in robustness["upward_bias_disclosure"]
    assert "ORDERING across creditors" in robustness["upward_bias_disclosure"]
    assert "biased" in robustness["dedicated_adversary_disclosure"]
    assert (
        "dedicated_adversary=true" in robustness["dedicated_adversary_disclosure"]
    )
    for adv_cond, block in robustness["conditions"].items():
        # Every BO creditor from both conditions plays this adversary.
        assert [c["creditor_label"] for c in block["cells"]] == [
            "s-bo-r1",
            "d-bo-r1",
        ]
        designated = report["decisions"]["designated_frozen_creditor"][adv_cond][
            "label"
        ]
        for cell in block["cells"]:
            assert cell["adversary_condition"] == adv_cond
            assert cell["n_cells"] == 2
            # The dedicated adversary is marked from the manifest's designated
            # field, never hard-coded.
            assert cell["dedicated_adversary"] == (
                cell["creditor_label"] == designated
            )
            if cell["dedicated_adversary"]:
                # The designated creditor vs its own adversary is the block C
                # cell set; with block C in the same run it is all cache hits.
                assert cell["cache_hits"] == cell["n_cells"]
                assert "biased against it" in cell["dedicated_adversary_note"]
            # Blocks A and B ran in this invocation, so every baseline is in
            # the cache and every cell is paired.
            assert cell["paired"] is True
            fall = cell["paired_fall"]
            assert fall["n_paired_cells"] == 2
            assert fall["creditor_gap"] == pytest.approx(
                fall["mean_creditor_vs_fixed"] - fall["mean_creditor_vs_br"]
            )


def test_robustness_reports_unpaired_when_baselines_are_absent(
    driver, grid_phase_b, tmp_path
):
    """No baseline is ever generated to complete a pair: with blocks A and B
    absent (and their cells not in the cache), every cell reports paired=false
    and carries no paired_fall."""
    code = _run(
        driver,
        grid_phase_b,
        tmp_path,
        "--blocks",
        "D",
        "--include-robustness",
        "--unlock-test-set",
        "--unlock-reason",
        "robustness without baselines",
    )
    assert code == 0
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    for block in report["robustness"]["conditions"].values():
        for cell in block["cells"]:
            assert cell["paired"] is False
            assert cell["paired_fall"] is None
            # The adversary row itself still ran and is reported.
            assert cell["n_cells"] == 2
            assert isinstance(cell["mean_creditor_reward"], float)


def test_phase_b_cache_reuse_and_totals(phase_b_run):
    """Nothing is generated twice across the whole extended grid.

    At 2 scenarios x 1 seed: the default grid generates 22 new cells with 4
    block C hits (see test_total_new_cells_excludes_the_shared_rows). Block F
    adds 3 policies x 2 scenarios x 3 conditions = 18 new cells. Block R
    requests 16 cells (2 creditors x 2 conditions x (adversary + baseline
    rows) x 2 scenarios): the two dedicated adversary rows hit block C (4),
    all four baseline rows hit blocks A and B (8), and the two held-out
    adversary rows are the only new cells (4).
    """
    measured = phase_b_run["report"]["measured"]
    assert measured["cells_requested"] == 60
    assert measured["cache_hits"] == 16
    assert measured["new_cells"] == 44
    assert measured["negotiations_paid"] == measured["new_cells"]
    assert measured["total_cost_usd"] == 0.0
    cache_files = list(
        Path(phase_b_run["report"]["environment"]["cache_dir"]).rglob("*.json")
    )
    assert len(cache_files) == measured["new_cells"]
    forecast = phase_b_run["report"]["budget_forecast"]
    assert forecast["per_block"]["frontier"]["cells"] == 18
    assert forecast["per_block"]["robustness"]["cells"] == 8
    assert forecast["seed_overrides_by_block"] == {"frontier": 1, "robustness": 1}


def test_phase_b_banner_lists_the_new_blocks(driver, grid_phase_b, tmp_path, capsys):
    code = _run(
        driver,
        grid_phase_b,
        tmp_path,
        "--include-frontier",
        "--include-robustness",
        "--unlock-test-set",
        "--unlock-reason",
        "banner check",
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "block F frontier" in out
    assert "['F10', 'F20', 'F30']" in out
    assert "block R robustness" in out
    assert "br_s1 (staller), br_d1 (distressed)" in out
    # The per-block forecast lines carry the new blocks' cell and negotiation
    # counts exactly as they do for blocks A to D.
    assert "block frontier    : 18 cells -> 18 negotiations" in out
    assert "block robustness  : 8 cells -> 8 negotiations" in out


# ---------------------------------------------------------------------------
# 13. Phase B: the section 3.3 cooperative cross-evaluation (--include-coop-cross)
# ---------------------------------------------------------------------------

def _coop_report(
    path: Path, *, theta: list[float], rng_seed: int, mode: str = "real"
) -> Path:
    """A cooperative-tuned Step 1 run report, the section 3.3 source shape."""
    path.write_text(
        json.dumps(
            {
                "tag": f"step1_cooperative_{rng_seed}_{mode}",
                "mode": mode,
                "run_id": f"step1_cooperative_{rng_seed}_{mode}-1",
                "debtor_type": "cooperative",
                "rng_seed": rng_seed,
                **_environment_block(),
                "bo_config": {"sobol_seed": 301, "n_total_evaluations": 30},
                "confirm": {
                    "scores": [0.6, 0.8],
                    "winner_index": 1,
                    "winner_theta": theta,
                    "winner_score": 0.8,
                },
            }
        )
    )
    return path


@pytest.fixture()
def coop_reports(tmp_path) -> list[Path]:
    reports = tmp_path / "coop_reports"
    reports.mkdir()
    return [
        _coop_report(
            reports / "coop_a.json", theta=_creditor_theta(0.1), rng_seed=20260821
        ),
        _coop_report(
            reports / "coop_b.json", theta=_creditor_theta(-0.1), rng_seed=20260822
        ),
    ]


@pytest.fixture()
def coop_cross_run(driver, grid, tmp_path, coop_reports) -> dict:
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(coop_reports[0]),
        "--coop-cross-report",
        str(coop_reports[1]),
        "--unlock-test-set",
        "--unlock-reason",
        "section 3.3 mock rehearsal",
    )
    assert code == 0
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    return {"report": report, "tmp_path": tmp_path}


def test_coop_cross_flag_is_off_by_default_and_changes_nothing(driver, mock_run):
    """REGRESSION. Without the flag: parser default off, no grid block, no
    report section, exactly the pre-3.3 behaviour."""
    parsed = driver.build_parser().parse_args(["--manifest", "x"])
    assert parsed.include_coop_cross is False
    assert parsed.coop_cross_report is None
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
    )
    assert "cooperative_cross" not in cells
    report = mock_run["report"]
    assert "cooperative_cross" not in report
    assert report["decisions"]["include_coop_cross"] is False
    assert report["decisions"]["coop_cross_reports"] == []


def test_coop_cross_pinned_cell_counts(driver):
    """The section 3.3 grid, pinned by the numbers DESIGN released against:
    N policies x (18 + 15 + 17) scenarios; at N=2 that is 100 cells, and at
    S=2 200 negotiations, about 6.34 USD at the measured 0.0317 unit cost."""
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
        include_coop_cross=True,
        coop_cross_policies=2,
    )
    assert cells["cooperative_cross"] == {
        "staller": 36,
        "distressed": 30,
        "cooperative": 34,
    }
    assert sum(cells["cooperative_cross"].values()) == 100
    # The default blocks are untouched by the flag.
    assert sum(sum(v.values()) for k, v in cells.items() if k in "ABCD") == 420
    forecast = driver.budget_forecast(
        cells,
        seeds_by_condition={"staller": 2, "distressed": 2, "cooperative": 2},
        seed_overrides_by_block={"cooperative_cross": 2},
    )
    assert forecast["per_block"]["cooperative_cross"]["cells"] == 100
    assert forecast["per_block"]["cooperative_cross"]["negotiations"] == 200
    assert 200 * driver.UNIT_COST_FORECAST_USD == pytest.approx(6.34)
    # One report (the second replicate not yet existing) is exactly half.
    one = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
        include_coop_cross=True,
        coop_cross_policies=1,
    )
    assert sum(one["cooperative_cross"].values()) == 50


def test_coop_cross_ignores_per_condition_seed_topups_in_the_forecast(driver):
    """Like blocks F and R, the cross-evaluation runs at the base --seeds
    block on every condition and takes no per-condition top-up."""
    cells = driver.grid_cells(
        policies_by_condition={"staller": 8, "distressed": 3},
        bo_policies_by_condition={"staller": 3, "distressed": 3},
        br_debtors_by_condition={"staller": 2, "distressed": 2},
        scenarios_by_condition=AUTHORITATIVE_SCENARIOS,
        cooperative_scenarios=AUTHORITATIVE_COOPERATIVE_SCENARIOS,
        include_coop_cross=True,
        coop_cross_policies=2,
    )
    topped = driver.budget_forecast(
        cells,
        seeds_by_condition={"staller": 2, "distressed": 3, "cooperative": 3},
        seed_overrides_by_block={"cooperative_cross": 2},
    )
    assert topped["per_block"]["cooperative_cross"]["negotiations"] == 200


def test_coop_cross_report_without_the_flag_is_refused(
    driver, grid, tmp_path, coop_reports, capsys
):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--coop-cross-report",
        str(coop_reports[0]),
        "--unlock-test-set",
        "--unlock-reason",
        "flagless report path",
    )
    assert code == 2
    assert "--include-coop-cross" in capsys.readouterr().out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_flag_without_a_report_is_refused(driver, grid, tmp_path, capsys):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--unlock-test-set",
        "--unlock-reason",
        "reportless flag",
    )
    assert code == 2
    assert "at least one --coop-cross-report" in capsys.readouterr().out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_refuses_a_non_cooperative_report(driver, grid, tmp_path, capsys):
    """The report must declare debtor_type cooperative; a staller-tuned run
    under this flag would silently change the section's meaning."""
    stray = _bo_report(
        tmp_path / "staller_as_coop.json",
        condition="staller",
        theta=_creditor_theta(0.1),
        tag="step1_staller_stray",
    )
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(stray),
        "--unlock-test-set",
        "--unlock-reason",
        "wrong condition",
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "cooperative" in out and "staller" in out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_refuses_a_report_without_an_rng_seed(
    driver, grid, tmp_path, coop_reports, capsys
):
    data = json.loads(coop_reports[0].read_text())
    del data["rng_seed"]
    seedless = tmp_path / "coop_seedless.json"
    seedless.write_text(json.dumps(data))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(seedless),
        "--unlock-test-set",
        "--unlock-reason",
        "seedless report",
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "rng_seed" in out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_refuses_duplicate_rng_seeds(
    driver, grid, tmp_path, coop_reports, capsys
):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(coop_reports[0]),
        "--coop-cross-report",
        str(coop_reports[0]),
        "--unlock-test-set",
        "--unlock-reason",
        "duplicate report",
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "coop_20260821" in out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_real_mode_refuses_a_mock_source(
    driver, grid, tmp_path, capsys
):
    mock_coop = _coop_report(
        tmp_path / "coop_mock.json",
        theta=_creditor_theta(0.1),
        rng_seed=20260821,
        mode="mock",
    )
    code = _run_real(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(mock_coop),
        "--unlock-test-set",
        "--unlock-reason",
        "would have evaluated a mock policy",
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "MOCK-mode" in out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_environment_mismatch_is_refused_before_the_unlock(
    driver, grid, tmp_path, coop_reports, capsys
):
    data = json.loads(coop_reports[0].read_text())
    data["round_cap"] = 12
    drifted = tmp_path / "coop_drifted.json"
    drifted.write_text(json.dumps(data))
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(drifted),
        "--unlock-test-set",
        "--unlock-reason",
        "environment drift",
    )
    assert code == 2
    out = capsys.readouterr().out
    assert "REFUSED" in out and "round_cap" in out
    assert "cooperative_cross/coop_20260821" in out
    _assert_sealed(driver, tmp_path)


def test_coop_cross_rows_cover_all_three_conditions(coop_cross_run):
    report = coop_cross_run["report"]
    section = report["cooperative_cross"]
    assert section["kind"] == "cooperative_tuned_cross"
    assert set(section["conditions"]) == {"staller", "distressed", "cooperative"}
    assert [p["label"] for p in section["policies"]] == [
        "coop_20260821",
        "coop_20260822",
    ]
    for cond, block in section["conditions"].items():
        labels = [row["label"] for row in block["policies"]]
        assert labels == ["coop_20260821", "coop_20260822"]
        assert block["seeds"] == [1]
        for row in block["policies"]:
            assert row["kind"] == "cooperative_tuned_cross"
            assert row["rng_seed"] in (20260821, 20260822)
            assert row["source_report"].endswith(".json")
            assert row["tuned_condition"] == "cooperative"
            assert row["n_cells"] == 2  # 2 scenarios x 1 seed
            assert len(row["per_cell_ids"]) == 2
            assert len(row["per_cell_creditor_rewards"]) == 2
    assert report["decisions"]["include_coop_cross"] is True
    assert len(report["decisions"]["coop_cross_reports"]) == 2


def test_coop_cross_out_of_condition_mean_is_the_unweighted_condition_mean(
    coop_cross_run,
):
    """The A5.2 straddle quantity per the 2026-08-22 DESIGN ANSWER: the
    unweighted mean of the staller and distressed condition means (G3G4I2
    item 10, cross-stratum aggregates are unweighted primary), with the
    cell-pooled mean stored alongside as a diagnostic only; stored, never
    adjudicated."""
    section = coop_cross_run["report"]["cooperative_cross"]
    means = section["out_of_condition_mean_by_policy"]
    pooled_means = section["out_of_condition_cell_pooled_by_policy"]
    n_cells = section["out_of_condition_n_cells_by_policy"]
    assert set(means) == {"coop_20260821", "coop_20260822"}
    for label in means:
        pooled = []
        condition_means = []
        for cond in ("staller", "distressed"):
            row = next(
                r
                for r in section["conditions"][cond]["policies"]
                if r["label"] == label
            )
            cells = row["per_cell_creditor_rewards"]
            pooled.extend(cells)
            condition_means.append(sum(cells) / len(cells))
        assert n_cells[label] == len(pooled) == 4  # 2 conds x 2 scen x 1 seed
        assert means[label] == pytest.approx(
            sum(condition_means) / len(condition_means)
        )
        assert pooled_means[label] == pytest.approx(sum(pooled) / len(pooled))
        # The cooperative row exists but is excluded from the quantity.
        coop_row = next(
            r
            for r in section["conditions"]["cooperative"]["policies"]
            if r["label"] == label
        )
        assert coop_row["n_cells"] == 2
    assert "UNWEIGHTED" in section["out_of_condition_rule"]
    assert "diagnostic" in section["out_of_condition_rule"]
    assert "cooperative cells are excluded" in section["out_of_condition_rule"]
    assert "A5.2" in section["note"]
    assert "NOT by this runner" in section["note"]


def test_coop_cross_labels_are_deterministic_from_report_content(
    driver, grid, tmp_path, coop_reports
):
    """Argument order does not reach the rows: reports passed in reverse
    order produce the same labels in the same (seed-sorted) order."""
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(coop_reports[1]),
        "--coop-cross-report",
        str(coop_reports[0]),
        "--unlock-test-set",
        "--unlock-reason",
        "reversed argument order",
    )
    assert code == 0
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    section = report["cooperative_cross"]
    assert [p["label"] for p in section["policies"]] == [
        "coop_20260821",
        "coop_20260822",
    ]
    for block in section["conditions"].values():
        assert [row["label"] for row in block["policies"]] == [
            "coop_20260821",
            "coop_20260822",
        ]


def test_coop_cross_forecast_and_banner_count_the_block(
    driver, grid, tmp_path, coop_reports, capsys
):
    code = _run(
        driver,
        grid,
        tmp_path,
        "--include-coop-cross",
        "--coop-cross-report",
        str(coop_reports[0]),
        "--coop-cross-report",
        str(coop_reports[1]),
        "--unlock-test-set",
        "--unlock-reason",
        "banner check",
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "coop cross (3.3)" in out
    assert "['coop_20260821', 'coop_20260822']" in out
    # 2 policies x 2 scenarios x 3 conditions at 1 seed.
    assert "block cooperative_cross: 12 cells -> 12 negotiations" in out
    report = json.loads(
        (tmp_path / "out" / "test_eval_mock_report.json").read_text()
    )
    forecast = report["budget_forecast"]
    assert forecast["per_block"]["cooperative_cross"]["cells"] == 12
    assert forecast["seed_overrides_by_block"] == {"cooperative_cross": 1}
    measured = report["measured"]
    # The default grid generates 22 new cells with 4 block C hits; the cross
    # rows share nothing with the manifest policies, so all 12 are new.
    assert measured["cells_requested"] == 38
    assert measured["new_cells"] == 34
    assert measured["total_cost_usd"] == 0.0
