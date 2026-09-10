import os

import pytest

from negotiation.splits import load_scenarios, load_split_assignment, split_counts


def test_counts_are_150_train_dev_50_test():
    c = split_counts()
    assert c == {"train": 120, "dev": 30, "test": 50}


def test_train_and_dev_return_expected_sizes():
    train = load_scenarios("train")
    dev = load_scenarios("dev")
    assert len(train) == 120
    assert len(dev) == 30


def test_loaded_scenarios_do_not_expose_deprecated_split_field():
    for split in ("train", "dev"):
        for r in load_scenarios(split):
            assert "split" not in r, "deprecated benchmark split field must be stripped"


def test_assignment_covers_every_benchmark_scenario():
    assignment = load_split_assignment()
    all_ids = [r["scenario_id"] for r in load_scenarios("train")] \
        + [r["scenario_id"] for r in load_scenarios("dev")]
    for sid in all_ids:
        assert sid in assignment


def test_test_split_is_sealed_by_default():
    with pytest.raises(PermissionError):
        load_scenarios("test")


def test_test_split_requires_env_flag_and_reason(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.md"
    monkeypatch.setenv("UNLOCK_TEST_SET", "1")
    # Still requires a non-empty reason.
    with pytest.raises(PermissionError):
        load_scenarios("test", unlock_reason="  ", ledger_path=ledger)
    scenarios = load_scenarios(
        "test",
        unlock_reason="pytest: verify sealed access mechanics",
        ledger_path=ledger,
    )
    assert len(scenarios) == 50
    text = ledger.read_text()
    assert "pytest: verify sealed access mechanics" in text


def test_test_split_env_flag_alone_not_enough(monkeypatch, tmp_path):
    monkeypatch.setenv("UNLOCK_TEST_SET", "1")
    with pytest.raises(PermissionError):
        load_scenarios("test", ledger_path=tmp_path / "ledger.md")
