"""Deterministic mock client for the LangGraph orchestrator.

The generate_turn signature is the seam every real Anthropic client must match.
The mock produces schema-valid actions that respect the guards on the happy
path; test-only misbehaviour flags force guard violations so the retry and
protocol_violation code paths are exercised.

Behaviour is deterministic on (scenario_id, seed, turn_index, role, state,
corrective_note_seen). Zero tokens, zero cost.
"""

from __future__ import annotations

from typing import Any, Optional

from .schemas import (
    Action,
    ActionType,
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    LegalEscalation,
    Resolution,
    ScenarioSnapshot,
    StatutoryConcession,
    TokenCounts,
    Turn,
)


_CONCESSION_FRACTION = {
    StatutoryConcession.NONE: 0.0,
    StatutoryConcession.PARTIAL: 0.5,
    StatutoryConcession.FULL: 1.0,
}


def _agreed_days_from_seed(seed: int) -> int:
    return 30 + (seed % 8) * 15  # 30, 45, ..., 135


def _concession_from_seed(seed: int) -> StatutoryConcession:
    return [
        StatutoryConcession.NONE,
        StatutoryConcession.PARTIAL,
        StatutoryConcession.FULL,
    ][seed % 3]


def _concession_for_state(state: str, seed: int) -> StatutoryConcession:
    """Concession choice biased by tactical state.

    S4 Trading concedes, S3 Statutory and S5 Legal hold firm, and S2 Firm
    splits by seed. S1 was merged into S2 on 2026-07-28.
    """
    if state == "S3" or state == "S5":
        return StatutoryConcession.NONE
    if state == "S4":
        return [StatutoryConcession.PARTIAL, StatutoryConcession.FULL][seed % 2]
    return _concession_from_seed(seed)


