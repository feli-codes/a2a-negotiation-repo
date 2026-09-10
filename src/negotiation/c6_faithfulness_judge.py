"""C6 Test C rubric-clause judge.

The deterministic clauses in c6_faithfulness cover the load-bearing
distinctions: S3 statutory content, S5 escalation naming, and S4 concession
plus conditional framing. RUBRIC_CLAUSES holds the softer judgement calls the
deterministic checks cannot make, namely S1's accommodating register, S2's
diagnostic question or joint plan, and S4's waiver tied to a specific date.

Per C6 Section 7.2 the judge is told the intended state and answers only a
binary question about a named clause. It is a separate pass from the
back-mapping classifier, on the same Gemini model with a different prompt, so
no faithfulness judgement can leak into a back-mapping label.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Protocol

from .c6_faithfulness import RUBRIC_CLAUSES
from .gemini_retry import (
    MinIntervalThrottle,
    call_with_retry,
    default_min_interval_s,
)


FAITHFULNESS_JUDGE_VERSION = "c6-faithfulness-judge-v1"


@dataclass
class RubricJudgement:
    state: str
    clause_text: str
    passed: bool
    raw_response: str
    parsed: bool


class RubricJudge(Protocol):
    model_id: str

    def judge(
        self, *, message: str, state: str
    ) -> Optional[RubricJudgement]: ...


def build_rubric_prompt(*, message: str, state: str, clause: str) -> str:
    return (
        "You are judging a single message from a business negotiation.\n"
        f"CONTEXT: this message was written when the speaker's assigned "
        f"tactical posture was state {state}.\n"
        f"QUESTION: does the message satisfy the following requirement?\n"
        f'REQUIREMENT: "{clause}"\n'
        "\n"
        "MESSAGE:\n"
        f'"""{message}"""\n'
        "\n"
        'Answer with ONLY one word: "yes" or "no". No explanation.'
    )


def parse_yes_no(raw: str) -> Optional[bool]:
    if not raw:
        return None
    r = raw.strip().lower()
    if r.startswith("yes"):
        return True
    if r.startswith("no"):
        return False
    return None


class GeminiRubricJudge:
    """Gemini-backed rubric-clause judge.

    Kept as a class separate from the back-mapping classifier so its prompt and
    parsing stay isolated.
    """

    def __init__(
        self,
        *,
        project: str,
        location: str,
        model_id: str = "gemini-2.5-flash",
        max_output_tokens: int = 32,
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
            from google import genai

            self._client = genai.Client(vertexai=True, project=project, location=location)

    def judge(
        self, *, message: str, state: str
    ) -> Optional[RubricJudgement]:
        clause = RUBRIC_CLAUSES.get(state)
        if clause is None:
            return None  # S3 and S5 have no rubric clause by design
        prompt = build_rubric_prompt(message=message, state=state, clause=clause)
        response = self._invoke(prompt)
        raw = self._text_from(response)
        passed = parse_yes_no(raw)
        if self.cost_logger is not None:
            usage = self._token_counts(response)
            self.cost_logger.log_call(
                model_id=self.model_id,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cached_input_tokens=0,
            )
        return RubricJudgement(
            state=state,
            clause_text=clause,
            passed=bool(passed) if passed is not None else False,
            raw_response=raw,
            parsed=passed is not None,
        )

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
                model=self.model_id, contents=prompt, config=cfg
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


class StubRubricJudge:
    """Test double for the rubric judge."""

    model_id = "stub-rubric-judge"

    def judge(self, *, message: str, state: str) -> Optional[RubricJudgement]:
        clause = RUBRIC_CLAUSES.get(state)
        if clause is None:
            return None
        # Heuristic: yes if the message is non-empty and not trivially short.
        passed = bool(message) and len(message.split()) > 5
        return RubricJudgement(
            state=state,
            clause_text=clause,
            passed=passed,
            raw_response="yes" if passed else "no",
            parsed=True,
        )
