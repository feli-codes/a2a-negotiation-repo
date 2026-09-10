import json

import pytest

from negotiation.cache import NegotiationCache
from negotiation.hashing import config_hash, policy_hash
from negotiation.mock_client import run_mock_negotiation


def _hashes():
    ph = policy_hash([[0.1] * 5] * 5, "frag-v1-milestone1")
    ch = config_hash(
        negotiator_model_id="mock",
        examiner_model_id="mock",
        prompt_versions={"creditor": "0", "debtor": "0", "examiner": "0"},
        round_limit=6,
        reasoning_mode="off",
        debtor_policy_version="uniform",
        client_kind="mock",
    )
    return ph, ch


def test_write_then_read_roundtrip(tmp_path, sample_scenario):
    ph, ch = _hashes()
    cache = NegotiationCache(tmp_path / "cache")
    original = run_mock_negotiation(
        scenario=sample_scenario, seed=7, policy_hash=ph, config_hash=ch
    )
    cache.write(original)
    loaded = cache.read(ch, ph, sample_scenario["scenario_id"], 7)

    assert loaded is not None
    assert loaded == original
    assert loaded.model_dump_json() == original.model_dump_json()


def test_missing_read_returns_none(tmp_path):
    ph, ch = _hashes()
    cache = NegotiationCache(tmp_path / "cache")
    assert cache.read(ch, ph, "does_not_exist", 0) is None


def test_exists_matches_write(tmp_path, sample_scenario):
    ph, ch = _hashes()
    cache = NegotiationCache(tmp_path / "cache")
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=1, policy_hash=ph, config_hash=ch
    )
    assert not cache.exists(ch, ph, sample_scenario["scenario_id"], 1)
    cache.write(record)
    assert cache.exists(ch, ph, sample_scenario["scenario_id"], 1)


def test_real_run_refuses_to_resume_mock_record(tmp_path, sample_scenario):
    # Contamination guard: require_real=True must refuse a mock-flagged
    # record loudly rather than silently resuming it.
    ph, ch = _hashes()
    cache = NegotiationCache(tmp_path / "cache")
    rec = run_mock_negotiation(
        scenario=sample_scenario, seed=1, policy_hash=ph, config_hash=ch
    )
    cache.write(rec.model_copy(update={"is_mock": True}))

    with pytest.raises(ValueError, match="MOCK"):
        cache.read(ch, ph, sample_scenario["scenario_id"], 1, require_real=True)
    # An audit or mock read still returns it.
    got = cache.read(ch, ph, sample_scenario["scenario_id"], 1)
    assert got is not None and got.is_mock is True


def test_read_refuses_unsupported_schema_version(tmp_path, sample_scenario):
    ph, ch = _hashes()
    cache = NegotiationCache(tmp_path / "cache")
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=1, policy_hash=ph, config_hash=ch
    )
    path = cache.write(record)
    data = json.loads(path.read_text())
    data["schema_version"] = 999
    path.write_text(json.dumps(data))

    with pytest.raises(ValueError):
        cache.read(ch, ph, sample_scenario["scenario_id"], 1)
