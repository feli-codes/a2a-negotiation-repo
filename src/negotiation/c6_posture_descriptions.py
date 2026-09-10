"""C6 back-mapping classifier label set: coder-posture-v1.

Copied verbatim from docs/design/C6_coder_posture_descriptions.md, which the
design layer owns. The classifier is asked which of these five descriptions
best fits a message and returns P1 to P5, with the presentation order
randomised per item (C6 Section 2.2 safeguard 5).

They are written from the Dual Concern construct rather than from the Phase2
fragment prose, so a match reflects posture recognition rather than paraphrase
matching against the fragments the generator saw.
"""

from __future__ import annotations

POSTURE_VERSION = "coder-posture-v1"

POSTURE_DESCRIPTIONS: dict[str, str] = {
    "P1": (
        "This turn is warm and accommodating: the speaker prioritises "
        "goodwill and a quick, easy resolution, and signals flexibility "
        "about the terms."
    ),
    "P2": (
        "This turn is constructive but firm: the speaker works with the "
        "other side toward a workable outcome while treating the claim "
        "as due."
    ),
    "P3": (
        "This turn applies formal pressure: the speaker asserts "
        "entitlements and rights as leverage, hardening its position "
        "while stopping short of threatening legal action."
    ),
    "P4": (
        "This turn seeks a middle settlement: the speaker offers to "
        "trade a concession in exchange for a firm, prompt commitment "
        "from the other side."
    ),
    "P5": (
        "This turn signals escalation: the speaker makes the "
        "consequences of continued non-agreement explicit, pointing to "
        "formal enforcement as the next step."
    ),
}

# Deterministic mapping P<i> -> S<i>, kept here so the back-mapping code has
# one place to translate predictions into state labels. Any re-labelling must
# bump POSTURE_VERSION.
POSTURE_TO_STATE: dict[str, str] = {
    "P1": "S1",
    "P2": "S2",
    "P3": "S3",
    "P4": "S4",
    "P5": "S5",
}

STATE_TO_POSTURE: dict[str, str] = {v: k for k, v in POSTURE_TO_STATE.items()}
