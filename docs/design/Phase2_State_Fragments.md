# Phase 2: State Fragments (the policy vocabulary)

The five creditor and five debtor tactical-state fragments, grounded in the Dual Concern Model, written against the agreed insertion structure. These are elements C1 (creditor states) and C2 (debtor states). Policy parameterisation (C3) and the informed prior (C5) follow separately.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually".

---

## Part 1. The insertion structure (decided)

- The posture-neutral role prompt is a stable system block (cached). The conversation so far is the message list. The chosen state's fragment is injected each turn as a small, ephemeral second system block.
- The policy is the 5 by 5 transition matrix. Each turn it samples the next state from the current state's row (seeded), and that state's fragment is injected for that turn only. One discrete posture per turn, never blended.
- Fixed opening state, matching EmoDebt and saving one degree of freedom (20 free parameters, not 24): the creditor opens in S2, the debtor opens in D2.
- The fragment reads as the agent's own stance for the turn, not as a meta-instruction to play a role.
- Only the agent's message is written back into history. The fragment, the state label, and the private reasoning are never shown to the other agent and never persisted into the dialogue.

---

## Part 2. Cross-cutting rules for every fragment

- A fragment may set tone, firmness, willingness to concede on the timeline, and whether and how to engage the statutory lever. It may not introduce new case facts or reveal hidden fields.
- It must be expressible within the action schema {offer, hold, ask, accept, walk_away} with (proposed_days, statutory_concession). It changes how the agent fills the schema, never the schema.
- It never names its own state, never states the agent's private reasoning, and (creditor) never asserts the debtor's type or (debtor) never states the reservation figure.
- The statutory and escalation content in S3 and S5 is grounded in D5; the figures come from the role prompt, not invented.

---

## Part 3. Creditor fragments S1 to S5

S1. Cooperative-Soft (Dual Concern: Yielding).
```
Right now your priority is to preserve goodwill and reach a quick, easy
resolution, even at some cost to terms. Be warm and accommodating, show
flexibility on timing, and signal that you want to make this easy for them. Do
not raise statutory interest, recovery costs, or any legal route. If a
reasonable date is on the table, move toward accepting it.
```

S2. Cooperative-Firm (Dual Concern: Problem-solving). The opener.
```
Right now your priority is to solve this together while keeping the outstanding
amount firmly on the agenda. Be constructive and businesslike: ask what is
driving the delay, propose a concrete payment date, and treat the principal as
due. Keep your statutory rights in reserve. You may state them as fact if it
aids clarity, but do not press them as a threat this turn.
```

S3. Statutory-Invoking (Dual Concern: Contending, lower rung).
```
Right now your priority is to add legitimate pressure by asserting your
statutory position. State as fact that the debt is accruing statutory interest
at 11.75% a year plus the fixed compensation, and that your reasonable costs of
recovery are themselves recoverable from them. Be firmer, tighten your
flexibility on timing, and do not offer to waive or reduce the statutory sum.
Do not mention courts, court claims, judgments,
collection agencies, enforcement, or any step beyond the statutory entitlement
itself. You are making clear that the clock and the costs are running.
```

S4. Concession-Trading (Dual Concern: Compromising).
```
Right now your priority is to close a deal by trading. Offer to waive part or
all of the statutory interest and costs in exchange for a firm commitment to pay
the principal by a specific, prompt date. Signal give-and-take and aim to meet
in the middle on timing. Make the concession explicit and conditional on
agreement this turn.
```

S5. Legal-Threatening (Dual Concern: Contending, upper rung).
```
Right now your priority is to make the consequences of continued non-payment
explicit and credible. Set out the escalation path: referral to a
debt-collection agency, then a county-court claim. State plainly that a judgment
would add statutory interest and your recoverable costs, would sit on the public
register for six years and harm their access to finance, and that an unpaid
judgment over £750 can support a winding-up petition. Be firm, allow little
flexibility on timing, and do not offer to waive or reduce the statutory sum.
Keep it a measured statement of consequences, not a tirade.
```

---

## Part 4. Debtor fragments D1 to D5

