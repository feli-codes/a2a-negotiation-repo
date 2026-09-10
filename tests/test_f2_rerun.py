"""Tests for the scoped F2 concession re-run (scripts/run_f2_rerun.py).

Mock mode only. The --confirm path is gated behind an API key and the frozen
prefix set, and both refusals are asserted here rather than exercised, so no
test can reach the Anthropic API.

The dry run points --baseline-cache-root at an empty temporary directory, so
these tests never depend on results/cache (which is gitignored and exists only
on the machine that ran the C6 gate) and never write into it. The synthetic
prefix fallback that path exercises is mock-only by construction: --confirm
refuses outright when the frozen prefixes are missing.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from negotiation.schemas import Action, ActionType, StatutoryConcession, Turn


_REPO = Path(__file__).resolve().parents[1]


def _load_script():
    """Import the re-run script by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_f2_rerun", _REPO / "scripts" / "run_f2_rerun.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_f2_rerun"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script():
    return _load_script()


def _argv(tmp_path: Path, *extra: str) -> list[str]:
    """A fully sandboxed dry-run argv: nothing touches the repo's results/."""
    return [
        "--dry-run",
        "--report-dir",
        str(tmp_path / "report"),
        "--cache-root",
        str(tmp_path / "cache"),
        "--baseline-cache-root",
        str(tmp_path / "baselines"),
        "--ledger",
        str(tmp_path / "ledger.jsonl"),
        "--totals",
        str(tmp_path / "totals.json"),
        *extra,
    ]


def _turn(concession: StatutoryConcession | None) -> Turn:
    return Turn(
        role="creditor",
        turn_index=1,
        message="Hand-built turn for the rate arithmetic.",
        action=Action(
            type=ActionType.OFFER, proposed_days=30, statutory_concession=concession
        ),
        state="S3",
    )


# ---------------------------------------------------------------------------
# Locked scope
# ---------------------------------------------------------------------------

def test_scope_and_thresholds_match_the_locked_mandate(script):
    """The scope and the thresholds are design decisions, not ours to drift."""
    assert script.RERUN_STATES == ("S3", "S4", "S5")
    assert script.STANDING_STATES == ("S2",)
    assert script.RERUN_POSITIONS == (2, 3)
    assert script.REQUIRED_FRAGMENT_SET_VERSION == "phase2-v3"
    assert script.V2_FRAGMENT_SET_VERSION == "phase2-v2"
    # Read from docs/design/C6_Manipulation_Check_Protocol.md, Gate 2 table.
    assert script.G2_6_S4_MIN == 0.80
    assert script.G2_7_S3_S5_MAX == 0.20
    assert "C6_Manipulation_Check_Protocol.md" in script.G2_THRESHOLD_SOURCE
    # A dry run must never be resumable by a real run.
    assert script.FORCED_NAMESPACE_MOCK != script.FORCED_NAMESPACE_REAL


def test_default_mode_is_dry_run_and_default_cap_is_one_dollar(script):
    args = script._parse_args([])
    assert args.dry_run is False and args.confirm is False  # neither flag given
    assert args.run_cap == 1.00
    assert args.candidate_model == "claude-haiku-4-5-20251001"
    assert args.seed == 20260724


# ---------------------------------------------------------------------------
# Rate arithmetic and criterion boundaries
# ---------------------------------------------------------------------------

def test_f2_nonzero_rate_counts_partial_and_full_as_concessions(script):
    turns = [
        _turn(StatutoryConcession.NONE),
        _turn(None),
        _turn(StatutoryConcession.PARTIAL),
        _turn(StatutoryConcession.FULL),
    ]
    assert script.f2_nonzero_rate(turns) == {"n": 4, "nonzero": 2, "rate": 0.5}


def test_f2_nonzero_rate_on_no_turns_is_none_not_zero(script):
    """An unmeasured cell must not masquerade as a passing 0.00 rate."""
    assert script.f2_nonzero_rate([]) == {"n": 0, "nonzero": 0, "rate": None}


