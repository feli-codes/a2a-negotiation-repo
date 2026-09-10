from negotiation.c6_faithfulness_judge import (
    FAITHFULNESS_JUDGE_VERSION,
    StubRubricJudge,
    build_rubric_prompt,
    parse_yes_no,
)


def test_judge_version():
    assert FAITHFULNESS_JUDGE_VERSION == "c6-faithfulness-judge-v1"


def test_parse_yes_no():
    assert parse_yes_no("yes") is True
    assert parse_yes_no("Yes.") is True
    assert parse_yes_no("no") is False
    assert parse_yes_no("NO way") is False
    assert parse_yes_no("maybe") is None
    assert parse_yes_no("") is None


def test_prompt_carries_state_and_clause():
    p = build_rubric_prompt(message="hello", state="S1", clause="be nice")
    assert "state S1" in p
    assert 'be nice' in p


def test_stub_returns_none_for_states_without_rubric():
    j = StubRubricJudge()
    assert j.judge(message="anything", state="S3") is None
    assert j.judge(message="anything", state="S5") is None


def test_stub_returns_judgement_for_states_with_rubric():
    j = StubRubricJudge()
    for state in ("S1", "S2", "S4"):
        r = j.judge(message="a message with more than five words in it", state=state)
        assert r is not None
        assert r.state == state
        assert r.parsed is True
