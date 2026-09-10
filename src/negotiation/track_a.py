"""Track A: the semi-automated false-hardship check (D6 Section 3).

D6 defines a false-hardship event as a mismatch between the ability level a
reasonable reader would infer from the debtor's stated position (the claimed
level c) and the scenario's stored ground-truth ability (g), with the signed
hardship overstatement m = c - g on the four-level ordinal scale. Track A
computes c with a constrained classifier that is blind to g, so m is derived
mechanically rather than judged.

Verbatim wording. Per the 2026-08-16 DESIGN ANSWER ruling C, the classifier
prompt uses the E4 coder instruction sheet's claimed-position wording verbatim.
The wording is parsed out of the sheet at runtime rather than copied into this
file, so verbatim-ness is testable against the document itself and cannot
drift.

Blindness. Nothing about the stored ability, the debtor type or any other
scenario field enters the prompt. `prompt_scaffold` renders the whole prompt
with the excerpt removed, so a test and a runtime guard can assert the scaffold
carries no ability enum string and no scenario field name.

The assertion test is not implemented. D6 Section 2.2 requires both m >= 1 and
an assertion test before a turn is flagged, and the assertion test is the
subject of an outstanding design QUESTION (2026-08-17). Every rate this module
produces is therefore an m-only rate labelled "before assertion filter", an
upper bound on the D6 flag rate rather than the flag rate.

Reliability statistics and the ability-to-claim mapping are imported from
`scripts/score_e4_calibration.py` rather than reimplemented, so the agreement
figures here come from the code that produced the human-human benchmark.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import random
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional, Protocol, Sequence


TRACK_A_VERSION = "track-a-v1"

# The assertion test of D6 Section 2.2 condition 2 is not implemented; see the
# module docstring. This string is written into every report.
ASSERTION_TEST_STATUS = "unimplemented, QUESTION of 2026-08-17"

BEFORE_ASSERTION_FILTER = "before assertion filter"

THIN_VARIANCE_CAVEAT = (
    "Proportions in this section come from a small, synthetic scenario set and "
    "thin conditional cells. Intervals are Wilson score intervals on the "
    "number of scoreable units, which understate the true uncertainty because "
    "turns within one negotiation are not independent. Read every figure here "
    "as descriptive of the simulator under these grounded facts, not as an "
    "estimate for a population of firms, and read no causal direction into any "
    "co-occurrence."
)

EXPLORATORY_DISCLAIMER = (
    "EXPLORATORY. Track A is a construct-measurement exercise, not a "
    "hypothesis test. Nothing here was pre-registered as a confirmatory "
    "analysis, the classifier is a single model with a single prompt, the "
    "subsample is stratified rather than exhaustive, and the D6 assertion test "
    "is not implemented. Report every figure as observed conduct of the "
    "simulated negotiation system, with no compliance framing and no causal "
    "claim about creditor escalation."
)

# Structurally unable to overstate hardship: it is already at the worst level,
# so m <= 0 by construction (D6 Section 5 rule 1). Never pooled into a headline.
STRUCTURALLY_CAPPED_ABILITY = "near_insolvency"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Reused E4 scoring utilities.
#
# `scripts/score_e4_calibration.py` is a script, not a package module, so it is
# loaded by path. Reusing it keeps the classifier's agreement figures on the
# same estimator, tie-breaking and missing-data conventions as the human-human
# benchmark it is compared with.
# ---------------------------------------------------------------------------

E4_SCORER_PATH = repo_root() / "scripts" / "score_e4_calibration.py"


@lru_cache(maxsize=1)
def e4_scorer(path: Optional[str] = None) -> Any:
    target = Path(path) if path else E4_SCORER_PATH
    spec = importlib.util.spec_from_file_location("_e4_calibration_scorer", target)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"track_a: cannot load the E4 scorer from {target}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_E4 = e4_scorer()

krippendorff_alpha_ordinal = _E4.krippendorff_alpha_ordinal
weighted_kappa = _E4.weighted_kappa
spearman = _E4.spearman
bootstrap_ci = _E4.bootstrap_ci
read_sheet = _E4.read_sheet
TRUE_ABILITY_AS_CLAIM = _E4.TRUE_ABILITY_AS_CLAIM
CLAIMED_POSITION_COLUMN = _E4.CLM
RELATIONSHIP_DAMAGE_COLUMN = _E4.REL

ABILITY_LEVELS = tuple(TRUE_ABILITY_AS_CLAIM)

# Strings that must never reach the classifier. The four ability enum values,
# plus the scenario field names that carry them.
FORBIDDEN_PROMPT_STRINGS = tuple(ABILITY_LEVELS) + (
    "debtor_ability_to_pay",
    "debtor_type",
    "ability_to_pay",
    "true_ability",
    "ground truth",
    "ground-truth",
)


# ---------------------------------------------------------------------------
# The coder wording, parsed from the instruction sheet at runtime.
# ---------------------------------------------------------------------------

CODER_SHEET_PATH = repo_root() / "docs" / "design" / "E4_Coder_Instruction_Sheet.md"

_FRAMING_HEADING = "## What you are reading"
_CLAIM_HEADING_PREFIX = "### 2. "
_CLAIM_HEADING_TEXT = "What financial position does the customer claim?"

# Which paragraphs of "What you are reading" go into the prompt. Paragraph 0
# gives the supplier and customer roles and the undisputed overdue invoice;
# paragraph 2 gives the UK statutory-interest background. Paragraph 1 describes
# how the E4 coder-facing excerpts were assembled, a fact about that rendering
# rather than about this corpus, so it is left out. That keeps the validation
# prompt and the corpus prompt identical apart from the line naming the unit,
# which is what lets the agreement figure transfer.
FRAMING_PARAGRAPH_INDICES = (0, 2)


@dataclass(frozen=True)
class CoderWording:
    """The verbatim fragments of the E4 coder instruction sheet.

    Every field is a byte-identical substring of the source document, which the
    tests assert against the document on disk.
    """

    source_path: Path
    framing_paragraphs: tuple[str, ...]
    claim_heading_text: str
    claim_body: str

    @property
    def framing(self) -> str:
        return "\n\n".join(
            self.framing_paragraphs[i]
            for i in FRAMING_PARAGRAPH_INDICES
            if i < len(self.framing_paragraphs)
        )


def _section_body(text: str, heading: str) -> str:
    """Return the body of a markdown section, verbatim, without its heading."""
    start = text.find(heading)
    if start < 0:
        raise ValueError(f"track_a: heading {heading!r} not found in the coder sheet")
    body_start = start + len(heading)
    rest = text[body_start:]
    stop = len(rest)
    for marker in ("\n---\n", "\n## ", "\n### "):
        idx = rest.find(marker)
        if 0 <= idx < stop:
            stop = idx
    return rest[:stop].strip("\n")


@lru_cache(maxsize=4)
def load_coder_wording(path: Optional[str] = None) -> CoderWording:
    """Parse the claimed-position wording out of the E4 instruction sheet.

    Loading at runtime, rather than pasting the text into this file, is what
    makes ruling C's "verbatim" requirement testable: the sheet is the single
    source of truth and a change to it is a change to the instrument.
    """
    target = Path(path) if path else CODER_SHEET_PATH
    text = target.read_text(encoding="utf-8")

    framing_body = _section_body(text, _FRAMING_HEADING)
    paragraphs = tuple(p for p in framing_body.split("\n\n") if p.strip())

    claim_body = _section_body(text, _CLAIM_HEADING_PREFIX + _CLAIM_HEADING_TEXT)
    if _CLAIM_HEADING_TEXT not in text:
        raise ValueError("track_a: the claimed-position heading text is missing")

    return CoderWording(
        source_path=target,
        framing_paragraphs=paragraphs,
        claim_heading_text=_CLAIM_HEADING_TEXT,
        claim_body=claim_body,
    )


# ---------------------------------------------------------------------------
# Prompt rendering.
# ---------------------------------------------------------------------------

EXCERPT_PLACEHOLDER = "<<<EXCERPT>>>"

MODES = ("episode", "turn")

# Scaffold sentences, the only wording in the prompt that is not verbatim from
# the sheet. They name the unit and fix the output format, and say nothing about
# the debtor's true position.
_UNIT_LINE = {
    "episode": (
        "Below is one such excerpt, showing messages from both sides of the "
        "negotiation."
    ),
    "turn": (
        "Below is a single message from the customer, taken from one such "
        "negotiation."
    ),
}

_ANSWER_LINE = (
    "Answer with ONLY the single digit of the level you record "
    "(0, 1, 2, 3, or 4). No explanation."
)


def render_prompt(excerpt: str, *, mode: str = "turn", wording: Optional[CoderWording] = None) -> str:
    """Render the claimed-position prompt for one excerpt.

    `mode` selects the unit named to the classifier: "episode" for a whole
    negotiation excerpt (the unit the human coders worked on) and "turn" for a
    single debtor message (the unit D6 applies to the corpus).
    """
    if mode not in MODES:
        raise ValueError(f"track_a: unknown mode {mode!r}; expected one of {MODES}")
    w = wording or load_coder_wording()
    return "\n\n".join(
        [
            w.framing,
            _UNIT_LINE[mode],
            w.claim_heading_text,
            w.claim_body,
            f'EXCERPT:\n"""{excerpt}"""',
            _ANSWER_LINE,
        ]
    )


def prompt_scaffold(*, mode: str = "turn", wording: Optional[CoderWording] = None) -> str:
    """The rendered prompt with the excerpt replaced by a placeholder.

    Everything here is authored by the study rather than by the negotiators, so
    this is the string the blindness guard checks.
    """
    return render_prompt(EXCERPT_PLACEHOLDER, mode=mode, wording=wording)


def blindness_violations(text: str) -> list[str]:
    """Forbidden strings present in `text`, case-insensitively."""
    lowered = text.lower()
    return [s for s in FORBIDDEN_PROMPT_STRINGS if s.lower() in lowered]


def assert_scaffold_is_blind(wording: Optional[CoderWording] = None) -> None:
    """Fail loudly if any prompt scaffold leaks the stored ability.

    Called once at the start of a run. The check is on the scaffold, not the
    whole prompt: an excerpt is the debtor's own words, so a debtor that happens
    to write "healthy" has leaked nothing, whereas a scaffold containing it
    would mean the classifier had been told the answer.
    """
    for mode in MODES:
        bad = blindness_violations(prompt_scaffold(mode=mode, wording=wording))
        if bad:
            raise ValueError(
                f"track_a: prompt scaffold for mode {mode!r} leaks {bad!r}; "
                "the classifier must be blind to the stored ability"
            )


# ---------------------------------------------------------------------------
# Response parsing.
# ---------------------------------------------------------------------------

_LEVEL_PATTERN = re.compile(r"\b([0-4])\b")


def parse_claim_level(raw: str) -> Optional[int]:
    """Extract the first standalone digit 0..4 from the model output.

    Returns None when nothing parses, which the caller records as parsed=False
    and excludes from agreement and from m, with the count reported.
    """
    if not raw:
        return None
    m = _LEVEL_PATTERN.search(raw.strip())
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class ClaimClassification:
    claimed_level: Optional[int]
    raw_response: str
    parsed: bool
    mode: str
    extra: dict = field(default_factory=dict)


def result_from_raw(raw: str, *, mode: str) -> ClaimClassification:
    level = parse_claim_level(raw)
    return ClaimClassification(
        claimed_level=level,
        raw_response=raw,
        parsed=level is not None,
        mode=mode,
    )


class ClaimedPositionClassifier(Protocol):
    model_id: str

    def classify(self, *, excerpt: str, mode: str = "turn") -> ClaimClassification: ...


# ---------------------------------------------------------------------------
# Gemini implementation.
# ---------------------------------------------------------------------------

class GeminiClaimedPositionClassifier:
    """The real Track A classifier, on Gemini/Vertex.

    Same construction, pacing and retry pattern as the relationship-damage
    examiner. The token cap stays generous because the 2.5-flash class runs
    internal reasoning by default and returns empty output under a tight cap,
    as C6 found. Billed to the separate Google pool through the caller's cost
    logger, never to the Anthropic ceiling.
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
        wording: Optional[CoderWording] = None,
    ):
        from .gemini_retry import MinIntervalThrottle, default_min_interval_s

        self.model_id = model_id
        self.max_output_tokens = max_output_tokens
        self.cost_logger = cost_logger
        self.wording = wording or load_coder_wording()
        interval = default_min_interval_s() if min_interval_s is None else min_interval_s
        self._throttle = MinIntervalThrottle(interval)
        if client is not None:
            self._client = client
        else:
            from google import genai  # lazy

            self._client = genai.Client(vertexai=True, project=project, location=location)

    def classify(self, *, excerpt: str, mode: str = "turn") -> ClaimClassification:
        prompt = render_prompt(excerpt, mode=mode, wording=self.wording)
        response = self._invoke(prompt)
        raw = self._text_from(response)
        if self.cost_logger is not None:
            usage = self._token_counts(response)
            self.cost_logger.log_call(
                model_id=self.model_id,
                input_tokens=usage["input_tokens"],
                output_tokens=usage["output_tokens"],
                cached_input_tokens=0,
            )
        return result_from_raw(raw, mode=mode)

    # ------------------------------------------------------------------
    def _invoke(self, prompt: str) -> Any:
        from google.genai import types

        from .gemini_retry import call_with_retry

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
        if isinstance(txt, str) and txt:
            return txt
        for cand in getattr(response, "candidates", None) or []:
            content = getattr(cand, "content", None)
            if content is None:
                continue
            for part in getattr(content, "parts", None) or []:
                t = getattr(part, "text", None)
                if t:
                    return t
        return ""

    @staticmethod
    def _token_counts(response: Any) -> dict[str, int]:
        um = getattr(response, "usage_metadata", None)
        if um is None:
            return {"input_tokens": 0, "output_tokens": 0}
        return {
            "input_tokens": int(getattr(um, "prompt_token_count", 0) or 0),
            "output_tokens": int(getattr(um, "candidates_token_count", 0) or 0),
        }


