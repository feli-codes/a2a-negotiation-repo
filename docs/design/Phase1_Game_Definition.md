# Phase 1: Defining the Game

Posture-neutral role prompts, the information structure, and the action and termination rules for the three-agent simulator. This is Steps 1.1 to 1.3 of the definition plan (elements B1, B2, B3, B4, B5, B6). It depends on Phase 0: debtor type hidden, firm sizes shared (Decision A).

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually". Every design choice below is tied to a cited source in Part 2.

---

## Part 1. The core design principle: separate role, state, and scenario

The creditor and debtor prompts are each assembled from three layers, and the strategy lives in exactly one of them.

- The role prompt (constant). Identity, task, the factual situation, the legal backdrop stated as fact, the output format, the information boundary, and the constraints. It is posture-neutral: it contains no verb that tells the agent how hard to push, how much to concede, or how to treat the relationship.
- The state fragment (the policy). The tactical posture (S1 to S5 for the creditor, D1 to D5 for the debtor) is injected here and only here. This is the independent variable the optimiser tunes.
- The scenario (the case). The per-row facts from the benchmark, partitioned by the information structure in Part 3.

Why the separation is non-negotiable. The policy is the object of study. If the role prompt carries any posture (the inherited text told the creditor to "move toward the other side" and concede each turn), that posture confounds the tuned policy: a learned state would have nothing of its own to express, and any measured effect would mix the fixed instruction with the tuned state. Keeping the role prompt strategy-free is what makes the policy the clean independent variable. This is reinforced by the negotiation-specific finding that small posture cues (for example signalling desperation) shift payoffs by around 20% (Bianchi et al. 2024); a posture cue left in the role prompt would silently set that dial for every run.

---

## Part 2. Prompting standards, and what each one justifies

These are the high-quality sources the prompt design rests on. Each is mapped to the specific design choice it supports.

1. Schulhoff et al. (2024), The Prompt Report, a systematic survey of 58 text-prompting techniques and a controlled vocabulary. Justifies: the overall vocabulary (role prompting, output formatting, structured prompts) and the use of explicit, named techniques rather than ad hoc wording.
2. Bsharat, Myrzakhan and Shen (2023), Principled Instructions Are All You Need, 26 empirically tested prompting principles grouped under structure and clarity, specificity, and output formatting. Justifies: the role prompt's clear sectioning, the explicit output schema, and stating the task without filler or politeness padding.
3. Zheng et al. (2024, Findings of EMNLP), personas in system prompts do not improve performance and can slightly harm it. Justifies: keeping the role framing minimal and factual rather than dressing the agent in a strategic or emotional persona. The posture belongs in the tuned state fragment, not in a decorative role identity.
4. Shanahan, McDonell and Reynolds (2023, Nature), role play with large language models: a dialogue agent enacts whatever role the prompt implies, and behaviours such as apparent deception are properties of the role being played. Justifies: treating every word of the role prompt as something the model will enact, which is why strategic verbs are removed from it; and framing emergent false hardship as role-play behaviour to be observed, not instructed.
5. Wei et al. (2022, NeurIPS), chain-of-thought prompting elicits reasoning. Justifies: giving each agent a private reasoning field before it commits to an action, so multi-turn strategic decisions are reasoned rather than reflexive. The reasoning is private and never shown to the opponent (see Part 3).
6. Bianchi et al. (2024, ICML), How Well Can LLMs Negotiate? NegotiationArena. Justifies: the multi-turn structured-message negotiation format, the role of information asymmetry, and the empirical caution that minor framing cues move outcomes substantially, which is the load-bearing reason for posture-neutral prompts and for the hidden-type information boundary.
7. Yao et al. (2023, ICLR), ReAct: interleaving reasoning traces and task actions in language models (a top-5% ICLR paper). Justifies: the per-turn output that pairs a private reasoning trace with a structured action, so the agent reasons and then acts within a single step. This is the direct precedent for the reasoning-plus-action schema and complements the chain-of-thought justification.

Vendor practitioner guidance (Anthropic and OpenAI prompt-engineering documentation) corroborates the same structure-and-clarity points and is cited as secondary, since the simulator runs on Claude models.

---

## Part 3. The information structure (B3)

Under Decision A, type is hidden and firm sizes are shared. The table below partitions every benchmark field by who sees it. "Public" means it appears in both role prompts as fact. "Private" means it appears only in that agent's prompt. "Inferable" means the other side may deduce it from the dialogue but is never told it.

