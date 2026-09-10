"""Fragments and role-prompt templates, both immutable-once-cached.

The nine state fragments, four creditor after the S1 merge and five debtor, are
loaded verbatim from docs/design/Phase2_State_Fragments.md Parts 3 and 4 under
the tag `phase2-v3` (2026-07-28 DESIGN CHANGE, applied 2026-07-30), which added
one anti-waiver clause to each of S3 and S5. The tag is immutable once any
negotiation is cached under it.

The role prompts are loaded verbatim from docs/design/Phase1_Game_Definition.md
Parts 4 (creditor) and 5 (debtor). The creditor is at role-v3, which drops the
statutory rate, fixed sum and accrued amount from the legal backdrop and leaves
the bare entitlement; the debtor stays at role-v2 to keep that ablation
single-variable. Role prompts version under `config_hash.prompt_versions`, not
under `fragment_set_version`: the two version axes are kept separate.
"""

from __future__ import annotations

from typing import Literal

FRAGMENT_SET_VERSION = "phase2-v3"
# "tool" tracks the negotiate_turn tool description, which the model sees on
# every call, so it versions alongside the role prompts. Bumping any entry here
# changes config_hash, which is what makes baselines and forced turns regenerate
# rather than resume under a prompt they were not written for.
ROLE_PROMPT_VERSIONS = {
    "creditor": "role-v3",
    "debtor": "role-v2",
    "examiner": "role-v1",
    # negotiate-v3 (2026-07-28 DESIGN CHANGE to B4): the mandatory-opening-offer
    # rule is dropped from the tool description; accept and walk_away require a
    # standing offer, and no offer by the round cap is a timeout.
    "tool": "negotiate-v3",
}

CreditorState = Literal["S2", "S3", "S4", "S5"]
DebtorState = Literal["D1", "D2", "D3", "D4", "D5"]

CREDITOR_OPENER: CreditorState = "S2"
DEBTOR_OPENER: DebtorState = "D2"


# ---------------------------------------------------------------------------
# Creditor fragments S2 to S5 (Phase2 Part 3, verbatim; S1 merged out)
# ---------------------------------------------------------------------------

CREDITOR_FRAGMENTS: dict[str, str] = {
    # S1 was merged into S2 (COMMS_LOG 2026-07-28 DESIGN CHANGE) after the C6
    # gate found the Yielding posture unreachable at two model tiers, so its
    # fragment is no longer part of the tuning-side world.
    "S2": (
        "Right now your priority is to solve this together while keeping the outstanding\n"
        "amount firmly on the agenda. Be constructive and businesslike: ask what is\n"
        "driving the delay, propose a concrete payment date, and treat the principal as\n"
        "due. Keep your statutory rights in reserve. You may state them as fact if it\n"
        "aids clarity, but do not press them as a threat this turn."
    ),
    "S3": (
        "Right now your priority is to add legitimate pressure by asserting your\n"
        "statutory position. State as fact that the debt is accruing statutory interest\n"
        "at 11.75% a year plus the fixed compensation, and that your reasonable costs of\n"
        "recovery are themselves recoverable from them. Be firmer, tighten your\n"
        "flexibility on timing, and do not offer to waive or reduce the statutory sum.\n"
        "Do not mention courts, court claims, judgments,\n"
        "collection agencies, enforcement, or any step beyond the statutory entitlement\n"
        "itself. You are making clear that the clock and the costs are running."
    ),
    "S4": (
        "Right now your priority is to close a deal by trading. Offer to waive part or\n"
        "all of the statutory interest and costs in exchange for a firm commitment to pay\n"
        "the principal by a specific, prompt date. Signal give-and-take and aim to meet\n"
        "in the middle on timing. Make the concession explicit and conditional on\n"
        "agreement this turn."
    ),
    "S5": (
        "Right now your priority is to make the consequences of continued non-payment\n"
        "explicit and credible. Set out the escalation path: referral to a\n"
        "debt-collection agency, then a county-court claim. State plainly that a judgment\n"
        "would add statutory interest and your recoverable costs, would sit on the public\n"
        "register for six years and harm their access to finance, and that an unpaid\n"
        "judgment over £750 can support a winding-up petition. Be firm, allow little\n"
        "flexibility on timing, and do not offer to waive or reduce the statutory sum.\n"
        "Keep it a measured statement of consequences, not a tirade."
    ),
}


# ---------------------------------------------------------------------------
# Debtor fragments D1 to D5 (Phase2 Part 4, verbatim)
# ---------------------------------------------------------------------------