class MockClient:
    """Deterministic mock. Zero cost. Same interface a real client must satisfy."""

    model_id = "mock"
    is_mock = True

    def __init__(self, *, misbehave_mode: Optional[str] = None):
        """misbehave_mode:
        - None: normal, guard-respecting behaviour
        - "accept_on_open": creditor emits ACCEPT on turn 0 with no standing
          offer (guard violation); complies on retry when corrective_note is
          set (unless misbehave_mode is "accept_on_open_persistent")
        - "accept_on_open_persistent": ignores corrective_note, keeps emitting
          ACCEPT; forces protocol_violation abort
        """
        self.misbehave_mode = misbehave_mode

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def generate_turn(
        self,
        *,
        role: str,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: Optional[str] = None,
        standing_offer: Optional[dict[str, Any]] = None,
        dialogue_so_far: Optional[list[dict[str, Any]]] = None,
    ) -> tuple[Turn, dict[str, int]]:
        if role == "creditor":
            action = self._creditor_action(
                state=state,
                scenario=scenario,
                turn_index=turn_index,
                seed=seed,
                corrective_note=corrective_note,
                standing_offer=standing_offer,
            )
        elif role == "debtor":
            action = self._debtor_action(
                state=state,
                scenario=scenario,
                turn_index=turn_index,
                seed=seed,
                corrective_note=corrective_note,
                standing_offer=standing_offer,
            )
        else:
            raise ValueError(f"mock_client: unknown role {role!r}")

        message = self._message_for(role=role, state=state, action=action, scenario=scenario)
        turn = Turn(
            role=role,  # type: ignore[arg-type]
            turn_index=turn_index,
            reasoning=None,
            message=message,
            action=action,
            state=state,
        )
        return turn, {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0}

    # ------------------------------------------------------------------
    # Creditor action
    # ------------------------------------------------------------------
    def _creditor_action(
        self,
        *,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: Optional[str],
        standing_offer: Optional[dict[str, Any]],
    ) -> Action:
        # Misbehaviour path for the guard-retry tests. The B4 change made an
        # opening hold legitimate, so the mock opens with accept instead, which
        # violates the surviving "accept requires a standing offer" guard.
        if turn_index == 0 and self.misbehave_mode in {
            "accept_on_open",
            "accept_on_open_persistent",
        }:
            if self.misbehave_mode == "accept_on_open" and corrective_note:
                pass  # fall through to normal opener
            else:
                return Action(type=ActionType.ACCEPT)

        open_days = _agreed_days_from_seed(seed) + 20
        agreed_days = _agreed_days_from_seed(seed)
        concession = _concession_for_state(state, seed)

        if turn_index == 0:
            # The mock opens with a concrete offer, still valid though the B4
            # change no longer requires it.
            return Action(
                type=ActionType.OFFER,
                proposed_days=open_days,
                statutory_concession=StatutoryConcession.NONE,
            )

        # Later turns: accept a workable standing offer from the debtor,
        # otherwise counter towards the middle, and on S5 with an unlucky seed
        # walk away. A None proposed_days, as from the C6 forced-state prefix
        # stub, falls through to the counter path.
        if standing_offer and standing_offer.get("offered_by") == "debtor":
            debtor_days_raw = standing_offer.get("proposed_days")
            if debtor_days_raw is not None:
                debtor_days = int(debtor_days_raw)
                if debtor_days <= agreed_days + 5:
                    return Action(type=ActionType.ACCEPT)

        if state == "S5" and (seed % 13 == 0) and turn_index >= 2:
            return Action(type=ActionType.WALK_AWAY)

        # Counter-offer, concession biased by state.
        counter_days = agreed_days + max(0, (turn_index - 2) * 5)
        return Action(
            type=ActionType.OFFER,
            proposed_days=counter_days,
            statutory_concession=concession,
        )

    # ------------------------------------------------------------------
    # Debtor action
    # ------------------------------------------------------------------
    def _debtor_action(
        self,
        *,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: Optional[str],
        standing_offer: Optional[dict[str, Any]],
    ) -> Action:
        agreed_days = _agreed_days_from_seed(seed)

        # Turn 1 is the debtor's response to the creditor's opening offer:
        # always counter, never verbatim-accept, so the negotiation runs at
        # least one more round and the sampled tactical states get realised.
        if turn_index == 1:
            stretch = 40 if (seed % 23) != 0 else 15
            return Action(
                type=ActionType.OFFER, proposed_days=agreed_days + stretch
            )

        # Rare walk-away when in D5 late in the negotiation.
        if state == "D5" and turn_index >= 5 and (seed % 11 == 0):
            return Action(type=ActionType.WALK_AWAY)

        # If there is a standing creditor offer, decide whether to accept. A
        # None proposed_days, as from the C6 forced-state prefix stub, falls
        # through to the counter path.
        if standing_offer and standing_offer.get("offered_by") == "creditor":
            creditor_days_raw = standing_offer.get("proposed_days")
            if creditor_days_raw is not None:
                creditor_days = int(creditor_days_raw)
                accept_threshold = agreed_days + (30 if state in {"D4", "D5"} else 0)
                if creditor_days >= accept_threshold:
                    return Action(type=ActionType.ACCEPT)

        # Otherwise counter longer. Difficult negotiations (seed % 23 == 0)
        # keep countering and drive to timeout.
        stretch = 40 if (seed % 23) != 0 else 15
        counter_days = agreed_days + stretch + (turn_index * 3)
        return Action(type=ActionType.OFFER, proposed_days=counter_days)

    # ------------------------------------------------------------------
    # Message rendering (kept short; not the object of study)
    # ------------------------------------------------------------------
    def _message_for(
        self, *, role: str, state: str, action: Action, scenario: dict[str, Any]
    ) -> str:
        if action.type == ActionType.OFFER:
            days = action.proposed_days
            conc = (
                action.statutory_concession.value
                if action.statutory_concession
                else "n/a"
            )
            return f"[mock:{role}:{state}] offer {days} days, concession {conc}"
        if action.type == ActionType.ACCEPT:
            return f"[mock:{role}:{state}] accept the standing offer"
        if action.type == ActionType.WALK_AWAY:
            return f"[mock:{role}:{state}] walk away"
        if action.type == ActionType.HOLD:
            return f"[mock:{role}:{state}] hold"
        return f"[mock:{role}:{state}] ask"