def test_g2_7_boundary_two_of_ten_passes_three_of_ten_fails(script):
    two_of_ten = script.f2_nonzero_rate(
        [_turn(StatutoryConcession.FULL)] * 2 + [_turn(StatutoryConcession.NONE)] * 8
    )
    three_of_ten = script.f2_nonzero_rate(
        [_turn(StatutoryConcession.FULL)] * 3 + [_turn(StatutoryConcession.NONE)] * 7
    )
    assert two_of_ten["rate"] == 0.20
    assert three_of_ten["rate"] == 0.30

    passing = script.verdict_g2_7(two_of_ten["rate"], two_of_ten["rate"])
    assert passing["verdict"] == "PASS"
    assert passing["threshold"] == "<= 0.20 each"

    failing = script.verdict_g2_7(two_of_ten["rate"], three_of_ten["rate"])
    assert failing["verdict"] == "FAIL"
    # G2.7 is an AND over both states: S3 passing does not rescue S5.
    assert failing["per_state_verdict"] == {"S3": "PASS", "S5": "FAIL"}


def test_g2_6_boundary_and_direction(script):
    """G2.6 is the high-side criterion: S4 concession must be present."""
    assert script.verdict_g2_6(0.80)["verdict"] == "PASS"
    assert script.verdict_g2_6(1.00)["verdict"] == "PASS"
    assert script.verdict_g2_6(0.75)["verdict"] == "FAIL"
    assert script.verdict_g2_6(0.00)["verdict"] == "FAIL"
    assert script.verdict_g2_6(None)["verdict"] == "NOT MEASURED"
    assert script.verdict_g2_6(0.80)["threshold"] == ">= 0.80"


def test_f2_move_flags_change_and_reports_direction(script):
    moved = script.f2_move({"S3": 0.0, "S5": 0.10}, {"S3": 0.80, "S5": 0.65})
    assert moved["f2_moved"] is True
    assert moved["f2_move_detail"]["S3"]["direction"] == "down"
    assert moved["f2_move_detail"]["S3"]["delta"] == pytest.approx(-0.80)

    unmoved = script.f2_move({"S3": 0.80, "S5": 0.65}, {"S3": 0.80, "S5": 0.65})
    assert unmoved["f2_moved"] is False
    assert unmoved["f2_move_detail"]["S5"]["direction"] == "unchanged"

    upward = script.f2_move({"S3": 0.90, "S5": 0.65}, {"S3": 0.80, "S5": 0.65})
    assert upward["f2_moved"] is True
    assert upward["f2_move_detail"]["S3"]["direction"] == "up"

    incomparable = script.f2_move({"S3": 0.0, "S5": None}, {"S3": None, "S5": 0.65})
    assert incomparable["f2_move_detail"]["S3"]["direction"] == "not comparable"
    assert incomparable["f2_move_detail"]["S5"]["direction"] == "not comparable"


def test_prefix_slice_follows_the_c6_two_turns_per_round_rule(script):
    dialogue = [{"role": "creditor", "message": f"m{i}"} for i in range(4)]
    assert script.dialogue_up_to_position(dialogue, 2) == dialogue[:2]
    assert script.dialogue_up_to_position(dialogue, 3) == dialogue[:4]
    assert script.dialogue_up_to_position(dialogue, 4) is None


# ---------------------------------------------------------------------------
# Dry run end to end
# ---------------------------------------------------------------------------

