"""Milestone 2 definition of done: 200 mock negotiations run clean, guards
enforced, and the legal-escalation axis derived correctly from the
realised state sequence.

Draw: 100 scenarios from the 120 train scenarios in data/splits.json,
stratified across the nine debtor_type x invoice_size_band cells
(per Q2 answer), times 2 seeds = 200 records.
"""

from collections import Counter

from negotiation import policy
from negotiation.cache import NegotiationCache
from negotiation.harness import run_vertical_slice, stratified_draw, summarise
from negotiation.orchestrator import OrchestrationConfig
from negotiation.prompts import realised_states
from negotiation.schemas import ActionType, LegalEscalation, Resolution
from negotiation.splits import load_scenarios


def test_dod_two_hundred_mock_negotiations_clean(tmp_path):
    train = load_scenarios("train")
    scenarios = stratified_draw(train, n=100, seed=20260723)
    assert len(scenarios) == 100

    # Strata coverage: every cell of the 9-cell grid is represented.
    cells = Counter((r["debtor_type"], r["invoice_size_band"]) for r in scenarios)
    assert len(cells) == 9, f"expected 9 strata cells, got {len(cells)}"
    assert all(v >= 10 for v in cells.values()), f"cell sizes too skewed: {cells}"

    cache = NegotiationCache(tmp_path / "cache")
    records = run_vertical_slice(scenarios, seeds=[1, 2], cache=cache)
    assert len(records) == 200

    # No unexpected crashes: all records are schema-valid CachedRecords.
    for r in records:
        assert r.transcript, "empty transcript"
        assert r.scenario_id in {s["scenario_id"] for s in scenarios}

    # Guard 1: creditor's first turn is always an OFFER.
    for r in records:
        assert r.transcript[0].role == "creditor"
        assert r.transcript[0].action.type == ActionType.OFFER

    # Guard 2: HOLD or ASK never appears before any OFFER.
    for r in records:
        seen_offer = False
        for turn in r.transcript:
            if turn.action.type == ActionType.OFFER:
                seen_offer = True
            elif turn.action.type in {ActionType.HOLD, ActionType.ASK}:
                assert seen_offer, (
                    f"{r.scenario_id} seed={r.seed}: hold/ask before offer"
                )

    # Escalation axis matches realised states (Q3).
    for r in records:
        states = realised_states(r.transcript)
        if "S5" in states:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.COURT_THREAT
        elif "S3" in states:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.STATUTORY
        else:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.NONE

    # Coverage: across 200 negotiations we hit both S3 and S5 at least once,
    # so the escalation axis is actually exercised.
    axis_seen = Counter(r.derived_outcomes.legal_escalation for r in records)
    assert axis_seen[LegalEscalation.STATUTORY] >= 1
    assert axis_seen[LegalEscalation.COURT_THREAT] >= 1

    # Q1 alarm: protocol_violation rate on the mock harness must be 0.
    summary = summarise(records)
    assert summary["protocol_violation_rate"] == 0.0

    # Cache round-trip: pick a few and read them back.
    for r in records[:5]:
        loaded = cache.read(r.config_hash, r.policy_hash, r.scenario_id, r.seed)
        assert loaded == r


def test_stratified_draw_is_deterministic():
    train = load_scenarios("train")
    a = [r["scenario_id"] for r in stratified_draw(train, n=50, seed=1)]
    b = [r["scenario_id"] for r in stratified_draw(train, n=50, seed=1)]
    assert a == b


def test_stratified_draw_totals_match_target():
    train = load_scenarios("train")
    draw = stratified_draw(train, n=100, seed=42)
    assert len(draw) == 100
    # No scenario appears twice.
    assert len({r["scenario_id"] for r in draw}) == 100


def test_vertical_slice_tuned_opener_path(tmp_path):
    """The 200-negotiation DoD gate above always runs the fixed-S2 default
    (OrchestrationConfig().creditor_initial_prior is None), so it never
    exercises the tuned-opener sampling path added by the C5 opener prior.
    This smaller slice wires creditor_initial_prior explicitly and checks
    the realised opening-state distribution and run cleanliness.
    """
    train = load_scenarios("train")
    scenarios = stratified_draw(train, n=25, seed=20260730)
    assert len(scenarios) == 25

    cache = NegotiationCache(tmp_path / "cache")
    cfg = OrchestrationConfig(creditor_initial_prior=policy.CREDITOR_INITIAL_PRIOR)
    records = run_vertical_slice(scenarios, seeds=[1, 2], cache=cache, config=cfg)
    assert len(records) == 50

    # No unexpected crashes: all records are schema-valid CachedRecords.
    for r in records:
        assert r.transcript, "empty transcript"
        assert r.scenario_id in {s["scenario_id"] for s in scenarios}

    # Guard 1: creditor's first turn is always an OFFER, regardless of the
    # opening tactical state drawn.
    for r in records:
        assert r.transcript[0].role == "creditor"
        assert r.transcript[0].action.type == ActionType.OFFER

    # Guard 2: HOLD or ASK never appears before any OFFER.
    for r in records:
        seen_offer = False
        for turn in r.transcript:
            if turn.action.type == ActionType.OFFER:
                seen_offer = True
            elif turn.action.type in {ActionType.HOLD, ActionType.ASK}:
                assert seen_offer, (
                    f"{r.scenario_id} seed={r.seed}: hold/ask before offer"
                )

    # Tuned-opener path: the realised opening state is the creditor's first
    # transcript turn's state, drawn from CREDITOR_INITIAL_PRIOR, which
    # carries zero mass on S5 (excluded from the opener support on realism
    # grounds; see policy.py).
    opening_states = Counter(r.transcript[0].state for r in records)
    assert "S5" not in opening_states
    assert {"S2", "S3", "S4"} <= set(opening_states)

    # Q1 alarm: protocol_violation rate on the mock harness must be 0.
    summary = summarise(records)
    assert summary["protocol_violation_rate"] == 0.0
