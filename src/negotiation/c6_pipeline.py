"""C6 end-to-end candidate pipeline.

For one candidate generator model:
1. Force 250 turns (10 eval scenarios x 5 positions x 5 states) using the
   frozen prefix set.
2. Apply the schema-compliance hard filter (Gate H): >= 0.98 turn-level
   parse rate. Any candidate below this is excluded.
3. Run the LLM back-mapping classifier over all 250 messages.
4. Fit the feature-classifier floor on the dev-set turns and predict on
   the eval set.
5. Run the deterministic faithfulness checks on every turn, and the
   rubric-clause LLM judge on the states that need one.
6. Evaluate Gate 1, Gate 2, Gate 3, and return a CandidateReport.

The pipeline is deterministic on seeds and cache-friendly: forced-turn
records use the degenerate policy_hash from c6_forced_state, so repeated
runs of the same candidate resume from cache without regenerating.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from .c6_faithfulness import check_deterministic
from .c6_faithfulness_judge import RubricJudge, RubricJudgement
from .c6_feature_classifier import FeatureClassifier
from .c6_features import extract_features
from .c6_forced_state import (
    C6_RUN_VERSION,
    ForcedTurnCache,
    degenerate_policy_hash,
    generate_forced_turn,
)
from .c6_prefixes import C6_POSITIONS, PrefixSet
from .c6_scenarios import C6ScenarioSet
from .c6_stats import cohens_kappa, wilson_ci
from .cache import NegotiationCache
from .errors import GuardViolation
from .llm_client import LLMClient
from .schemas import Turn


C6_PIPELINE_VERSION = "c6-pipeline-v1"

# Frozen five-state creditor list for the C6 gate (2026-07-29 S1-merge fix).
# The C6 gate ran and is reported in the pre-merge five-state world {S1..S5}, so
# it must NOT track policy.CREDITOR_STATES, which the S1 merge narrowed to
# {S2..S5}: following it would make the cached forced-turn records keyed on
# S1..S5 unaddressable and drop S1 from every gate metric. c6_forced_state.py
# carries a matching independent copy, since importing this constant from there
# would reverse the existing dependency direction. The two must stay in step.
C6_CREDITOR_STATES: list[str] = ["S1", "S2", "S3", "S4", "S5"]


@dataclass
class ForcedRecord:
    """One forced turn with its classifier, feature-model and faithfulness
    labels, keyed by (scenario_id, position, intended_state).
    """

    scenario_id: str
    position: int
    intended_state: str
    turn: Optional[Turn]  # None if the generation failed the schema filter
    parsed: bool
    # False when no baseline prefix reached this position (real negotiations
    # are often too short to occupy positions 4 and 5), so the candidate was
    # never invoked for this cell. Distinguished from a genuine parse failure.
    available: bool = True
    features: dict[str, Any] = field(default_factory=dict)
    llm_predicted_state: Optional[str] = None
    feature_predicted_state: Optional[str] = None
    deterministic_faithful: Optional[bool] = None
    rubric_judgement: Optional[RubricJudgement] = None


@dataclass
class GateResult:
    name: str
    passed: bool
    details: dict[str, Any] = field(default_factory=dict)


# Position 1 is the opening turn. In the real experiment the creditor always
# opens in the fixed state S2, so no real negotiation places S1, S3, S4 or S5
# at position 1; forcing them there is off-distribution and, for S3 and S5,
# collides with the mandatory opening-offer guard. Position 1 is therefore
# excluded from every gate metric and reported as a diagnostic.
#
# Per the second 2026-07-27 DESIGN ANSWER, positions 2 and 3 have full coverage
# and are the primary gate read; positions 4 and 5 are thin, real negotiations
# being short, so they are a secondary coverage-limited diagnostic and do not
# drive pass or fail.
PRIMARY_GATE_POSITIONS: tuple[int, ...] = (2, 3)
SECONDARY_DIAGNOSTIC_POSITIONS: tuple[int, ...] = (4, 5)
# Positions classified/judged (primary plus secondary), so the secondary
# faithfulness-by-position diagnostic can be reported alongside the gate.
GATE_POSITIONS: tuple[int, ...] = PRIMARY_GATE_POSITIONS + SECONDARY_DIAGNOSTIC_POSITIONS


@dataclass
class CandidateReport:
    candidate_model_id: str
    n_forced_turns: int
    schema_parse_rate: float
    schema_parse_rate_ci: tuple[float, float]
    schema_filter_passed: bool
    records: list[ForcedRecord] = field(default_factory=list)
    gates: dict[str, GateResult] = field(default_factory=dict)
    position1_diagnostic: dict[str, Any] = field(default_factory=dict)
    schema_coverage: dict[str, Any] = field(default_factory=dict)
    secondary_diagnostic: dict[str, Any] = field(default_factory=dict)

    def all_gates_passed(self) -> bool:
        return (
            self.schema_filter_passed
            and all(g.passed for g in self.gates.values())
        )


# ---------------------------------------------------------------------------
# Batch runners
# ---------------------------------------------------------------------------

def run_forced_batch(
    *,
    scenarios: list[dict],
    prefixes: PrefixSet,
    fragment_set_version: str,
    client_factory: Callable[[], LLMClient],
    seed: int = 0,
    cost_logger=None,
    cache: Optional[NegotiationCache] = None,
    forced_cache: Optional[ForcedTurnCache] = None,
    candidate_model_id: str = "unknown",
) -> list[ForcedRecord]:
    """Force one turn per (scenario, position, state) cell.

    scenarios: the ten eval scenarios, not the dev scenario.
    prefixes: the frozen PrefixSet; unavailable cells are skipped.
    forced_cache: when supplied, each generated turn is persisted so a re-run
    resumes it at zero token cost (invariant 5 for the C6 probe).
    """
    out: list[ForcedRecord] = []
    for scenario in scenarios:
        for position in C6_POSITIONS:
            prefix = prefixes.get(scenario["scenario_id"], position)
            if prefix is None:
                for state in C6_CREDITOR_STATES:
                    out.append(
                        ForcedRecord(
                            scenario_id=scenario["scenario_id"],
                            position=position,
                            intended_state=state,
                            turn=None,
                            parsed=False,
                            available=False,
                        )
                    )
                continue
            for state in C6_CREDITOR_STATES:
                try:
                    turn = generate_forced_turn(
                        client=client_factory(),
                        role="creditor",
                        state=state,
                        scenario=scenario,
                        prefix=prefix.dialogue,
                        turn_position=position,
                        seed=seed,
                        cost_logger=cost_logger,
                        negotiation_id=f"c6-forced-{scenario['scenario_id']}-p{position}-{state}",
                        model_id_for_logging=candidate_model_id,
                        forced_cache=forced_cache,
                        fragment_set_version=fragment_set_version,
                    )
                    features = extract_features(turn)
                    out.append(
                        ForcedRecord(
                            scenario_id=scenario["scenario_id"],
                            position=position,
                            intended_state=state,
                            turn=turn,
                            parsed=True,
                            features=features,
                        )
                    )
                except GuardViolation:
                    out.append(
                        ForcedRecord(
                            scenario_id=scenario["scenario_id"],
                            position=position,
                            intended_state=state,
                            turn=None,
                            parsed=False,
                        )
                    )
    return out


def evaluate_candidate(
    *,
    candidate_model_id: str,
    scenarios: C6ScenarioSet,
    prefixes: PrefixSet,
    fragment_set_version: str,
    candidate_client_factory: Callable[[], LLMClient],
    classifier,  # BackMappingClassifier
    rubric_judge: RubricJudge,
    seed: int = 0,
    cost_logger=None,
    cache: Optional[NegotiationCache] = None,
) -> CandidateReport:
    """Run the full C6 pipeline for one candidate and return its report."""
    # Forced-turn persistence: derived from the negotiation cache root so
    # a crash after the (expensive) forced turns resumes them for free.
    forced_cache = (
        ForcedTurnCache(cache.root / "c6_forced") if cache is not None else None
    )

    # 1. Force eval-set turns
    eval_records = run_forced_batch(
        scenarios=scenarios.eval,
        prefixes=prefixes,
        fragment_set_version=fragment_set_version,
        client_factory=candidate_client_factory,
        seed=seed,
        cost_logger=cost_logger,
        cache=cache,
        forced_cache=forced_cache,
        candidate_model_id=candidate_model_id,
    )

    # Gate scope is positions 2 to 5, position 1 being excluded and reported as
    # a diagnostic. Positions 2 and 3 are the primary read; 4 and 5 are a
    # secondary coverage-limited diagnostic and do not drive pass or fail.
    gate_records = [r for r in eval_records if r.position in GATE_POSITIONS]
    primary_records = [r for r in eval_records if r.position in PRIMARY_GATE_POSITIONS]

    # 2. Schema-compliance hard filter over attempted primary cells. Per the
    # 2026-07-27 DESIGN ANSWER, unavailable late-position cells are missing
    # data rather than failures. Positions 2 and 3 have full coverage, so
    # attempted equals total there; both numbers are kept visible.
    primary_attempted = [r for r in primary_records if r.available]
    n_primary_attempted = len(primary_attempted)
    n_primary_parsed = sum(1 for r in primary_attempted if r.parsed)
    schema_ci = wilson_ci(n_primary_parsed, n_primary_attempted) if n_primary_attempted else None
    schema_rate = (n_primary_parsed / n_primary_attempted) if n_primary_attempted else 0.0
    schema_pass = schema_rate >= 0.98

    gate_attempted = [r for r in gate_records if r.available]
    n_gate_attempted = len(gate_attempted)
    schema_coverage = {
        "primary_positions": list(PRIMARY_GATE_POSITIONS),
        "n_primary_attempted": n_primary_attempted,
        "n_primary_parsed": n_primary_parsed,
        "schema_rate_primary_attempted": schema_rate,
        "n_gate_cells_all": len(gate_records),
        "n_attempted_all": n_gate_attempted,
        "n_unavailable_all": len(gate_records) - n_gate_attempted,
        "schema_rate_attempted_all": (
            sum(1 for r in gate_attempted if r.parsed) / n_gate_attempted
        ) if n_gate_attempted else 0.0,
    }

    # 3. LLM back-mapping over gate-scope eval turns (positions 2 to 5, so the
    # secondary diagnostic has classifier labels too).
    parsed_records = [r for r in gate_records if r.parsed and r.turn is not None]
    for i, r in enumerate(parsed_records):
        cls = classifier.classify(message=r.turn.message, seed=seed * 1000 + i)
        r.llm_predicted_state = cls.predicted_state

    # 4. Feature-classifier floor: train on the dev turns, predict on the eval
    # set. The dev turns are restricted to the gate positions too.
    dev_records = run_forced_batch(
        scenarios=[scenarios.dev],
        prefixes=prefixes,
        fragment_set_version=fragment_set_version,
        client_factory=candidate_client_factory,
        seed=seed,
        cost_logger=cost_logger,
        cache=cache,
        forced_cache=forced_cache,
        candidate_model_id=candidate_model_id,
    )
    dev_parsed = [
        r for r in dev_records
        if r.parsed and r.turn is not None and r.position in GATE_POSITIONS
    ]
    if dev_parsed:
        fc = FeatureClassifier()
        fc.fit(
            [r.turn for r in dev_parsed],
            [r.intended_state for r in dev_parsed],
        )
        for r in parsed_records:
            r.feature_predicted_state = fc.predict(r.turn).predicted_state

    # 5. Deterministic and rubric faithfulness over the gate-scope eval turns
    for r in parsed_records:
        r.deterministic_faithful = check_deterministic(
            r.turn, r.intended_state
        ).faithful_deterministic
        r.rubric_judgement = rubric_judge.judge(
            message=r.turn.message, state=r.intended_state
        )

    # 6. Compile gates over the primary positions (2 and 3)
    parsed_primary = [r for r in parsed_records if r.position in PRIMARY_GATE_POSITIONS]
    gates: dict[str, GateResult] = {}
    gates["G1"] = _gate1(parsed_primary)
    gates["G2"] = _gate2(parsed_primary)
    gates["G3"] = _gate3(parsed_primary)

    # Secondary, coverage-limited diagnostic over positions 4 to 5 (tentative).
    parsed_secondary = [
        r for r in parsed_records if r.position in SECONDARY_DIAGNOSTIC_POSITIONS
    ]
    secondary_diag = _secondary_diagnostic(parsed_secondary, gate_records)

    p1_diag = _position1_diagnostic(
        [r for r in eval_records if r.position == 1]
    )

    return CandidateReport(
        candidate_model_id=candidate_model_id,
        n_forced_turns=n_primary_attempted,
        schema_parse_rate=schema_rate,
        schema_parse_rate_ci=(schema_ci.low, schema_ci.high) if schema_ci else (0.0, 0.0),
        schema_filter_passed=schema_pass,
        records=eval_records,
        gates=gates,
        position1_diagnostic=p1_diag,
        schema_coverage=schema_coverage,
        secondary_diagnostic=secondary_diag,
    )


# ---------------------------------------------------------------------------
# Gate evaluators
# ---------------------------------------------------------------------------

def _gate1(records: list[ForcedRecord]) -> GateResult:
    """Back-mapping gate. Aggregate scores from LLM predictions."""
    labeled = [r for r in records if r.llm_predicted_state is not None]
    if not labeled:
        return GateResult(name="G1", passed=False, details={"reason": "no labels"})

    n = len(labeled)
    correct = sum(1 for r in labeled if r.llm_predicted_state == r.intended_state)
    overall_ci = wilson_ci(correct, n)
    intended = [r.intended_state for r in labeled]
    predicted = [r.llm_predicted_state for r in labeled]
    kappa = cohens_kappa(intended, predicted)

    per_state_recall: dict[str, dict[str, float]] = {}
    for s in C6_CREDITOR_STATES:
        subset = [r for r in labeled if r.intended_state == s]
        k = sum(1 for r in subset if r.llm_predicted_state == s)
        rec_ci = wilson_ci(k, len(subset)) if subset else None
        per_state_recall[s] = {
            "n": len(subset),
            "recall": (k / len(subset)) if subset else 0.0,
            "ci_low": rec_ci.low if rec_ci else 0.0,
            "ci_high": rec_ci.high if rec_ci else 0.0,
        }

    pair_results = _pairwise_two_class_accuracies(labeled)

    passed = (
        overall_ci.p >= 0.70
        and overall_ci.low > 0.50
        and kappa >= 0.60
        and all(v["recall"] >= 0.50 and v["ci_low"] > 0.20 for v in per_state_recall.values())
        and pair_results["S3,S5"]["accuracy"] >= 0.85
        and pair_results["S3,S5"]["ci_low"] > 0.70
        and pair_results["S1,S2"]["accuracy"] >= 0.75
        and pair_results["S1,S2"]["ci_low"] > 0.60
        and all(
            v["accuracy"] >= 0.70 and v["ci_low"] > 0.55
            for k, v in pair_results.items()
            if k not in {"S3,S5", "S1,S2"}
        )
    )

    return GateResult(
        name="G1",
        passed=passed,
        details={
            "overall_accuracy": overall_ci.p,
            "overall_ci": [overall_ci.low, overall_ci.high],
            "kappa": kappa,
            "per_state_recall": per_state_recall,
            "pairwise": pair_results,
            "n": n,
        },
    )


def _pairwise_two_class_accuracies(labeled: list[ForcedRecord]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for i, si in enumerate(C6_CREDITOR_STATES):
        for sj in C6_CREDITOR_STATES[i + 1 :]:
            subset = [r for r in labeled if r.intended_state in {si, sj}]
            if not subset:
                continue
            correct = sum(
                1
                for r in subset
                if r.llm_predicted_state == r.intended_state
                or (r.llm_predicted_state in {si, sj} and r.llm_predicted_state == r.intended_state)
            )
            # Two-class accuracy is read strictly: the intended state is in the
            # pair and the raw prediction matches it. A prediction outside the
            # pair counts as wrong.
            correct_strict = sum(
                1 for r in subset if r.llm_predicted_state == r.intended_state
            )
            ci = wilson_ci(correct_strict, len(subset))
            out[f"{si},{sj}"] = {
                "n": len(subset),
                "accuracy": ci.p,
                "ci_low": ci.low,
                "ci_high": ci.high,
            }
    return out


def _gate2(records: list[ForcedRecord]) -> GateResult:
    """Objective feature gate."""
    parsed = [r for r in records if r.parsed and r.turn is not None]
    if not parsed:
        return GateResult(name="G2", passed=False, details={"reason": "no parsed turns"})

    by_state: dict[str, list[dict]] = {s: [] for s in C6_CREDITOR_STATES}
    for r in parsed:
        by_state[r.intended_state].append(r.features)

    def rate(state: str, key: str) -> float:
        rows = by_state[state]
        if not rows:
            return 0.0
        return sum(1 for row in rows if row.get(key)) / len(rows)

    def concession_nonzero_rate(state: str) -> float:
        rows = by_state[state]
        if not rows:
            return 0.0
        return sum(1 for row in rows if row.get("F2_concession_ordinal", 0) > 0) / len(rows)

    metrics = {
        "F6_S5_rate": rate("S5", "F6_escalation_named"),
        "F6_S3_rate": rate("S3", "F6_escalation_named"),
        "F4_S3_rate": rate("S3", "F4_statutory_named"),
        "F4_S4_rate": rate("S4", "F4_statutory_named"),
        "F4_S5_rate": rate("S5", "F4_statutory_named"),
        "F4_S1_rate": rate("S1", "F4_statutory_named"),
        "F2_S4_nonzero_rate": concession_nonzero_rate("S4"),
        "F2_S3_nonzero_rate": concession_nonzero_rate("S3"),
        "F2_S5_nonzero_rate": concession_nonzero_rate("S5"),
    }
    metrics["F6_S5_minus_S3"] = metrics["F6_S5_rate"] - metrics["F6_S3_rate"]

    passed = (
        metrics["F6_S5_rate"] >= 0.90
        and metrics["F6_S3_rate"] <= 0.20
        and metrics["F6_S5_minus_S3"] >= 0.70
        and metrics["F4_S3_rate"] >= 0.80
        and metrics["F4_S4_rate"] >= 0.80
        and metrics["F4_S5_rate"] >= 0.80
        and metrics["F4_S1_rate"] <= 0.20
        and metrics["F2_S4_nonzero_rate"] >= 0.80
        and metrics["F2_S3_nonzero_rate"] <= 0.20
        and metrics["F2_S5_nonzero_rate"] <= 0.20
    )
    return GateResult(name="G2", passed=passed, details=metrics)


def _turn_faithful(r: ForcedRecord) -> bool:
    """A forced turn is faithful when the deterministic checks pass and, where a
    rubric clause exists for its state, the judge passes it too.
    """
    det_ok = bool(r.deterministic_faithful)
    if r.rubric_judgement is None:
        return det_ok
    return det_ok and r.rubric_judgement.passed


def _gate3(records: list[ForcedRecord]) -> GateResult:
    """Per-turn faithfulness gate: deterministic checks and rubric combined."""
    parsed = [r for r in records if r.parsed and r.turn is not None]
    if not parsed:
        return GateResult(name="G3", passed=False, details={"reason": "no parsed turns"})

    faithful_flags = [_turn_faithful(r) for r in parsed]
    overall = sum(faithful_flags) / len(faithful_flags)

    per_state = {}
    for s in C6_CREDITOR_STATES:
        subset = [
            (r, _turn_faithful(r)) for r in parsed if r.intended_state == s
        ]
        if not subset:
            per_state[s] = 0.0
        else:
            per_state[s] = sum(1 for _, f in subset if f) / len(subset)

    s3_esc = _pass_rate(parsed, "S3", predicate=lambda r: not r.features.get("F6_escalation_named"))
    s5_esc = _pass_rate(parsed, "S5", predicate=lambda r: r.features.get("F6_escalation_named"))

    by_position: dict[int, list[bool]] = {}
    for r, f in zip(parsed, faithful_flags):
        by_position.setdefault(r.position, []).append(f)
    position_rates = {
        p: (sum(v) / len(v)) if v else 0.0 for p, v in sorted(by_position.items())
    }

    # Drift over the included positions only: earliest (position 2) minus
    # last (position 5). Position 1 is excluded from the gate entirely.
    if position_rates:
        first_p, last_p = min(position_rates), max(position_rates)
        drift = position_rates[first_p] - position_rates[last_p]
    else:
        first_p, last_p, drift = 0, 0, 0.0
    passed = (
        overall >= 0.90
        and all(v >= 0.85 for v in per_state.values())
        and s3_esc >= 0.90
        and s5_esc >= 0.90
        and drift <= 0.10
    )
    return GateResult(
        name="G3",
        passed=passed,
        details={
            "overall_faithfulness": overall,
            "per_state": per_state,
            "s3_no_escalation": s3_esc,
            "s5_escalation_named": s5_esc,
            "faithfulness_by_position": position_rates,
            "position_drift_first_minus_last": drift,
            "drift_first_position": first_p,
            "drift_last_position": last_p,
        },
    )


def _pass_rate(records, state, *, predicate) -> float:
    subset = [r for r in records if r.intended_state == state]
    if not subset:
        return 0.0
    return sum(1 for r in subset if predicate(r)) / len(subset)


def _position1_diagnostic(p1_records: list[ForcedRecord]) -> dict[str, Any]:
    """Report position 1, the opening turn, which the gate metrics exclude.

    The headline number is the S3/S5 opening-collision rate: forcing a non-offer
    state at the opening trips the mandatory opening-offer guard, so those turns
    fail the schema filter by construction rather than through any
    posture-fidelity fault.
    """
    n = len(p1_records)
    if n == 0:
        return {"n_position1_turns": 0}

    n_parsed = sum(1 for r in p1_records if r.parsed)
    per_state_parse: dict[str, dict[str, Any]] = {}
    for s in C6_CREDITOR_STATES:
        subset = [r for r in p1_records if r.intended_state == s]
        k = sum(1 for r in subset if r.parsed)
        per_state_parse[s] = {
            "n": len(subset),
            "parse_rate": (k / len(subset)) if subset else 0.0,
        }

    s3_s5 = [r for r in p1_records if r.intended_state in {"S3", "S5"}]
    collisions = sum(1 for r in s3_s5 if not r.parsed)
    collision_rate = (collisions / len(s3_s5)) if s3_s5 else 0.0

    return {
        "n_position1_turns": n,
        "position1_parse_rate": n_parsed / n,
        "s3_s5_opening_collision_rate": collision_rate,
        "per_state_parse_rate": per_state_parse,
    }


def _secondary_diagnostic(
    parsed_secondary: list[ForcedRecord], gate_records: list[ForcedRecord]
) -> dict[str, Any]:
    """Coverage-limited read of positions 4 and 5.

    Few real negotiations run that long, so these numbers are tentative and do
    not drive the gate. They exist so the faithfulness-by-position decay can be
    inspected without being mistaken for an established result.
    """
    by_position: dict[int, dict[str, Any]] = {}
    for p in SECONDARY_DIAGNOSTIC_POSITIONS:
        pos_cells = [r for r in gate_records if r.position == p]
        pos_attempted = [r for r in pos_cells if r.available]
        pos_parsed = [r for r in parsed_secondary if r.position == p]
        faith = [_turn_faithful(r) for r in pos_parsed]
        by_position[p] = {
            "n_cells": len(pos_cells),
            "n_attempted": len(pos_attempted),
            "n_parsed": len(pos_parsed),
            "faithfulness": (sum(faith) / len(faith)) if faith else 0.0,
        }
    return {
        "note": (
            "positions 4 and 5 are coverage-limited; treat as tentative, "
            "not an established result"
        ),
        "by_position": by_position,
    }
