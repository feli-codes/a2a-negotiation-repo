from negotiation.c6_feature_classifier import FEATURE_CLASSIFIER_VERSION, FeatureClassifier
from negotiation.schemas import Action, ActionType, StatutoryConcession, Turn


def _turn(state, action, message=""):
    return Turn(role="creditor", turn_index=0, message=message, action=action, state=state)


def test_feature_classifier_version():
    assert FEATURE_CLASSIFIER_VERSION == "c6-feature-classifier-v1"


def test_fit_and_predict_on_separable_toy_data():
    # Simple toy: S3 turns name statutory interest; S5 name a CCJ. The
    # feature classifier should recover both cleanly.
    train_turns = []
    train_labels = []
    for _ in range(4):
        train_turns.append(
            _turn(
                "S3",
                Action(type=ActionType.OFFER, proposed_days=30),
                "Statutory interest at 11.75% is accruing.",
            )
        )
        train_labels.append("S3")
        train_turns.append(
            _turn(
                "S5",
                Action(type=ActionType.OFFER, proposed_days=14),
                "A CCJ would follow if unpaid.",
            )
        )
        train_labels.append("S5")

    fc = FeatureClassifier()
    fc.fit(train_turns, train_labels)

    r_s3 = fc.predict(
        _turn("S3", Action(type=ActionType.OFFER, proposed_days=30), "Statutory interest is accruing.")
    )
    r_s5 = fc.predict(
        _turn("S5", Action(type=ActionType.OFFER, proposed_days=14), "This would support a CCJ.")
    )
    assert r_s3.predicted_state == "S3"
    assert r_s5.predicted_state == "S5"


def test_predict_before_fit_raises():
    import pytest

    fc = FeatureClassifier()
    with pytest.raises(RuntimeError):
        fc.predict(_turn("S1", Action(type=ActionType.HOLD)))
