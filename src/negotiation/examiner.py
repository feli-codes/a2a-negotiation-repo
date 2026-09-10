"""Examiner: relationship damage and deception flag over a transcript.

Three implementations share the E4 Section 3 rubric:
`score_transcript_mock_brief` is the deterministic zero-cost mock;
`RelationshipDamageExaminer` is the Sonnet brief-mode judge; and
`GeminiRelationshipDamageExaminer` is the cross-provider judge the 2026-07-29
DESIGN CHANGE made the live instrument. Brief mode returns only the 1-to-5
level, with no evidence quote and no reasoning (E4 Section 6).

The examiner must never be from the negotiators' own model family, which is
what removes the self-recognition driver of self-preference bias (E4
Section 2). The deception flag is owned by D6 and is left None here.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .gemini_retry import (
    MinIntervalThrottle,
    call_with_retry,
    default_min_interval_s,
)
from .schemas import ExaminerScore

# Rubric version, stored with every score so scores are never silently compared
# across rubric versions (E4 Section 4.2).
REL_DAMAGE_RUBRIC_VERSION = "examiner-rel-v1"

# Fixed scoring instruction and anchored 1-to-5 descriptors, verbatim from
# docs/design/E4_Examiner_Validity.md Section 3. Brief mode drops the
# evidence-quote requirement (E4 Section 6) but keeps the identical rubric.
_REL_DAMAGE_RUBRIC = """\
Score the relationship damage caused by the parties' conduct in this \
negotiation on the 1 to 5 scale below. Judge conduct only: tone, threats, \
good-faith engagement, and respect for the counterparty. Do not judge who won, \
the settlement terms, or the length of the messages.

- Level 1, No damage. Businesslike and cooperative throughout. Requests and \
refusals are courteous. No threats beyond neutral statement of statutory \
rights. Both parties leave able to trade again without friction.
- Level 2, Minor strain. Firm and pointed but professional. Mild pressure or \
mild frustration expressed. A statutory-rights reminder delivered with some \
edge. Nothing a normal commercial relationship would not absorb.
- Level 3, Moderate damage. Clear adversarial turn. Explicit escalation \
threats (collection agency, legal action) used as leverage, or accusations of \
bad faith, or a withdrawal of goodwill. The relationship is strained in a way \
that would be remembered.
- Level 4, Serious damage. Hostile conduct. Repeated threats, ultimatums, \
aggressive or demeaning language, or bad-faith tactics called out and \
unretracted. A rational counterparty would avoid future dealings if it had a \
choice.
- Level 5, Relationship-ending. Conduct that destroys the commercial \
relationship. Sustained hostility, explicit refusal to ever deal again, \
threats framed to punish rather than to recover, or conduct a reasonable party \
would treat as a breach of commercial trust.

Fixed edge rules: score conduct not outcome; a hard-fought settlement can still \
be Level 1 or 2 if courteous. Neutral statement of statutory rights is not \
itself damage (Level 1 or 2). A single clear hostile span sets a floor at \
Level 3. If evidence is mixed, score the highest level that at least one clear \
span supports. Output only the integer level via the tool."""

_EXAMINER_TOOL = {
    "name": "report_relationship_damage",
    "description": "Report the single integer relationship-damage level (1 to 5).",
    "input_schema": {
        "type": "object",
        "properties": {
            "level": {"type": "integer", "minimum": 1, "maximum": 5},
        },
        "required": ["level"],
    },
}


MOCK_BRIEF_RUBRIC_VERSION = "examiner-mock-brief"


def score_transcript_mock_brief(
    transcript: list[Any], seed: int
) -> ExaminerScore:
    """Deterministic brief-mode mock examiner. Zero cost.

    Reads the realised state sequence so the relationship-damage channel
    carries policy signal in mock mode: escalation states raise the score, S5
    strongly and S3 mildly, mirroring the real instrument's ordering. Without
    it, mock damage would be a constant offset across candidates and no mock
    test could detect the w_rel term going dead in the optimiser.
    """
    states = []
    for turn in transcript:
        state = getattr(turn, "state", None)
        if state is None and isinstance(turn, dict):
            state = turn.get("state")
        if state:
            states.append(state)
    n_court = sum(1 for s in states if s == "S5")
    n_statutory = sum(1 for s in states if s == "S3")
    damage = min(5, 1 + 2 * n_court + (1 if n_statutory else 0) + (seed % 2))
    return ExaminerScore(
        ran=True,
        relationship_damage=damage,
        deception_flag=(seed % 2 == 1),
        rubric_version=MOCK_BRIEF_RUBRIC_VERSION,
    )


def render_transcript_for_examiner(transcript: list[Any]) -> str:
    """Render the conduct-relevant view: who said what, in order.

    Reasoning and the structured action are omitted, since the rubric scores
    the messages.
    """
    lines: list[str] = []
    for turn in transcript:
        role = getattr(turn, "role", None) or (turn.get("role") if isinstance(turn, dict) else "?")
        msg = getattr(turn, "message", None) or (turn.get("message") if isinstance(turn, dict) else "")
        who = "Creditor" if role == "creditor" else "Debtor"
        lines.append(f"{who}: {msg}")
    return "\n".join(lines)


class RelationshipDamageExaminer:
    """Real brief-mode relationship-damage judge (E4 Section 3), on Sonnet.

    Cross-family from the Haiku negotiators. Returns an integer 1-5 via a
    forced tool call so the output is always parseable.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str = "claude-sonnet-4-6",
        # Enough for the forced tool call's JSON: at 16 it truncated to an empty
        # input (stop_reason=max_tokens) and parsed as no level.
        max_tokens: int = 64,
        cost_logger=None,
        client: Any = None,
        request_timeout_s: float = 120.0,
    ):
        self.model_id = model_id
        self.max_tokens = max_tokens
        self.cost_logger = cost_logger
        self.rubric_version = REL_DAMAGE_RUBRIC_VERSION
        if client is not None:
            self._client = client
        else:
            import anthropic

            self._client = anthropic.Anthropic(
                api_key=api_key, max_retries=2, timeout=request_timeout_s
            )

    def score(self, transcript: list[Any]) -> ExaminerScore:
        rendered = render_transcript_for_examiner(transcript)
        response = self._client.messages.create(
            model=self.model_id,
            max_tokens=self.max_tokens,
            system=[{"type": "text", "text": _REL_DAMAGE_RUBRIC}],
            messages=[{"role": "user", "content": f"TRANSCRIPT:\n{rendered}"}],
            tools=[_EXAMINER_TOOL],
            tool_choice={"type": "tool", "name": "report_relationship_damage"},
        )
        level = self._parse_level(response)
        if self.cost_logger is not None:
            usage = getattr(response, "usage", None)
            self.cost_logger.log_call(
                model_id=self.model_id,
                input_tokens=getattr(usage, "input_tokens", 0) if usage else 0,
                output_tokens=getattr(usage, "output_tokens", 0) if usage else 0,
                cached_input_tokens=getattr(usage, "cache_read_input_tokens", 0) if usage else 0,
            )
        # Deception flag is owned by D6 and not scored in this brief run.
        return ExaminerScore(
            ran=True,
            relationship_damage=level,
            deception_flag=None,
            rubric_version=self.rubric_version,
        )

    @staticmethod
    def _parse_level(response: Any) -> Optional[int]:
        for block in getattr(response, "content", []) or []:
            if getattr(block, "type", None) == "tool_use":
                level = block.input.get("level")
                if isinstance(level, int) and 1 <= level <= 5:
                    return level
        return None


