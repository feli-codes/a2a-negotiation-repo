from negotiation.hashing import canonical_json, config_hash, policy_hash, sha256_of  # noqa: F401


def test_canonical_json_key_order_invariant():
    a = canonical_json({"b": 1, "a": 2})
    b = canonical_json({"a": 2, "b": 1})
    assert a == b


def test_canonical_json_float_rounding_stable():
    a = sha256_of({"x": 0.1 + 0.2})
    b = sha256_of({"x": 0.3})
    assert a == b


def test_policy_hash_is_deterministic():
    logits = [[0.1, 0.2, 0.3, 0.4, 0.5]] * 5
    assert policy_hash(logits, "v1") == policy_hash(logits, "v1")


def test_policy_hash_changes_with_fragment_version():
    logits = [[0.1, 0.2, 0.3, 0.4, 0.5]] * 5
    assert policy_hash(logits, "v1") != policy_hash(logits, "v2")


def test_policy_hash_opener_none_reproduces_legacy_hash():
    """opener=None must match omitting the argument, and both must reproduce
    the pre-2026-07-30 hash so records cached before opener existed still
    resume under the same policy_hash."""
    logits = [[0.1, 0.2, 0.3, 0.4, 0.5]] * 5
    omitted = policy_hash(logits, "v1")
    explicit_none = policy_hash(logits, "v1", opener=None)
    assert omitted == explicit_none
    # Legacy format hashes a payload with no opener key at all.
    legacy = sha256_of({"logits": logits, "fragment_set_version": "v1"})
    assert omitted == legacy
    assert explicit_none == legacy


def test_policy_hash_differs_only_by_opener():
    logits = [[0.1, 0.2, 0.3, 0.4, 0.5]] * 5
    a = policy_hash(logits, "v1", opener=[0.55, 0.28, 0.17, 0.0])
    b = policy_hash(logits, "v1", opener=[0.25, 0.35, 0.40, 0.0])
    assert a != b


def test_config_hash_is_deterministic_and_sensitive():
    base = dict(
        negotiator_model_id="mock",
        examiner_model_id="mock",
        prompt_versions={"creditor": "1", "debtor": "1"},
        round_limit=6,
        reasoning_mode="off",
        debtor_policy_version="fixed-debtor-v1",
        client_kind="real",
    )
    assert config_hash(**base) == config_hash(**base)
    assert config_hash(**base) != config_hash(**{**base, "round_limit": 8})
    assert config_hash(**base) != config_hash(
        **{**base, "debtor_policy_version": "uniform"}
    )
    # A mock run and a real run must never share a config_hash.
    assert config_hash(**base) != config_hash(**{**base, "client_kind": "mock"})
