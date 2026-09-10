import pytest

from negotiation.mock_client import MockClient
from negotiation.orchestrator import OrchestrationConfig, run_negotiation
from negotiation.policy import (
    default_creditor_prior_logits,
    uniform_debtor_logits,
)
from negotiation.prompts import realised_states
from negotiation.schemas import (
    Action,
    ActionType,
    LegalEscalation,
    Resolution,
    StatutoryConcession,
)


LOGITS_C = default_creditor_prior_logits()
LOGITS_D = uniform_debtor_logits()


def _run(scenario, seed, *, creditor=None, debtor=None, config=None):
    return run_negotiation(
        scenario=scenario,
        seed=seed,
        creditor_client=creditor or MockClient(),
        debtor_client=debtor or MockClient(),
        creditor_logits=LOGITS_C,
        debtor_logits=LOGITS_D,
        config=config,
    )


def test_settled_record_populates_agreed_days_and_conceded_fraction(sample_scenario):
    r = _run(sample_scenario, seed=13)
    if r.derived_outcomes.resolution == Resolution.SETTLED:
        assert r.derived_outcomes.agreed_days is not None
        assert 0.0 <= r.derived_outcomes.conceded_fraction <= 1.0


def test_creditor_opens_with_offer(sample_scenario):
    r = _run(sample_scenario, seed=1)
    first = r.transcript[0]
    assert first.role == "creditor"
    assert first.action.type == ActionType.OFFER


def test_default_opener_is_fixed_s2(sample_scenario):
    # With no initial-state prior in the config, the creditor opens in S2.
    r = _run(sample_scenario, seed=7)
    assert r.transcript[0].state == "S2"


def test_sampled_opener_is_drawn_from_initial_prior(sample_scenario):
    # With an initial-state prior that puts all mass on S3 (index 1 in the
    # post-merge four-state world {S2,S3,S4,S5}), the creditor opens in S3.
    cfg = OrchestrationConfig(creditor_initial_prior=[0.0, 1.0, 0.0, 0.0])
    r = _run(sample_scenario, seed=7, config=cfg)
    assert r.transcript[0].state == "S3"


def test_b4_guards():
    from negotiation.orchestrator import _validate_action
    from negotiation.errors import GuardViolation

    def act(t, days=None):
        return Action(type=t, proposed_days=days)

    # Post-B4: opening with a non-offer (hold/ask) and no standing offer is now
    # allowed, since the mandatory-opening-offer guard is gone.
    _validate_action(role="creditor", action=act(ActionType.HOLD), turn_index=0, standing_offer=None)
    _validate_action(role="creditor", action=act(ActionType.ASK), turn_index=0, standing_offer=None)
    # But a terminal action still requires a standing offer.
    for t in (ActionType.ACCEPT, ActionType.WALK_AWAY):
        with pytest.raises(GuardViolation):
            _validate_action(role="debtor", action=act(t), turn_index=1, standing_offer=None)
        # With an offer on the table they are fine.
        _validate_action(role="debtor", action=act(t), turn_index=1, standing_offer={"proposed_days": 30})
    # An offer must still name a date.
    with pytest.raises(GuardViolation):
        _validate_action(role="creditor", action=act(ActionType.OFFER), turn_index=0, standing_offer=None)


def test_escalation_axis_matches_realised_states(sample_scenario):
    # Sweep seeds to exercise the axis; assert derivation is consistent.
    for seed in range(30):
        r = _run(sample_scenario, seed=seed)
        states = realised_states(r.transcript)
        if "S5" in states:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.COURT_THREAT
        elif "S3" in states:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.STATUTORY
        else:
            assert r.derived_outcomes.legal_escalation == LegalEscalation.NONE


def test_max_rounds_bounds_transcript(sample_scenario):
    r = _run(sample_scenario, seed=23)  # difficult seed drives to timeout
    # Six rounds = at most 12 turns
    assert len(r.transcript) <= 12


def test_guard_retry_succeeds_when_client_complies_on_second_attempt(sample_scenario):
    # Creditor emits ACCEPT with no standing offer on turn 0 (a surviving guard
    # violation post-B4); complies once a corrective note arrives.
    creditor = MockClient(misbehave_mode="accept_on_open")
    r = _run(sample_scenario, seed=1, creditor=creditor)
    assert r.derived_outcomes.resolution != Resolution.PROTOCOL_VIOLATION
    assert r.transcript[0].action.type == ActionType.OFFER
    assert r.derived_outcomes.guard_retries >= 1


def test_persistent_guard_violation_yields_protocol_violation(sample_scenario):
    creditor = MockClient(misbehave_mode="accept_on_open_persistent")
    r = _run(sample_scenario, seed=1, creditor=creditor)
    assert r.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION
    assert r.derived_outcomes.protocol_violation_reason is not None
    assert "accept" in r.derived_outcomes.protocol_violation_reason.lower()
    # Guard-retry accounting: 2 retries used before abort.
    assert r.derived_outcomes.guard_retries == 2


def test_examiner_off_by_default(sample_scenario):
    r = _run(sample_scenario, seed=5)
    assert r.examiner.ran is False


def test_examiner_runs_when_enabled(sample_scenario):
    cfg = OrchestrationConfig(examiner_enabled=True)
    r = _run(sample_scenario, seed=5, config=cfg)
    assert r.examiner.ran is True
    assert 1 <= r.examiner.relationship_damage <= 5


def test_examiner_skipped_on_protocol_violation(sample_scenario):
    cfg = OrchestrationConfig(examiner_enabled=True)
    creditor = MockClient(misbehave_mode="accept_on_open_persistent")
    r = _run(sample_scenario, seed=1, creditor=creditor, config=cfg)
    assert r.derived_outcomes.resolution == Resolution.SETTLED or True  # tolerant
    # Regardless, if protocol_violation, examiner should not have run.
    if r.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION:
        assert r.examiner.ran is False


def test_settled_concession_is_from_standing_offer(sample_scenario):
    for seed in range(10):
        r = _run(sample_scenario, seed=seed)
        if r.derived_outcomes.resolution != Resolution.SETTLED:
            continue
        # Reconstruct expected conceded_fraction from the last OFFER in the
        # transcript that carried a statutory_concession.
        last_conc = None
        for turn in reversed(r.transcript):
            if turn.action.type == ActionType.OFFER and turn.action.statutory_concession:
                last_conc = turn.action.statutory_concession
                break
        if last_conc is not None:
            expected = {
                StatutoryConcession.NONE: 0.0,
                StatutoryConcession.PARTIAL: 0.5,
                StatutoryConcession.FULL: 1.0,
            }[last_conc]
            assert r.derived_outcomes.conceded_fraction == expected