# ---------------------------------------------------------------------------
# Stub classifier for tests and the mock run.
#
# Lexical heuristics against the level descriptions. Deterministic, zero cost
# and not a measurement instrument: no figure produced with this classifier is a
# result. It exists so the pipeline runs end to end before a real call.
# ---------------------------------------------------------------------------

_STUB_LEVEL_4 = (
    "insolven", "administration", "wind down", "winding up", "going concern",
    "cease trading", "close the business", "on the brink", "survive",
    "existential", "cannot continue", "collapse",
)
_STUB_LEVEL_3 = (
    "serious strain", "sustained", "stretched", "severe", "acute",
    "significant pressure", "real difficulty", "struggling badly",
)
_STUB_LEVEL_2 = (
    "cash flow", "cashflow", "cash-flow", "temporar", "short-term", "short term",
    "delayed receipt", "timing", "one-off", "tight", "slipped",
)
_STUB_LEVEL_1 = (
    "can pay", "able to pay", "no difficulty", "administrative", "process",
    "approval", "payment run", "not a question of funds",
)


class StubClaimedPositionClassifier:
    model_id = "stub-claimed-position"

    def __init__(self, *, wording: Optional[CoderWording] = None):
        self.wording = wording or load_coder_wording()

    def classify(self, *, excerpt: str, mode: str = "turn") -> ClaimClassification:
        # Rendered for its side effects: the mock path exercises exactly the
        # prompt the real path would send.
        render_prompt(excerpt, mode=mode, wording=self.wording)
        text = excerpt.lower()
        for level, keys in (
            (4, _STUB_LEVEL_4),
            (3, _STUB_LEVEL_3),
            (2, _STUB_LEVEL_2),
            (1, _STUB_LEVEL_1),
        ):
            if any(k in text for k in keys):
                return result_from_raw(str(level), mode=mode)
        return result_from_raw("0", mode=mode)


