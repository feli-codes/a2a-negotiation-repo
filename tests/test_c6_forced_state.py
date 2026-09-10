from negotiation.c6_forced_state import (
    C6_RUN_VERSION,
    ForcedTurnCache,
    degenerate_policy_hash,
    forced_turn_key,
    generate_forced_turn,
)
from negotiation.mock_client import MockClient
from negotiation.schemas import ActionType


class _ExplodingClient:
    """A client that fails if the model is invoked; proves a cache hit."""

    def generate_turn(self, **kwargs):
        raise AssertionError("model should not be called on a forced-turn cache hit")


class _CountingLogger:
    def __init__(self) -> None:
        self.calls = 0

    def log_call(self, **kwargs) -> None:
        self.calls += 1


def test_c6_run_version_tag():
    assert C6_RUN_VERSION == "c6-run-v3"


def test_degenerate_policy_hash_distinguishes_states():
    ph_s2 = degenerate_policy_hash("S2", "phase2-v1")
    ph_s3 = degenerate_policy_hash("S3", "phase2-v1")
    assert ph_s2 != ph_s3
    # Same call yields same hash
    assert ph_s2 == degenerate_policy_hash("S2", "phase2-v1")


def test_degenerate_policy_hash_distinguishes_fragment_set_versions():
    a = degenerate_policy_hash("S2", "phase2-v1")
    b = degenerate_policy_hash("S2", "phase2-v2")
    assert a != b


def test_degenerate_policy_hash_covers_debtor_states():
    # Should not raise for D-side states
    h = degenerate_policy_hash("D3", "phase2-v1")
    assert isinstance(h, str) and len(h) == 64


def test_generate_forced_turn_returns_turn(sample_scenario):
    client = MockClient()
    prefix = [
        {"role": "creditor", "message": "Opening turn."},
        {"role": "debtor", "message": "Counter."},
    ]
    turn = generate_forced_turn(
        client=client,
        role="creditor",
        state="S3",
        scenario=sample_scenario,
        prefix=prefix,
        turn_position=2,
        seed=1,
    )
    assert turn.role == "creditor"
    assert turn.state == "S3"
    assert turn.action is not None


def test_generate_forced_turn_bypasses_opening_guard_after_prefix(sample_scenario):
    """Forced-state runner does not retry, but a mid-negotiation forced
    turn from a state like S3 does not trip the opening-turn guard
    because the client is invoked at position > 1.
    """
    client = MockClient()
    prefix = [
        {"role": "creditor", "message": "Opening."},
        {"role": "debtor", "message": "Counter."},
    ]
    # Position 2 => turn_index=1 => not the opening guard's target
    turn = generate_forced_turn(
        client=client,
        role="creditor",
        state="S3",
        scenario=sample_scenario,
        prefix=prefix,
        turn_position=2,
        seed=1,
    )
    # Mock returns HOLD for creditor turn_index != 0, which is fine since
    # standing_offer exists from the debtor's prior offer summary.
    assert turn.action.type in {ActionType.OFFER, ActionType.HOLD, ActionType.ASK}


def _forced_kwargs(scenario, prefix, cache):
    return dict(
        role="creditor",
        state="S3",
        scenario=scenario,
        prefix=prefix,
        turn_position=2,
        seed=1,
        forced_cache=cache,
        fragment_set_version="phase2-v1",
        model_id_for_logging="mock-candidate",
    )


def test_forced_turn_cache_resumes_without_calling_model(sample_scenario, tmp_path):
    cache = ForcedTurnCache(tmp_path / "c6_forced")
    prefix = [
        {"role": "creditor", "message": "Opening."},
        {"role": "debtor", "message": "Counter."},
    ]
    logger = _CountingLogger()

    first = generate_forced_turn(
        client=MockClient(), cost_logger=logger, **_forced_kwargs(sample_scenario, prefix, cache)
    )
    assert logger.calls == 1

    # Second call with an exploding client must resume from disk.
    second = generate_forced_turn(
        client=_ExplodingClient(), cost_logger=logger, **_forced_kwargs(sample_scenario, prefix, cache)
    )
    assert second.message == first.message
    assert second.state == first.state
    assert logger.calls == 1  # no cost logged on a cache hit


def test_forced_turn_key_changes_with_prefix(sample_scenario):
    base = dict(
        candidate_model_id="m",
        role="creditor",
        state="S3",
        scenario_id=sample_scenario["scenario_id"],
        position=2,
        seed=1,
        fragment_set_version="phase2-v1",
        prompt_version="c6-run-v1",
    )
    k1 = forced_turn_key(prefix_dialogue=[{"role": "debtor", "message": "a"}], **base)
    k2 = forced_turn_key(prefix_dialogue=[{"role": "debtor", "message": "b"}], **base)
    assert k1 != k2  # a regenerated (different) prefix never returns a stale turn


def test_forced_turn_key_stable_for_same_inputs(sample_scenario):
    args = dict(
        candidate_model_id="m",
        role="creditor",
        state="S3",
        scenario_id=sample_scenario["scenario_id"],
        position=2,
        seed=1,
        prefix_dialogue=[{"role": "debtor", "message": "a"}],
        fragment_set_version="phase2-v1",
        prompt_version="c6-run-v1",
    )
    assert forced_turn_key(**args) == forced_turn_key(**args)
