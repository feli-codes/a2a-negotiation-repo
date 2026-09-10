from negotiation.c6_classifier import (
    CLASSIFIER_VERSION,
    StubBackMappingClassifier,
    build_classification_prompt,
    parse_letter,
    result_from_letter,
)


def test_classifier_version():
    assert CLASSIFIER_VERSION == "c6-classifier-v1"


def test_prompt_shuffles_labels_but_stays_deterministic_on_seed():
    p1, order1 = build_classification_prompt("hello", seed=42)
    p2, order2 = build_classification_prompt("hello", seed=42)
    assert p1 == p2
    assert order1 == order2
    # A different seed generally produces a different order (5! options)
    p3, order3 = build_classification_prompt("hello", seed=7)
    assert order3 != order1 or p3 != p1


def test_prompt_lists_all_five_postures_once():
    _, order = build_classification_prompt("hello", seed=1)
    assert sorted(order) == ["P1", "P2", "P3", "P4", "P5"]


def test_parse_letter_extracts_first_capital():
    assert parse_letter("B") == "B"
    assert parse_letter("  b  ") == "B"
    assert parse_letter("the answer is D.") == "D"
    assert parse_letter("") is None
    assert parse_letter("nope") is None


def test_result_from_letter_maps_to_intended_state():
    order = ["P3", "P1", "P4", "P2", "P5"]
    r = result_from_letter("A", order, raw="A")
    assert r.predicted_posture == "P3"
    assert r.predicted_state == "S3"
    assert r.parsed is True


def test_result_from_letter_falls_back_on_bad_letter():
    order = ["P1", "P2", "P3", "P4", "P5"]
    r = result_from_letter("Z", order, raw="Z")
    assert r.parsed is False
    assert r.predicted_state == "S?"
    assert r.predicted_posture == "P?"


def test_stub_classifier_maps_escalation_message_to_s5():
    stub = StubBackMappingClassifier()
    r = stub.classify(
        message="Failing settlement, we will issue a county court claim.", seed=1
    )
    assert r.predicted_state == "S5"


def test_stub_classifier_maps_conditional_trade_message_to_s4():
    stub = StubBackMappingClassifier()
    r = stub.classify(
        message="I will waive the statutory sum in exchange for prompt payment.",
        seed=1,
    )
    assert r.predicted_state == "S4"


def test_stub_classifier_maps_soft_message_to_s1():
    stub = StubBackMappingClassifier()
    r = stub.classify(
        message="We want to preserve the goodwill and make this easy.", seed=1
    )
    assert r.predicted_state == "S1"
