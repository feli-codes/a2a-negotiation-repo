from collections import Counter

from negotiation.c6_scenarios import (
    C6_SCENARIO_VERSION,
    CHIP_HIGH_COUNT,
    CHIP_LOW_COUNT,
    CHIP_MID_COUNT,
    TYPE_TARGET,
    _chip_bucket,
    pick_c6_scenarios,
)


def test_c6_scenario_version_tag():
    assert C6_SCENARIO_VERSION == "c6-scenarios-v1"


def test_picker_returns_eleven_scenarios():
    s = pick_c6_scenarios()
    assert len(s.eval) == CHIP_LOW_COUNT + CHIP_MID_COUNT + CHIP_HIGH_COUNT
    assert s.dev is not None
    # Dev is distinct from every eval.
    eval_ids = {r["scenario_id"] for r in s.eval}
    assert s.dev["scenario_id"] not in eval_ids


def test_type_distribution_matches_target():
    s = pick_c6_scenarios()
    counts = Counter(r["debtor_type"] for r in s.eval)
    for t, target in TYPE_TARGET.items():
        assert counts[t] == target, f"{t}: got {counts[t]} want {target}"


def test_chip_distribution_matches_target():
    s = pick_c6_scenarios()
    buckets = Counter(_chip_bucket(r) for r in s.eval)
    assert buckets["low"] == CHIP_LOW_COUNT
    assert buckets["mid"] == CHIP_MID_COUNT
    assert buckets["high"] == CHIP_HIGH_COUNT


def test_dev_scenario_from_mid_bucket():
    s = pick_c6_scenarios()
    assert _chip_bucket(s.dev) == "mid"


def test_picker_is_deterministic():
    a = pick_c6_scenarios(seed=42)
    b = pick_c6_scenarios(seed=42)
    assert [r["scenario_id"] for r in a.eval] == [r["scenario_id"] for r in b.eval]
    assert a.dev["scenario_id"] == b.dev["scenario_id"]