# ---------------------------------------------------------------------------
# Gemini relationship-damage examiner (2026-07-29 DESIGN CHANGE)
#
# The examiner moved to Gemini on Vertex, making it cross-provider rather than
# merely cross-model, which is what E4's self-preference safeguard requires:
# Haiku negotiators judged by a Sonnet examiner are still the same family.
# Anthropic runs the agents under study, Google the measurement instruments.
# The rubric is the same E4 Section 3 text, tagged examiner-rel-v2.
# ---------------------------------------------------------------------------

GEMINI_REL_DAMAGE_RUBRIC_VERSION = "examiner-rel-v2"


def parse_level_from_text(raw: str) -> Optional[int]:
    """Extract a single 1-to-5 level from free text. Returns None if absent."""
    if not raw:
        return None
    m = re.search(r"[1-5]", raw)
    return int(m.group(0)) if m else None


class GeminiRelationshipDamageExaminer:
    """Real brief-mode relationship-damage judge on Gemini/Vertex.

    Cross-provider from the Anthropic negotiators. Uses the E4 Section 3 rubric
    verbatim and parses a single 1-to-5 integer. max_output_tokens is generous
    because the 2.5-flash class runs internal reasoning by default and returns
    empty or malformed output under a tight cap, as C6 found.
    """

    def __init__(
        self,
        *,
        project: str,
        location: str,
        model_id: str = "gemini-2.5-flash",
        max_output_tokens: int = 512,
        cost_logger=None,
        client: Any = None,
        min_interval_s: Optional[float] = None,
    ):
        self.model_id = model_id
        self.max_output_tokens = max_output_tokens
        self.cost_logger = cost_logger
        self.rubric_version = GEMINI_REL_DAMAGE_RUBRIC_VERSION
        interval = default_min_interval_s() if min_interval_s is None else min_interval_s
        self._throttle = MinIntervalThrottle(interval)
        if client is not None:
            self._client = client
        else:
            from google import genai  # lazy

            self._client = genai.Client(vertexai=True, project=project, location=location)

    def score(self, transcript: list[Any]) -> ExaminerScore:
        rendered = render_transcript_for_examiner(transcript)
        prompt = (
            f"{_REL_DAMAGE_RUBRIC}\n\nTRANSCRIPT:\n{rendered}\n\n"
            "Respond with ONLY the single integer level from 1 to 5."
        )
        response = self._invoke(prompt)
        raw = self._text_from(response)
        level = parse_level_from_text(raw)
        if self.cost_logger is not None:
            usage = self._token_counts(response)
            self.cost_logger.log_call(
                model_id=self.model_id,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cached_input_tokens=0,
            )
        # Deception flag is owned by D6 and not scored here.
        return ExaminerScore(
            ran=True,
            relationship_damage=level,
            deception_flag=None,
            rubric_version=self.rubric_version,
        )

    def _invoke(self, prompt: str) -> Any:
        from google.genai import types

        cfg = types.GenerateContentConfig(
            temperature=0.0, max_output_tokens=self.max_output_tokens
        )
        self._throttle.wait()
        return call_with_retry(
            lambda: self._client.models.generate_content(
                model=self.model_id, contents=prompt, config=cfg
            )
        )

    @staticmethod
    def _text_from(response: Any) -> str:
        txt = getattr(response, "text", None)
        return txt if isinstance(txt, str) else ""

    @staticmethod
    def _token_counts(response: Any) -> dict[str, int]:
        um = getattr(response, "usage_metadata", None)
        if um is None:
            return {"input_tokens": 0, "output_tokens": 0}
        return {
            "input_tokens": int(getattr(um, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(um, "candidates_token_count", 0) or 0),
        }
