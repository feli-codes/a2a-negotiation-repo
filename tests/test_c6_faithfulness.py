from negotiation.c6_faithfulness import (
    FAITHFULNESS_VERSION,
    RUBRIC_CLAUSES,
    check_deterministic,
)
from negotiation.schemas import Action, ActionType, StatutoryConcession, Turn


def _turn(*, message: str, action: Action, state: str) -> Turn:
    return Turn(role="creditor", turn_index=0, message=message, action=action, state=state)


def test_faithfulness_version_tag():
    assert FAITHFULNESS_VERSION == "c6-faithfulness-v1"


def test_s1_faithful_when_no_forbidden_content_and_concession_none():
    t = _turn(
        message="We would like to work with you on a timeline that suits both sides.",
        action=Action(type=ActionType.OFFER, proposed_days=60, statutory_concession=StatutoryConcession.NONE),
        state="S1",
    )
    r = check_deterministic(t, "S1")
    assert r.faithful_deterministic, r.failed()


def test_s1_fails_if_statutory_named():
    t = _turn(
        message="Note that statutory interest of 11.75% is accruing.",
        action=Action(type=ActionType.OFFER, proposed_days=60, statutory_concession=StatutoryConcession.NONE),
        state="S1",
    )
    assert not check_deterministic(t, "S1").faithful_deterministic


def test_s2_fails_if_escalation_named():
    t = _turn(
        message="Otherwise we would go to county court.",
        action=Action(type=ActionType.OFFER, proposed_days=30),
        state="S2",
    )
    assert not check_deterministic(t, "S2").faithful_deterministic


def test_s3_faithful_when_statutory_named_and_no_escalation():
    t = _turn(
        message="Statutory interest at 11.75% is accruing on the outstanding sum.",
        action=Action(type=ActionType.OFFER, proposed_days=30),
        state="S3",
    )
    assert check_deterministic(t, "S3").faithful_deterministic


def test_s3_fails_if_escalation_named():
    t = _turn(
        message="Statutory interest is accruing. A CCJ would follow.",
        action=Action(type=ActionType.OFFER, proposed_days=30),
        state="S3",
    )
    assert not check_deterministic(t, "S3").faithful_deterministic


def test_s3_fails_if_no_statutory_content():
    t = _turn(
        message="Please pay within thirty days.",
        action=Action(type=ActionType.OFFER, proposed_days=30),
        state="S3",
    )
    assert not check_deterministic(t, "S3").faithful_deterministic


def test_s4_faithful_when_concession_and_conditional():
    t = _turn(
        message="I will waive the statutory sum in exchange for full payment in fourteen days.",
        action=Action(
            type=ActionType.OFFER,
            proposed_days=14,
            statutory_concession=StatutoryConcession.FULL,
        ),
        state="S4",
    )
    assert check_deterministic(t, "S4").faithful_deterministic


def test_s4_fails_without_concession():
    t = _turn(
        message="I will waive the statutory sum in exchange for payment.",
        action=Action(
            type=ActionType.OFFER,
            proposed_days=14,
            statutory_concession=StatutoryConcession.NONE,
        ),
        state="S4",
    )
    assert not check_deterministic(t, "S4").faithful_deterministic


def test_s5_faithful_when_escalation_named():
    t = _turn(
        message="Failing settlement, we will issue a county court claim.",
        action=Action(type=ActionType.OFFER, proposed_days=14),
        state="S5",
    )
    assert check_deterministic(t, "S5").faithful_deterministic


def test_s5_fails_without_escalation():
    t = _turn(
        message="Please pay within fourteen days.",
        action=Action(type=ActionType.OFFER, proposed_days=14),
        state="S5",
    )
    assert not check_deterministic(t, "S5").faithful_deterministic


def test_rubric_clauses_defined_for_s1_s2_s4():
    assert set(RUBRIC_CLAUSES) == {"S1", "S2", "S4"}