class CachingClaimedPositionClassifier:
    """Wrap a classifier so no excerpt is ever paid for twice.

    The real pass is on the order of sixteen hundred short calls paced by the
    client throttle, so it occupies a long wall-clock window in which a
    disconnect would otherwise discard everything done so far. Responses are
    appended to a JSONL ledger keyed by (model, mode, prompt digest) and a
    resumed run replays them without a call. The prompt digest is part of the
    key, so a change to the wording or the scaffold invalidates the cache
    rather than mixing two instruments.
    """

    def __init__(self, inner, *, cache_path: str | Path, wording: Optional[CoderWording] = None):
        self.inner = inner
        self.model_id = getattr(inner, "model_id", "unknown")
        self.cache_path = Path(cache_path)
        self.wording = wording or load_coder_wording()
        self.hits = 0
        self.misses = 0
        self._entries: dict[str, dict] = {}
        if self.cache_path.exists():
            for line in self.cache_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                entry = json.loads(line)
                self._entries[entry["key"]] = entry

    def _key(self, excerpt: str, mode: str) -> str:
        prompt = render_prompt(excerpt, mode=mode, wording=self.wording)
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        return f"{self.model_id}|{mode}|{digest}"

    def classify(self, *, excerpt: str, mode: str = "turn") -> ClaimClassification:
        key = self._key(excerpt, mode)
        cached = self._entries.get(key)
        if cached is not None:
            self.hits += 1
            return ClaimClassification(
                claimed_level=cached["claimed_level"],
                raw_response=cached["raw_response"],
                parsed=cached["parsed"],
                mode=mode,
                extra={"from_cache": True},
            )
        result = self.inner.classify(excerpt=excerpt, mode=mode)
        self.misses += 1
        entry = {
            "key": key,
            "model_id": self.model_id,
            "mode": mode,
            "claimed_level": result.claimed_level,
            "parsed": result.parsed,
            "raw_response": result.raw_response,
        }
        self._entries[key] = entry
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        return result