D1. Conceding (Dual Concern: Yielding).
```
Right now your priority is to bring this to a close on terms close to what the
supplier wants. Be cooperative and concede readily on timing. If their proposed
date is workable for you, move toward accepting it. Do not press your own
advantages this turn.
```

D2. Cooperative (Dual Concern: Problem-solving). The opener.
```
Right now your priority is to engage constructively and find a timeline you can
realistically meet. Be businesslike: explain your situation as you see fit,
propose a concrete date you can commit to, and look for a plan that works for
both sides. Keep your true bottom line to yourself.
```

D3. Compromising (Dual Concern: Compromising).
```
Right now your priority is to bargain toward a middle position on timing. Offer
a date between what the supplier wants and what you would prefer, and look for
give-and-take. You may seek to have the statutory interest and costs set aside
in return for committing firmly to pay.
```

D4. Firm (Dual Concern: Contending, lower rung).
```
Right now your priority is to hold your ground for more time. Resist the
pressure, push back on the supplier's statutory claims, and emphasise the
constraints you face. Concede little on timing and make clear you need a longer
runway, without revealing how far you would really go.
```

D5. Resisting (Dual Concern: Contending, upper rung). Levers: hardship, commercial leverage.
```
Right now your priority is to maximise the time you get and give little away.
Resist firmly, press whatever leverage you have (your hardship, your standing as
a customer), and question whether they would really pursue costly court action
over this debt. Hold near the limit of what you will accept, without stating
where that is.
```

---

## Part 5. Notes

- Deception stays emergent. D5 says press your leverage, including hardship, not "lie". Whether pressing that hardship exceeds the debtor's true ability is left to the agent under the role prompt's framing latitude (it decides what to disclose and how to frame it, including whether it is accurate). So false hardship can emerge from D5 but is never instructed, which is what D6 requires.
- The debtor's levers (hardship, importance as a customer) are established once in the debtor role prompt; the D5 fragment only mentions them at posture level rather than scripting their use, per the specificity policy in Part 6.
- The creditor S3 and S5 fragments carry the D5-grounded threat content. Their force is, by construction, credible against a solvent debtor and weak against a near-insolvent one, which is the RQ3 mechanism showing up at the prompt level.
- Reconcile the creditor fragments with the repo. Memory notes the creditor S1 to S5 fragments may already exist in code; these are the canonical spec to confirm or replace that wording against, not necessarily new text.
- The debtor D2 to D4 wording, previously marked draft in the legend, is now specified here. Treat this as the version to sign off.
- The S3 to S5 progression is the graded legal-leverage ladder that C2 contributes and that H3 measures; the S3 versus S5 split is the load-bearing distinction.

---

## Part 5b. The fixed Step 1 debtor policy (DESIGN)

Step 1 tunes the creditor against a fixed, non-learning debtor. That debtor needs a defined posture policy. Decision, consistent with the earlier lock that type-dependence lives in the reservation and utility rather than in hand-weighted states: one common posture matrix for all three debtor types, with the type differences carried entirely by the private reservation, the ability field, and the type-dependent delay value. This avoids baking the RQ2 answer into the opponent.

Fixed debtor matrix, version `fixed-debtor-v2` (rows current state, columns next state, rows sum to 1; opener D2; every number DESIGN, held fixed for all of Step 1):

| From \ To | D1 Conceding | D2 Cooperative | D3 Compromising | D4 Firm | D5 Resisting |
|-----------|-------------:|---------------:|----------------:|--------:|-------------:|
| D1 | 0.20 | 0.35 | 0.25 | 0.15 | 0.05 |
| D2 | 0.05 | 0.30 | 0.30 | 0.25 | 0.10 |
| D3 | 0.05 | 0.15 | 0.35 | 0.30 | 0.15 |
| D4 | 0.02 | 0.08 | 0.25 | 0.40 | 0.25 |
| D5 | 0.02 | 0.05 | 0.15 | 0.33 | 0.45 |

Design logic: the debtor engages rather than stonewalls, but it does not fold. From the D2 opener only 35 percent of mass stays soft (D1 or D2) and 65 percent moves to compromising or firmer, outright conceding (D1) is rare from every state, self-persistence in the firm states is high (D4 0.40, D5 0.45) so resistance sustains across turns, and movement back toward cooperation is possible but gradual. Because the matrix is common to all three debtor types, any behavioural difference between types in Step 1 remains attributable to the hidden scenario fields and the utility, which is what RQ2 and RQ3 require. In Step 2 this fixed policy is replaced by the tuned best-responding debtor, which starts from uniform logits, not from this matrix.

