"""Canonical hashing for cache keys.

policy_hash covers logits and the fragment-set version; config_hash covers
model ids, prompt versions, round limit, and reasoning mode. Reward weights
are deliberately not part of either hash; re-scoring at a new w_rel must not
invalidate cached negotiations.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def _round_floats(obj: Any, ndigits: int = 12) -> Any:
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, float):
        return round(obj, ndigits)
    if isinstance(obj, dict):
        return {k: _round_floats(v, ndigits) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round_floats(v, ndigits) for v in obj]
    return obj


def canonical_json(obj: Any) -> str:
    return json.dumps(
        _round_floats(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def sha256_of(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def policy_hash(
    logits: list,
    fragment_set_version: str,
    opener: list | None = None,
) -> str:
    """Hash the creditor+debtor policy.

    `opener` is the creditor's initial-state distribution: a 4-vector over the
    tuning-side state world, or the pre-merge 5-vector. It defaults to None,
    which reproduces the pre-2026-07-30 hash exactly, so records cached before
    the opener became tunable stay addressable. When it is set, two candidates
    differing only in the opener hash differently, closing the cache-collision
    path the objective evaluator would otherwise take.
    """
    payload: dict = {"logits": logits, "fragment_set_version": fragment_set_version}
    if opener is not None:
        payload["opener"] = list(opener)
    return sha256_of(payload)


def config_hash(
    negotiator_model_id: str,
    examiner_model_id: str,
    prompt_versions: dict,
    round_limit: int,
    reasoning_mode: str,
    debtor_policy_version: str,
    client_kind: str,
) -> str:
    """Config-side hash.

    `debtor_policy_version` pins the debtor identity here (Phase2 Part 5b and
    the 2026-07-23 DESIGN ANSWER on Q3); `fragment_set_version` stays in
    policy_hash instead.

    `client_kind` ("mock" or "real") is derived from the client actually used
    rather than the declared model id, so a mock run and a real run cannot land
    on the same cache key even when the config names a real model. That closes
    the contamination path where a dry run seeds a fresh config_hash with mock
    records a later real run then resumes.
    """
    return sha256_of(
        {
            "negotiator_model_id": negotiator_model_id,
            "examiner_model_id": examiner_model_id,
            "prompt_versions": prompt_versions,
            "round_limit": round_limit,
            "reasoning_mode": reasoning_mode,
            "debtor_policy_version": debtor_policy_version,
            "client_kind": client_kind,
        }
    )
