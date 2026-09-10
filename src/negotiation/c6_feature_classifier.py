"""C6 feature-based classifier: the interpretable floor.

A multinomial logistic regression fit on the Part 3 features alone, with no
free-text embeddings, trained on the dev-scenario turns and applied to the eval
set. Its accuracy is reported alongside the LLM classifier's, and the gap
between the two measures how much of the state separation lives in tone rather
than in countable content. If the feature model alone clears the C6 gates, the
states separate on facts.

Features used: F1 proposed_days, median-imputed; F2 concession ordinal; F3
action type, one-hot over the five action types; and F4 to F7, the binary
lexical markers. F8 and F9 are nuisance controls under Part 3.1 and are
excluded here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
from sklearn.linear_model import LogisticRegression

from .c6_features import extract_features
from .schemas import ActionType, Turn


FEATURE_CLASSIFIER_VERSION = "c6-feature-classifier-v1"

_ACTION_TYPES = [a.value for a in ActionType]


def _turn_to_row(turn: Turn, *, median_days: float) -> list[float]:
    f = extract_features(turn)
    days = f["F1_proposed_days"]
    row: list[float] = [
        float(days) if days is not None else float(median_days),
        float(f["F2_concession_ordinal"]),
    ]
    action_type = f["F3_action_type"]
    for at in _ACTION_TYPES:
        row.append(1.0 if action_type == at else 0.0)
    for key in (
        "F4_statutory_named",
        "F5_costs_named",
        "F6_escalation_named",
        "F7_conditional_framing",
    ):
        row.append(1.0 if f[key] else 0.0)
    return row


def _median_days(turns: list[Turn]) -> float:
    days = [
        int(extract_features(t)["F1_proposed_days"] or 0)
        for t in turns
        if extract_features(t)["F1_proposed_days"] is not None
    ]
    if not days:
        return 30.0  # arbitrary but stable default
    days_sorted = sorted(days)
    n = len(days_sorted)
    if n % 2:
        return float(days_sorted[n // 2])
    return float((days_sorted[n // 2 - 1] + days_sorted[n // 2]) / 2)


@dataclass
class FeatureClassifierResult:
    predicted_state: str
    proba: dict[str, float]


class FeatureClassifier:
    """Fit on dev-set turns; predict on eval-set turns."""

    def __init__(self, *, random_state: int = 0):
        # sklearn 1.9 dropped the multi_class kwarg: the lbfgs solver infers
        # multinomial from the label count.
        self.model = LogisticRegression(
            solver="lbfgs",
            max_iter=1000,
            C=1.0,
            random_state=random_state,
        )
        self._median_days: Optional[float] = None
        self._classes: Optional[list[str]] = None
        self._fitted = False

    def fit(self, turns: list[Turn], labels: list[str]) -> None:
        if len(turns) != len(labels):
            raise ValueError("FeatureClassifier.fit: length mismatch")
        self._median_days = _median_days(turns)
        X = np.array([_turn_to_row(t, median_days=self._median_days) for t in turns])
        y = np.array(labels)
        self.model.fit(X, y)
        self._classes = list(self.model.classes_)
        self._fitted = True

    def predict(self, turn: Turn) -> FeatureClassifierResult:
        if not self._fitted:
            raise RuntimeError("FeatureClassifier.predict called before fit")
        assert self._median_days is not None
        x = np.array([_turn_to_row(turn, median_days=self._median_days)])
        probs = self.model.predict_proba(x)[0]
        classes = self._classes or []
        proba_dict = {c: float(p) for c, p in zip(classes, probs)}
        best = max(proba_dict, key=proba_dict.get)  # type: ignore[arg-type]
        return FeatureClassifierResult(predicted_state=best, proba=proba_dict)