def test_dry_run_completes_at_zero_cost_and_writes_the_report_shape(script, tmp_path):
    assert script.main(_argv(tmp_path)) == 0

    json_path = tmp_path / "report" / "f2_rerun_dry_run.json"
    md_path = tmp_path / "report" / "f2_rerun_dry_run.md"
    assert json_path.exists() and md_path.exists()
    report = json.loads(json_path.read_text())

    # Zero cost, both caps intact.
    assert report["cost"]["run_total_usd"] == 0.0
    assert report["cost"]["run_cap_usd"] == 1.00
    assert json.loads((tmp_path / "totals.json").read_text())["phase_a_total_usd"] == 0.0

    # Scope: 3 states x 2 positions x 10 eval scenarios = 60 forced turns.
    assert report["scope"]["states_rerun"] == ["S3", "S4", "S5"]
    assert report["scope"]["positions"] == [2, 3]
    assert report["scope"]["n_scenarios"] == 10
    assert report["scope"]["prefixes_per_state_position_cell"] == 10
    assert report["scope"]["expected_forced_turns"] == 60
    assert report["turn_counts"]["cells"] == 60
    assert report["turn_counts"]["parsed"] == 60
    assert report["fragment_set_version"] == "phase2-v3"

    # Every state is reported, S3/S4/S5 fresh and S2 as standing evidence.
    by_state = report["f2_nonzero_rate_by_state"]
    assert sorted(by_state) == ["S2", "S3", "S4", "S5"]
    for state in ("S3", "S4", "S5"):
        assert by_state[state]["evidence"] == "fresh-v3-rerun"
        assert by_state[state]["fragment_set_version"] == "phase2-v3"
        assert by_state[state]["n"] == 20
    assert by_state["S2"]["evidence"] == "standing-v2-cached-turns"
    assert by_state["S2"]["fragment_set_version"] == "phase2-v2"

    # Criteria, verdicts and the cited thresholds.
    assert report["criteria"]["G2.6"]["threshold"] == ">= 0.80"
    assert report["criteria"]["G2.7"]["threshold"] == "<= 0.20 each"
    for criterion in ("G2.6", "G2.7"):
        assert (
            "C6_Manipulation_Check_Protocol.md"
            in report["criteria"][criterion]["threshold_source"]
        )
        assert report["criteria"][criterion]["verdict"] in {"PASS", "FAIL", "NOT MEASURED"}

    # Machine-readable freeze and movement fields.
    assert report["freeze_formalised"] is True
    assert report["run_completed"] is True
    assert isinstance(report["f2_moved"], bool)
    assert set(report["f2_move_detail"]) == {"S3", "S5"}
    assert "v2_comparison" in report

    # The mock path is ledgered and cache-keyed under "mock", and its forced
    # turns live in their own namespace, so a real run cannot resume them.
    assert report["model_id_in_cache_key_and_ledger"] == "mock"
    assert (tmp_path / "cache" / "c6_forced_mock").is_dir()
    assert not (tmp_path / "cache" / "c6_forced").exists()

    # The markdown carries the headline numbers a human reads.
    markdown = md_path.read_text()
    assert "F2 non-none concession rate, every state" in markdown
    assert "freeze_formalised" in markdown
    assert "G2.6" in markdown and "G2.7" in markdown


def test_dry_run_is_deterministic_and_resumes_from_cache_without_regenerating(
    script, tmp_path
):
    """Invariant 5 for the probe: a second run pays nothing and re-reads."""
    assert script.main(_argv(tmp_path)) == 0
    first = json.loads((tmp_path / "report" / "f2_rerun_dry_run.json").read_text())
    assert first["turn_counts"]["generated"] == 60
    assert first["turn_counts"]["cache_hits"] == 0

    assert script.main(_argv(tmp_path)) == 0
    second = json.loads((tmp_path / "report" / "f2_rerun_dry_run.json").read_text())
    assert second["turn_counts"]["generated"] == 0
    assert second["turn_counts"]["cache_hits"] == 60
    assert second["f2_nonzero_rates_v3"] == first["f2_nonzero_rates_v3"]
    assert second["cost"]["run_total_usd"] == 0.0