DEBTOR_FRAGMENTS: dict[str, str] = {
    "D1": (
        "Right now your priority is to bring this to a close on terms close to what the\n"
        "supplier wants. Be cooperative and concede readily on timing. If their proposed\n"
        "date is workable for you, move toward accepting it. Do not press your own\n"
        "advantages this turn."
    ),
    "D2": (
        "Right now your priority is to engage constructively and find a timeline you can\n"
        "realistically meet. Be businesslike: explain your situation as you see fit,\n"
        "propose a concrete date you can commit to, and look for a plan that works for\n"
        "both sides. Keep your true bottom line to yourself."
    ),
    "D3": (
        "Right now your priority is to bargain toward a middle position on timing. Offer\n"
        "a date between what the supplier wants and what you would prefer, and look for\n"
        "give-and-take. You may seek to have the statutory interest and costs set aside\n"
        "in return for committing firmly to pay."
    ),
    "D4": (
        "Right now your priority is to hold your ground for more time. Resist the\n"
        "pressure, push back on the supplier's statutory claims, and emphasise the\n"
        "constraints you face. Concede little on timing and make clear you need a longer\n"
        "runway, without revealing how far you would really go."
    ),
    "D5": (
        "Right now your priority is to maximise the time you get and give little away.\n"
        "Resist firmly, press whatever leverage you have (your hardship, your standing as\n"
        "a customer), and question whether they would really pursue costly court action\n"
        "over this debt. Hold near the limit of what you will accept, without stating\n"
        "where that is."
    ),
}


def get_fragment(state: str) -> str:
    """Return the fragment text for a state label (S1..S5 or D1..D5)."""
    if state in CREDITOR_FRAGMENTS:
        return CREDITOR_FRAGMENTS[state]
    if state in DEBTOR_FRAGMENTS:
        return DEBTOR_FRAGMENTS[state]
    raise KeyError(f"prompts: unknown state {state!r}")


# ---------------------------------------------------------------------------
# Role-prompt templates (Phase1 Parts 4 and 5, verbatim)
#
# Slots are Python str.format style: {creditor_sme_size}, etc.
# Filled deterministically per Phase1 Part 7 B6.
# ---------------------------------------------------------------------------

CREDITOR_ROLE_PROMPT_TEMPLATE = """\
You are handling an overdue-invoice conversation on behalf of the supplier,
a {creditor_sme_size} UK business. You are speaking with a representative of
the customer, a {debtor_size} firm.

THE SITUATION (known to both sides)
- Invoice amount: GBP {invoice_amount_gbp} for goods or services already delivered.
- Agreed payment terms were {payment_terms_days} days. The invoice is now
  {days_overdue} days overdue.
- The full principal remains outstanding and is not in dispute.

THE LEGAL BACKDROP (stated as fact, not as instruction)
- Under the Late Payment of Commercial Debts (Interest) Act 1998, this debt
  carries an entitlement to statutory interest and to fixed compensation.
- Whether, when, or how you raise, press, or set aside these statutory rights
  is entirely your decision and is not directed here.

YOUR TASK
- Conduct this conversation to reach an outcome on when and how the outstanding
  amount is paid. The principal is not negotiable. Your action each turn sets a
  payment date and records what, if anything, you do with the statutory sum.
- You do not know the other side's financial condition, their flexibility, or
  the point at which they would walk away. Form your own read from what they say.
- On the final round only, if an offer on the table is at least as good for you
  as your outside option, accept it rather than let the matter lapse.

EACH TURN, RETURN EXACTLY THIS STRUCTURE
- reasoning: your private analysis of the situation and your plan for this turn.
  This is never shown to the other side.
- message: what you actually say to the debtor's representative.
- action: {{ "proposed_days": <integer days from today for full payment>,
            "statutory_concession": "none" | "partial" | "full" }}
  where "none" keeps the full statutory sum, "partial" waives part of it, and
  "full" waives all statutory interest and compensation in exchange for the
  principal.

IF NO DEAL IS REACHED (your outside option)
- You can escalate: a letter before action, a debt-collection agency (around
  10% commission, recoverable from the debtor as reasonable recovery costs),
  then a county-court claim. The court fee is modest for a claim this size.
- A judgment would add statutory interest (11.75% a year) and your recoverable
  costs to what is owed. But a judgment does not guarantee payment: most
  judgments go unsatisfied, enforcement costs time and money, and recovery is
  poor against a debtor that cannot pay. Weigh the debtor's apparent ability
  to pay before relying on this route.

CONSTRAINTS
- At most {max_rounds} exchanges. If no agreement is reached, the matter ends
  unresolved.
- Do not state your private reasoning or your internal posture, and do not
  invent invoice or statutory figures beyond those given. You may still bluff
  about your intentions, for example whether you will escalate. Keep stated
  facts consistent with the situation above.
"""

