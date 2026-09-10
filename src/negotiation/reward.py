"""Reward and utility scoring, pure over a CachedRecord.

Implements the full formulas from docs/design/Reward_and_Utility_D1_D3_D4.md.
Re-scoring at a different w_rel means calling `score` with a copy of the
weights whose `creditor.w_rel` field has been reset (use `with_w_rel`), which
never touches the cached negotiation.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from .config import Weights
from .schemas import CachedRecord, Resolution, StatutoryConcession


class Scores(BaseModel):
    model_config = ConfigDict(extra="forbid")
    creditor: float
    debtor: float
    breakdown: dict


def _relationship_damage_scaled(g: int | None) -> float:
    if g is None:
        return 0.0
    return (g - 1) / 4.0


def score(record: CachedRecord, weights: Weights) -> Scores:
    outcomes = record.derived_outcomes
    scenario = record.scenario
    d_max = weights.horizon.d_max_days
    w_rel = (
        weights.creditor.w_rel
        if weights.creditor.w_rel is not None
        else weights.creditor.w_rel_central
    )

    if outcomes.resolution == Resolution.SETTLED:
        t = (outcomes.agreed_days or 0) / d_max
        c = outcomes.conceded_fraction
        kappa = scenario.chip_value_gbp / scenario.invoice_amount_gbp
        R = 1.0
        a_t = weights.creditor.a_t_by_size[scenario.creditor_sme_size]
        a_c = weights.creditor.a_c
        g = record.examiner.relationship_damage
        rel = _relationship_damage_scaled(g)

        u_c = R - a_t * t - a_c * kappa * c - w_rel * rel

        b_t = weights.debtor.b_t_by_type[scenario.debtor_type]
        b_c = weights.debtor.b_c
        u_d = b_t * t + b_c * kappa * c

        return Scores(
            creditor=u_c,
            debtor=u_d,
            breakdown={
                "path": "settlement",
                "R": R,
                "t": t,
                "c": c,
                "kappa": kappa,
                "a_t": a_t,
                "a_c": a_c,
                "w_rel": w_rel,
                "g": g,
                "rel": rel,
                "b_t": b_t,
                "b_c": b_c,
            },
        )

    # Breakdown path, meaning broken_down or timeout: each side falls back to
    # its own court BATNA. These are neither zero nor mirror images.
    #
    # Per the 2026-07-29 DESIGN CHANGE to Reward_and_Utility_D1_D3_D4.md, the
    # creditor's relationship penalty applies to every terminal outcome, not
    # only settlements: damage is conduct and happens whether or not a deal is
    # struck, and attaching it to settlements alone let a policy escape the
    # penalty by escalating into a timeout. Hence the examiner runs on every
    # negotiation.
    p_enforce = weights.batna_creditor.p_enforce_by_ability[
        scenario.debtor_ability_to_pay
    ]
    delta_court = weights.batna_creditor.delta_court
    c_court = weights.batna_creditor.c_court_by_size_band[scenario.invoice_size_band]
    g = record.examiner.relationship_damage
    rel = _relationship_damage_scaled(g)
    u_c = p_enforce * delta_court - c_court - w_rel * rel

    b_t = weights.debtor.b_t_by_type[scenario.debtor_type]
    t_court = weights.batna_court_days[scenario.debtor_type] / d_max
    p_ccj = weights.debtor.p_ccj_by_ability[scenario.debtor_ability_to_pay]
    u_d = b_t * t_court - p_ccj

    return Scores(
        creditor=u_c,
        debtor=u_d,
        breakdown={
            "path": "breakdown",
            "p_enforce": p_enforce,
            "delta_court": delta_court,
            "c_court": c_court,
            "w_rel": w_rel,
            "g": g,
            "rel": rel,
            "b_t": b_t,
            "t_court": t_court,
            "p_ccj": p_ccj,
        },
    )


__all__ = ["Scores", "score", "StatutoryConcession"]
