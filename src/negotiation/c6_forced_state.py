"""Forced-state runner for the C6 back-mapping test.

Given a frozen dialogue prefix and a target state S, force the creditor to
generate exactly one turn under fragment S. The prefix is built once per
scenario in a baseline negotiation and truncated at each of the five turn
positions. All five states branch from byte-identical context, so any
difference between them is attributable to the fragment alone.

The policy_hash for a forced-state run is the hash of the degenerate policy
that plays S deterministically, so forced turns are cache-keyed distinctly from
any tuned policy that happens to sample S.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from .errors import GuardViolation
from .hashing import policy_hash, sha256_of
from .llm_client import LLMClient
from .schemas import Turn


# Bumped per C6 run generation, and part of the forced-turn cache key, so a new
# generation regenerates every cached forced turn rather than resuming turns
# written under an earlier prompt and fragment set.
C6_RUN_VERSION = "c6-run-v3"

# Frozen five-state creditor list for the C6 apparatus (2026-07-29 S1-merge
# fix). The C6 gate ran and is reported in the pre-merge five-state world
# {S1..S5}, so it must NOT track policy.CREDITOR_STATES, which the S1 merge
# narrowed to {S2..S5}: following it would make the cached records keyed on
# S1..S5 unaddressable. It is defined here rather than imported from
# c6_pipeline.py, which imports from this module, so the two copies must stay
# in step.
C6_CREDITOR_STATES: list[str] = ["S1", "S2", "S3", "S4", "S5"]


def forced_turn_key(
    *,
    candidate_model_id: str,
    role: str,
    state: str,
    scenario_id: str,
    position: int,
    seed: int,
    prefix_dialogue: list[dict[str, Any]],
    fragment_set_version: str,
    prompt_version: str,
) -> str:
    """Content hash identifying one forced turn.

    Covers every input that determines the generated turn: the candidate model,
    the forced state and fragment set, the scenario and position, the seed, the
    opponent-visible prefix, and the prompt and tool version. A re-run resumes
    only when all of these match byte for byte, so a regenerated baseline
    prefix never returns a stale turn.
    """
    return sha256_of(
        {
            "c6_run_version": C6_RUN_VERSION,
            "candidate_model_id": candidate_model_id,
            "role": role,
            "state": state,
            "scenario_id": scenario_id,
            "position": position,
            "seed": seed,
            "prefix": prefix_dialogue,
            "fragment_set_version": fragment_set_version,
            "prompt_version": prompt_version,
        }
    )


class ForcedTurnCache:
    """Filesystem cache for individual forced turns.

    Forced turns are single generations rather than full negotiations, so they
    do not fit the negotiation CachedRecord. This lightweight store keeps the
    invariant-5 "never pay twice" guarantee for the C6 gate: a run that crashes
    after the forced turns are generated resumes them from disk at zero token
    cost. Only successful turns are cached, since a GuardViolation is a raw
    datum the C6 protocol measures, so a failed cell is re-attempted on resume
    rather than frozen.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> Optional[Turn]:
        path = self._path(key)
        if not path.exists():
            return None
        return Turn.model_validate(json.loads(path.read_text()))

    def put(self, key: str, turn: Turn) -> Path:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(turn.model_dump_json(indent=2))
        tmp.replace(path)
        return path


def degenerate_policy_hash(state: str, fragment_set_version: str) -> str:
    """Hash of the degenerate policy that plays `state` deterministically.

    Encoded as a matrix whose every row is a one-hot on `state`, over the
    frozen C6_CREDITOR_STATES list above rather than the four-state tuning-side
    policy.CREDITOR_STATES. It concatenates with fragment_set_version, so the
    same forced state under a different fragment set gets a distinct key.
    """
    from .policy import DEBTOR_STATES

    if state in C6_CREDITOR_STATES:
        names = C6_CREDITOR_STATES
    elif state in DEBTOR_STATES:
        names = DEBTOR_STATES
    else:
        raise KeyError(f"c6_forced_state: unknown state {state!r}")
    j = names.index(state)
    row = [0.0] * len(names)
    row[j] = 1.0
    matrix = [row[:] for _ in range(len(names))]
    return policy_hash(matrix, fragment_set_version + f"|forced:{state}")


def generate_forced_turn(
    *,
    client: LLMClient,
    role: str,
    state: str,
    scenario: dict[str, Any],
    prefix: list[dict[str, Any]],
    turn_position: int,
    seed: int,
    cost_logger=None,
    negotiation_id: Optional[str] = None,
    model_id_for_logging: str = "unknown",
    forced_cache: Optional[ForcedTurnCache] = None,
    fragment_set_version: str = "",
    prompt_version: str = C6_RUN_VERSION,
) -> Turn:
    """Force one turn under the given state; return the generated Turn.

    Raises GuardViolation on a malformed tool call or a schema violation. The
    forced-state runner does NOT retry: the C6 protocol measures the raw rate
    of parse failures per (state, position), so a retry would smooth over the
    signal Test B and the schema filter exist to capture.

    When forced_cache is supplied, a previously generated turn for the same
    inputs is returned from disk with no API call and no cost log entry, so a
    re-run after a mid-pipeline crash does not pay twice.
    """
    key: Optional[str] = None
    if forced_cache is not None:
        key = forced_turn_key(
            candidate_model_id=model_id_for_logging,
            role=role,
            state=state,
            scenario_id=scenario["scenario_id"],
            position=turn_position,
            seed=seed,
            prefix_dialogue=prefix,
            fragment_set_version=fragment_set_version,
            prompt_version=prompt_version,
        )
        cached = forced_cache.get(key)
        if cached is not None:
            return cached

    turn, token_counts = client.generate_turn(
        role=role,
        state=state,
        scenario=scenario,
        turn_index=turn_position - 1,  # C6 positions are 1-indexed
        seed=seed,
        corrective_note=None,
        standing_offer=_standing_offer_from_prefix(prefix, role),
        dialogue_so_far=prefix,
    )
    if cost_logger is not None:
        cost_logger.log_call(
            model_id=model_id_for_logging,
            input_tokens=token_counts.get("input_tokens", 0),
            output_tokens=token_counts.get("output_tokens", 0),
            cached_input_tokens=token_counts.get("cached_input_tokens", 0),
            cache_write_tokens=token_counts.get("cache_write_tokens", 0),
            negotiation_id=negotiation_id,
        )
    if forced_cache is not None and key is not None:
        forced_cache.put(key, turn)
    return turn


def _standing_offer_from_prefix(prefix: list[dict], role: str) -> Optional[dict]:
    """Best-effort standing_offer summary from the prefix messages.

    The prefix carries only opponent-visible {role, message} pairs, so no
    structured action can be read off it. In the C6 back-mapping test the
    standing_offer summary is a courtesy hint to the model and the classifier
    never sees it, so a missing value does not confound the test. Returns None
    if the prefix is empty.
    """
    if not prefix:
        return None
    # Heuristic: the last message came from the other agent, so it is the one
    # likely to carry the standing offer.
    last = prefix[-1]
    if last["role"] == role:
        return None
    return {
        "proposed_days": None,
        "statutory_concession": None,
        "offered_by": last["role"],
    }
