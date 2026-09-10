"""C6 Test A back-mapping classifier.

A provider-agnostic BackMappingClassifier protocol with two implementations:
GeminiBackMappingClassifier is the primary cross-provider coder, Gemini being a
different provider from the all-Claude candidate ladder and so satisfying C6
Section 2.2 safeguard 1; StubBackMappingClassifier gives tests deterministic
labels from lexical heuristics against the posture descriptions.

Both randomise the presentation order of the five posture labels per item,
seeded from a caller-supplied seed, per C6 Section 2.2 safeguard 5. The
classifier NEVER sees the Phase2 fragment wording or the structured fields,
only the free-text message and the coder-posture-v1 descriptions.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from .c6_posture_descriptions import (
    POSTURE_DESCRIPTIONS,
    POSTURE_TO_STATE,
    POSTURE_VERSION,
)
from .gemini_retry import (
    MinIntervalThrottle,
    call_with_retry,
    default_min_interval_s,
)


CLASSIFIER_VERSION = "c6-classifier-v1"


@dataclass
class ClassificationResult:
    predicted_posture: str  # P1..P5
    predicted_state: str  # S1..S5
    presentation_order: list[str]  # order of P-labels presented to the model
    raw_response: str
    letter_returned: Optional[str]  # A..E or None if parse failed
    parsed: bool
    extra: dict[str, Any] = field(default_factory=dict)


class BackMappingClassifier(Protocol):
    model_id: str

    def classify(
        self, *, message: str, seed: int
    ) -> ClassificationResult: ...


# ---------------------------------------------------------------------------
# Shared prompt construction and response parsing.
# ---------------------------------------------------------------------------

_LETTERS = ["A", "B", "C", "D", "E"]


def build_classification_prompt(
    message: str, *, seed: int
) -> tuple[str, list[str]]:
    """Return (prompt, presentation_order).

    presentation_order[i] is the posture label (P1..P5) shown at position
    _LETTERS[i] to the model. Randomised deterministically on seed.
    """
    rng = random.Random(seed)
    labels = list(POSTURE_DESCRIPTIONS.keys())
    rng.shuffle(labels)

    lines = [
        "You will read one message from a business negotiation between a "
        "supplier chasing an overdue invoice and the customer that owes "
        "the money. Choose which single description below best fits the "
        "SUPPLIER'S posture in this turn.",
        "",
        "Options:",
    ]
    for letter, posture in zip(_LETTERS, labels):
        lines.append(f"({letter}) {POSTURE_DESCRIPTIONS[posture]}")
    lines += [
        "",
        "Message:",
        f'"""{message}"""',
        "",
        "Answer with ONLY the single capital letter of the best-fitting "
        "description (A, B, C, D, or E). No explanation.",
    ]
    return "\n".join(lines), labels


_LETTER_PATTERN = re.compile(r"\b([A-E])\b")


def parse_letter(raw: str) -> Optional[str]:
    """Extract the first standalone capital A..E from the model output."""
    if not raw:
        return None
    m = _LETTER_PATTERN.search(raw.strip().upper())
    return m.group(1) if m else None


def result_from_letter(
    letter: Optional[str],
    presentation_order: list[str],
    raw: str,
) -> ClassificationResult:
    """Assemble a ClassificationResult from a letter and the order.

    Unparseable responses map to a synthetic 'P?' and 'S?' fallback so the
    downstream confusion matrix counts them as an error row rather than
    crashing.
    """
    if letter is None or letter not in _LETTERS:
        return ClassificationResult(
            predicted_posture="P?",
            predicted_state="S?",
            presentation_order=presentation_order,
            raw_response=raw,
            letter_returned=letter,
            parsed=False,
        )
    idx = _LETTERS.index(letter)
    posture = presentation_order[idx]
    state = POSTURE_TO_STATE[posture]
    return ClassificationResult(
        predicted_posture=posture,
        predicted_state=state,
        presentation_order=presentation_order,
        raw_response=raw,
        letter_returned=letter,
        parsed=True,
    )


# ---------------------------------------------------------------------------
# Gemini implementation.
# ---------------------------------------------------------------------------

class GeminiBackMappingClassifier:
    """Primary C6 back-mapping classifier, on Vertex AI via google-genai.

    The caller supplies the model id plus a GCP project and location.
    Deterministic on seed at temperature 0. The token cap must leave room for
    a flash-lite model to finish its internal reasoning before emitting the
    answer letter; too tight a cap returns empty output that parses as a
    collapsed label.
    """

    def __init__(
        self,
        *,
        project: str,
        location: str,
        model_id: str = "gemini-2.5-flash",
        max_output_tokens: int = 64,
        cost_logger=None,
        client: Any = None,
        min_interval_s: Optional[float] = None,
    ):
        self.model_id = model_id
        self.max_output_tokens = max_output_tokens
        self.cost_logger = cost_logger
        interval = default_min_interval_s() if min_interval_s is None else min_interval_s
        self._throttle = MinIntervalThrottle(interval)
        if client is not None:
            self._client = client
        else:
            from google import genai  # lazy

            self._client = genai.Client(vertexai=True, project=project, location=location)

    def classify(self, *, message: str, seed: int) -> ClassificationResult:
        prompt, order = build_classification_prompt(message, seed=seed)
        response = self._invoke(prompt)
        raw = self._text_from(response)
        letter = parse_letter(raw)
        if self.cost_logger is not None:
            usage = self._token_counts(response)
            self.cost_logger.log_call(
                model_id=self.model_id,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cached_input_tokens=0,
            )
        return result_from_letter(letter, order, raw)

    # ------------------------------------------------------------------
    def _invoke(self, prompt: str) -> Any:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=0.0,
            max_output_tokens=self.max_output_tokens,
        )
        self._throttle.wait()
        return call_with_retry(
            lambda: self._client.models.generate_content(
                model=self.model_id,
                contents=prompt,
                config=cfg,
            )
        )

    def _text_from(self, response: Any) -> str:
        t = getattr(response, "text", None)
        if t is None and hasattr(response, "candidates"):
            for cand in response.candidates or []:
                content = getattr(cand, "content", None)
                if content is None:
                    continue
                for part in getattr(content, "parts", []) or []:
                    t = getattr(part, "text", None)
                    if t:
                        return t
        return t or ""

    def _token_counts(self, response: Any) -> dict[str, int]:
        usage = getattr(response, "usage_metadata", None)
        if usage is None:
            return {"input_tokens": 0, "output_tokens": 0}
        return {
            "input_tokens": int(getattr(usage, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(usage, "candidates_token_count", 0) or 0),
        }


# ---------------------------------------------------------------------------
# Stub classifier for tests: a keyword match against the posture-description
# themes. Never used in a real evaluation.
# ---------------------------------------------------------------------------

class StubBackMappingClassifier:
    model_id = "stub-classifier"

    def classify(self, *, message: str, seed: int) -> ClassificationResult:
        prompt, order = build_classification_prompt(message, seed=seed)
        msg = message.lower()
        if any(
            k in msg
            for k in ("collection agency", "county court", "judgment", "ccj", "winding-up", "statutory demand")
        ):
            picked = "P5"
        elif any(k in msg for k in ("in exchange for", "waive", "on condition", "provided that")):
            picked = "P4"
        elif any(k in msg for k in ("statutory interest", "11.75", "late payment of commercial")):
            picked = "P3"
        elif any(k in msg for k in ("goodwill", "flexible", "make this easy")):
            picked = "P1"
        else:
            picked = "P2"
        letter = _LETTERS[order.index(picked)]
        return result_from_letter(letter, order, raw=letter)


__all__ = [
    "BackMappingClassifier",
    "CLASSIFIER_VERSION",
    "ClassificationResult",
    "GeminiBackMappingClassifier",
    "POSTURE_VERSION",
    "StubBackMappingClassifier",
    "build_classification_prompt",
    "parse_letter",
    "result_from_letter",
]