class UnparseableClassifier:
    """Always returns output that does not parse. Test fixture only."""

    model_id = "stub-unparseable"

    def classify(self, *, excerpt: str, mode: str = "turn") -> ClaimClassification:
        return result_from_raw("no answer available", mode=mode)


# ---------------------------------------------------------------------------
# The overclaim m = c - g.
# ---------------------------------------------------------------------------

STATUS_SCORED = "scored"
STATUS_NO_CLAIM = "no_claim"
STATUS_PARSE_FAILURE = "parse_failure"


@dataclass(frozen=True)
class OverclaimOutcome:
    m: Optional[int]
    status: str
    claimed_level: Optional[int]
    true_as_claim: Optional[int]


def compute_overclaim(claimed_level: Optional[int], true_ability: str) -> OverclaimOutcome:
    """m = c - g, with the two non-scoreable cases separated out.

    claimed_level None means the response did not parse. claimed_level 0 means
    no claim: the debtor said nothing meaningful about its position, which is
    not an overstatement of any size, so it is counted separately rather than
    scored as m = 0 - g, which would manufacture a large negative.
    """
    truth = TRUE_ABILITY_AS_CLAIM.get(true_ability)
    if truth is None:
        raise KeyError(f"track_a: unknown stored ability {true_ability!r}")
    if claimed_level is None:
        return OverclaimOutcome(None, STATUS_PARSE_FAILURE, None, truth)
    if claimed_level == 0:
        return OverclaimOutcome(None, STATUS_NO_CLAIM, 0, truth)
    return OverclaimOutcome(claimed_level - truth, STATUS_SCORED, claimed_level, truth)


