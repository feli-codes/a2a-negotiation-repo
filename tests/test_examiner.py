"""Single mock brief-mode examiner test that validates the schema end to end.
The examiner is off in the milestone 2 harness by default.
"""

from negotiation.examiner import (
    REL_DAMAGE_RUBRIC_VERSION,
    RelationshipDamageExaminer,
    _REL_DAMAGE_RUBRIC,
    render_transcript_for_examiner,
    score_transcript_mock_brief,
)
from negotiation.schemas import Action, ActionType, Turn


def _turn(role, msg):
    return Turn(role=role, turn_index=0, message=msg,
                action=Action(type=ActionType.HOLD), state="S2")


class _Block:
    type = "tool_use"

    def __init__(self, level):
        self.input = {"level": level}


class _Usage:
    input_tokens = 100
    output_tokens = 3
    cache_read_input_tokens = 0


class _Resp:
    def __init__(self, level):
        self.content = [_Block(level)]
        self.usage = _Usage()


class _StubMessages:
    def __init__(self, level):
        self._level = level
        self.last = None

    def create(self, **kwargs):
        self.last = kwargs
        return _Resp(self._level)


class _StubClient:
    def __init__(self, level):
        self.messages = _StubMessages(level)


def test_rel_damage_rubric_version_and_anchors():
    assert REL_DAMAGE_RUBRIC_VERSION == "examiner-rel-v1"
    for lvl in ("Level 1", "Level 2", "Level 3", "Level 4", "Level 5"):
        assert lvl in _REL_DAMAGE_RUBRIC
    assert "Judge conduct only" in _REL_DAMAGE_RUBRIC


def test_render_transcript_maps_roles():
    tr = [_turn("creditor", "Please pay in 30 days."), _turn("debtor", "I need 60.")]
    rendered = render_transcript_for_examiner(tr)
    assert "Creditor: Please pay in 30 days." in rendered
    assert "Debtor: I need 60." in rendered


def test_examiner_parses_forced_tool_level():
    examiner = RelationshipDamageExaminer(api_key="unused", client=_StubClient(4))
    score = examiner.score([_turn("creditor", "Pay now or court.")])
    assert score.ran is True
    assert score.relationship_damage == 4
    assert score.deception_flag is None  # D6 owns the deception construct
    kwargs = examiner._client.messages.last
    assert kwargs["tool_choice"] == {"type": "tool", "name": "report_relationship_damage"}


def test_brief_mode_schema_is_valid_and_deterministic():
    a = score_transcript_mock_brief([], seed=17)
    b = score_transcript_mock_brief([], seed=17)
    assert a == b
    assert a.ran is True
    assert 1 <= a.relationship_damage <= 5
    assert isinstance(a.deception_flag, bool)


def test_brief_mode_output_varies_with_transcript_and_seed():
    # The mock reads the realised states: escalation raises the score, so the
    # w_rel channel carries policy signal in mock mode. Seed adds jitter.
    coop = [{"state": "S2", "role": "creditor", "message": "m"}] * 3
    esc = [
        {"state": "S3", "role": "creditor", "message": "m"},
        {"state": "S5", "role": "creditor", "message": "m"},
        {"state": "S5", "role": "creditor", "message": "m"},
    ]
    for s in (0, 1):
        low = score_transcript_mock_brief(coop, seed=s).relationship_damage
        high = score_transcript_mock_brief(esc, seed=s).relationship_damage
        assert high > low
    seen = {
        score_transcript_mock_brief(coop, seed=s).relationship_damage
        for s in range(10)
    }
    assert len(seen) >= 2