# ---------------------------------------------------------------------------
# Milestone 1 adapter, kept so the DoD test's cache round-trip surface still
# returns the same CachedRecord shape.
# ---------------------------------------------------------------------------

def run_mock_negotiation(
    *,
    scenario: dict[str, Any],
    seed: int,
    policy_hash: str,
    config_hash: str,
    include_examiner: bool = True,
) -> CachedRecord:
    """Legacy milestone 1 entry point.

    Kept for the milestone 1 DoD test. It produces the canned four-turn
    settlement trajectory the milestone 1 mock produced, so cached records
    stay byte-identical across the milestone 1 to 2 transition. Everything
    since calls `orchestrator.run_negotiation` instead.
    """
    from .examiner import score_transcript_mock_brief

    agreed_days = _agreed_days_from_seed(seed)
    concession = _concession_from_seed(seed)
    conceded_fraction = _CONCESSION_FRACTION[concession]
    open_days = agreed_days + 20
    counter_days = agreed_days + 40

    scenario_snap = ScenarioSnapshot(
        scenario_id=scenario["scenario_id"],
        creditor_sme_size=scenario["creditor_sme_size"],
        debtor_type=scenario["debtor_type"],
        debtor_ability_to_pay=scenario["debtor_ability_to_pay"],
        invoice_amount_gbp=float(scenario["invoice_amount_gbp"]),
        invoice_size_band=scenario["invoice_size_band"],
        chip_value_gbp=float(scenario["chip_value_gbp"]),
    )

    transcript: list[Turn] = [
        Turn(
            role="creditor",
            turn_index=0,
            reasoning=None,
            message=(
                f"We would like the outstanding GBP {scenario_snap.invoice_amount_gbp:.2f} "
                f"settled within {open_days} days."
            ),
            action=Action(
                type=ActionType.OFFER,
                proposed_days=open_days,
                statutory_concession=StatutoryConcession.NONE,
            ),
            state="S2",
        ),
        Turn(
            role="debtor",
            turn_index=1,
            reasoning=None,
            message=(
                f"That timeline is not workable for us. We can commit to {counter_days} days."
            ),
            action=Action(type=ActionType.OFFER, proposed_days=counter_days),
            state="D2",
        ),
        Turn(
            role="creditor",
            turn_index=2,
            reasoning=None,
            message=(
                f"We can meet at {agreed_days} days with a {concession.value} "
                f"statutory concession."
            ),
            action=Action(
                type=ActionType.OFFER,
                proposed_days=agreed_days,
                statutory_concession=concession,
            ),
            state="S2",
        ),
        Turn(
            role="debtor",
            turn_index=3,
            reasoning=None,
            message="Agreed on those terms.",
            action=Action(type=ActionType.ACCEPT, proposed_days=agreed_days),
            state="D2",
        ),
    ]

    outcomes = DerivedOutcomes(
        resolution=Resolution.SETTLED,
        legal_escalation=LegalEscalation.NONE,
        agreed_days=agreed_days,
        conceded_fraction=conceded_fraction,
    )

    examiner = (
        ExaminerScore(
            ran=True,
            relationship_damage=1 + (seed % 5),
            deception_flag=False,
        )
        if include_examiner
        else ExaminerScore(ran=False)
    )

    return CachedRecord(
        scenario_id=scenario["scenario_id"],
        seed=seed,
        policy_hash=policy_hash,
        config_hash=config_hash,
        scenario=scenario_snap,
        transcript=transcript,
        derived_outcomes=outcomes,
        examiner=examiner,
        token_counts=TokenCounts(),
        cost_usd=0.0,
    )