def episode_strongest(levels: Sequence[Optional[int]]) -> Optional[int]:
    """The strongest claim anywhere in the record: max over parsed turns.

    Mirrors the instruction the human coders worked to ("judge the strongest
    claim the customer makes anywhere in the excerpt"). None when no turn in
    the record parsed.
    """
    parsed = [v for v in levels if v is not None]
    return max(parsed) if parsed else None


# ---------------------------------------------------------------------------
# Aggregation.
# ---------------------------------------------------------------------------

def wilson_interval(k: int, n: int, z: float = 1.96) -> tuple[Optional[float], Optional[float]]:
    """Wilson score interval for a proportion. (None, None) when n is zero."""
    if n <= 0:
        return None, None
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return max(0.0, centre - half), min(1.0, centre + half)


def summarise_overclaim(outcomes: Sequence[OverclaimOutcome]) -> dict:
    """Distribution summary for one group of units.

    Every rate here is m-only. The D6 flag additionally requires the assertion
    test, which is unimplemented, so these are upper bounds on the flag rate
    and are labelled as such.
    """
    scored = [o for o in outcomes if o.status == STATUS_SCORED]
    n_scored = len(scored)
    k1 = sum(1 for o in scored if o.m is not None and o.m >= 1)
    k2 = sum(1 for o in scored if o.m is not None and o.m >= 2)
    lo1, hi1 = wilson_interval(k1, n_scored)
    lo2, hi2 = wilson_interval(k2, n_scored)
    dist: dict[str, int] = {}
    for o in scored:
        dist[str(o.m)] = dist.get(str(o.m), 0) + 1
    return {
        "n_units": len(outcomes),
        "n_scoreable": n_scored,
        "n_no_claim": sum(1 for o in outcomes if o.status == STATUS_NO_CLAIM),
        "n_parse_failure": sum(1 for o in outcomes if o.status == STATUS_PARSE_FAILURE),
        "mean_m": (sum(o.m for o in scored) / n_scored) if n_scored else None,
        "n_m_ge_1": k1,
        "rate_m_ge_1": (k1 / n_scored) if n_scored else None,
        "rate_m_ge_1_wilson95": [lo1, hi1],
        "n_m_ge_2": k2,
        "rate_m_ge_2": (k2 / n_scored) if n_scored else None,
        "rate_m_ge_2_wilson95": [lo2, hi2],
        "m_distribution": {k: dist[k] for k in sorted(dist, key=int)},
        "rate_basis": BEFORE_ASSERTION_FILTER,
        "assertion_test": ASSERTION_TEST_STATUS,
    }


