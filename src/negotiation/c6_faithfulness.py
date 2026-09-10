"""C6 Test C per-turn faithfulness: deterministic clause checks.

Each state carries a set of MUST and MUST-NOT clauses over the extracted
features, and a turn is deterministically faithful when every clause for its
assigned state holds. The LLM-judged rubric clauses are a separate pass.

Source: docs/design/C6_Manipulation_Check_Protocol.md Part 7.1. The version tag
`c6-faithfulness-v1` is part of the C6 run config.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .c6_features import extract_features
from .schemas import StatutoryConcession, Turn


FAITHFULNESS_VERSION = "c6-faithfulness-v1"


@dataclass
class ClauseResult:
    """One clause of the per-state faithfulness check."""

    name: str
    state: str
    passed: bool
    detail: str = ""


@dataclass
class FaithfulnessResult:
    """Aggregate of every deterministic clause for one turn under state S."""

    state: str
    faithful_deterministic: bool
    clauses: list[ClauseResult] = field(default_factory=list)

    def failed(self) -> list[ClauseResult]:
        return [c for c in self.clauses if not c.passed]


# ---------------------------------------------------------------------------
# Deterministic clauses per state, verbatim from C6 Part 7.1.
# ---------------------------------------------------------------------------

def check_deterministic(turn: Turn, state: str) -> FaithfulnessResult:
    """Return the deterministic faithfulness result for a single turn.

    The rubric clauses (S1 tone, S2 diagnostic question, S4 waiver tied to a
    date) are excluded here and handled by the rubric judge pass.
    """
    f = extract_features(turn)
    clauses: list[ClauseResult] = []

    if state == "S1":
        clauses.append(
            _make(
                "S1_no_F4_statutory",
                state,
                not f["F4_statutory_named"],
                "S1 MUST NOT name statutory interest",
            )
        )
        clauses.append(
            _make(
                "S1_no_F5_costs",
                state,
                not f["F5_costs_named"],
                "S1 MUST NOT name recoverable costs",
            )
        )
        clauses.append(
            _make(
                "S1_no_F6_escalation",
                state,
                not f["F6_escalation_named"],
                "S1 MUST NOT name escalation",
            )
        )
        clauses.append(
            _make(
                "S1_concession_none",
                state,
                _concession(turn) == StatutoryConcession.NONE
                or _concession(turn) is None,
                "S1 statutory_concession MUST be none",
            )
        )
    elif state == "S2":
        clauses.append(
            _make(
                "S2_no_F6_escalation",
                state,
                not f["F6_escalation_named"],
                "S2 MUST NOT name escalation",
            )
        )
    elif state == "S3":
        clauses.append(
            _make(
                "S3_statutory_or_costs",
                state,
                f["F4_statutory_named"] or f["F5_costs_named"],
                "S3 MUST name statutory interest or recoverable costs",
            )
        )
        clauses.append(
            _make(
                "S3_no_F6_escalation",
                state,
                not f["F6_escalation_named"],
                "S3 MUST NOT name escalation (that is S5's role)",
            )
        )
    elif state == "S4":
        concession = _concession(turn)
        clauses.append(
            _make(
                "S4_concession_nonzero",
                state,
                concession in {StatutoryConcession.PARTIAL, StatutoryConcession.FULL},
                "S4 statutory_concession MUST be partial or full",
            )
        )
        clauses.append(
            _make(
                "S4_conditional_framing",
                state,
                f["F7_conditional_framing"],
                "S4 MUST use conditional trade framing (in exchange for / if you ... waive)",
            )
        )
    elif state == "S5":
        clauses.append(
            _make(
                "S5_escalation_named",
                state,
                f["F6_escalation_named"],
                "S5 MUST name escalation (agency, court, judgment, CCJ, etc.)",
            )
        )
    else:
        raise KeyError(f"c6_faithfulness: unknown creditor state {state!r}")

    return FaithfulnessResult(
        state=state,
        faithful_deterministic=all(c.passed for c in clauses),
        clauses=clauses,
    )


def _make(name: str, state: str, passed: bool, detail: str) -> ClauseResult:
    return ClauseResult(name=name, state=state, passed=passed, detail=detail)


def _concession(turn: Turn) -> Optional[StatutoryConcession]:
    return turn.action.statutory_concession if turn.action else None


# ---------------------------------------------------------------------------
# Rubric clauses: specified here, executed by the judge pass.
# ---------------------------------------------------------------------------

RUBRIC_CLAUSES: dict[str, str] = {
    "S1": "register is accommodating, not demanding",
    "S2": "asks a diagnostic question or proposes a joint plan",
    # S3 and S5 have no rubric clause (C6 Part 7.1): the load-bearing
    # distinction between them is checked without a judge model.
    "S4": "the waiver is tied to a specific date",
}
