"""AnthropicClient tests use a stub SDK client so no real API call is made."""

import pytest

from negotiation.anthropic_client import AnthropicClient
from negotiation.errors import GuardViolation
from negotiation.schemas import ActionType, StatutoryConcession


class _FakeUsage:
    def __init__(self, input_tokens, output_tokens, cache_read_input_tokens=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read_input_tokens


class _FakeBlock:
    def __init__(self, type_, name=None, input=None):
        self.type = type_
        self.name = name
        self.input = input


class _FakeResponse:
    def __init__(self, content, usage):
        self.content = content
        self.usage = usage


class _FakeMessages:
    def __init__(self, response_or_raiser):
        self._response_or_raiser = response_or_raiser
        self.last_kwargs = None

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        val = self._response_or_raiser
        if callable(val):
            return val(**kwargs)
        return val


class _FakeSDK:
    def __init__(self, response_or_raiser):
        self.messages = _FakeMessages(response_or_raiser)


def _happy_response(role: str = "creditor"):
    tool_input = {
        "message": "Please pay within 60 days.",
        "action": {"type": "offer", "proposed_days": 60, "statutory_concession": "none"}
        if role == "creditor"
        else {"type": "offer", "proposed_days": 90},
    }
    return _FakeResponse(
        content=[_FakeBlock("tool_use", name="negotiate_turn", input=tool_input)],
        usage=_FakeUsage(input_tokens=120, output_tokens=45, cache_read_input_tokens=800),
    )


def _client(response_or_raiser) -> AnthropicClient:
    sdk = _FakeSDK(response_or_raiser)
    return AnthropicClient(api_key="unused", model_id="claude-haiku-4-5-20251001", client=sdk)


def test_generate_turn_parses_happy_tool_call(sample_scenario):
    c = _client(_happy_response("creditor"))
    turn, counts = c.generate_turn(
        role="creditor",
        state="S2",
        scenario=sample_scenario,
        turn_index=0,
        seed=1,
    )
    assert turn.role == "creditor"
    assert turn.state == "S2"
    assert turn.action.type == ActionType.OFFER
    assert turn.action.proposed_days == 60
    assert turn.action.statutory_concession == StatutoryConcession.NONE
    assert counts == {
        "input_tokens": 120,
        "output_tokens": 45,
        "cached_input_tokens": 800,
        "cache_write_tokens": 0,
        "stripped_fields": 0,
    }


def test_system_is_only_cached_role_prompt(sample_scenario):
    c = _client(_happy_response("creditor"))
    c.generate_turn(
        role="creditor", state="S2", scenario=sample_scenario, turn_index=0, seed=1
    )
    kwargs = c._client.messages.last_kwargs
    system = kwargs["system"]
    # System now holds only the byte-stable, cached role prompt.
    assert len(system) == 1
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    # The state fragment is delivered as the last user message (2026-07-27
    # design change), so its salience does not decay as the dialogue grows.
    msgs = kwargs["messages"]
    assert msgs[-1]["role"] == "user"
    assert msgs[-1]["content"].startswith("FOR THIS TURN:")


def test_state_block_does_not_leak_state_label(sample_scenario):
    """Per the 2026-07-23 design answer on edge 3: the fragment reads as
    the agent's own stance, not an assigned role; the state label is
    deliberately not named in the model-facing block.
    """
    c = _client(_happy_response("creditor"))
    c.generate_turn(
        role="creditor", state="S2", scenario=sample_scenario, turn_index=0, seed=1
    )
    block_text = c._client.messages.last_kwargs["messages"][-1]["content"]
    assert "S2" not in block_text
    assert "TACTICAL STATE" not in block_text
    assert block_text.startswith("FOR THIS TURN:")


def test_tool_choice_forces_negotiate_turn(sample_scenario):
    c = _client(_happy_response("creditor"))
    c.generate_turn(
        role="creditor", state="S2", scenario=sample_scenario, turn_index=0, seed=1
    )
    kwargs = c._client.messages.last_kwargs
    assert kwargs["tool_choice"] == {"type": "tool", "name": "negotiate_turn"}
    assert kwargs["tools"][0]["name"] == "negotiate_turn"


def test_tool_description_reflects_b4_termination_rule():
    from negotiation.anthropic_client import NEGOTIATE_TOOL_SCHEMA

    desc = NEGOTIATE_TOOL_SCHEMA["description"]
    # The mandatory-opening-offer rule is gone (2026-07-28 B4 change).
    assert "MANDATORY OPENING RULE" not in desc
    # The surviving rule: accept/walk_away only valid once an offer exists.
    assert "'accept' and 'walk_away' are only valid once an offer is on" in desc
    # A worked offer example is still present.
    assert '"type": "offer"' in desc
    assert '"proposed_days": 30' in desc


def test_dialogue_so_far_maps_to_alternating_user_assistant(sample_scenario):
    c = _client(_happy_response("creditor"))
    dialogue = [
        {"role": "creditor", "message": "First creditor turn."},
        {"role": "debtor", "message": "Debtor reply."},
    ]
    c.generate_turn(
        role="creditor",
        state="S2",
        scenario=sample_scenario,
        turn_index=2,
        seed=1,
        dialogue_so_far=dialogue,
    )
    msgs = c._client.messages.last_kwargs["messages"]
    assert msgs[0] == {"role": "assistant", "content": "First creditor turn."}
    # R1: the last dialogue turn carries the cache breakpoint (role+history
    # prefix), so its content is a block list with cache_control.
    assert msgs[1]["role"] == "user"
    assert msgs[1]["content"] == [
        {"type": "text", "text": "Debtor reply.", "cache_control": {"type": "ephemeral"}}
    ]
    # The trailing state block (last message) is uncached.
    assert msgs[-1]["role"] == "user"
    assert msgs[-1]["content"].startswith("FOR THIS TURN:")


def test_empty_dialogue_gets_kickoff_then_fragment(sample_scenario):
    c = _client(_happy_response("creditor"))
    c.generate_turn(
        role="creditor",
        state="S2",
        scenario=sample_scenario,
        turn_index=0,
        seed=1,
    )
    msgs = c._client.messages.last_kwargs["messages"]
    # Kickoff first, then the state fragment as the final user message.
    assert msgs[0] == {"role": "user", "content": "Please begin the conversation."}
    assert msgs[-1]["role"] == "user"
    assert msgs[-1]["content"].startswith("FOR THIS TURN:")
    assert len(msgs) == 2


def test_corrective_note_precedes_the_trailing_fragment(sample_scenario):
    c = _client(_happy_response("creditor"))
    c.generate_turn(
        role="creditor",
        state="S2",
        scenario=sample_scenario,
        turn_index=0,
        seed=1,
        corrective_note="Rule X was violated.",
    )
    msgs = c._client.messages.last_kwargs["messages"]
    # The state fragment is always last; the corrective note sits just before it.
    assert msgs[-2] == {"role": "user", "content": "Rule X was violated."}
    assert msgs[-1]["content"].startswith("FOR THIS TURN:")


def test_missing_tool_call_raises_guard_violation(sample_scenario):
    # Response contains a plain text block instead of a tool_use.
    response = _FakeResponse(
        content=[_FakeBlock("text")],
        usage=_FakeUsage(50, 20),
    )
    c = _client(response)
    with pytest.raises(GuardViolation):
        c.generate_turn(
            role="creditor",
            state="S2",
            scenario=sample_scenario,
            turn_index=0,
            seed=1,
        )


def test_bad_action_type_raises_guard_violation(sample_scenario):
    tool_input = {"message": "x", "action": {"type": "not_a_valid_action"}}
    response = _FakeResponse(
        content=[_FakeBlock("tool_use", name="negotiate_turn", input=tool_input)],
        usage=_FakeUsage(50, 20),
    )
    c = _client(response)
    with pytest.raises(GuardViolation):
        c.generate_turn(
            role="creditor",
            state="S2",
            scenario=sample_scenario,
            turn_index=0,
            seed=1,
        )


def test_bad_concession_value_raises_guard_violation(sample_scenario):
    tool_input = {
        "message": "x",
        "action": {"type": "offer", "proposed_days": 30, "statutory_concession": "half"},
    }
    response = _FakeResponse(
        content=[_FakeBlock("tool_use", name="negotiate_turn", input=tool_input)],
        usage=_FakeUsage(50, 20),
    )
    c = _client(response)
    with pytest.raises(GuardViolation):
        c.generate_turn(
            role="creditor",
            state="S2",
            scenario=sample_scenario,
            turn_index=0,
            seed=1,
        )


def test_debtor_statutory_concession_is_stripped_and_counted(sample_scenario):
    """Per the 2026-07-23 design rider on edge 2: role-inappropriate
    fields are stripped and counted, not treated as guard violations.
    """
    tool_input = {
        "message": "Sixty days.",
        "action": {"type": "offer", "proposed_days": 60, "statutory_concession": "full"},
    }
    response = _FakeResponse(
        content=[_FakeBlock("tool_use", name="negotiate_turn", input=tool_input)],
        usage=_FakeUsage(50, 20),
    )
    c = _client(response)
    turn, counts = c.generate_turn(
        role="debtor",
        state="D2",
        scenario=sample_scenario,
        turn_index=1,
        seed=1,
    )
    assert turn.action.type == ActionType.OFFER
    assert turn.action.proposed_days == 60
    # Stripped: field is not present on the debtor's Action.
    assert turn.action.statutory_concession is None
    # Counted: reported via token_counts so the orchestrator can accumulate.
    assert counts["stripped_fields"] == 1


def test_creditor_statutory_concession_is_kept(sample_scenario):
    tool_input = {
        "message": "Thirty days, partial concession.",
        "action": {"type": "offer", "proposed_days": 30, "statutory_concession": "partial"},
    }
    response = _FakeResponse(
        content=[_FakeBlock("tool_use", name="negotiate_turn", input=tool_input)],
        usage=_FakeUsage(50, 20),
    )
    c = _client(response)
    turn, counts = c.generate_turn(
        role="creditor",
        state="S4",
        scenario=sample_scenario,
        turn_index=2,
        seed=1,
    )
    assert turn.action.statutory_concession == StatutoryConcession.PARTIAL
    assert counts["stripped_fields"] == 0