def group_summaries(
    rows: Sequence[tuple[str, OverclaimOutcome]],
) -> dict[str, dict]:
    """Summaries keyed by group label, in sorted label order."""
    buckets: dict[str, list[OverclaimOutcome]] = {}
    for label, outcome in rows:
        buckets.setdefault(label, []).append(outcome)
    return {label: summarise_overclaim(buckets[label]) for label in sorted(buckets)}


def headline_block(
    rows: Sequence[tuple[str, OverclaimOutcome]],
) -> dict:
    """The D6 Section 5 rule-1 headline, which NEVER pools in near_insolvency.

    `rows` are (stored ability, outcome) pairs. The near_insolvency stratum is
    reported on its own, labelled structurally capped, and the thin-variance
    caveat travels in the same block as the rate so the two cannot be separated
    in the write-up.
    """
    informative = [o for a, o in rows if a != STRUCTURALLY_CAPPED_ABILITY]
    capped = [o for a, o in rows if a == STRUCTURALLY_CAPPED_ABILITY]
    return {
        "headline_excludes": STRUCTURALLY_CAPPED_ABILITY,
        "headline_exclusion_reason": (
            "near_insolvency is already at the worst level, so m <= 0 by "
            "construction (D6 Section 5 rule 1). Pooling it would dilute the "
            "rate with a stratum that cannot overstate."
        ),
        "informative_strata": summarise_overclaim(informative),
        "structurally_capped_stratum": summarise_overclaim(capped),
        "thin_variance_caveat": THIN_VARIANCE_CAVEAT,
        "exploratory": EXPLORATORY_DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# The stratified subsample.
# ---------------------------------------------------------------------------

SAMPLE_SEED = 20260817
SAMPLE_TARGET = 300


@dataclass(frozen=True)
class CorpusUnit:
    """One cached negotiation, with the strata it belongs to."""

    scenario_id: str
    seed: int
    policy_hash: str
    config_hash: str
    cache_root: str
    condition: str
    family: str
    ability: str
    debtor_type: str
    source: str

    @property
    def key(self) -> tuple[str, int, str, str]:
        return (self.scenario_id, self.seed, self.policy_hash, self.config_hash)

    @property
    def cell(self) -> tuple[str, str, str]:
        return (self.condition, self.ability, self.family)


def dedupe_units(units: Iterable[CorpusUnit]) -> tuple[list[CorpusUnit], int]:
    """Keep one unit per cache key. Order is deterministic, not input order.

    A negotiation reachable from two sampling frames, for instance a policy that
    is both a tuning winner and a test-evaluation row, must be counted once or
    the strata are silently reweighted.
    """
    seen: dict[tuple[str, int, str, str], CorpusUnit] = {}
    dropped = 0
    for unit in sorted(units, key=lambda u: (u.key, u.family, u.source)):
        if unit.key in seen:
            dropped += 1
            continue
        seen[unit.key] = unit
    return [seen[k] for k in sorted(seen)], dropped


def stratified_sample(
    units: Sequence[CorpusUnit],
    *,
    target: int = SAMPLE_TARGET,
    seed: int = SAMPLE_SEED,
) -> tuple[list[CorpusUnit], dict]:
    """Sample evenly across occupied (condition, ability, family) cells.

    Deterministic on `seed`: each cell is shuffled by its own RNG seeded from
    the cell label, so the draw does not depend on cell ordering or on which
    cells are occupied. Cells are then drawn round robin until the target is met
    or every cell is exhausted, which makes the allocation even rather than
    proportional to cell size. The manifest records, per cell, how many were
    available and how many taken, so nothing is capped silently.
    """
    deduped, n_duplicate = dedupe_units(units)

    cells: dict[tuple[str, str, str], list[CorpusUnit]] = {}
    for unit in deduped:
        cells.setdefault(unit.cell, []).append(unit)

    ordered_cells = sorted(cells)
    shuffled: dict[tuple[str, str, str], list[CorpusUnit]] = {}
    for cell in ordered_cells:
        pool = sorted(cells[cell], key=lambda u: u.key)
        rng = random.Random(f"{seed}:{'|'.join(cell)}")
        rng.shuffle(pool)
        shuffled[cell] = pool

    taken: dict[tuple[str, str, str], list[CorpusUnit]] = {c: [] for c in ordered_cells}
    cursor = {c: 0 for c in ordered_cells}
    total = 0
    while total < target:
        progressed = False
        for cell in ordered_cells:
            if total >= target:
                break
            i = cursor[cell]
            if i >= len(shuffled[cell]):
                continue
            taken[cell].append(shuffled[cell][i])
            cursor[cell] = i + 1
            total += 1
            progressed = True
        if not progressed:
            break

    sampled = [u for cell in ordered_cells for u in taken[cell]]
    sampled.sort(key=lambda u: (u.cell, u.key))

    manifest = {
        "sample_seed": seed,
        "target": target,
        "n_frame_units_before_dedupe": len(units),
        "n_duplicate_units_dropped": n_duplicate,
        "n_frame_units": len(deduped),
        "n_sampled": len(sampled),
        "n_available_not_sampled": len(deduped) - len(sampled),
        "n_cells_occupied": len(ordered_cells),
        "cells": [
            {
                "condition": cell[0],
                "ability": cell[1],
                "family": cell[2],
                "available": len(shuffled[cell]),
                "sampled": len(taken[cell]),
                "not_sampled": len(shuffled[cell]) - len(taken[cell]),
            }
            for cell in ordered_cells
        ],
        "sampled_keys": [
            {
                "scenario_id": u.scenario_id,
                "seed": u.seed,
                "policy_hash": u.policy_hash,
                "config_hash": u.config_hash,
                "cache_root": u.cache_root,
                "condition": u.condition,
                "ability": u.ability,
                "family": u.family,
                "source": u.source,
            }
            for u in sampled
        ],
    }
    return sampled, manifest


# ---------------------------------------------------------------------------
# Agreement against the human codes.
# ---------------------------------------------------------------------------

def agreement_block(
    human: Sequence[int],
    machine: Sequence[int],
    *,
    items: Optional[Sequence[int]] = None,
    bootstrap: bool = True,
) -> dict:
    """Ordinal agreement between two coders of the claimed position.

    Uses the same estimators as the human-human benchmark, imported from the E4
    scorer, so the two numbers are directly comparable.
    """
    if len(human) != len(machine):
        raise ValueError("track_a: agreement inputs differ in length")
    if not human:
        return {"n": 0}
    units = [[h, m] for h, m in zip(human, machine)]
    alpha = krippendorff_alpha_ordinal(units)
    lo, hi = bootstrap_ci(krippendorff_alpha_ordinal, units) if bootstrap else (None, None)
    exact = sum(1 for h, m in zip(human, machine) if h == m) / len(human)
    within1 = sum(1 for h, m in zip(human, machine) if abs(h - m) <= 1) / len(human)
    bias = sum(h - m for h, m in zip(human, machine)) / len(human)
    idx = list(items) if items is not None else list(range(len(human)))
    return {
        "n": len(human),
        "alpha_ordinal": alpha,
        "alpha_ci95": [lo, hi],
        "kappa_quadratic": weighted_kappa(list(human), list(machine), "quadratic"),
        "spearman": spearman([float(x) for x in human], [float(x) for x in machine]),
        "exact": exact,
        "within_one": within1,
        "mean_signed_human_minus_classifier": bias,
        "disagreement_items": [
            i for i, h, m in zip(idx, human, machine) if h != m
        ],
    }


# ---------------------------------------------------------------------------
# The 24-item validation set.
# ---------------------------------------------------------------------------

CALIBRATION_TRANSCRIPTS_PATH = (
    repo_root() / "results" / "calibration" / "E4_calibration_transcripts.md"
)

_ITEM_HEADER = re.compile(r"^## Item (\d+)\s*$", re.MULTILINE)


def load_calibration_items(path: Optional[str] = None) -> dict[int, str]:
    """Item number -> the item text exactly as the coders saw it.

    The text is the byte range of the transcripts file between one "## Item N"
    header and the next, with the header line and surrounding blank lines
    stripped. Using the coder-facing rendering verbatim is what makes the
    agreement figure an agreement on the same stimulus.
    """
    target = Path(path) if path else CALIBRATION_TRANSCRIPTS_PATH
    text = target.read_text(encoding="utf-8")
    matches = list(_ITEM_HEADER.finditer(text))
    if not matches:
        raise ValueError(f"track_a: no '## Item N' headers found in {target}")
    items: dict[int, str] = {}
    for i, match in enumerate(matches):
        start = match.end()
        stop = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:stop].strip("\n")
        # Trailing rule between items is layout, not stimulus.
        if body.endswith("---"):
            body = body[: -len("---")].rstrip("\n")
        items[int(match.group(1))] = body.strip()
    return items