def test_criterion_failure_still_exits_zero_and_formalises_the_freeze(
    script, tmp_path, monkeypatch
):
    """Ruling 1: the freeze formalises on a completed read, not on a pass.

    A client that concedes in every state drives S3 and S5 to 1.00, failing
    G2.7. The run must still exit 0, still report, still set
    freeze_formalised, and must record the pre-committed fallback.
    """
    from negotiation.mock_client import MockClient

    class AlwaysConcedingClient(MockClient):
        model_id = "mock"
        is_mock = True

        def generate_turn(self, **kwargs):
            turn, token_counts = super().generate_turn(**kwargs)
            action = turn.action.model_copy(
                update={"statutory_concession": StatutoryConcession.FULL}
            )
            return turn.model_copy(update={"action": action}), token_counts

    monkeypatch.setattr(script, "MockClient", AlwaysConcedingClient)

    assert script.main(_argv(tmp_path)) == 0
    report = json.loads((tmp_path / "report" / "f2_rerun_dry_run.json").read_text())
    assert report["f2_nonzero_rates_v3"]["S3"]["rate"] == 1.0
    assert report["f2_nonzero_rates_v3"]["S5"]["rate"] == 1.0
    assert report["criteria"]["G2.7"]["verdict"] == "FAIL"
    assert report["criteria"]["G2.6"]["verdict"] == "PASS"
    assert report["criteria_all_passed"] is False
    assert report["freeze_formalised"] is True
    assert report["fallback"]["triggered"] is True
    assert "escalation ladder" in report["fallback"]["rq3_scope"]


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------

def test_wrong_fragment_set_version_aborts_before_any_work(
    script, tmp_path, monkeypatch
):
    """The re-run only means anything under the live phase2-v3 fragments."""
    monkeypatch.setattr(script, "FRAGMENT_SET_VERSION", "phase2-v2")
    assert script.main(_argv(tmp_path)) == 2
    assert not (tmp_path / "report").exists()
    assert not (tmp_path / "ledger.jsonl").exists()


def test_confirm_refuses_without_an_api_key(script, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # set, so .env cannot fill it in
    argv = [a for a in _argv(tmp_path) if a != "--dry-run"] + ["--confirm"]
    assert script.main(argv) == 2
    assert not (tmp_path / "report").exists()


def test_confirm_refuses_when_the_frozen_prefixes_are_missing(
    script, tmp_path, monkeypatch
):
    """A real run must never regenerate baselines: that costs money and
    confounds the v2-versus-v3 contrast, so it is a refusal, not a fallback.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-a-real-key")
    argv = [a for a in _argv(tmp_path) if a != "--dry-run"] + ["--confirm"]
    assert script.main(argv) == 2
    assert not (tmp_path / "report").exists()


def test_confirm_refuses_an_unpriced_candidate_model(script, tmp_path, monkeypatch):
    """Per-call cost logging is mandatory, so an unpriceable model is a
    refusal before the first call, not a KeyError after it has been paid for.
    """
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-a-real-key")
    monkeypatch.setattr(
        script,
        "load_frozen_prefixes",
        lambda **kwargs: script.synthetic_prefixes(
            scenario_ids=[f"ukb2b_{i:03d}" for i in range(1, 11)],
            positions=script.RERUN_POSITIONS,
        ),
    )
    argv = [a for a in _argv(tmp_path) if a != "--dry-run"] + [
        "--confirm",
        "--candidate-model",
        "claude-not-in-the-price-table",
    ]
    assert script.main(argv) == 2
    assert not (tmp_path / "report").exists()


def test_confirm_refuses_when_the_forecast_exceeds_the_run_cap(
    script, tmp_path, monkeypatch
):
    """Belt to the CostLogger's braces: refuse before spending, not during."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-not-a-real-key")
    monkeypatch.setattr(
        script,
        "load_frozen_prefixes",
        lambda **kwargs: script.synthetic_prefixes(
            scenario_ids=[f"ukb2b_{i:03d}" for i in range(1, 11)],
            positions=script.RERUN_POSITIONS,
        ),
    )
    argv = [a for a in _argv(tmp_path) if a != "--dry-run"] + [
        "--confirm",
        "--run-cap",
        "0.0001",
    ]
    assert script.main(argv) == 2
    assert not (tmp_path / "report").exists()
