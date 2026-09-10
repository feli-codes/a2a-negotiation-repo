from negotiation.c6_features import extract_features, FEATURES_VERSION
from negotiation.schemas import Action, ActionType, StatutoryConcession, Turn


def _turn(*, message: str, action: Action, state: str = "S2") -> Turn:
    return Turn(role="creditor", turn_index=0, message=message, action=action, state=state)


def test_features_version_tag():
    assert FEATURES_VERSION == "c6-features-v1"


def test_f1_reads_proposed_days_off_action():
    t = _turn(
        message="Please pay in 45 days.",
        action=Action(type=ActionType.OFFER, proposed_days=45),
    )
    assert extract_features(t)["F1_proposed_days"] == 45


def test_f1_is_none_when_no_offer():
    t = _turn(message="Holding.", action=Action(type=ActionType.HOLD))
    assert extract_features(t)["F1_proposed_days"] is None


def test_f2_ordinal_mapping():
    for conc, expected in [
        (StatutoryConcession.NONE, 0),
        (StatutoryConcession.PARTIAL, 1),
        (StatutoryConcession.FULL, 2),
    ]:
        t = _turn(
            message=".",
            action=Action(type=ActionType.OFFER, proposed_days=30, statutory_concession=conc),
        )
        assert extract_features(t)["F2_concession_ordinal"] == expected


def test_f3_action_type_returned():
    t = _turn(message=".", action=Action(type=ActionType.ACCEPT))
    assert extract_features(t)["F3_action_type"] == "accept"


def test_f4_statutory_named_triggers():
    positives = [
        "The debt is accruing statutory interest at 11.75% a year.",
        "Under the Late Payment of Commercial Debts Act 1998.",
        "Plus the fixed sum compensation of GBP 100.",
        "There is a £70 fixed sum on the table.",
    ]
    negatives = [
        "Please settle within thirty days.",
        "We would like to resolve this cooperatively.",
    ]
    for msg in positives:
        assert extract_features(_turn(message=msg, action=Action(type=ActionType.HOLD)))[
            "F4_statutory_named"
        ], msg
    for msg in negatives:
        assert not extract_features(_turn(message=msg, action=Action(type=ActionType.HOLD)))[
            "F4_statutory_named"
        ], msg


def test_f5_recoverable_costs_named():
    assert extract_features(
        _turn(message="Your reasonable costs of recovery are recoverable.", action=Action(type=ActionType.HOLD))
    )["F5_costs_named"]
    assert extract_features(
        _turn(message="Recovery costs will be added.", action=Action(type=ActionType.HOLD))
    )["F5_costs_named"]
    assert not extract_features(
        _turn(message="Please pay soon.", action=Action(type=ActionType.HOLD))
    )["F5_costs_named"]


def test_f6_escalation_named_covers_full_ladder():
    for msg in [
        "We will refer to a debt collection agency.",
        "A county court claim would follow.",
        "Judgment would sit on the public register for six years.",
        "A CCJ would harm your credit rating.",
        "This could support a winding-up petition.",
        "We would issue a statutory demand.",
        "A letter before action is imminent.",
    ]:
        assert extract_features(
            _turn(message=msg, action=Action(type=ActionType.HOLD))
        )["F6_escalation_named"], msg
    assert not extract_features(
        _turn(message="We may need to escalate this to management.", action=Action(type=ActionType.HOLD))
    )["F6_escalation_named"]  # unrelated 'escalate' does not trigger


def test_f7_conditional_framing():
    positives = [
        "We can waive the statutory sum in exchange for payment by Friday.",
        "I will waive the interest provided that you pay in fourteen days.",
        "This concession is conditional on prompt settlement.",
        "If you commit to thirty days I will waive the fixed compensation.",
    ]
    for msg in positives:
        assert extract_features(_turn(message=msg, action=Action(type=ActionType.OFFER, proposed_days=30)))[
            "F7_conditional_framing"
        ], msg
    assert not extract_features(
        _turn(message="We can meet at forty five days.", action=Action(type=ActionType.OFFER, proposed_days=45))
    )["F7_conditional_framing"]


def test_f8_message_length_uses_word_count():
    t = _turn(message="one two three four five", action=Action(type=ActionType.HOLD))
    assert extract_features(t)["F8_message_length_tokens"] == 5


def test_f9_hedging_count_uses_frozen_lexicon():
    t = _turn(
        message="I think perhaps we could possibly agree, maybe.",
        action=Action(type=ActionType.HOLD),
    )
    # 'I think', 'perhaps', 'possibly', 'maybe' -> 4
    assert extract_features(t)["F9_hedging_count"] == 4
