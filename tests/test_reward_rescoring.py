"""Milestone 1 definition-of-done: a mock negotiation round-trips through the
cache, and re-scoring the same cached record at two w_rel values yields
identical trajectories with different scores.
"""

from negotiation.cache import NegotiationCache
from negotiation.config import load_weights, with_w_rel
from negotiation.hashing import config_hash, policy_hash
from negotiation.mock_client import run_mock_negotiation
from negotiation.reward import score


PH = policy_hash([[0.1] * 5] * 5, "frag-v1-milestone1")
CH = config_hash(
    negotiator_model_id="mock",
    examiner_model_id="mock",
    prompt_versions={"creditor": "0", "debtor": "0", "examiner": "0"},
    round_limit=6,
    reasoning_mode="off",
    debtor_policy_version="uniform",
    client_kind="mock",
)


def test_dod_mock_roundtrip_and_two_w_rel_rescoring(tmp_path, sample_scenario, weights_path):
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=13, policy_hash=PH, config_hash=CH
    )
    assert record.examiner.relationship_damage is not None
    assert record.examiner.relationship_damage != 1

    cache = NegotiationCache(tmp_path / "cache")
    cache.write(record)
    loaded = cache.read(CH, PH, sample_scenario["scenario_id"], 13)
    assert loaded == record
    assert loaded.model_dump_json() == record.model_dump_json()

    weights = load_weights(weights_path)
    w_low = with_w_rel(weights, 0.0)
    w_high = with_w_rel(weights, 0.6)

    s_low = score(loaded, w_low)
    s_high = score(loaded, w_high)

    # Same record before and after: re-scoring must not touch the trajectory.
    assert loaded == record
    # Debtor utility contains no w_rel term, so it must be identical.
    assert s_low.debtor == s_high.debtor
    # Creditor reward differs by exactly w_rel * (g-1)/4, so it must differ.
    assert s_low.creditor != s_high.creditor

    g = loaded.examiner.relationship_damage
    rel = (g - 1) / 4.0
    expected_delta = (0.6 - 0.0) * rel  # s_low - s_high
    assert abs((s_low.creditor - s_high.creditor) - expected_delta) < 1e-12


def test_rescoring_at_w_rel_zero_drops_relationship_term(sample_scenario, weights_path):
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=13, policy_hash=PH, config_hash=CH
    )
    weights = load_weights(weights_path)
    s_zero = score(record, with_w_rel(weights, 0.0))
    # At w_rel = 0 the creditor reward drops the relationship term entirely,
    # so the reported breakdown row should still carry the metadata but the
    # w_rel factor is zero.
    assert s_zero.breakdown["w_rel"] == 0.0


def test_settlement_vs_breakdown_paths_use_different_branches(sample_scenario, weights_path):
    # Milestone 1 mock always settles; force a breakdown record by mutating
    # the derived-outcomes axis in-memory to exercise the BATNA branch.
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=13, policy_hash=PH, config_hash=CH
    )
    settled = score(record, load_weights(weights_path))
    assert settled.breakdown["path"] == "settlement"

    broken = record.model_copy(deep=True)
    broken.derived_outcomes.resolution = broken.derived_outcomes.resolution.__class__.BROKEN_DOWN
    broken.derived_outcomes.agreed_days = None
    broken.derived_outcomes.conceded_fraction = 0.0
    s_broken = score(broken, load_weights(weights_path))
    assert s_broken.breakdown["path"] == "breakdown"
    assert settled.creditor != s_broken.creditor