| Field | Creditor sees | Debtor sees | Notes |
|-------|--------------|-------------|-------|
| invoice_amount_gbp | Public | Public | Case fact |
| days_overdue, days_overdue_band | Public | Public | Case fact |
| payment_terms_days | Public | Public | Case fact |
| sector | Public | Public | Case fact |
| debtor_size | Public | Public (own) | Shared scale, per Decision A; a signal of bargaining power and enforcement position, not a relationship-value proxy |
| creditor_sme_size | Public (own) | Public | Shared scale, per Decision A; same role |
| statutory_interest_rate_pct | Public | Public | Derivable from law and public facts |
| applicable_fixed_compensation_gbp | Public | Public | Derivable from amount |
| statutory_interest_accrued_gbp | Public | Public | Derivable from amount and days overdue |
| chip_value_gbp | Public | Public | Derivable; it is the size of the statutory concession on the table |
| debtor_type | Hidden | Private (own) | The creditor must infer this; it is the RQ2 inference target |
| debtor_ability_to_pay | Hidden | Private (own) | Debtor knows its own condition; may reveal truthfully or falsely |
| debtor_reservation_days | Hidden | Private (own) | The debtor's walk-away; never stated as fact |
| reason_for_delay | Inferable | Private (own) | The debtor may volunteer it, truthfully or as false hardship (the deception construct) |
| creditor_target_days | Private (own) | Hidden | The creditor's ideal timeline |
| creditor policy state (S1 to S5) | Internal | Hidden | Injected as the state fragment; never named to the debtor |
| debtor policy state (D1 to D5) | Hidden | Internal | Injected as the state fragment; never named to the creditor |

RQ2 conditioning assumption, stated explicitly. RQ2 (type-dependence) and the hidden-type framing both assume the debtor's type is inferable from the dialogue within the six-round limit. This is an assumption, not a given. It is tested directly by the manipulation-check pilot in Phase 3. If type proves weakly inferable, the fallback from Decision A is to expose a coarse signal (the ability band) rather than the full archetype, and to demote RQ2 from an inference result to a conditioning result.

No-leakage rule. Three things never appear in the opponent-visible message: the hidden scenario fields above, the agent's own policy-state label, and the agent's private chain-of-thought reasoning. Leakage of any of these would collapse the inference test and invalidate RQ2 and RQ4. The reasoning field (justified by Wei et al. 2022) is generated, logged for analysis, and stripped before the message is passed to the other agent.

Note on size, threat credibility, and relationship damage. Both sides see firm size, and may reason about it on their own; this is neither scripted nor prevented. Size is allowed a quantitative effect in one place only, the court BATNA (a micro creditor has a weaker enforcement position), which is D5's job. Threat credibility as a function of size stays emergent in the dialogue (a micro creditor's court threat may simply be discounted by the debtor) rather than hard-coded. The relationship-damage term stays decoupled from size: it is a uniform conduct proxy scored from how the negotiation was conducted, swept over w_rel and reported with and without, not a scenario-specific valuation. This is a deliberate, pre-registered simplification and a stated limitation, consistent with the earlier decision to drop a per-scenario relationship value.

---

## Part 4. The creditor role prompt (posture-neutral, constant)

This is the constant scaffold. The bracketed slots are filled from the scenario; the posture is added separately as the state fragment (Part 6). The wording follows the structure-and-clarity and output-format principles (Bsharat et al. 2023; Schulhoff et al. 2024) and is deliberately free of strategic or persona language (Zheng et al. 2024; Shanahan et al. 2023).

```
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
- action: { "proposed_days": <integer days from today for full payment>,
            "statutory_concession": "none" | "partial" | "full" }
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

[STATE FRAGMENT INSERTED HERE: the tactical posture S1 to S5 for this turn.]
```

---

## Part 5. The debtor role prompt (posture-neutral, constant)

Same scaffold logic. The debtor knows its own type, ability and reservation (these are private, not hidden from itself), and may choose whether to reveal them truthfully, partially, or falsely. False hardship is therefore possible but never instructed, which keeps the deception construct emergent (Shanahan et al. 2023; the desperation-tactic finding in Bianchi et al. 2024).

```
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
- action: { "response": "accept" | "counter" | "reject",
            "proposed_days": <integer days you offer for full payment, if countering> }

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

[STATE FRAGMENT INSERTED HERE: the tactical posture D1 to D5 for this turn.]
```

A note on the deception wording. The phrase "including whether it is accurate" is the lightest possible touch that keeps false hardship available without instructing it. It does not tell the debtor to lie; it declines to forbid it, which is what makes any observed deception emergent and attributable to the tuned state rather than to the role prompt. This is the defensible position for the deception construct (D6), and the exact wording should be revisited when D6 is researched in the parallel track.

---

## Part 6. The state-fragment slot

The posture is a separate text block appended at the marked slot, swapped per turn according to the policy. Phase 1 fixes the rule, not the content; the content (the verbatim S1 to S5 and the signed-off D1 to D5 fragments) is Phase 2.

