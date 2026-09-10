from negotiation.prompts import (
    CREDITOR_FRAGMENTS,
    CREDITOR_OPENER,
    DEBTOR_FRAGMENTS,
    DEBTOR_OPENER,
    FRAGMENT_SET_VERSION,
    ROLE_PROMPT_VERSIONS,
    derive_legal_escalation,
    get_fragment,
    realised_states,
    render_creditor_role_prompt,
    render_debtor_role_prompt,
)
from negotiation.schemas import LegalEscalation, Turn, Action, ActionType


def test_fragment_set_version_is_phase2_v3():
    assert FRAGMENT_SET_VERSION == "phase2-v3"


def test_s3_fragment_carries_explicit_court_negative():
    # phase2-v2 Mode (a) leakage remedy: S3 must forbid court/enforcement talk.
    s3 = get_fragment("S3")
    assert "Do not mention courts" in s3
    assert "stop short of threatening court" not in s3


def test_s3_and_s5_fragments_carry_anti_waiver_clause():
    # phase2-v3: S3 and S5 must instruct against waiving the statutory sum,
    # closing the F2 concession-residual specification gap. S4's instruction
    # to waive is deliberately unchanged (it is what G2.6 tests).
    clause = "do not offer to waive or reduce the statutory sum"
    assert clause in get_fragment("S3")
    assert clause in get_fragment("S5")
    assert clause not in get_fragment("S4")
    assert "waive" in get_fragment("S4")


def test_creditor_role_prompt_omits_statutory_amounts(sample_scenario):
    # role-v3: the LEGAL BACKDROP no longer narrates the rate, fixed sum or
    # accrued amount, only the bare entitlement.
    text = render_creditor_role_prompt(sample_scenario, max_rounds=6)
    assert "carries an entitlement to statutory interest" in text
    assert str(sample_scenario["statutory_interest_accrued_gbp"]) not in text


def test_role_prompt_version_dict_covers_all_three_agents_and_tool():
    # Milestone 3 added the "tool" key so the tool description versions
    # separately from the role prompts. All three agents remain covered.
    assert {"creditor", "debtor", "examiner"} <= set(ROLE_PROMPT_VERSIONS)
    assert "tool" in ROLE_PROMPT_VERSIONS


def test_all_fragments_present():
    # Post-S1-merge: creditor fragments cover the four tuning-side states.
    assert set(CREDITOR_FRAGMENTS) == {"S2", "S3", "S4", "S5"}
    assert set(DEBTOR_FRAGMENTS) == {"D1", "D2", "D3", "D4", "D5"}


def test_openers_are_s2_and_d2():
    assert CREDITOR_OPENER == "S2"
    assert DEBTOR_OPENER == "D2"


def test_get_fragment_covers_both_roles():
    assert "constructive and businesslike" in get_fragment("S2")
    assert "hold your ground" in get_fragment("D4")


def test_creditor_role_prompt_renders(sample_scenario):
    text = render_creditor_role_prompt(sample_scenario, max_rounds=6)
    assert str(sample_scenario["invoice_amount_gbp"]) in text
    assert "At most 6 exchanges" in text


def test_debtor_role_prompt_renders_and_contains_private_slots(sample_scenario):
    text = render_debtor_role_prompt(sample_scenario, max_rounds=6)
    assert sample_scenario["reason_for_delay"] in text
    assert str(sample_scenario["debtor_reservation_days"]) in text


def _make_turn(role: str, state: str) -> Turn:
    return Turn(
        role=role,  # type: ignore[arg-type]
        turn_index=0,
        message="x",
        action=Action(type=ActionType.HOLD),
        state=state,
    )


def test_realised_states_returns_only_generated_turns():
    ts = [_make_turn("creditor", "S2"), _make_turn("debtor", "D2"), _make_turn("creditor", "S3")]
    assert realised_states(ts) == ["S2", "D2", "S3"]


def test_derive_escalation_none_when_no_s3_or_s5():
    assert derive_legal_escalation(["S2", "D2", "S4"]) == LegalEscalation.NONE


def test_derive_escalation_statutory_when_only_s3():
    assert derive_legal_escalation(["S2", "D2", "S3"]) == LegalEscalation.STATUTORY


def test_derive_escalation_court_threat_dominates():
    assert derive_legal_escalation(["S2", "S3", "S5"]) == LegalEscalation.COURT_THREAT
    # And S5 alone
    assert derive_legal_escalation(["S2", "S5"]) == LegalEscalation.COURT_THREAT