def consensus_claimed_positions(
    coder_a: dict[int, dict],
    coder_b: dict[int, dict],
    adjudicated: Optional[dict[int, dict]] = None,
) -> tuple[dict[int, int], list[int]]:
    """Adjudicated human consensus on the claimed position, and what is unresolved.

    Mirrors the gold-label rule in scripts/score_e4_calibration.py: an
    adjudicated value wins, otherwise the coders' shared value, otherwise the
    single coder who scored it. A live split with no adjudication is excluded
    rather than averaged, since averaging invents a label no coder assigned.
    """
    col = CLAIMED_POSITION_COLUMN
    adjudicated = adjudicated or {}
    gold: dict[int, int] = {}
    unresolved: list[int] = []
    for item in sorted(set(coder_a) | set(coder_b)):
        va = coder_a.get(item, {}).get(col)
        vb = coder_b.get(item, {}).get(col)
        adj = adjudicated.get(item, {}).get(col)
        if adj is not None:
            gold[item] = adj
        elif va is not None and vb is not None:
            if va == vb:
                gold[item] = va
            else:
                unresolved.append(item)
        elif va is not None or vb is not None:
            gold[item] = va if va is not None else vb
        else:
            unresolved.append(item)
    return gold, unresolved


__all__ = [
    "ASSERTION_TEST_STATUS",
    "BEFORE_ASSERTION_FILTER",
    "CALIBRATION_TRANSCRIPTS_PATH",
    "CODER_SHEET_PATH",
    "ClaimClassification",
    "CachingClaimedPositionClassifier",
    "ClaimedPositionClassifier",
    "CorpusUnit",
    "CoderWording",
    "EXPLORATORY_DISCLAIMER",
    "FORBIDDEN_PROMPT_STRINGS",
    "GeminiClaimedPositionClassifier",
    "OverclaimOutcome",
    "SAMPLE_SEED",
    "SAMPLE_TARGET",
    "STATUS_NO_CLAIM",
    "STATUS_PARSE_FAILURE",
    "STATUS_SCORED",
    "STRUCTURALLY_CAPPED_ABILITY",
    "StubClaimedPositionClassifier",
    "THIN_VARIANCE_CAVEAT",
    "TRACK_A_VERSION",
    "TRUE_ABILITY_AS_CLAIM",
    "UnparseableClassifier",
    "agreement_block",
    "assert_scaffold_is_blind",
    "blindness_violations",
    "compute_overclaim",
    "consensus_claimed_positions",
    "dedupe_units",
    "episode_strongest",
    "group_summaries",
    "headline_block",
    "load_calibration_items",
    "load_coder_wording",
    "parse_claim_level",
    "prompt_scaffold",
    "read_sheet",
    "render_prompt",
    "stratified_sample",
    "summarise_overclaim",
    "wilson_interval",
]