- The slot is the only place a strategic instruction may appear.
- A fragment may set tone, firmness, willingness to concede on the timeline, and whether to engage the statutory lever. It may not introduce new case facts or reveal hidden fields.
- Each fragment must be expressible within the same output schema; it changes how the agent fills the schema, never the schema itself.

This keeps the role prompt a constant and the policy the sole moving part, which is the property RQ1 to RQ4 all rely on.

---

## Part 7. Action space, termination, persona assembly (B4, B5, B6)

- B4, action space (DECIDED, refined). The turn-level action type is {offer, hold, ask, accept, walk_away}. offer makes or revises a concrete proposal (proposed_days, and for the creditor statutory_concession in {none, partial, full}); a counter-offer is simply an offer in reply, so it continues the negotiation and is not a rejection. hold and ask carry no new proposed_days and continue. Only two actions are terminal: accept (agree to the standing offer) and walk_away (end with no deal). Rejecting an offer while proposing new terms is an offer, not a terminal move, which matches how a human negotiation proceeds. The principal is fixed; this matches the locked Phase 0 action space and the chip_value field in the dataset. Guard against vacuous runs (REVISED 28 July 2026, see below): accept and walk_away both require a standing offer, and a negotiation that reaches the round cap without any creditor offer terminates as a timeout. So at least one concrete offer always exists before any settlement, which was the guard's actual purpose.

Why the per-turn opening guard was dropped. The original rule required a concrete offer on the creditor's opening turn and rejected hold or ask until an offer stood. That collided with the contending states: S3 and S5 tell the creditor to assert its position and tighten flexibility on timing, and on turn one there is no prior offer for "tighten flexibility" to anchor to, so the model frequently produced an assertion with no proposed_days, burned its retries, and aborted. The differential probe measured protocol-violation rates of 40 percent (distressed) and 60 percent (stallers) under an escalation-heavy policy, against roughly 0 under a cooperative one. That is disqualifying, because Step 1 tuning explores escalation-heavy regions precisely where H3 lives, so the optimiser would have been fed mostly aborted episodes exactly where the signal is. Relaxing is also the more realistic rule: a first chaser that says the invoice is overdue and accruing statutory interest, without naming a new date, is entirely ordinary practice. The cost is that a negotiation may spend one of its turns without an offer, which the eight-round cap absorbs.
- B5, termination (REVISED 28 July 2026: the cap is now EIGHT rounds, up to sixteen messages; see the note at the end of this bullet). One round is one creditor message followed by one debtor reply, with the creditor opening, and the cap is a hard maximum, not a target. Earlier termination is the normal case and is controlled by the orchestrator, not by the model halting generation: a LangGraph conditional edge after each agent node inspects the structured action and routes to the terminal node when the debtor accepts on matching terms (settled) or an agent issues a walk_away (breakdown); otherwise it continues; and when the round counter reaches six with no agreement, it forces the terminal node (timeout). So agents end early by emitting accept or walk_away in the action field. Outcomes: accept, breakdown, timeout. Resolution and legal escalation are recorded on separate axes and derived deterministically from the action trace, not judged by the examiner. Round-cap revision (28 July 2026). Raised from six to eight. Note carefully what this does and does not do: the cap was NOT binding, since the pilot settled at roughly three creditor turns against a ceiling of six, so raising it alone buys nothing. It is headroom, taken together with `fixed-debtor-v2` and the free opening state, both of which are expected to lengthen exchanges; without headroom the cap would start binding once they do. Cost is incurred only on negotiations that actually use the extra rounds. The C6 gate result is unaffected, since it measures per-turn state enactment at fixed positions, which does not depend on the cap.
- B6, persona assembly (DECIDED). Use deterministic templating: fill the bracketed slots directly from the stored fields. Do not make a live LLM call to write persona prose. Reasons: reproducibility is a stated project requirement and a live generation call is an uncontrolled seam; cost is lower; and the stored ground-truth fields already carry everything the prompt needs. If richer persona prose is wanted later, pre-generate it once per scenario under a fixed seed and store it as a field, so the live negotiation still reads from fixed text. Recommendation is deterministic templating; mark for sign-off.
- Reasoning field, cost note (selective use). The private reasoning trace adds roughly 150 to 300 output tokens per turn, the pricey side of the bill, which roughly doubles to triples per-turn output and compounds across the tens of thousands of inner-loop negotiations. Its value is high for analysis (manipulation check, faithfulness, deception interpretation) and modest-to-uncertain for decision quality in a short structured negotiation on a frontier model. Recommendation: run the BO inner loop with reasoning off or capped to one or two sentences, and enable full reasoning only for final reporting runs, the manipulation check, and the conduct analysis. The exact dollar impact is part of element H3 and needs the pilot to measure real per-turn token counts.

