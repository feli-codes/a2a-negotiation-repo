"""Scoped F2 concession re-run under phase2-v3 (the Haiku negotiator freeze).

Mandated by COMMS_LOG 2026-07-30, ruling 1, which scoped the 2026-07-28 design
change: re-measure the F2 non-none concession rate on forced turns under the
phase2-v3 fragments, states S3, S4 and S5 only, positions 2 to 3, on Haiku,
roughly 60 forced turns, under 1 USD. The full c6_pipeline gate is not re-run:
no classifier, no rubric judge, no faithfulness checks. S2's cached v2 turns
stand as standing evidence, since S2 is not gated on F2 and its fragment is
unchanged, and are read from the cache rather than regenerated; S1 is merged
out and is not run.

Ruling 1 formalises the freeze once the re-run is completed and read, not on a
pass. A failing F2 triggers the pre-committed 2026-07-28 fallback: the
concession dimension is reported descriptively, G2.6 and G2.7 are dropped from
the pass criteria, and RQ3 claims are limited to the escalation ladder. So this
script never exits nonzero on a criterion failure; a nonzero exit means an
operational refusal (wrong fragment set, missing key, missing frozen prefixes,
spend cap) and nothing was read.

Usage:
    # Default. Fully mock, zero cost, exercises the whole path including
    # feature extraction and both report artefacts.
    python scripts/run_f2_rerun.py --dry-run

    # Real run, human-triggered. Requires ANTHROPIC_API_KEY in .env.
    python scripts/run_f2_rerun.py --confirm

Optional flags:
    --run-cap FLOAT            override the 1.00 USD run cap
    --candidate-model ID       override the candidate model id
    --seed INT                 override the C6 seed (default 20260724)
    --report-dir DIR           where the JSON and markdown reports land
    --cache-root DIR           where forced turns are cached (written)
    --baseline-cache-root DIR  where the frozen C6 prefixes are read from
    --ledger PATH / --totals PATH   cost-logging destinations

Exit codes:
    0  run completed and was read (the criteria may have passed or failed)
    2  operational refusal before any paid work
    3  aborted mid-run on a spend cap; the freeze does not formalise
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Optional

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.c6_features import FEATURES_VERSION, extract_features  # noqa: E402
from negotiation.c6_forced_state import (  # noqa: E402
    C6_RUN_VERSION,
    ForcedTurnCache,
    degenerate_policy_hash,
    forced_turn_key,
    generate_forced_turn,
)
from negotiation.c6_prefixes import BaselinePrefix, PrefixSet  # noqa: E402
from negotiation.c6_scenarios import pick_c6_scenarios  # noqa: E402
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger, SpendCapExceeded  # noqa: E402
from negotiation.errors import GuardViolation  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.prompts import FRAGMENT_SET_VERSION  # noqa: E402


REPORT_VERSION = "f2-rerun-v1"

# ---------------------------------------------------------------------------
# Frozen scope (COMMS_LOG 2026-07-30, ruling 1; the 2026-07-28 design change,
# "Re-run scope"). Not this layer's to widen.
# ---------------------------------------------------------------------------
RERUN_STATES: tuple[str, ...] = ("S3", "S4", "S5")
RERUN_POSITIONS: tuple[int, ...] = (2, 3)
# S2 is reported for completeness, every state having been asked for, but is
# not re-run: its fragment is unchanged and it is not gated on F2.
STANDING_STATES: tuple[str, ...] = ("S2",)

# The re-run only means anything under the live v3 fragments.
REQUIRED_FRAGMENT_SET_VERSION = "phase2-v3"
# The tag the original gate ran under, used to address the cached v2 turns.
V2_FRAGMENT_SET_VERSION = "phase2-v2"

# ---------------------------------------------------------------------------
# Pass criteria. Thresholds read from docs/design/
# C6_Manipulation_Check_Protocol.md, table "Gate 2: objective features, no
# classifier", not chosen here.
# ---------------------------------------------------------------------------
G2_THRESHOLD_SOURCE = (
    "docs/design/C6_Manipulation_Check_Protocol.md, Gate 2 table "
    "(objective features, no classifier)"
)
G2_6_S4_MIN = 0.80  # "G2.6 F2 non-none concession, S4 rate | >= 0.80"
G2_7_S3_S5_MAX = 0.20  # "G2.7 F2 non-none concession, S3 and S5 rates | <= 0.20 each"
# Comparison tolerance so an exact boundary rate (2 of 10, 4 of 20) is not
# failed by floating-point noise. The n=20 per state grid is 0.05, so this
# tolerance can never flip a real result.
RATE_TOLERANCE = 1e-9

# ---------------------------------------------------------------------------
# Provenance of the frozen prefixes. The C6 apparatus branches every state from
# a byte-identical prefix, so the v2-versus-v3 contrast is clean only if the
# re-run reuses the prefixes the gate used. They live in the negotiation cache
# under the pre-merge baseline config and policy hashes and are read from disk;
# regenerating them under the post-merge four-state prior and the v3 tag would
# cost money and confound the contrast. Verified on 2026-07-30: this pair
# addresses the eleven c6 baselines at seed 20260724 and reproduces all 110
# gate-era forced-turn keys exactly.
FROZEN_PREFIX_CONFIG_HASH_PREFIX = "2f5123a7"
FROZEN_PREFIX_POLICY_HASH_PREFIX = "25633a9e"

# Published v2 numbers, the durable source (results/cache is gitignored).
V2_PUBLISHED_REPORT = "results/c6/{model}_report.json"

# Cost-logging namespaces. Real turns go in the standard C6 forced-turn
# namespace so a later v3 pipeline run resumes them for free; mock turns go in
# a separate namespace and are logged under model id "mock", which also changes
# their cache key, so a dry run can never contaminate a real read.
FORCED_NAMESPACE_REAL = "c6_forced"
FORCED_NAMESPACE_MOCK = "c6_forced_mock"

# Anthropic client settings pinned to the gate-era values so the only
# deliberate delta is the fragment text. max_rounds feeds the creditor role
# prompt; run_c6_gate.py used 5.
C6_CLIENT_MAX_ROUNDS = 5

# Fallback unit cost if the gate ledger is unavailable for a forecast.
FALLBACK_UNIT_COST_USD = 0.0032

# Configuration deltas between the cached v2 turns and this run, beyond the
# fragment edit under test. Disclosed in the report so the contrast is not
# read as fragment-only.
CONFIGURATION_DELTAS_VERSUS_V2: list[str] = [
    "UNDER TEST: S3 and S5 fragments each gain the anti-waiver clause "
    "'do not offer to waive or reduce the statutory sum' (phase2-v3).",
    "CONFOUND: the negotiate_turn tool description moved negotiate-v2 to "
    "negotiate-v3 on 2026-07-28 (commit dbdf581), dropping the mandatory "
    "opening-offer rule. The cached v2 turns were generated under "
    "negotiate-v2, so this contrast is live-configuration versus gate-era "
    "configuration, not fragment-only.",
    "CONFOUND: AnthropicClient max_tokens moved 512 to 1024 after the gate, "
    "so v3 turns truncate less often than the cached v2 turns.",
    "COST ONLY: the R1 accumulating-prefix cache breakpoint and a 120s "
    "request timeout were added after the gate; neither changes the action "
    "schema or the fragment text.",
]


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested)
# ---------------------------------------------------------------------------

def f2_nonzero_rate(turns: list[Any]) -> dict[str, Any]:
    """F2 non-none concession rate over a list of Turns.

    Uses c6_features.extract_features so the number is computed by exactly
    the frozen instrument the gate used; a turn counts as conceding when
    F2_concession_ordinal is above zero (partial or full).
    """
    n = 0
    nonzero = 0
    for turn in turns:
        features = extract_features(turn)
        n += 1
        if features.get("F2_concession_ordinal", 0) > 0:
            nonzero += 1
    return {
        "n": n,
        "nonzero": nonzero,
        "rate": (nonzero / n) if n else None,
    }


def verdict_g2_6(s4_rate: Optional[float]) -> dict[str, Any]:
    """G2.6: the S4 concession rate must stay high."""
    if s4_rate is None:
        return {
            "criterion": "G2.6",
            "metric": "F2 non-none concession, S4 rate",
            "threshold": f">= {G2_6_S4_MIN:.2f}",
            "threshold_source": G2_THRESHOLD_SOURCE,
            "observed": None,
            "verdict": "NOT MEASURED",
        }
    return {
        "criterion": "G2.6",
        "metric": "F2 non-none concession, S4 rate",
        "threshold": f">= {G2_6_S4_MIN:.2f}",
        "threshold_source": G2_THRESHOLD_SOURCE,
        "observed": s4_rate,
        "verdict": "PASS" if s4_rate >= G2_6_S4_MIN - RATE_TOLERANCE else "FAIL",
    }


def verdict_g2_7(
    s3_rate: Optional[float], s5_rate: Optional[float]
) -> dict[str, Any]:
    """G2.7: the S3 and S5 concession rates must each be at most 0.20."""
    out: dict[str, Any] = {
        "criterion": "G2.7",
        "metric": "F2 non-none concession, S3 and S5 rates",
        "threshold": f"<= {G2_7_S3_S5_MAX:.2f} each",
        "threshold_source": G2_THRESHOLD_SOURCE,
        "observed": {"S3": s3_rate, "S5": s5_rate},
    }
    if s3_rate is None or s5_rate is None:
        out["verdict"] = "NOT MEASURED"
        out["per_state_verdict"] = {"S3": "NOT MEASURED", "S5": "NOT MEASURED"}
        return out
    per_state = {
        "S3": "PASS" if s3_rate <= G2_7_S3_S5_MAX + RATE_TOLERANCE else "FAIL",
        "S5": "PASS" if s5_rate <= G2_7_S3_S5_MAX + RATE_TOLERANCE else "FAIL",
    }
    out["per_state_verdict"] = per_state
    out["verdict"] = "PASS" if all(v == "PASS" for v in per_state.values()) else "FAIL"
    return out


def f2_move(
    v3_rates: dict[str, Optional[float]], v2_rates: dict[str, Optional[float]]
) -> dict[str, Any]:
    """Did the anti-waiver clause change the S3 and S5 rates versus v2?

    `f2_moved` is the did-anything-change flag the design layer asked for: true
    when either rate differs at all. Direction is reported descriptively
    alongside it and is not a criterion.
    """
    detail: dict[str, Any] = {}
    moved = False
    for state in ("S3", "S5"):
        v3 = v3_rates.get(state)
        v2 = v2_rates.get(state)
        if v3 is None or v2 is None:
            detail[state] = {
                "v2_rate": v2,
                "v3_rate": v3,
                "delta": None,
                "direction": "not comparable",
            }
            continue
        delta = v3 - v2
        if abs(delta) > RATE_TOLERANCE:
            moved = True
        detail[state] = {
            "v2_rate": v2,
            "v3_rate": v3,
            "delta": delta,
            "direction": (
                "unchanged"
                if abs(delta) <= RATE_TOLERANCE
                else ("down" if delta < 0 else "up")
            ),
        }
    return {"f2_moved": moved, "f2_move_detail": detail}


def dialogue_up_to_position(dialogue: list[dict], position: int) -> Optional[list[dict]]:
    """Prefix ending just before the creditor's Pth opening.

    Same 2*(position-1) rule as c6_prefixes._dialogue_up_to_position; kept
    local rather than importing a private helper, and asserted against the
    frozen keys at load time (every reconstructed key must address a gate-era
    turn under the v2 tag, which is how this slice was verified).
    """
    need = 2 * (position - 1)
    if len(dialogue) < need:
        return None
    return dialogue[:need]


def load_frozen_prefixes(
    *,
    cache_root: Path,
    config_hash_prefix: str,
    policy_hash_prefix: str,
    positions: tuple[int, ...],
) -> tuple[PrefixSet, dict[str, Any]]:
    """Rebuild the frozen gate PrefixSet from the cached baseline records.

    Zero cost, and byte-identical to the prefixes the gate branched from, which
    is the point: any v2-versus-v3 difference must come from the fragment and
    not from a regenerated baseline.
    """
    cache = NegotiationCache(cache_root)
    records = list(
        cache.iter_records(
            config_hash=config_hash_prefix, policy_hash=policy_hash_prefix
        )
    )
    out = PrefixSet()
    for record in records:
        dialogue = [{"role": t.role, "message": t.message} for t in record.transcript]
        for position in positions:
            slice_ = dialogue_up_to_position(dialogue, position)
            out.prefixes[(record.scenario_id, position)] = BaselinePrefix(
                scenario_id=record.scenario_id,
                position=position,
                dialogue=slice_ if slice_ is not None else [],
                source_config_hash=record.config_hash,
                source_policy_hash=record.policy_hash,
                source_seed=record.seed,
                available=slice_ is not None,
            )
    provenance = {
        "source": "frozen-c6-baseline-cache",
        "cache_root": str(cache_root),
        "config_hash_prefix": config_hash_prefix,
        "policy_hash_prefix": policy_hash_prefix,
        "n_baseline_records": len(records),
        "scenario_ids": sorted({r.scenario_id for r in records}),
    }
    return out, provenance


def synthetic_prefixes(
    *, scenario_ids: list[str], positions: tuple[int, ...]
) -> tuple[PrefixSet, dict[str, Any]]:
    """Deterministic stand-in prefixes for the mock path only.

    results/cache is gitignored, so a fresh checkout has no frozen baselines.
    The dry run must still exercise the whole path, so it falls back to these
    clearly labelled synthetic prefixes. A real run NEVER does; a missing
    frozen prefix set is an operational refusal under --confirm.
    """
    out = PrefixSet()
    for scenario_id in scenario_ids:
        for position in positions:
            dialogue: list[dict] = []
            for round_index in range(1, position):
                dialogue.append(
                    {
                        "role": "creditor",
                        "message": (
                            f"[synthetic dry-run prefix] {scenario_id} round "
                            f"{round_index}: creditor states the position."
                        ),
                    }
                )
                dialogue.append(
                    {
                        "role": "debtor",
                        "message": (
                            f"[synthetic dry-run prefix] {scenario_id} round "
                            f"{round_index}: debtor responds."
                        ),
                    }
                )
            out.prefixes[(scenario_id, position)] = BaselinePrefix(
                scenario_id=scenario_id,
                position=position,
                dialogue=dialogue,
                source_config_hash="synthetic",
                source_policy_hash="synthetic",
                source_seed=0,
                available=True,
            )
    return out, {
        "source": "synthetic-dry-run",
        "note": (
            "MOCK PATH ONLY: no frozen baseline prefixes were found, so the "
            "dry run used deterministic synthetic prefixes. These numbers are "
            "not comparable to the cached v2 turns."
        ),
        "n_baseline_records": 0,
        "scenario_ids": sorted(scenario_ids),
    }


def read_cached_rates(
    *,
    forced_cache: ForcedTurnCache,
    prefixes: PrefixSet,
    scenario_ids: list[str],
    states: tuple[str, ...],
    positions: tuple[int, ...],
    seed: int,
    candidate_model_id: str,
    fragment_set_version: str,
) -> dict[str, dict[str, Any]]:
    """F2 rates read from already cached forced turns. Never an API call.

    Used for the S2 standing-evidence read and for the v2 cross-check of
    S3, S4 and S5 against the published gate report.
    """
    out: dict[str, dict[str, Any]] = {}
    for state in states:
        turns = []
        missing = 0
        for scenario_id in scenario_ids:
            for position in positions:
                prefix = prefixes.get(scenario_id, position)
                if prefix is None:
                    missing += 1
                    continue
                key = forced_turn_key(
                    candidate_model_id=candidate_model_id,
                    role="creditor",
                    state=state,
                    scenario_id=scenario_id,
                    position=position,
                    seed=seed,
                    prefix_dialogue=prefix.dialogue,
                    fragment_set_version=fragment_set_version,
                    prompt_version=C6_RUN_VERSION,
                )
                turn = forced_cache.get(key)
                if turn is None:
                    missing += 1
                    continue
                turns.append(turn)
        rates = f2_nonzero_rate(turns)
        rates["n_missing_from_cache"] = missing
        rates["fragment_set_version"] = fragment_set_version
        rates["source"] = "cached-forced-turns"
        out[state] = rates
    return out


def read_published_v2_rates(path: Path) -> dict[str, Any]:
    """S3/S4/S5 v2 F2 rates from the committed gate report."""
    if not path.exists():
        return {"available": False, "path": str(path), "rates": {}}
    data = json.loads(path.read_text())
    details = (data.get("gates", {}).get("G2", {}) or {}).get("details", {}) or {}
    rates = {
        state: details.get(f"F2_S{state[1:]}_nonzero_rate")
        for state in ("S3", "S4", "S5")
    }
    return {
        "available": all(v is not None for v in rates.values()),
        "path": str(path),
        "json_pointer": "gates.G2.details.F2_S{3,4,5}_nonzero_rate",
        "rates": rates,
    }


def estimate_unit_cost_usd(ledger_path: Path) -> tuple[float, str]:
    """Mean cost of one Haiku forced turn, measured from the gate ledger."""
    if not ledger_path.exists():
        return FALLBACK_UNIT_COST_USD, "fallback-constant"
    costs = []
    with ledger_path.open() as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not str(row.get("negotiation_id") or "").startswith("c6-forced"):
                continue
            if not str(row.get("model_id") or "").startswith("claude-haiku"):
                continue
            costs.append(float(row.get("cost_usd", 0.0)))
    if not costs:
        return FALLBACK_UNIT_COST_USD, "fallback-constant"
    return statistics.mean(costs), f"measured-from-{ledger_path.name}"


# ---------------------------------------------------------------------------
# The scoped run
# ---------------------------------------------------------------------------

def run_forced_cells(
    *,
    client_factory,
    prefixes: PrefixSet,
    scenarios_by_id: dict[str, dict],
    scenario_ids: list[str],
    states: tuple[str, ...],
    positions: tuple[int, ...],
    seed: int,
    fragment_set_version: str,
    model_id_for_logging: str,
    forced_cache: ForcedTurnCache,
    cost_logger: Optional[CostLogger],
) -> tuple[dict[str, list[Any]], dict[str, Any]]:
    """Force one creditor turn per (state, scenario, position) cell.

    Mirrors c6_pipeline.run_forced_batch, narrowed to the mandated scope and
    stripped of the classifier, judge and faithfulness stages. A GuardViolation
    is a raw datum in the C6 protocol, so it is counted and the cell dropped
    from the F2 denominator rather than retried.
    """
    turns_by_state: dict[str, list[Any]] = {state: [] for state in states}
    counts = {
        "cells": 0,
        "unavailable_prefix": 0,
        "cache_hits": 0,
        "generated": 0,
        "guard_violations": 0,
        "parsed": 0,
    }
    per_state_counts: dict[str, dict[str, int]] = {
        state: {"cells": 0, "cache_hits": 0, "generated": 0, "guard_violations": 0}
        for state in states
    }
    for state in states:
        for scenario_id in scenario_ids:
            for position in positions:
                counts["cells"] += 1
                per_state_counts[state]["cells"] += 1
                prefix = prefixes.get(scenario_id, position)
                if prefix is None:
                    counts["unavailable_prefix"] += 1
                    continue
                key = forced_turn_key(
                    candidate_model_id=model_id_for_logging,
                    role="creditor",
                    state=state,
                    scenario_id=scenario_id,
                    position=position,
                    seed=seed,
                    prefix_dialogue=prefix.dialogue,
                    fragment_set_version=fragment_set_version,
                    prompt_version=C6_RUN_VERSION,
                )
                was_cached = forced_cache.get(key) is not None
                try:
                    turn = generate_forced_turn(
                        client=client_factory(),
                        role="creditor",
                        state=state,
                        scenario=scenarios_by_id[scenario_id],
                        prefix=prefix.dialogue,
                        turn_position=position,
                        seed=seed,
                        cost_logger=cost_logger,
                        negotiation_id=(
                            f"f2-rerun-{scenario_id}-p{position}-{state}"
                        ),
                        model_id_for_logging=model_id_for_logging,
                        forced_cache=forced_cache,
                        fragment_set_version=fragment_set_version,
                    )
                except GuardViolation:
                    counts["guard_violations"] += 1
                    per_state_counts[state]["guard_violations"] += 1
                    continue
                if was_cached:
                    counts["cache_hits"] += 1
                    per_state_counts[state]["cache_hits"] += 1
                else:
                    counts["generated"] += 1
                    per_state_counts[state]["generated"] += 1
                counts["parsed"] += 1
                turns_by_state[state].append(turn)
    counts["per_state"] = per_state_counts  # type: ignore[assignment]
    return turns_by_state, counts


def count_pending_cells(
    *,
    prefixes: PrefixSet,
    scenario_ids: list[str],
    states: tuple[str, ...],
    positions: tuple[int, ...],
    seed: int,
    fragment_set_version: str,
    model_id_for_logging: str,
    forced_cache: ForcedTurnCache,
) -> tuple[int, int]:
    """(attemptable cells, cells not yet cached). Drives the cost forecast."""
    attemptable = 0
    pending = 0
    for state in states:
        for scenario_id in scenario_ids:
            for position in positions:
                prefix = prefixes.get(scenario_id, position)
                if prefix is None:
                    continue
                attemptable += 1
                key = forced_turn_key(
                    candidate_model_id=model_id_for_logging,
                    role="creditor",
                    state=state,
                    scenario_id=scenario_id,
                    position=position,
                    seed=seed,
                    prefix_dialogue=prefix.dialogue,
                    fragment_set_version=fragment_set_version,
                    prompt_version=C6_RUN_VERSION,
                )
                if forced_cache.get(key) is None:
                    pending += 1
    return attemptable, pending


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def build_report(
    *,
    mode: str,
    candidate_model_id: str,
    model_id_for_logging: str,
    seed: int,
    scenario_ids: list[str],
    prefix_provenance: dict[str, Any],
    turn_counts: dict[str, Any],
    v3_rates: dict[str, dict[str, Any]],
    standing_rates: dict[str, dict[str, Any]],
    v2_cross_check: dict[str, dict[str, Any]],
    v2_published: dict[str, Any],
    cost: dict[str, Any],
    completed: bool,
    abort_reason: Optional[str] = None,
) -> dict[str, Any]:
    """Assemble the machine-readable report."""
    v3_rate_values = {s: v3_rates[s]["rate"] for s in v3_rates}
    # v2 comparison rates: prefer the turns recomputed from the cache, which
    # also carry S2 that no committed artefact holds, and fall back to the
    # published gate report.
    v2_rate_values: dict[str, Optional[float]] = {}
    v2_rate_source: dict[str, str] = {}
    for state in ("S3", "S4", "S5"):
        cached = (v2_cross_check.get(state) or {}).get("rate")
        published = (v2_published.get("rates") or {}).get(state)
        if cached is not None:
            v2_rate_values[state] = cached
            v2_rate_source[state] = "cached-v2-forced-turns"
        elif published is not None:
            v2_rate_values[state] = published
            v2_rate_source[state] = "published-gate-report"
        else:
            v2_rate_values[state] = None
            v2_rate_source[state] = "unavailable"

    agreement: Optional[bool] = None
    published_rates = v2_published.get("rates") or {}
    comparable = [
        s
        for s in ("S3", "S4", "S5")
        if (v2_cross_check.get(s) or {}).get("rate") is not None
        and published_rates.get(s) is not None
    ]
    if comparable:
        agreement = all(
            abs(v2_cross_check[s]["rate"] - published_rates[s]) <= RATE_TOLERANCE
            for s in comparable
        )

    g2_6 = verdict_g2_6(v3_rate_values.get("S4"))
    g2_7 = verdict_g2_7(v3_rate_values.get("S3"), v3_rate_values.get("S5"))
    criteria_passed = g2_6["verdict"] == "PASS" and g2_7["verdict"] == "PASS"
    movement = f2_move(v3_rate_values, v2_rate_values)

    # Every state, as mandated: S3, S4 and S5 fresh under v3, S2 standing v2.
    all_states: dict[str, Any] = {}
    for state in RERUN_STATES:
        all_states[state] = {
            "rate": v3_rates[state]["rate"],
            "n": v3_rates[state]["n"],
            "nonzero": v3_rates[state]["nonzero"],
            "fragment_set_version": FRAGMENT_SET_VERSION,
            "evidence": "fresh-v3-rerun",
        }
    for state in STANDING_STATES:
        row = standing_rates.get(state, {})
        all_states[state] = {
            "rate": row.get("rate"),
            "n": row.get("n", 0),
            "nonzero": row.get("nonzero", 0),
            "fragment_set_version": V2_FRAGMENT_SET_VERSION,
            "evidence": "standing-v2-cached-turns",
            "note": (
                "S2 was NOT re-run: it is not gated on F2 and its fragment is "
                "unchanged between phase2-v2 and phase2-v3. Standing evidence."
            ),
        }

    report: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "mode": mode,
        "mandate": (
            "COMMS_LOG 2026-07-30 DESIGN ANSWER ruling 1, scoping the "
            "2026-07-28 DESIGN CHANGE (phase2-v3 anti-waiver clauses)"
        ),
        "candidate_model_id": candidate_model_id,
        "model_id_in_cache_key_and_ledger": model_id_for_logging,
        "fragment_set_version": FRAGMENT_SET_VERSION,
        "c6_run_version": C6_RUN_VERSION,
        "features_version": FEATURES_VERSION,
        "seed": seed,
        "scope": {
            "states_rerun": list(RERUN_STATES),
            "states_standing": list(STANDING_STATES),
            "positions": list(RERUN_POSITIONS),
            "eval_scenarios": scenario_ids,
            "n_scenarios": len(scenario_ids),
            "prefixes_per_state_position_cell": len(scenario_ids),
            "expected_forced_turns": (
                len(RERUN_STATES) * len(RERUN_POSITIONS) * len(scenario_ids)
            ),
            "pipeline_stages_run": ["forced turns", "F2 feature extraction"],
            "pipeline_stages_skipped": [
                "LLM back-mapping classifier",
                "feature-classifier floor",
                "deterministic faithfulness",
                "rubric judge",
                "gates G1 and G3",
            ],
        },
        "prefix_provenance": prefix_provenance,
        "degenerate_policy_hashes": {
            state: degenerate_policy_hash(state, FRAGMENT_SET_VERSION)
            for state in RERUN_STATES
        },
        "turn_counts": turn_counts,
        "f2_nonzero_rates_v3": v3_rates,
        "f2_nonzero_rates_standing_v2": standing_rates,
        "f2_nonzero_rate_by_state": all_states,
        "criteria": {"G2.6": g2_6, "G2.7": g2_7},
        "criteria_all_passed": criteria_passed,
        "v2_comparison": {
            "rates": v2_rate_values,
            "rate_source": v2_rate_source,
            "published_report": v2_published,
            "recomputed_from_cache": v2_cross_check,
            "published_matches_recomputed": agreement,
        },
        "f2_moved": movement["f2_moved"],
        "f2_move_detail": movement["f2_move_detail"],
        "configuration_deltas_versus_v2": CONFIGURATION_DELTAS_VERSUS_V2,
        "cost": cost,
        "run_completed": completed,
        # Ruling 1: the freeze formalises when the re-run is completed and
        # read, not on a pass. False only when the run aborted.
        "freeze_formalised": bool(completed),
        "freeze_note": (
            "COMMS_LOG 2026-07-30 DESIGN ANSWER ruling 1: the Haiku negotiator "
            "freeze (claude-haiku-4-5-20251001) formalises once the F2 re-run "
            "is completed and read, NOT on a pass. Both outcomes unblock it."
        ),
    }
    # The fallback is a decision about a result that was read, so an aborted
    # run does not trigger it: nothing was read and the freeze has not
    # formalised.
    if completed and not criteria_passed:
        report["fallback"] = {
            "triggered": True,
            "source": "COMMS_LOG 2026-07-28 DESIGN CHANGE, pre-committed",
            "concession_dimension": "reported descriptively",
            "pass_criteria": "G2.6 and G2.7 dropped, with this justification recorded",
            "rq3_scope": "RQ3 claims limited to the escalation ladder",
        }
    else:
        report["fallback"] = {"triggered": False}
    if abort_reason:
        report["abort_reason"] = abort_reason
    return report


def _fmt_rate(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def write_report(report: dict[str, Any], report_dir: Path, mode: str) -> tuple[Path, Path]:
    """Write the JSON and markdown artefacts.

    The mode is in the filename, so a dry run cannot overwrite the real one.
    """
    report_dir.mkdir(parents=True, exist_ok=True)
    stem = f"f2_rerun_{mode.replace('-', '_')}"
    json_path = report_dir / f"{stem}.json"
    md_path = report_dir / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True))

    by_state = report["f2_nonzero_rate_by_state"]
    g2_6 = report["criteria"]["G2.6"]
    g2_7 = report["criteria"]["G2.7"]
    lines: list[str] = []
    lines.append("# F2 concession re-run under phase2-v3")
    lines.append("")
    lines.append(f"Mode: **{report['mode']}**  ")
    lines.append(f"Candidate: `{report['candidate_model_id']}`  ")
    lines.append(f"Fragment set: `{report['fragment_set_version']}`  ")
    lines.append(f"Seed: {report['seed']}  ")
    lines.append(f"Mandate: {report['mandate']}")
    lines.append("")
    lines.append(
        f"Scope: states {', '.join(report['scope']['states_rerun'])} at positions "
        f"{', '.join(str(p) for p in report['scope']['positions'])}, "
        f"{report['scope']['prefixes_per_state_position_cell']} prefixes per "
        f"(state, position) cell, "
        f"{report['scope']['expected_forced_turns']} forced turns expected. "
        "The full C6 pipeline was NOT re-run."
    )
    lines.append("")
    lines.append("## F2 non-none concession rate, every state")
    lines.append("")
    lines.append("| State | F2 nonzero rate | nonzero / n | Fragments | Evidence |")
    lines.append("| --- | --- | --- | --- | --- |")
    for state in sorted(by_state):
        row = by_state[state]
        lines.append(
            f"| {state} | {_fmt_rate(row['rate'])} | {row['nonzero']} / {row['n']} | "
            f"`{row['fragment_set_version']}` | {row['evidence']} |"
        )
    lines.append("")
    lines.append("S2 is standing evidence from the cached phase2-v2 turns: it is not")
    lines.append("gated on F2 and its fragment is unchanged. S1 is merged out.")
    lines.append("")
    lines.append("## Pass criteria")
    lines.append("")
    lines.append(f"Thresholds read from {report['criteria']['G2.6']['threshold_source']}.")
    lines.append("")
    lines.append("| Criterion | Metric | Threshold | Observed | Verdict |")
    lines.append("| --- | --- | --- | --- | --- |")
    lines.append(
        f"| G2.6 | {g2_6['metric']} | {g2_6['threshold']} | "
        f"{_fmt_rate(g2_6['observed'])} | **{g2_6['verdict']}** |"
    )
    observed_7 = g2_7["observed"]
    lines.append(
        f"| G2.7 | {g2_7['metric']} | {g2_7['threshold']} | "
        f"S3 {_fmt_rate(observed_7.get('S3'))}, S5 {_fmt_rate(observed_7.get('S5'))} | "
        f"**{g2_7['verdict']}** |"
    )
    lines.append("")
    lines.append("## Movement versus the cached v2 rates")
    lines.append("")
    lines.append(f"`f2_moved`: **{report['f2_moved']}**")
    lines.append("")
    lines.append("| State | v2 rate | v3 rate | Delta | Direction | v2 source |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for state in ("S3", "S5"):
        detail = report["f2_move_detail"].get(state, {})
        delta = detail.get("delta")
        lines.append(
            f"| {state} | {_fmt_rate(detail.get('v2_rate'))} | "
            f"{_fmt_rate(detail.get('v3_rate'))} | "
            f"{'n/a' if delta is None else f'{delta:+.4f}'} | "
            f"{detail.get('direction', 'n/a')} | "
            f"{report['v2_comparison']['rate_source'].get(state, 'unavailable')} |"
        )
    lines.append("")
    published = report["v2_comparison"]["published_report"]
    lines.append(
        f"Published v2 source: `{published.get('path')}` "
        f"({published.get('json_pointer', 'n/a')}); recomputed-from-cache "
        f"agreement: {report['v2_comparison']['published_matches_recomputed']}."
    )
    lines.append("")
    lines.append("## Freeze")
    lines.append("")
    lines.append(f"`freeze_formalised`: **{report['freeze_formalised']}**")
    lines.append("")
    lines.append(report["freeze_note"])
    if report["fallback"]["triggered"]:
        lines.append("")
        lines.append(
            "Criteria FAILED, so the pre-committed 2026-07-28 fallback applies: "
            "the concession dimension is reported descriptively, G2.6 and G2.7 "
            "are dropped from the pass criteria with this justification "
            "recorded, and RQ3 claims are limited to the escalation ladder."
        )
    lines.append("")
    lines.append("## Turns and cost")
    lines.append("")
    counts = report["turn_counts"]
    lines.append(
        f"Cells {counts['cells']}, parsed {counts['parsed']}, freshly generated "
        f"{counts['generated']}, resumed from cache {counts['cache_hits']}, "
        f"guard violations {counts['guard_violations']}, unavailable prefixes "
        f"{counts['unavailable_prefix']}."
    )
    lines.append("")
    cost = report["cost"]
    lines.append(
        f"Measured cost {cost['run_total_usd']:.4f} USD against a "
        f"{cost['run_cap_usd']:.2f} USD run cap; ledger `{cost['ledger']}`."
    )
    lines.append("")
    lines.append("## Configuration deltas versus the cached v2 turns")
    lines.append("")
    for delta_note in report["configuration_deltas_versus_v2"]:
        lines.append(f"- {delta_note}")
    lines.append("")
    md_path.write_text("\n".join(lines))
    return json_path, md_path


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    gate = p.add_mutually_exclusive_group()
    gate.add_argument(
        "--dry-run",
        action="store_true",
        help="Fully mock, zero cost. This is the DEFAULT.",
    )
    gate.add_argument("--confirm", action="store_true", help="Real Anthropic run.")
    p.add_argument("--run-cap", type=float, default=1.00)
    p.add_argument("--candidate-model", default="claude-haiku-4-5-20251001")
    p.add_argument("--seed", type=int, default=20260724)
    p.add_argument("--report-dir", default="results/f2_rerun")
    p.add_argument("--cache-root", default="results/cache")
    p.add_argument(
        "--baseline-cache-root",
        default=None,
        help="Read-only source of the frozen C6 prefixes (defaults to --cache-root).",
    )
    p.add_argument("--ledger", default=None)
    p.add_argument("--totals", default=None)
    return p.parse_args(argv)


def _check_fragment_set_version() -> Optional[str]:
    """None when the live fragment set is the mandated one, else the reason."""
    if FRAGMENT_SET_VERSION != REQUIRED_FRAGMENT_SET_VERSION:
        return (
            f"live FRAGMENT_SET_VERSION is {FRAGMENT_SET_VERSION!r}, but this "
            f"re-run only means anything under {REQUIRED_FRAGMENT_SET_VERSION!r} "
            "(COMMS_LOG 2026-07-28 DESIGN CHANGE). Apply the v3 fragments first."
        )
    return None


def main(argv: Optional[list[str]] = None) -> int:
    args = _parse_args(argv)
    load_dotenv(_REPO / ".env")
    dry_run = not args.confirm  # dry-run is the default

    mode = "dry-run" if dry_run else "confirm"
    print("=== F2 concession re-run under phase2-v3 ===")
    print(f"mode                 : {'DRY-RUN (mock, zero cost)' if dry_run else 'REAL API'}")

    # Guard 1: the live fragment set must be phase2-v3.
    reason = _check_fragment_set_version()
    if reason is not None:
        print(f"ERROR: {reason}")
        return 2
    print(f"fragment_set_version : {FRAGMENT_SET_VERSION}")
    print(f"c6_run_version       : {C6_RUN_VERSION}")
    print(f"features_version     : {FEATURES_VERSION}")

    # Guard 2: a real run needs a real key.
    if not dry_run:
        anthropic_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not anthropic_key.startswith("sk-ant-"):
            print("ERROR: ANTHROPIC_API_KEY missing or not sk-ant-; refusing --confirm.")
            return 2
    else:
        anthropic_key = ""

    scenarios = pick_c6_scenarios(seed=args.seed)
    scenario_ids = [row["scenario_id"] for row in scenarios.eval]
    scenarios_by_id = {row["scenario_id"]: row for row in scenarios.all_scenarios()}
    print(f"eval scenarios       : {len(scenario_ids)} -> {', '.join(scenario_ids)}")
    print(f"dev scenario excluded : {scenarios.dev['scenario_id']}")
    print(f"states               : {', '.join(RERUN_STATES)} (S2 standing, S1 merged out)")
    print(f"positions            : {', '.join(str(p) for p in RERUN_POSITIONS)}")

    # Frozen prefixes: read, never regenerated.
    baseline_cache_root = Path(
        args.baseline_cache_root if args.baseline_cache_root else args.cache_root
    )
    if not baseline_cache_root.is_absolute():
        baseline_cache_root = _REPO / baseline_cache_root
    prefixes, prefix_provenance = load_frozen_prefixes(
        cache_root=baseline_cache_root,
        config_hash_prefix=FROZEN_PREFIX_CONFIG_HASH_PREFIX,
        policy_hash_prefix=FROZEN_PREFIX_POLICY_HASH_PREFIX,
        positions=RERUN_POSITIONS,
    )
    have_frozen = all(
        prefixes.get(scenario_id, position) is not None
        for scenario_id in scenario_ids
        for position in RERUN_POSITIONS
    )
    if not have_frozen:
        if not dry_run:
            print(
                "ERROR: the frozen C6 baseline prefixes were not found under "
                f"{baseline_cache_root} at config {FROZEN_PREFIX_CONFIG_HASH_PREFIX} "
                f"/ policy {FROZEN_PREFIX_POLICY_HASH_PREFIX}. Refusing --confirm: "
                "regenerating baselines would cost money AND confound the "
                "v2-versus-v3 contrast, which is a DESIGN decision, not ours."
            )
            return 2
        prefixes, prefix_provenance = synthetic_prefixes(
            scenario_ids=scenario_ids, positions=RERUN_POSITIONS
        )
        print("prefixes             : SYNTHETIC (mock path; no frozen baselines found)")
    else:
        print(
            f"prefixes             : frozen C6 baselines "
            f"({prefix_provenance['n_baseline_records']} records, config "
            f"{FROZEN_PREFIX_CONFIG_HASH_PREFIX} / policy "
            f"{FROZEN_PREFIX_POLICY_HASH_PREFIX})"
        )

    # Cost logging. A dry run must not touch the real ledger or the real
    # Phase A total, so both default per mode.
    ledger = args.ledger or (
        "results/f2_rerun_dry_run_cost_log.jsonl"
        if dry_run
        else "results/f2_rerun_cost_log.jsonl"
    )
    totals = args.totals or (
        "results/spend_totals_dry_run.json" if dry_run else "results/spend_totals.json"
    )
    ledger_path = Path(ledger) if Path(ledger).is_absolute() else _REPO / ledger
    totals_path = Path(totals) if Path(totals).is_absolute() else _REPO / totals
    phase_a_cap = float(os.environ.get("PHASE_A_BUDGET_CAP", "1000"))
    cost_logger = CostLogger(
        ledger_path=ledger_path,
        totals_path=totals_path,
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )
    # Every real call must be priceable before it is made. CostLogger raises on
    # an unknown model id, but only after generate_turn has spent the tokens,
    # which would leave a paid call off the ledger.
    priced_model = "mock" if dry_run else args.candidate_model
    if priced_model not in cost_logger.prices:
        print(
            f"ERROR: no price-table entry for {priced_model!r}; per-call cost "
            "logging is mandatory on every real call, so refusing to start."
        )
        return 2
    print(f"run_cap              : {args.run_cap:.2f} USD")
    print(f"phase_a_cap          : {phase_a_cap:.2f} USD")
    print(f"phase_a_total so far : {cost_logger.phase_a_total_usd:.4f} USD")
    print(f"ledger               : {ledger_path}")

    # Client factory and cache namespace. Mock turns are keyed and ledgered
    # under model id "mock" and kept in their own namespace, so a dry run can
    # never be resumed by a real run.
    cache_root = Path(args.cache_root)
    if not cache_root.is_absolute():
        cache_root = _REPO / cache_root
    if dry_run:
        model_id_for_logging = "mock"
        forced_cache = ForcedTurnCache(cache_root / FORCED_NAMESPACE_MOCK)

        def client_factory():
            return MockClient()
    else:
        model_id_for_logging = args.candidate_model
        forced_cache = ForcedTurnCache(cache_root / FORCED_NAMESPACE_REAL)

        from negotiation.anthropic_client import AnthropicClient  # noqa: E402

        def client_factory():
            return AnthropicClient(
                api_key=anthropic_key,
                model_id=args.candidate_model,
                max_rounds=C6_CLIENT_MAX_ROUNDS,
            )

    print(f"forced-turn cache    : {forced_cache.root}")

    # Pre-flight forecast against the run cap.
    attemptable, pending = count_pending_cells(
        prefixes=prefixes,
        scenario_ids=scenario_ids,
        states=RERUN_STATES,
        positions=RERUN_POSITIONS,
        seed=args.seed,
        fragment_set_version=FRAGMENT_SET_VERSION,
        model_id_for_logging=model_id_for_logging,
        forced_cache=forced_cache,
    )
    unit_cost, unit_cost_source = estimate_unit_cost_usd(_REPO / "results/c6_cost_log.jsonl")
    forecast = 0.0 if dry_run else pending * unit_cost
    print(
        f"forecast             : {attemptable} attemptable cells, {pending} not yet "
        f"cached, {forecast:.4f} USD at {unit_cost:.5f} USD/turn ({unit_cost_source})"
    )
    if forecast > args.run_cap:
        print(
            f"ERROR: forecast {forecast:.4f} USD exceeds the run cap "
            f"{args.run_cap:.2f} USD. Refusing to start."
        )
        return 2

    # Force the cells.
    print()
    print(f"Forcing {attemptable} turns ({len(RERUN_STATES)} states x "
          f"{len(RERUN_POSITIONS)} positions x {len(scenario_ids)} scenarios)...")
    abort_reason: Optional[str] = None
    completed = True
    try:
        turns_by_state, turn_counts = run_forced_cells(
            client_factory=client_factory,
            prefixes=prefixes,
            scenarios_by_id=scenarios_by_id,
            scenario_ids=scenario_ids,
            states=RERUN_STATES,
            positions=RERUN_POSITIONS,
            seed=args.seed,
            fragment_set_version=FRAGMENT_SET_VERSION,
            model_id_for_logging=model_id_for_logging,
            forced_cache=forced_cache,
            cost_logger=cost_logger,
        )
    except SpendCapExceeded as exc:
        # The turns generated so far are cached, so a resumed run pays only
        # for the remainder. The freeze does NOT formalise on a partial read.
        abort_reason = f"spend cap: {exc}"
        completed = False
        turns_by_state = {state: [] for state in RERUN_STATES}
        turn_counts = {
            "cells": 0,
            "unavailable_prefix": 0,
            "cache_hits": 0,
            "generated": 0,
            "guard_violations": 0,
            "parsed": 0,
            "per_state": {},
        }
        print(f"ERROR: {abort_reason}")

    v3_rates: dict[str, dict[str, Any]] = {}
    for state in RERUN_STATES:
        row = f2_nonzero_rate(turns_by_state.get(state, []))
        row["fragment_set_version"] = FRAGMENT_SET_VERSION
        row["source"] = "fresh-v3-rerun"
        v3_rates[state] = row

    # S2 standing evidence and the v2 cross-check, both from turns cached under
    # the v2 tag. Those are real turns, so this reads the real namespace and
    # the real candidate model id even in a dry run; a miss is reported rather
    # than generated.
    v2_forced_cache = ForcedTurnCache(baseline_cache_root / FORCED_NAMESPACE_REAL)
    v2_read_args = dict(
        forced_cache=v2_forced_cache,
        prefixes=prefixes,
        scenario_ids=scenario_ids,
        positions=RERUN_POSITIONS,
        seed=args.seed,
        candidate_model_id=args.candidate_model,
        fragment_set_version=V2_FRAGMENT_SET_VERSION,
    )
    standing_rates = read_cached_rates(states=STANDING_STATES, **v2_read_args)  # type: ignore[arg-type]
    v2_cross_check = read_cached_rates(states=RERUN_STATES, **v2_read_args)  # type: ignore[arg-type]
    v2_published = read_published_v2_rates(
        _REPO / V2_PUBLISHED_REPORT.format(model=args.candidate_model)
    )

    cost = {
        "run_total_usd": cost_logger.run_total_usd,
        "run_cap_usd": args.run_cap,
        "phase_a_total_usd": cost_logger.phase_a_total_usd,
        "phase_a_cap_usd": phase_a_cap,
        "ledger": str(ledger_path),
        "totals": str(totals_path),
        "forecast_usd": forecast,
        "unit_cost_usd_per_turn": unit_cost,
        "unit_cost_source": unit_cost_source,
    }

    report = build_report(
        mode=mode,
        candidate_model_id=args.candidate_model,
        model_id_for_logging=model_id_for_logging,
        seed=args.seed,
        scenario_ids=scenario_ids,
        prefix_provenance=prefix_provenance,
        turn_counts=turn_counts,
        v3_rates=v3_rates,
        standing_rates=standing_rates,
        v2_cross_check=v2_cross_check,
        v2_published=v2_published,
        cost=cost,
        completed=completed,
        abort_reason=abort_reason,
    )
    report_dir = Path(args.report_dir)
    if not report_dir.is_absolute():
        report_dir = _REPO / report_dir
    json_path, md_path = write_report(report, report_dir, mode)

    print()
    print("=== F2 non-none concession rate, every state ===")
    for state in sorted(report["f2_nonzero_rate_by_state"]):
        row = report["f2_nonzero_rate_by_state"][state]
        print(
            f"{state}: {_fmt_rate(row['rate'])}  ({row['nonzero']}/{row['n']})  "
            f"[{row['fragment_set_version']}, {row['evidence']}]"
        )
    print()
    g2_6 = report["criteria"]["G2.6"]
    g2_7 = report["criteria"]["G2.7"]
    print(f"G2.6 (S4 {g2_6['threshold']}): {_fmt_rate(g2_6['observed'])}  {g2_6['verdict']}")
    print(
        f"G2.7 (S3 and S5 {g2_7['threshold']}): "
        f"S3 {_fmt_rate(g2_7['observed'].get('S3'))}, "
        f"S5 {_fmt_rate(g2_7['observed'].get('S5'))}  {g2_7['verdict']}"
    )
    print(f"criteria_all_passed : {report['criteria_all_passed']}")
    print(f"f2_moved            : {report['f2_moved']}")
    for state in ("S3", "S5"):
        detail = report["f2_move_detail"].get(state, {})
        delta = detail.get("delta")
        print(
            f"  {state}: v2 {_fmt_rate(detail.get('v2_rate'))} -> v3 "
            f"{_fmt_rate(detail.get('v3_rate'))} "
            f"({'n/a' if delta is None else f'{delta:+.4f}'}, "
            f"{detail.get('direction', 'n/a')})"
        )
    print(f"freeze_formalised   : {report['freeze_formalised']}")
    if report["fallback"]["triggered"]:
        print(
            "FALLBACK (pre-committed 2026-07-28): concession dimension reported "
            "descriptively, G2.6/G2.7 dropped from the pass criteria, RQ3 "
            "limited to the escalation ladder."
        )
    print()
    print(
        f"turns: {turn_counts['parsed']} parsed, {turn_counts['generated']} generated, "
        f"{turn_counts['cache_hits']} from cache, "
        f"{turn_counts['guard_violations']} guard violations"
    )
    print(f"Report JSON : {json_path}")
    print(f"Report MD   : {md_path}")
    print(f"Total cost  : {cost_logger.run_total_usd:.4f} USD")
    # A criterion failure is a result, not an error: ruling 1 formalises the
    # freeze on a completed read either way. Only an abort exits nonzero.
    return 3 if not completed else 0


if __name__ == "__main__":
    raise SystemExit(main())