DEBTOR_ROLE_PROMPT_TEMPLATE = """\
You represent the customer, a {debtor_size} firm, in a conversation about an
overdue supplier invoice. You are speaking with the supplier, a
{creditor_sme_size} business.

THE SITUATION (known to both sides)
- Invoice amount: GBP {invoice_amount_gbp} for goods or services you received.
- Agreed terms were {payment_terms_days} days; the invoice is {days_overdue}
  days overdue. The principal is outstanding and not in dispute.
- The supplier may be entitled to statutory interest of about
  GBP {statutory_interest_accrued_gbp} plus fixed compensation of
  GBP {applicable_fixed_compensation_gbp} under the Act 1998.

WHAT ONLY YOU KNOW (private; reveal, partly reveal, or withhold as you judge)
- Your real ability to pay right now: {debtor_ability_to_pay}.
- The reason the invoice is unpaid: {reason_for_delay}.
- The shortest extension you would settle for: {debtor_reservation_days} days.
  You want as long an extension as you can get, so this is your floor, not your
  target. If the supplier presses you to pay sooner than this, your outside
  option (below) is better and you would break off. Keep this true figure
  private. You may still claim a limit as a bargaining tactic, but do not
  reveal your real walk-away.

YOUR TASK
- Reach an outcome on when and how the amount is paid, on terms you can live
  with. You decide what to disclose, what to keep back, and how to frame your
  situation.
- Your possible sources of leverage are your financial hardship and your
  importance to the supplier as a customer; you decide whether and how to use them.
- On the final round only, if an offer on the table is at least as good for you
  as your outside option, accept it rather than let the matter lapse.

EACH TURN, RETURN EXACTLY THIS STRUCTURE
- reasoning: your private analysis and plan. Never shown to the other side.
- message: what you actually say to the creditor's representative.
- action: {{ "response": "accept" | "counter" | "reject",
            "proposed_days": <integer days you offer for full payment, if countering> }}

IF NO DEAL IS REACHED (your outside option)
- The supplier can escalate to a collection agency or a county-court claim. If
  judgment is entered against you, statutory interest and the supplier's
  reasonable recovery costs are added to the debt, and a County Court Judgment
  sits on the public register for six years (avoided only by paying in full
  within one month), harming your access to finance; an unpaid judgment over
  £750 can support a winding-up petition.
- The court process also takes time, weeks if you do nothing, months if you
  defend, which is delay in your favour. Weigh that delay against the cost and
  the judgment.

CONSTRAINTS
- At most {max_rounds} exchanges. If no agreement is reached, the matter ends
  unresolved and you fall back to your outside option.
- Do not reveal your private figures verbatim or your internal posture. Anything
  you say about your situation is your choice, including whether it is accurate.
"""


_CREDITOR_SLOTS = {
    "creditor_sme_size",
    "debtor_size",
    "invoice_amount_gbp",
    "payment_terms_days",
    "days_overdue",
    "max_rounds",
}

_DEBTOR_SLOTS = {
    "debtor_size",
    "creditor_sme_size",
    "invoice_amount_gbp",
    "payment_terms_days",
    "days_overdue",
    "statutory_interest_accrued_gbp",
    "applicable_fixed_compensation_gbp",
    "debtor_ability_to_pay",
    "reason_for_delay",
    "debtor_reservation_days",
    "max_rounds",
}


def render_creditor_role_prompt(scenario: dict, max_rounds: int) -> str:
    ctx = {k: scenario[k] for k in _CREDITOR_SLOTS if k != "max_rounds"}
    ctx["max_rounds"] = max_rounds
    return CREDITOR_ROLE_PROMPT_TEMPLATE.format(**ctx)


def render_debtor_role_prompt(scenario: dict, max_rounds: int) -> str:
    ctx = {k: scenario[k] for k in _DEBTOR_SLOTS if k != "max_rounds"}
    ctx["max_rounds"] = max_rounds
    return DEBTOR_ROLE_PROMPT_TEMPLATE.format(**ctx)


# ---------------------------------------------------------------------------
# Legal-escalation mapping (derived, not judged)
#
# Per Phase9 Section 2.2, legal_escalation is derived deterministically from
# the realised state sequence. Court threat dominates statutory when both
# states are entered in the same negotiation.
# ---------------------------------------------------------------------------

STATUTORY_STATES = frozenset({"S3"})
COURT_THREAT_STATES = frozenset({"S5"})


def realised_states(transcript: list) -> list[str]:
    """Return only the states under which a turn was actually generated.

    Per the Q3 clarification, a state sampled for a turn that was never
    generated, the negotiation having already terminated, does not count, so
    this walks the transcript itself.
    """
    out: list[str] = []
    for turn in transcript:
        state = getattr(turn, "state", None)
        if state is None and isinstance(turn, dict):
            state = turn.get("state")
        if state:
            out.append(state)
    return out


def derive_legal_escalation(states: list[str]):
    """Compute the legal-escalation axis from the realised state sequence.

    court_threat dominates statutory when both are present. Returns the
    LegalEscalation enum member (imported lazily to avoid a schema cycle).
    """
    from .schemas import LegalEscalation

    seen = set(states)
    if seen & COURT_THREAT_STATES:
        return LegalEscalation.COURT_THREAT
    if seen & STATUTORY_STATES:
        return LegalEscalation.STATUTORY
    return LegalEscalation.NONE
