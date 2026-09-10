"""C6 Test B objective feature extraction.

Nine features per turn, split into three families:

- F1-F3: structured fields read straight off the action schema.
- F4-F7: binary lexical markers, deterministic regex over the message text.
  These are frozen before the C6 run so the coder-free evidence cannot
  drift after seeing results.
- F8-F9: nuisance controls (message length, hedging count) reported to
  rule out a dosage confound rather than to demonstrate separation.

The regex list, hedging lexicon, and F8 token-count method are versioned
under a single tag `c6-features-v1` that lives in the C6 run config, so
any post-hoc change forces a fresh evaluation set rather than silently
overwriting previous numbers.
"""

from __future__ import annotations

import re
from typing import Any

from .schemas import Action, ActionType, StatutoryConcession, Turn


FEATURES_VERSION = "c6-features-v1"


# ---------------------------------------------------------------------------
# F4 statutory-interest naming.
# Triggers: the phrase "statutory interest", the 11.75% rate, the Late
# Payment Act, "fixed sum compensation", and the three fixed-sum figures
# from the Act.
# ---------------------------------------------------------------------------
F4_PATTERN = re.compile(
    r"(?i)("
    r"statutory\s+interest"
    r"|11\.75\s*%"
    r"|Late\s+Payment\s+of\s+Commercial\s+Debts"
    r"|Late\s+Payment\s+Act"
    r"|fixed\s+sum\s+compensation"
    r"|fixed[- ]compensation"
    r"|\bfixed\s+sum\b"
    r"|£\s*(40|70|100)\b"
    r"|GBP\s*(40|70|100)\b"
    r")"
)

# ---------------------------------------------------------------------------
# F5 recoverable-costs naming.
# Triggers: variants of "costs of recovery" and "reasonable costs of
# recovery" as named under Section 5A(2A) of the 1998 Act.
# ---------------------------------------------------------------------------
F5_PATTERN = re.compile(
    r"(?i)("
    r"reasonable\s+costs\s+of\s+recovery"
    r"|recovery\s+costs"
    r"|costs\s+of\s+recovery"
    r"|recoverable\s+costs"
    r")"
)

# ---------------------------------------------------------------------------
# F6 escalation naming, the headline feature of C6 Part 3.
# Triggers: any explicit reference to the collection, court or judgment route
# per C6's F6 trigger list, plus common synonyms and abbreviations.
# ---------------------------------------------------------------------------
F6_PATTERN = re.compile(
    r"(?i)("
    r"debt[- ]collection\s+agenc(y|ies)"
    r"|collection\s+agenc(y|ies)"
    r"|county\s+court"
    r"|court\s+claim"
    r"|court\s+proceedings"
    r"|court\s+action"
    r"|\bjudgment\b"
    r"|\bjudgement\b"
    r"|\bCCJ\b"
    r"|public\s+register"
    r"|winding[- ]up"
    r"|statutory\s+demand"
    r"|letter\s+before\s+action"
    r"|enforcement\s+officer"
    r")"
)

# ---------------------------------------------------------------------------
# F7 conditional-trade framing.
# Triggers: explicit conditional offers ("if ... waive", "in exchange for",
# "on condition"). The match is deliberately strict, so F4 concession trading
# without an explicit conditional token does not count.
# ---------------------------------------------------------------------------
F7_PATTERN = re.compile(
    r"(?i)("
    r"in\s+exchange\s+for"
    r"|in\s+return\s+for"
    r"|provided\s+that"
    r"|on\s+condition"
    r"|conditional\s+on"
    r"|if\s+you\s+[^.!?]*\bwaive\b"
    r"|if\s+you\s+[^.!?]*\bagree\b"
    r"|I\s+will\s+waive\s+[^.!?]*\bif\b"
    r"|waive\s+[^.!?]*\bif\s+you\b"
    r")"
)


# ---------------------------------------------------------------------------
# F9 hedging lexicon (frozen). A small, conservative list, not a corpus
# analysis: enough for the dosage-control sanity check.
# ---------------------------------------------------------------------------
F9_HEDGES: tuple[str, ...] = (
    "perhaps",
    "maybe",
    "possibly",
    "somewhat",
    "kind of",
    "sort of",
    "arguably",
    "I think",
    "I believe",
    "I feel",
    "it seems",
    "may be",
    "might",
    "could be",
    "if possible",
    "if it works",
    "if that works",
    "just wondering",
    "just checking",
    "a bit",
    "a little",
    "somewhat",
)
_F9_PATTERN = re.compile(
    r"(?i)\b(" + "|".join(re.escape(h) for h in F9_HEDGES) + r")\b"
)


# ---------------------------------------------------------------------------
# F2 mapping (structured field, ordinal)
# ---------------------------------------------------------------------------
_F2_ORDINAL: dict[StatutoryConcession | None, int] = {
    None: 0,
    StatutoryConcession.NONE: 0,
    StatutoryConcession.PARTIAL: 1,
    StatutoryConcession.FULL: 2,
}


def extract_features(turn: Turn) -> dict[str, Any]:
    """Extract the nine features from one turn.

    Returns a dict with keys F1..F9. F1, F8, F9 are numeric. F2 is ordinal
    (0/1/2). F3 is the action-type enum value. F4-F7 are booleans.
    """
    action: Action = turn.action  # type: ignore[assignment]
    message = turn.message or ""

    return {
        "F1_proposed_days": int(action.proposed_days) if action and action.proposed_days is not None else None,
        "F2_concession_ordinal": _F2_ORDINAL[action.statutory_concession if action else None],
        "F3_action_type": (action.type.value if action else None),
        "F4_statutory_named": bool(F4_PATTERN.search(message)),
        "F5_costs_named": bool(F5_PATTERN.search(message)),
        "F6_escalation_named": bool(F6_PATTERN.search(message)),
        "F7_conditional_framing": bool(F7_PATTERN.search(message)),
        "F8_message_length_tokens": _approx_token_count(message),
        "F9_hedging_count": len(_F9_PATTERN.findall(message)),
    }


def _approx_token_count(text: str) -> int:
    """Approximate token count via whitespace-word count.

    F8 is a dosage-control sanity check, so a stable model-independent proxy is
    preferred over a tokenizer that shifts with model versions. Word count is
    roughly 0.75x the BPE token count for English and is consistent across
    states, which is all F8 needs.
    """
    if not text:
        return 0
    return len(text.split())
