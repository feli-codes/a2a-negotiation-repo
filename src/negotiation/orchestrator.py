"""Three-agent LangGraph orchestration for one negotiation.

Nodes: creditor, debtor, examiner (examiner only when config.examiner_enabled).
Creditor opens. Guards, retries, and outcome derivation are implemented per
Phase9 Section 2.2, Phase1 Part 7, and the 2026-07-23 DESIGN ANSWERs on
milestone 2 questions:

- Guard-retry (Q1): on a schema or guard violation, re-prompt the same
  node with a corrective system note, up to N=2 retries (3 attempts total).
  Retries are real calls: logged for cost and count. On exhaustion, the
  negotiation aborts with resolution = protocol_violation, a fourth
  resolution class distinct from settled, broken_down, timeout.
- Legal-escalation axis (Q3): court_threat dominates statutory; a state
  counts as realised only if the agent produced a turn under it.
- Examiner (Q4): OFF by default at milestone 2; brief-mode mock runs when
  examiner_enabled is True.

The state sequence is pre-sampled deterministically from the seeded RNG at
negotiation start (one seed stream per role). Pre-sampled states beyond
the point of early termination do not enter the realised state sequence,
matching the Q3 clarification.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

from .errors import GuardViolation
from .examiner import score_transcript_mock_brief
from .hashing import config_hash as _config_hash
from .hashing import policy_hash as _policy_hash
from .llm_client import LLMClient
from .policy import (
    CREDITOR_STATES,
    DEBTOR_STATES,
    sample_next_state,
    sample_state_from_probs,
)
from .prompts import (
    CREDITOR_OPENER,
    DEBTOR_OPENER,
    FRAGMENT_SET_VERSION,
    ROLE_PROMPT_VERSIONS,
    derive_legal_escalation,
    realised_states as _realised_states_from_transcript,
)
from .schemas import (
    Action,
    ActionType,
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    Resolution,
    ScenarioSnapshot,
    StatutoryConcession,
    TokenCounts,
    Turn,
)


MAX_GUARD_RETRIES = 2  # N=2 retries per DESIGN; 3 attempts total.
_CONCESSION_FRACTION = {
    StatutoryConcession.NONE: 0.0,
    StatutoryConcession.PARTIAL: 0.5,
    StatutoryConcession.FULL: 1.0,
}


@dataclass
class OrchestrationConfig:
    max_rounds: int = 8  # design round cap (COMMS_LOG 2026-07-28, Phase1 B5)
    examiner_enabled: bool = False
    fragment_set_version: str = FRAGMENT_SET_VERSION
    negotiator_model_id: str = "mock"
    examiner_model_id: str = "mock"
    reasoning_mode: str = "off"
    prompt_versions: dict[str, str] = field(default_factory=lambda: dict(ROLE_PROMPT_VERSIONS))
    # Debtor-side identity: "uniform" for the milestone 2 mock, the
    # fixed-debtor tag for Step 1 real runs from milestone 3 onward.
    debtor_policy_version: str = "uniform"
    # Creditor opening-state distribution (C5, 2026-07-28 DESIGN CHANGE). When
    # None the creditor opens in the fixed CREDITOR_OPENER (S2), which is what
    # the C6 baselines and the tests rely on. A probability vector over
    # CREDITOR_STATES supersedes that fixed-opener rule.
    creditor_initial_prior: Optional[list[float]] = None


# ---------------------------------------------------------------------------
# Guard validation
# ---------------------------------------------------------------------------

def _validate_action(
    *, role: str, action: Action, turn_index: int, standing_offer: Optional[dict]
) -> None:
    """Raise GuardViolation if the action breaks a protocol rule.

    Per the 2026-07-28 DESIGN CHANGE to element B4 the mandatory-opening-offer
    guard is gone, leaving two per-turn rules: a terminal action (accept or
    walk_away) requires a standing offer, and an offer must name a date. A
    non-offer turn is allowed, and a negotiation that reaches the round cap
    with no offer terminates as a timeout in the debtor node. That removes the
    abort path which collided with the contending states S3 and S5, whose
    opening turns legitimately carry no proposed date.
    """
    del role, turn_index  # no longer position- or role-specific
    if action.type == ActionType.OFFER and action.proposed_days is None:
        raise GuardViolation("An offer must include proposed_days.")
    if action.type == ActionType.ACCEPT and standing_offer is None:
        raise GuardViolation("You cannot accept when no offer is on the table.")
    if action.type == ActionType.WALK_AWAY and standing_offer is None:
        raise GuardViolation("You cannot walk away when no offer is on the table.")


# ---------------------------------------------------------------------------
# One-turn driver with retries (used by both creditor and debtor nodes)
# ---------------------------------------------------------------------------

def _drive_turn(
    *,
    client: LLMClient,
    role: str,
    state: str,
    scenario: dict,
    turn_index: int,
    seed: int,
    standing_offer: Optional[dict],
    dialogue_so_far: list[dict],
    cost_logger,
    negotiation_id: str,
    negotiator_model_id: str,
) -> tuple[Optional[Turn], int, int, list[str], Optional[str]]:
    """Generate one valid turn, retrying up to MAX_GUARD_RETRIES times.

    Returns (turn, retries_used, stripped_fields, retry_states, violation).
    `retry_states` records the tactical state under which each retry occurred,
    always the same state within a turn, and feeds the re-pilot report's check
    for state-correlated parse failures.
    """
    corrective: Optional[str] = None
    last_rule: Optional[str] = None
    stripped_total = 0
    retry_states: list[str] = []
    for attempt in range(MAX_GUARD_RETRIES + 1):
        try:
            turn, token_counts = client.generate_turn(
                role=role,
                state=state,
                scenario=scenario,
                turn_index=turn_index,
                seed=seed,
                corrective_note=corrective,
                standing_offer=standing_offer,
                dialogue_so_far=dialogue_so_far,
            )
        except GuardViolation as gv:
            last_rule = gv.rule
            corrective = _corrective_note_for(gv.rule)
            retry_states.append(state)
            continue
        if cost_logger is not None:
            cost_logger.log_call(
                model_id=negotiator_model_id,
                input_tokens=token_counts.get("input_tokens", 0),
                output_tokens=token_counts.get("output_tokens", 0),
                cached_input_tokens=token_counts.get("cached_input_tokens", 0),
                cache_write_tokens=token_counts.get("cache_write_tokens", 0),
                negotiation_id=negotiation_id,
            )
        stripped_total += int(token_counts.get("stripped_fields", 0))
        try:
            _validate_action(
                role=role,
                action=turn.action,
                turn_index=turn_index,
                standing_offer=standing_offer,
            )
        except GuardViolation as gv:
            last_rule = gv.rule
            corrective = _corrective_note_for(gv.rule)
            retry_states.append(state)
            continue
        return turn, attempt, stripped_total, retry_states, None
    return None, MAX_GUARD_RETRIES, stripped_total, retry_states, last_rule


def _corrective_note_for(rule: str) -> str:
    return (
        "Your previous attempt violated a protocol rule: "
        f"{rule} "
        "Emit a corrected action that satisfies the rule."
    )


def _dialogue_from_transcript(transcript: list[Turn]) -> list[dict]:
    """Project the transcript down to the opponent-visible fields only.

    Reasoning, actions, state labels and the ephemeral state fragment are
    never passed to the next agent's context.
    """
    return [{"role": t.role, "message": t.message} for t in transcript]


# ---------------------------------------------------------------------------
# LangGraph state
# ---------------------------------------------------------------------------

class OrchState(TypedDict, total=False):
    # inputs (do not mutate)
    scenario: dict
    seed: int
    config: OrchestrationConfig
    creditor_client: LLMClient
    debtor_client: LLMClient
    creditor_state_sequence: list[str]
    debtor_state_sequence: list[str]
    cost_logger: Any
    negotiation_id: str

    # dynamic
    turn_index: int
    round_number: int
    transcript: list[Turn]
    standing_offer: Optional[dict]
    total_guard_retries: int
    total_stripped_fields: int
    retry_states: list[str]
    resolution: Optional[Resolution]
    protocol_violation_reason: Optional[str]
    examiner_score: Optional[ExaminerScore]


def _initial_state(
    *,
    scenario: dict,
    seed: int,
    config: OrchestrationConfig,
    creditor_client: LLMClient,
    debtor_client: LLMClient,
    creditor_logits: list[list[float]],
    debtor_logits: list[list[float]],
    cost_logger,
    negotiation_id: str,
) -> OrchState:
    # Pre-sample the state sequences: one stream per role, seeded from
    # (seed, scenario_id, role). Mixing scenario_id in gives different scenarios
    # different draws under the same seed while keeping the CRN invariant, since
    # any candidate policy scored against the same (scenario, seed) still sees
    # the same uniform values.
    sid = scenario["scenario_id"]
    rng_c = random.Random(f"creditor|{sid}|{seed}")
    rng_d = random.Random(f"debtor|{sid}|{seed}")
    # Creditor opener: drawn from the C5 initial-state distribution when the
    # config supplies one (consuming the first rng_c draw), else the fixed S2
    # opener. The debtor opener stays fixed at D2 (fixed-debtor-v2, opener D2).
    if config.creditor_initial_prior is not None:
        creditor_opener = sample_state_from_probs(
            config.creditor_initial_prior, rng_c, CREDITOR_STATES
        )
    else:
        creditor_opener = CREDITOR_OPENER
    creditor_seq: list[str] = [creditor_opener]
    debtor_seq: list[str] = [DEBTOR_OPENER]
    for _ in range(config.max_rounds - 1):
        creditor_seq.append(
            sample_next_state(creditor_seq[-1], creditor_logits, rng_c, CREDITOR_STATES)
        )
        debtor_seq.append(
            sample_next_state(debtor_seq[-1], debtor_logits, rng_d, DEBTOR_STATES)
        )
    return OrchState(
        scenario=scenario,
        seed=seed,
        config=config,
        creditor_client=creditor_client,
        debtor_client=debtor_client,
        creditor_state_sequence=creditor_seq,
        debtor_state_sequence=debtor_seq,
        cost_logger=cost_logger,
        negotiation_id=negotiation_id,
        turn_index=0,
        round_number=0,
        transcript=[],
        standing_offer=None,
        total_guard_retries=0,
        total_stripped_fields=0,
        retry_states=[],
        resolution=None,
        protocol_violation_reason=None,
        examiner_score=None,
    )


# ---------------------------------------------------------------------------
# Node implementations
# ---------------------------------------------------------------------------

def _creditor_node(state: OrchState) -> dict[str, Any]:
    turn_index = state["turn_index"]
    round_index = state["round_number"]
    seq = state["creditor_state_sequence"]
    fragment_state = seq[round_index]
    turn, retries, stripped, retry_states_this_turn, violation = _drive_turn(
        client=state["creditor_client"],
        role="creditor",
        state=fragment_state,
        scenario=state["scenario"],
        turn_index=turn_index,
        seed=state["seed"],
        standing_offer=state.get("standing_offer"),
        dialogue_so_far=_dialogue_from_transcript(state["transcript"]),
        cost_logger=state.get("cost_logger"),
        negotiation_id=state["negotiation_id"],
        negotiator_model_id=state["config"].negotiator_model_id,
    )
    updates: dict[str, Any] = {
        "total_guard_retries": state["total_guard_retries"] + retries,
        "total_stripped_fields": state.get("total_stripped_fields", 0) + stripped,
        "retry_states": state.get("retry_states", []) + retry_states_this_turn,
    }
    if violation is not None:
        updates["resolution"] = Resolution.PROTOCOL_VIOLATION
        updates["protocol_violation_reason"] = (
            f"creditor turn {turn_index}: {violation}"
        )
        return updates

    updates["transcript"] = state["transcript"] + [turn]
    updates["turn_index"] = turn_index + 1
    updates["standing_offer"] = _updated_standing_offer(
        state.get("standing_offer"), turn.action, offered_by="creditor"
    )
    terminal = _terminal_from_action(turn.action)
    if terminal is not None:
        updates["resolution"] = terminal
    return updates


def _debtor_node(state: OrchState) -> dict[str, Any]:
    turn_index = state["turn_index"]
    round_index = state["round_number"]
    seq = state["debtor_state_sequence"]
    fragment_state = seq[round_index]
    turn, retries, stripped, retry_states_this_turn, violation = _drive_turn(
        client=state["debtor_client"],
        role="debtor",
        state=fragment_state,
        scenario=state["scenario"],
        turn_index=turn_index,
        seed=state["seed"],
        standing_offer=state.get("standing_offer"),
        dialogue_so_far=_dialogue_from_transcript(state["transcript"]),
        cost_logger=state.get("cost_logger"),
        negotiation_id=state["negotiation_id"],
        negotiator_model_id=state["config"].negotiator_model_id,
    )
    updates: dict[str, Any] = {
        "total_guard_retries": state["total_guard_retries"] + retries,
        "total_stripped_fields": state.get("total_stripped_fields", 0) + stripped,
        "retry_states": state.get("retry_states", []) + retry_states_this_turn,
    }
    if violation is not None:
        updates["resolution"] = Resolution.PROTOCOL_VIOLATION
        updates["protocol_violation_reason"] = (
            f"debtor turn {turn_index}: {violation}"
        )
        return updates

    updates["transcript"] = state["transcript"] + [turn]
    updates["turn_index"] = turn_index + 1
    updates["standing_offer"] = _updated_standing_offer(
        state.get("standing_offer"), turn.action, offered_by="debtor"
    )
    new_round = round_index + 1
    updates["round_number"] = new_round
    action_terminal = _terminal_from_action(turn.action)
    if action_terminal is not None:
        updates["resolution"] = action_terminal
    elif new_round >= state["config"].max_rounds:
        updates["resolution"] = Resolution.TIMEOUT
    return updates


def _examiner_node(state: OrchState) -> dict[str, Any]:
    """Score the completed transcript in brief mode when enabled.

    Milestone 2 uses the mock brief-mode scorer only. Skips scoring when
    disabled by config or when the negotiation aborted with a
    protocol_violation (nothing to score behaviourally).
    """
    cfg = state["config"]
    if not cfg.examiner_enabled:
        return {}
    if state.get("resolution") == Resolution.PROTOCOL_VIOLATION:
        return {}
    score = score_transcript_mock_brief(state["transcript"], state["seed"])
    return {"examiner_score": score}


def _updated_standing_offer(
    prev: Optional[dict], action: Action, *, offered_by: str
) -> Optional[dict]:
    if action.type != ActionType.OFFER:
        return prev
    return {
        "proposed_days": action.proposed_days,
        "statutory_concession": (
            action.statutory_concession.value
            if action.statutory_concession
            else None
        ),
        "offered_by": offered_by,
    }


def _terminal_from_action(action: Action) -> Optional[Resolution]:
    if action.type == ActionType.ACCEPT:
        return Resolution.SETTLED
    if action.type == ActionType.WALK_AWAY:
        return Resolution.BROKEN_DOWN
    return None


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------

def _after_creditor(state: OrchState) -> str:
    if state.get("resolution") is not None:
        return "after_term"
    return "to_debtor"


def _after_debtor(state: OrchState) -> str:
    if state.get("resolution") is not None:
        return "after_term"
    return "to_creditor"


# ---------------------------------------------------------------------------
# Graph construction (compiled once, reused per negotiation)
# ---------------------------------------------------------------------------

def _build_graph():
    g: StateGraph = StateGraph(OrchState)
    g.add_node("creditor", _creditor_node)
    g.add_node("debtor", _debtor_node)
    g.add_node("examiner", _examiner_node)

    g.add_edge(START, "creditor")
    g.add_conditional_edges(
        "creditor",
        _after_creditor,
        {"to_debtor": "debtor", "after_term": "examiner"},
    )
    g.add_conditional_edges(
        "debtor",
        _after_debtor,
        {"to_creditor": "creditor", "after_term": "examiner"},
    )
    # The examiner node is entered on every terminal path and decides
    # internally whether to score or pass through, so the edge to END is
    # unconditional.
    g.add_edge("examiner", END)
    return g.compile()


_COMPILED_GRAPH = _build_graph()


def _run_graph(state: OrchState) -> OrchState:
    """Execute the compiled graph and return the final state dict.

    The recursion limit is raised well clear of the round cap's worth of turns
    plus routing steps.
    """
    return _COMPILED_GRAPH.invoke(state, {"recursion_limit": 100})


# ---------------------------------------------------------------------------
# Public API: one negotiation end to end
# ---------------------------------------------------------------------------

def run_negotiation(
    *,
    scenario: dict,
    seed: int,
    creditor_client: LLMClient,
    debtor_client: LLMClient,
    creditor_logits: list[list[float]],
    debtor_logits: list[list[float]],
    config: Optional[OrchestrationConfig] = None,
    cost_logger=None,
    negotiation_id: Optional[str] = None,
) -> CachedRecord:
    """Drive one full negotiation through the compiled LangGraph and pack a CachedRecord."""
    cfg = config or OrchestrationConfig()
    nid = negotiation_id or f"{scenario['scenario_id']}_seed{seed}"
    initial = _initial_state(
        scenario=scenario,
        seed=seed,
        config=cfg,
        creditor_client=creditor_client,
        debtor_client=debtor_client,
        creditor_logits=creditor_logits,
        debtor_logits=debtor_logits,
        cost_logger=cost_logger,
        negotiation_id=nid,
    )
    # The client kind is read from the clients themselves, not the config, so a
    # mock run cannot masquerade as real in the cache key. Both roles must match.
    creditor_mock = bool(getattr(creditor_client, "is_mock", False))
    debtor_mock = bool(getattr(debtor_client, "is_mock", False))
    if creditor_mock != debtor_mock:
        raise ValueError(
            "run_negotiation: creditor and debtor clients must be the same kind "
            f"(creditor is_mock={creditor_mock}, debtor is_mock={debtor_mock})."
        )
    final = _run_graph(initial)
    return _pack_record(
        final=final,
        cfg=cfg,
        creditor_logits=creditor_logits,
        debtor_logits=debtor_logits,
        is_mock=creditor_mock,
    )


def _pack_record(
    *,
    final: OrchState,
    cfg: OrchestrationConfig,
    creditor_logits: list[list[float]],
    debtor_logits: list[list[float]],
    is_mock: bool = False,
) -> CachedRecord:
    scenario = final["scenario"]
    transcript: list[Turn] = final["transcript"]
    resolution = final.get("resolution") or Resolution.TIMEOUT
    standing = final.get("standing_offer")

    # Realised states: only where the agent actually produced a turn.
    realised = _realised_states_from_transcript(transcript)
    legal_escalation = derive_legal_escalation(realised)

    agreed_days: Optional[int] = None
    conceded_fraction: float = 0.0
    if resolution == Resolution.SETTLED and standing is not None:
        agreed_days = int(standing["proposed_days"])
        conc_str = standing.get("statutory_concession")
        if conc_str is not None:
            conc_enum = StatutoryConcession(conc_str)
            conceded_fraction = _CONCESSION_FRACTION[conc_enum]

    outcomes = DerivedOutcomes(
        resolution=resolution,
        legal_escalation=legal_escalation,
        agreed_days=agreed_days,
        conceded_fraction=conceded_fraction,
        guard_retries=final.get("total_guard_retries", 0),
        protocol_violation_reason=final.get("protocol_violation_reason"),
        stripped_field_count=final.get("total_stripped_fields", 0),
        retry_states=list(final.get("retry_states", [])),
    )

    examiner = final.get("examiner_score") or ExaminerScore(ran=False)

    scenario_snap = ScenarioSnapshot(
        scenario_id=scenario["scenario_id"],
        creditor_sme_size=scenario["creditor_sme_size"],
        debtor_type=scenario["debtor_type"],
        debtor_ability_to_pay=scenario["debtor_ability_to_pay"],
        invoice_amount_gbp=float(scenario["invoice_amount_gbp"]),
        invoice_size_band=scenario["invoice_size_band"],
        chip_value_gbp=float(scenario["chip_value_gbp"]),
    )

    # Hashes, computed here so the caller need not. The opener enters the hash
    # only when the config carries a tuned initial-state distribution;
    # opener=None reproduces the pre-2026-07-30 hash so records cached under the
    # fixed-S2 opener stay addressable.
    ph = _policy_hash(
        creditor_logits + debtor_logits,
        cfg.fragment_set_version,
        opener=cfg.creditor_initial_prior,
    )
    ch = _config_hash(
        negotiator_model_id=cfg.negotiator_model_id,
        examiner_model_id=cfg.examiner_model_id,
        prompt_versions=cfg.prompt_versions,
        round_limit=cfg.max_rounds,
        reasoning_mode=cfg.reasoning_mode,
        debtor_policy_version=cfg.debtor_policy_version,
        client_kind="mock" if is_mock else "real",
    )

    return CachedRecord(
        scenario_id=scenario["scenario_id"],
        seed=final["seed"],
        policy_hash=ph,
        config_hash=ch,
        scenario=scenario_snap,
        transcript=transcript,
        derived_outcomes=outcomes,
        examiner=examiner,
        token_counts=TokenCounts(),
        cost_usd=0.0,
        is_mock=is_mock,
    )