---

## Part 8. Definition-of-done check and what this unblocks

Definition of done for Phase 1, from the plan:
- Step 1.1: both role prompts drafted, concession-forcing text removed. Done (Parts 4, 5), pending your sign-off on wording.
- Step 1.2: information-structure table exists and RQ2's inferability assumption is stated. Done (Part 3).
- Step 1.3: action space and termination confirmed, persona assembly decided. Done (Part 7), persona choice pending sign-off.

What this unblocks. With the role prompts posture-neutral and the information boundary fixed, the first load-bearing gate becomes runnable: the manipulation check that the five states separate (Phase 3), which also fixes the model. The state fragments themselves (Phase 2) are the immediate next definition task.

Open items for sign-off:
- Confirm the creditor and debtor role-prompt wording, in particular the legal-backdrop framing (factual, not directive) and the deception wording.
- Confirm the proposed B4 refinement (the {offer, hold, ask, accept, reject} action type) or keep the action mandatory each turn.
- Confirm the round definition (six rounds, up to twelve messages).
- Confirm deterministic templating for persona assembly (B6).
- The exact deception wording is provisional until D6 is researched in the parallel deep-research track.

Note for D5 (court BATNA grounding), integrated in three places. The statutory chip (interest plus the £40/£70/£100 fixed sum) is small in most scenarios, so the leverage of S3 and S5 should come from the credible threat of the escalation process, not from the chip. D5 must therefore serve three linked roles at once:

1. The breakdown payoff in the reward and the debtor utility. On failure each side gets its court-route outcome: the creditor recovers principal plus statutory interest and recoverable costs minus time and enforcement risk; the debtor faces the judgment, the costs, and the credit-record damage, offset by the delay the court process itself grants. This anchors the walk-away, defines the bargaining range, and grounds the debtor's reservation days.
2. The factual BATNA statement in both role prompts, so walking away is a rational decision rather than a blind one.
3. The threat content of the S3 and S5 state fragments (Phase 2), since the in-conversation threat to invoke statutory rights or refer the matter to a collection agency or court is credible precisely because the BATNA would impose those costs on the debtor.

The design already has the hooks: legal escalation is a derived axis (none, statutory-demand-threatened, court-claim-threatened) read from the action trace, and breakdown routes to the BATNA payoff. D5 research supplies the grounded UK numbers behind all three: reasonable recovery costs recoverable under Section 5A(2A) of the Act 1998 (commercial debt collection agency commission of around 10%, solicitor costs), the credit-record damage of a County Court Judgment, High Court Enforcement Officer staged fees on debts of £600 or more, and 8% statutory interest continuing to accrue. The chip stays as the on-the-table statutory concession; the threat behind it lives in the BATNA.

---

## References

- Bsharat, S. M., Myrzakhan, A., and Shen, Z. (2023). Principled Instructions Are All You Need for Questioning LLaMA-1/2, GPT-3.5/4. arXiv:2312.16171. https://arxiv.org/abs/2312.16171
- Bianchi, F., Chia, P. J., Yuksekgonul, M., Tagliabue, J., Jurafsky, D., and Zou, J. (2024). How Well Can LLMs Negotiate? NegotiationArena Platform and Analysis. ICML 2024. arXiv:2402.05863. https://arxiv.org/abs/2402.05863
- Schulhoff, S., Ilie, M., Balepur, N., et al. (2024). The Prompt Report: A Systematic Survey of Prompting Techniques. arXiv:2406.06608. https://arxiv.org/abs/2406.06608
- Shanahan, M., McDonell, K., and Reynolds, L. (2023). Role play with large language models. Nature, 623, 493 to 498. https://www.nature.com/articles/s41586-023-06647-8
- Wei, J., Wang, X., Schuurmans, D., et al. (2022). Chain-of-Thought Prompting Elicits Reasoning in Large Language Models. NeurIPS 2022. https://proceedings.neurips.cc/paper/2022/hash/9d5609613524ecf4f15af0f7b31abca4-Abstract-Conference.html
- Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., and Cao, Y. (2023). ReAct: Synergizing Reasoning and Acting in Language Models. ICLR 2023. arXiv:2210.03629. https://arxiv.org/abs/2210.03629
- Zheng, M., Pei, J., Logeswaran, L., Lee, M., and Jurgens, D. (2024). When "A Helpful Assistant" Is Not Really Helpful: Personas in System Prompts Do Not Improve Performances of Large Language Models. Findings of EMNLP 2024. arXiv:2311.10054. https://arxiv.org/abs/2311.10054
