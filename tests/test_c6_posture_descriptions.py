from negotiation.c6_posture_descriptions import (
    POSTURE_DESCRIPTIONS,
    POSTURE_TO_STATE,
    POSTURE_VERSION,
    STATE_TO_POSTURE,
)


def test_posture_version_tag():
    assert POSTURE_VERSION == "coder-posture-v1"


def test_five_postures_present():
    assert set(POSTURE_DESCRIPTIONS) == {"P1", "P2", "P3", "P4", "P5"}


def test_state_mapping_is_bijective():
    assert set(POSTURE_TO_STATE.values()) == {"S1", "S2", "S3", "S4", "S5"}
    assert set(STATE_TO_POSTURE) == {"S1", "S2", "S3", "S4", "S5"}
    for k, v in POSTURE_TO_STATE.items():
        assert STATE_TO_POSTURE[v] == k


def test_descriptions_do_not_leak_fragment_specifics():
    # Independence per DESIGN's CHANGE note: no percentages, no named
    # statute, no "collection agency", no specific figures.
    for text in POSTURE_DESCRIPTIONS.values():
        assert "11.75" not in text
        assert "Late Payment" not in text
        assert "collection agency" not in text.lower()
        assert "county court" not in text.lower()
        assert "£" not in text


def test_descriptions_length_matched():
    lengths = [len(text.split()) for text in POSTURE_DESCRIPTIONS.values()]
    assert min(lengths) >= 20 and max(lengths) <= 25
