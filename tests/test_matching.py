"""Unit tests for the factored-out matched-cell rule (negotiation.matching).

The rule itself is pre-registered: where a protocol violation removed a cell
on one side of a paired comparison, the cell is dropped from both sides before
either is scored. These tests pin that behaviour, pin the unsanctioned
keep_clean_side variant the 2026-09-02 exclusion review needs, and check that
neither path can touch the sealed-split ledger.

All of it runs at zero cost: no API call, no negotiation, no cache write.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from negotiation import splits as splits_module
from negotiation.matching import (
    DROP_RULES,
    PREREGISTERED_DROP_RULE,
    MatchingError,
    is_violation,
    matched_cells,
    violation_reason,
)
from negotiation.schemas import (
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    LegalEscalation,
    Resolution,
    ScenarioSnapshot,
)

REPO = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Fixtures: the smallest thing the rule can read
# ---------------------------------------------------------------------------

def clean(resolution: str = "settled") -> dict:
    return {
        "derived_outcomes": {
            "resolution": resolution,
            "protocol_violation_reason": None,
        }
    }


def violated(reason: str = "creditor turn 2: malformed tool call") -> dict:
    return {
        "derived_outcomes": {
            "resolution": "protocol_violation",
            "protocol_violation_reason": reason,
        }
    }


def grid(*cells) -> dict:
    return {c: clean() for c in cells}


A1, A2, B1 = ("s_a", 1), ("s_a", 2), ("s_b", 1)


# ---------------------------------------------------------------------------
# The pre-registered rule
# ---------------------------------------------------------------------------

def test_the_default_rule_is_the_preregistered_one():
    assert PREREGISTERED_DROP_RULE == "both_sides"
    assert DROP_RULES == ("both_sides", "keep_clean_side")
    a, b = grid(A1, A2), grid(A1, A2)
    assert matched_cells(a, b).drop_rule == "both_sides"


def test_clean_cells_all_survive_on_both_sides():
    a, b = grid(A1, A2, B1), grid(A1, A2, B1)
    mc = matched_cells(a, b)
    assert mc.kept == (A1, A2, B1)
    assert mc.kept_a == mc.kept_b == mc.kept
    assert mc.dropped == ()


def test_a_violation_on_side_a_drops_the_cell_from_both_sides():
    a = {A1: violated("debtor turn 5: malformed"), A2: clean(), B1: clean()}
    b = grid(A1, A2, B1)
    mc = matched_cells(a, b)
    assert mc.kept == (A2, B1)
    assert mc.kept_a == mc.kept_b == (A2, B1)
    assert [d["cell"] for d in mc.dropped] == [A1]
    assert mc.dropped[0]["dropped_because"] == "violation_on_a"
    assert mc.dropped[0]["dropped_from"] == "both"
    assert mc.dropped[0]["violation_reason"] == "debtor turn 5: malformed"


def test_a_violation_on_side_b_drops_the_cell_from_both_sides():
    a = grid(A1, A2, B1)
    b = {A1: clean(), A2: clean(), B1: violated("creditor turn 6: malformed")}
    mc = matched_cells(a, b)
    assert mc.kept == (A1, A2)
    assert mc.kept_a == mc.kept_b == (A1, A2)
    assert mc.dropped[0]["dropped_because"] == "violation_on_b"
    assert mc.dropped[0]["violation_reason"] == "creditor turn 6: malformed"


def test_a_violation_on_both_sides_is_dropped_once_from_both():
    a = {A1: violated("a side"), A2: clean()}
    b = {A1: violated("b side"), A2: clean()}
    for rule in DROP_RULES:
        mc = matched_cells(a, b, drop_rule=rule)
        assert mc.kept == (A2,)
        assert mc.kept_a == mc.kept_b == (A2,)
        assert len(mc.dropped) == 1
        assert mc.dropped[0]["dropped_from"] == "both"
        # Side a is tested first, so its reason is the one reported.
        assert mc.dropped[0]["dropped_because"] == "violation_on_a"


# ---------------------------------------------------------------------------
# The unsanctioned variant
# ---------------------------------------------------------------------------

def test_keep_clean_side_keeps_the_counterpart_of_a_violation_on_a():
    a = {A1: violated(), A2: clean(), B1: clean()}
    b = grid(A1, A2, B1)
    mc = matched_cells(a, b, drop_rule="keep_clean_side")
    assert mc.kept_a == (A2, B1)
    assert mc.kept_b == (A1, A2, B1)
    assert mc.kept == (A2, B1)
    assert mc.dropped[0]["dropped_because"] == "violation_on_a"
    assert mc.dropped[0]["dropped_from"] == "a"


def test_keep_clean_side_keeps_the_counterpart_of_a_violation_on_b():
    a = grid(A1, A2, B1)
    b = {A1: clean(), A2: clean(), B1: violated()}
    mc = matched_cells(a, b, drop_rule="keep_clean_side")
    assert mc.kept_a == (A1, A2, B1)
    assert mc.kept_b == (A1, A2)
    assert mc.dropped[0]["dropped_from"] == "b"


def test_the_two_rules_agree_whenever_nothing_is_flagged():
    a, b = grid(A1, A2, B1), grid(A1, A2, B1)
    both = matched_cells(a, b, drop_rule="both_sides")
    clean_side = matched_cells(a, b, drop_rule="keep_clean_side")
    assert both.kept_a == clean_side.kept_a
    assert both.kept_b == clean_side.kept_b
    assert both.dropped == clean_side.dropped == ()


# ---------------------------------------------------------------------------
# Missing cells
# ---------------------------------------------------------------------------

def test_a_cell_missing_on_one_side_is_dropped_from_both_under_either_rule():
    a = grid(A1, A2)
    b = grid(A1, B1)
    for rule in DROP_RULES:
        mc = matched_cells(a, b, drop_rule=rule)
        assert mc.kept == mc.kept_a == mc.kept_b == (A1,)
        reasons = {d["cell"]: d["dropped_because"] for d in mc.dropped}
        assert reasons == {A2: "missing_on_b", B1: "missing_on_a"}
        assert all(d["dropped_from"] == "both" for d in mc.dropped)
        assert all(d["violation_reason"] is None for d in mc.dropped)


def test_missing_beats_violation_in_the_precedence_order():
    a = grid(A1)
    b = {A1: clean(), B1: violated()}
    mc = matched_cells(a, b)
    assert {d["cell"]: d["dropped_because"] for d in mc.dropped} == {
        B1: "missing_on_a"
    }


# ---------------------------------------------------------------------------
# Loud failures
# ---------------------------------------------------------------------------

def test_an_empty_intersection_raises():
    a = grid(A1)
    b = grid(B1)
    with pytest.raises(MatchingError, match="share no cell"):
        matched_cells(a, b)


def test_every_shared_cell_violated_raises():
    a = {A1: violated()}
    b = {A1: clean()}
    with pytest.raises(MatchingError, match="share no cell"):
        matched_cells(a, b)


def test_two_empty_sides_raise():
    with pytest.raises(MatchingError, match="both sides are empty"):
        matched_cells({}, {})


def test_an_unknown_drop_rule_raises():
    a, b = grid(A1), grid(A1)
    with pytest.raises(MatchingError, match="unknown drop_rule"):
        matched_cells(a, b, drop_rule="whatever_is_convenient")  # type: ignore[arg-type]


def test_a_record_without_derived_outcomes_raises():
    with pytest.raises(MatchingError, match="no derived_outcomes"):
        matched_cells({A1: {"nope": True}}, {A1: clean()})


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------

def test_the_result_is_deterministic_and_sorted():
    cells = [("s_c", 2), ("s_a", 3), ("s_b", 1), ("s_a", 1)]
    a = {c: clean() for c in cells}
    b = {c: clean() for c in reversed(cells)}
    a[("s_b", 1)] = violated()
    first = matched_cells(a, b)
    second = matched_cells(dict(reversed(list(a.items()))), b)
    assert first == second
    assert first.kept == tuple(sorted(first.kept))
    assert first.to_dict() == second.to_dict()


def test_to_dict_is_json_serialisable():
    a = {A1: violated(), A2: clean()}
    b = grid(A1, A2)
    payload = json.dumps(matched_cells(a, b).to_dict())
    assert "violation_on_a" in payload


# ---------------------------------------------------------------------------
# Real CachedRecord objects, not only dicts
# ---------------------------------------------------------------------------

def _record(resolution: Resolution, reason: str | None = None) -> CachedRecord:
    return CachedRecord(
        scenario_id="s_a",
        seed=1,
        policy_hash="p" * 8,
        config_hash="c" * 8,
        scenario=ScenarioSnapshot(
            scenario_id="s_a",
            creditor_sme_size="micro",
            debtor_type="staller",
            debtor_ability_to_pay="able",
            invoice_amount_gbp=1000.0,
            invoice_size_band="small",
            chip_value_gbp=10.0,
        ),
        transcript=[],
        derived_outcomes=DerivedOutcomes(
            resolution=resolution,
            legal_escalation=LegalEscalation.NONE,
            protocol_violation_reason=reason,
        ),
        examiner=ExaminerScore(ran=False),
    )


def test_pydantic_cached_records_are_accepted():
    viol = _record(Resolution.PROTOCOL_VIOLATION, "creditor turn 2: malformed")
    ok = _record(Resolution.SETTLED)
    assert is_violation(viol) is True
    assert is_violation(ok) is False
    assert violation_reason(viol) == "creditor turn 2: malformed"
    assert violation_reason(ok) is None
    mc = matched_cells({A1: viol, A2: ok}, {A1: ok, A2: ok})
    assert mc.kept == (A2,)
    assert mc.dropped[0]["violation_reason"] == "creditor turn 2: malformed"


def test_a_timeout_is_not_a_violation():
    assert is_violation(_record(Resolution.TIMEOUT)) is False
    assert is_violation(_record(Resolution.BROKEN_DOWN)) is False


# ---------------------------------------------------------------------------
# Against the real disputed cells of the 2026-09-02 exclusion review
# ---------------------------------------------------------------------------

CACHE = REPO / "results" / "test_eval_cache"
S3_REPORT = REPO / "results" / "test_eval_real_s3_report.json"

real_corpus = pytest.mark.skipif(
    not (CACHE.exists() and S3_REPORT.exists()),
    reason="the sealed test-evaluation cache is not present in this checkout",
)


def _rows_for(family: str, condition: str, label: str):
    from negotiation.test_eval_loader import load_test_eval_report

    report = load_test_eval_report(S3_REPORT)
    row = report.one(family=family, condition=condition, label=label)
    return row.restrict_seeds((1, 2, 3))


@real_corpus
def test_the_rq3_distressed_disputed_cell_matches_the_authoritative_counts():
    coop = _rows_for("D", "distressed", "COOP")
    esc = _rows_for("D", "distressed", "ESC")
    mc = matched_cells(coop.records(), esc.records())
    assert len(coop.grid_cells) == len(esc.grid_cells) == 45
    assert mc.n_kept == 44
    assert [d["cell"] for d in mc.dropped] == [("ukb2b_117", 1)]
    assert mc.dropped[0]["dropped_because"] == "violation_on_a"
    variant = matched_cells(
        coop.records(), esc.records(), drop_rule="keep_clean_side"
    )
    assert (len(variant.kept_a), len(variant.kept_b)) == (44, 45)


@real_corpus
def test_the_rq4_staller_disputed_cell_matches_the_authoritative_counts():
    fixed = _rows_for("C", "staller", "fixed-debtor-v2")
    br_s1 = _rows_for("C", "staller", "br_s1")
    mc = matched_cells(fixed.records(), br_s1.records())
    assert len(fixed.grid_cells) == len(br_s1.grid_cells) == 54
    assert mc.n_kept == 53
    assert [d["cell"] for d in mc.dropped] == [("ukb2b_103", 2)]
    assert mc.dropped[0]["dropped_because"] == "violation_on_b"
    variant = matched_cells(
        fixed.records(), br_s1.records(), drop_rule="keep_clean_side"
    )
    assert (len(variant.kept_a), len(variant.kept_b)) == (54, 53)


# ---------------------------------------------------------------------------
# The seal
# ---------------------------------------------------------------------------

@real_corpus
def test_the_register_build_never_touches_the_sealed_split_ledger(monkeypatch):
    """Neither the matcher nor the register's own machinery may ledger.

    The rule and the register read cached records and the scenario_id ->
    stratum map. Neither is an access to the held-out scenarios, so neither
    may append a line to results/test_set_ledger.md: a ledger line for an
    access that is not happening would corrupt the audit trail of the seal.
    """
    import importlib.util
    import sys

    def _boom(*a, **k):  # pragma: no cover - the assertion is that it is unreachable
        raise AssertionError(
            "the matched-cells register reached splits._append_test_unlock_ledger"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _boom)
    monkeypatch.setattr(
        splits_module,
        "load_scenarios",
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("the register called splits.load_scenarios")
        ),
    )

    ledger = REPO / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    spec = importlib.util.spec_from_file_location(
        "build_matched_cells_register",
        REPO / "scripts" / "build_matched_cells_register.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_matched_cells_register"] = module
    spec.loader.exec_module(module)

    from negotiation.config import load_weights
    from negotiation.test_eval_loader import test_scenario_strata

    reports = module.load_reports(REPO / "results")
    by_prefix = module.label_map(reports)
    rows = module.build_rows(
        CACHE,
        weights=load_weights(REPO / "config" / "weights.json"),
        by_prefix=by_prefix,
    )
    register = module.Register(rows)
    strata = test_scenario_strata()
    assert strata, "the stratum map must be non-empty"
    disputed = module.build_disputed_cells(register, reports, b=50, seed=1)
    assert set(disputed["comparisons"]) == {
        "rq3_distressed_coop_minus_esc",
        "rq4_staller_br_s1_creditor_gap",
    }

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the sealed-split ledger was modified by the register"


@real_corpus
def test_exactly_five_records_are_flagged_and_none_carries_a_reward(monkeypatch):
    """The register's own invariant, checked here rather than only at runtime."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "build_matched_cells_register_2",
        REPO / "scripts" / "build_matched_cells_register.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    from negotiation.config import load_weights

    reports = module.load_reports(REPO / "results")
    rows = module.build_rows(
        CACHE,
        weights=load_weights(REPO / "config" / "weights.json"),
        by_prefix=module.label_map(reports),
    )
    flagged = [r for r in rows if r["violation"]]
    assert len(rows) == module.EXPECTED_N_RECORDS
    assert len(flagged) == module.EXPECTED_N_VIOLATIONS
    for r in flagged:
        assert r["creditor_reward_w030"] is None
        assert r["reason"]
        assert r["outcome"] == "protocol_violation"
        assert r["creditor_reward_w030_if_reclassified"] is not None
    for r in rows:
        if not r["violation"]:
            assert r["creditor_reward_w030"] is not None
            assert r["reason"] is None