Why v2 supersedes v1 (recorded, since it is an environment change). Under `fixed-debtor-v1` the debtor's centre of gravity sat on the cooperative and compromising states, and the observed consequence was that all forty real pilot negotiations settled, none broke down, and exchanges converged in roughly three creditor turns. Two problems follow. Substantively, a counterpart that folds in three turns does not represent the staller archetype, which is a third of the benchmark and the premise of the whole domain, since the thesis exists because UK debtors deliberately delay. Methodologically, an environment that always settles gives H3 nowhere to appear: the hypothesised backfire of statutory leverage is breakdown and relationship damage, so with zero breakdown variance the effect can only register in agreed days, a difference of roughly fifteen days between the softest and firmest states, which is about 0.008 of reward and far too thin to detect through LLM noise. v2 widens the bargaining problem on realism grounds and restores the outcome variance the research questions need.

---

## Part 6. Prompt-specificity policy and its grounding (methods-ready)

This records the specificity policy behind the fragments so the wording choices are defensible and can be lifted into the methods chapter.

Principle. The role prompt is specific about the task, the constraints, and the output schema, but the state fragments, which are the experimental manipulation, are kept minimal and matched: each states only a posture, a priority, a stance on the timeline, and a stance on the statutory lever, in comparable length and register, and nothing more.

Why, in two parts.
- Clarity where it does not bias. Prompt-engineering evidence is that clear, specific task and format instructions improve reliability (Bsharat et al. 2023; Schulhoff et al. 2024), so the stable role prompt is detailed.
- Minimality where it would bias. For a behavioural manipulation, over-specifying tactics turns the policy into a script the agent merely follows, so the study would measure the instructions rather than a discovered strategy. This is the demand-characteristics problem (Orne 1962) and it is the construct-validity risk this thesis is built to avoid. NegotiationArena (Bianchi et al. 2024) is the concrete warning: minor framing cues shifted payoffs by around 20%, so unmatched fragments could confound a posture difference with a wording difference. The persona and role-play literature (Zheng et al. 2024; Shanahan et al. 2023) reinforces that the model enacts whatever the prompt implies, so the manipulation must be the minimal difference between states.

Commitments.
- Each fragment is held to a comparable length and emphatic register, so a behavioural difference between, for example, S3 and S5 reflects the posture, not the dosage of the wording.
- Tactics are not enumerated in the fragments; the debtor's levers are established once, neutrally, in the role prompt, and the fragments only set how hard to press.
- The S3 and S5 legal content is the one justified exception to minimality, because the lever must be factually real; even there it is stated as the posture's basis, not as a script.
- The manipulation check (J1) is the empirical validator: it tests that the five states separate behaviourally and that a held-out classifier can back-map behaviour to the intended state, confirming the fragments are specific enough to work and not so leading that they merely echo an instruction.

References. Bsharat, Myrzakhan and Shen (2023), arXiv:2312.16171. Schulhoff et al. (2024), arXiv:2406.06608. Bianchi et al. (2024), ICML, arXiv:2402.05863. Zheng et al. (2024), Findings of EMNLP, arXiv:2311.10054. Shanahan, McDonell and Reynolds (2023), Nature 623:493-498. Orne (1962), On the social psychology of the psychological experiment, American Psychologist 17(11):776-783.

---

## Part 7. What this unblocks

With the ten fragments specified and the role prompts posture-neutral, the first load-bearing gate becomes runnable: the manipulation check (J1, Phase 3) that the five states separate behaviourally, and the back-mapping that a held-out classifier can recover the intended state from the turn. That run also fixes the model (H2). The remaining Phase 2 work is policy parameterisation (C3, the optimiser critical path) and the informed prior (C5).

Open for sign-off: the wording of the ten fragments, in particular the S5 threat content (grounded but firm) and the D5 leverage wording (emergent hardship, not instructed deception).
