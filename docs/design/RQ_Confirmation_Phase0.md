# Research Questions: Confirmation and Framing Lock

Phase 0, Step 0.1 of the definition plan. This document takes the four reconstructed research questions to sign-off quality, maps them to hypotheses and experimental steps, states the objection each one preempts, and isolates the two framing decisions that need a ruling from Dr Ferraro before the set can be called locked.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually".

How to use this document. Read Part 1 and Part 2. If the four questions read correctly, sign them off and they go into the context file as DECIDED. Part 4 holds the two framing decisions: Decision A (information structure) is now resolved; Decision B (game-theory scope) has a recommended target and a single item to put to Dr Ferraro. Revised 24 June 2026 to reflect your sign-off notes: RQ4 sub-question benched to the final week and stripped of the EU AI Act framing, Decision A set to hidden type with shared firm size, Decision B reworked around NashConv, and a prompt-grounding requirement added.

---

## Part 1. The central contribution in one sentence

The robustness and exploitability of an optimiser-tuned structured creditor policy under a co-learning debtor, in a three-agent UK B2B late-payment simulator, with creditor strategy expressed as a transition matrix over five legal-tactical states grounded in the Dual Concern Model and the Late Payment of Commercial Debts (Interest) Act 1998.

Headline framing. The exploitability and robustness result (RQ4) is the headline, because the bilateral test is what answers the deeper question of whether tuned competence is real or an artifact of a fixed environment. RQ1 and RQ2 are the foundations that make RQ3 and RQ4 interpretable. This reconciles the earlier "is competence real or an artifact" reframe with the later bilateral-exploitability spine: the bilateral design operationalises that reframe rather than replacing it.

Where the legal grounding lives. The thesis is legally grounded whether or not RQ3 is the headline, because the grounding sits in the environment, not in one hypothesis. The legal-tactical state taxonomy (S1 to S5, with S3 statutory-invoking and S5 legal-threatening grounded in the Act 1998) and the action space (the statutory chip, accrued interest plus fixed compensation, as a transactable concession) are load-bearing for every RQ. So even if RQ3 is repositioned as a Step 1 characterisation result rather than the headline, the statutory grounding is not weakened; it is carried by C2 and the action space, which all four questions run on. If you want the legal angle to read as a primary contribution, the lever is to elevate the C2 taxonomy as a contribution in its own right and to emphasise the adaptive version of RQ3 (does the statutory lever stay effective when the debtor adapts to it), which connects it to the RQ4 headline.

---

## Part 2. The four research questions

Each question is stated with its hypothesis, the prediction that would confirm it, what answers it, and the objection it is built to preempt.

### RQ1. Effectiveness (H1, Step 1)

Does a Bayesian-optimised policy over the five legal-tactical states (S1 to S5) achieve higher creditor reward than (a) an unguided LLM creditor and (b) cheaper search baselines (random search, CMA-ES) at a matched evaluation budget?

- Hypothesis H1. The BO-tuned structured policy beats the unguided creditor and beats random search and CMA-ES at equal evaluation budget.
- Prediction. Higher recovery and shorter time-to-resolution; the BO curve separates from random search, so the search is doing real work and not just consuming compute.
- Answered by. Step 1, full benchmark, fixed debtor, five seeds, matched-budget baselines.
- Baseline note. The unguided baseline uses the same posture-neutral role prompt with no tuned policy, which isolates the contribution of the tactical-state structure. It is best practice (the floor that shows structure helps at all) and cheap: it is scenarios times seeds, run once, a small fraction of the BO loop's tens of thousands of negotiations, so it is not a meaningful token cost.
- Preempts. "The gain is just more compute or more sampling." The matched-budget comparison removes that read. Including CMA-ES preempts "BO is the wrong tool at this dimensionality" by testing it head to head rather than asserting it. EmoDebt's own ablation, where random search did worse than the static prior, is the prior evidence that the guided search matters. [UNVERIFIED as of Aug 2026: this claim could not be confirmed against the AAMAS 2026 version or the released repository, and may derive from an earlier draft of arXiv:2503.21080, which was rewritten in place. Confirm against the camera-ready before it enters the thesis, since the Section 2.4.4 random-search argument depends on the literature being divided.]

### RQ2. Type-dependence (H2, Step 1)

Is the optimal creditor policy debtor-type-dependent, so that no single fixed policy is best across cooperative, staller, and distressed debtors?

- Hypothesis H2. Per-type optimal policies differ in their state usage, and a single pooled policy is dominated on at least one type.
- Prediction. Three per-type matrices outperform one pooled matrix; the matrices differ in how often they enter the statutory and legal-threat states.
- Answered by. Step 1, three per-type matrices versus a pooled matrix, on held-out scenarios.
- Preempts. "You conditioned the policy on the type you handed it, so of course it differs." The strength of this preemption depends on Decision A in Part 4. If type is hidden, RQ2 becomes a capability test (can the agent infer type from dialogue and adapt), which is a far stronger claim than conditioning on a given label.

### RQ3. Statutory leverage, the crown jewel (H3, Step 1)

Does escalating the statutory leverage under the Act 1998, which spans invoking statutory rights and threatening collection-agency or court involvement, help recovery against high-ability stallers but backfire, through breakdown and relationship damage, against low-ability distressed debtors?

- Scope of the lever. "Statutory leverage" here is the graded escalation ladder (S3 statutory-invoking through S5 legal-threatening), not the small statutory chip alone. Its credibility rests on the court BATNA (the recoverable recovery costs, the credit-record damage of a judgment, and enforcement), which D5 grounds.
- Hypothesis H3. Escalating statutory leverage is an interaction effect, not a main effect: positive for stallers, negative for the distressed, measured as escalation level by debtor type on settlement probability and on relationship damage.
- Prediction. Optimal policies for stallers use S3 (statutory-invoking) and S5 (legal-threatening) more; optimal policies for the distressed use them less; ablating S3 and S5 hurts staller outcomes but is neutral or helpful for the distressed.
- Answered by. Step 1, with-and-without statutory-state ablation, reported with and without the relationship term in the reward.
- Preempts. "The backfire is baked into your relationship penalty." Reporting the result with and without the relationship term, and pre-registering the weight, separates a real behavioural backfire from a penalty artifact. The deeper construct-dependence objection, that the environment defines the distressed debtor as low-ability so the backfire is entailed, is addressed by Decision A (hide the type) and by the benched adaptive check (does the result survive an adapting opponent).
- Positioning. As a static, fixed-opponent result, RQ3 is construct-dependent and reads closer to a consistency check than a discovery, so on its own it is a strong Step 1 characterisation result rather than the thesis headline. It becomes more than a side-observation in its adaptive form: whether the statutory lever stays effective once the debtor adapts to it. Recommendation: keep RQ3 as the crown-jewel single result of Step 1, let the legal grounding be carried by the taxonomy and action space (see Part 1), and elevate it toward the headline only through the adaptive version. Your call on how hard to lean on it.

### RQ4. Exploitability, the capstone (Steps 2 and 3)

When the debtor is optimised to best-respond against the frozen, fixed-opponent-tuned creditor, how large is the exploitability gap, and does it differ by ability condition?

- Hypothesis H4. A creditor tuned against a fixed debtor is materially exploitable; the gap is non-trivial and differs between the high-ability and low-ability conditions.
- Prediction. A best-responding debtor recovers a significant share of utility back from the creditor; the creditor's reward drops measurably from its Step 1 level. This exposes a fixed-opponent headline result (the kind EmoDebt reports) as partly an artifact of the fixed opponent.
- Answered by. Step 2 (a per-creditor best-response debtor) and Step 3 (the measured gap), across the two ability conditions, on held-out scenarios.
- Preempts. "You measured the wrong thing." Using a per-creditor best response, rather than one shared adversary, ties the gap to the specific creditor being attacked. Keeping the formal claims cautious, treating the measured gap as a lower bound on true exploitability because the best response is approximate, preempts "your debtor is not a true best response."

### RQ4 sub-question. Robustness and conduct (structural now, analysed last)

Does the RQ3 result survive an adapting debtor, and what conduct emerges (relationship damage, emergent false-hardship deception)?

Status: build the structural hooks into the setup from the start, then bench the analysis until the final week. This costs almost nothing to prepare, because the debtor is already optimisable in Step 2, so re-reporting the RQ3 quantities under the adapting debtor is a reporting addition rather than a new mechanism. Emergent conduct (relationship damage, false hardship against ground-truth ability) is logged throughout but analysed only in this final pass. The EU AI Act Article 5 framing is dropped; this is a robustness-of-finding question, not a regulatory-compliance one. The reason to keep the hooks in now is that retrofitting them later is expensive, whereas leaving the analysis to the end protects the core timeline.

---

## Part 3. Hypothesis and step mapping

| RQ | Hypothesis | Step | Primary comparison | Reported |
|----|-----------|------|--------------------|----------|
| RQ1 effectiveness | H1 | Step 1 | BO vs unguided vs random vs CMA-ES, matched budget | Recovery, time-to-resolution, search curves |
| RQ2 type-dependence | H2 | Step 1 | Per-type matrices vs pooled | Per-type reward, state-usage differences |
| RQ3 statutory leverage | H3 | Step 1 | With vs without S3/S5; escalation x type | Settlement probability, relationship damage, with and without relationship term |
| RQ4 exploitability | H4 | Steps 2, 3 | Frozen creditor vs best-responding debtor | Exploitability gap by ability condition |
| RQ4 sub-question (benched to final week) | H3-under-adaptation | Steps 2, 3 | RQ3 result, fixed vs adapting debtor | Survival of backfire; relationship damage; deception flag |

---

## Part 4. The two framing decisions

### Decision A. Debtor type hidden; firm sizes shared. RESOLVED (your call, 24 June 2026).

The debtor's type, ability, and reservation are private. The creditor infers them from the dialogue, as in a realistic negotiation. What is shared is the scale of each firm: the dataset already carries `debtor_size` (large_corporate or sme) and `creditor_sme_size` (micro, small, medium), so each side knows the counterpart's size.

What the shared size signals, and what it does not. Size is shared as an observable signal of bargaining power and enforcement position: a micro creditor against a large corporate has a weaker cash-flow and court-enforcement position, which is grounded in the power-asymmetry evidence and feeds the court BATNA work (D5). Size is not used as a proxy for relationship value. Relationship value (future revenue, customer concentration, switching costs) is not tracked by size, which conflates power and dependency with value, and a per-scenario relationship value was already dropped in the benchmark work for lack of grounding. The relationship-damage penalty therefore stays uniform (w_rel swept, reported with and without) plus `debtor_type` conditioning; it is not scaled by size. True relationship-value heterogeneity stays in the multi-period enrichment (Option B).

Why this is the right design. It mirrors real late-payment negotiation, where you know who you are dealing with by scale but not their true willingness or distress. Hiding the type also keeps RQ2 and RQ3 honest: the agent is not handed the archetype it then conditions on, so a type-conditional policy is a genuine inference result.

Dependency, carried forward. Type must be inferable from dialogue within the six-round limit. The manipulation-check pilot (Phase 3) confirms this. If inferability proves weak, the fallback is to expose a coarse signal (for example the ability band) rather than the full type, not to reveal the archetype.

### Decision B. Game-theory scope: NashConv is reachable as a point measure, and is the more interesting finding.

You asked whether NashConv can be part of this, and whether the setup can be adapted to allow it without breaking the compute budget. It can, with an important distinction between measuring NashConv at a profile and computing an equilibrium.

What NashConv is. For a two-player game, NashConv at a strategy profile is the sum of both players' best-response gains: how much the creditor could gain by deviating against the current debtor, plus how much the debtor could gain by deviating against the current creditor. It is the total incentive to deviate from that profile, so a NashConv near zero means the profile is near a Nash equilibrium.

Why it is affordable here. Your three-step design already computes one of the two directions. Step 2 best-responds the debtor against the frozen creditor, which is the debtor's gain. NashConv at the tuned profile needs only the other direction: best-respond the creditor against the tuned debtor, which is the creditor's gain. That is one extra optimisation run per ability condition, the same kind of run as Step 1, not a new method. You then report NashConv decomposed into a creditor share and a debtor share, showing which player is more exploitable and how that shifts between the high-ability and low-ability conditions. That is a real game-theoretic result and goes beyond a one-sided exploitability number.

What stays out of scope. Driving NashConv toward zero by iterating best responses (double oracle, PSRO) is what multiplies compute by the number of oracle rounds, and full equilibrium computation is beyond the budget. A middle path, a short alternating-best-response sequence of two or three rounds (a mini double oracle) that shows NashConv shrinking, is a stretch goal that needs a cost check against the lean and full configurations before committing.

Honest caveats. The best responses are approximate (found by BO), so the measured NashConv is a lower bound on the true value; report it as such. A single NashConv number is most interpretable in comparison, across ability conditions or across creditor-tuning methods, rather than in isolation.

Recommendation. Target NashConv at the tuned profile, decomposed by player, as the headline game-theoretic finding. Treat the mini double-oracle sequence as a stretch conditional on the Week-1 cost probe. Keep full PSRO and any Nash-existence claims as future work. Confirm exact feasibility once the cost model (H3, H4) is filled in, since exploitability scope is one of the five deep-research elements. This is the one item to put to Dr Ferraro directly, since it is where scope can expand.

Deferrable, with one build implication. The scope decision can be made later without affecting the initial build, as long as the optimiser is constructed to tune either player against a frozen opponent. Steps 1 and 2 already require exactly that, so NashConv (one extra best-response direction) and even the mini double-oracle (iterating the same operation) stay available for free; nothing extra needs to be designed in now. The only thing to honour during the build is that the best-response procedure stays symmetric and reusable for either agent.

---

## Part 5. What locking this unblocks

Once the four questions are signed off and Decisions A and B are set (provisionally is enough to proceed):

- Phase 1 can start: the posture-neutral role prompts and the information-structure spec, the latter shaped directly by Decision A (type hidden, firm sizes shared).
- The five deep-research elements can run in parallel, since none depends on RQ wording: policy parameterisation, examiner validity, the deception construct, court BATNA grounding, and exploitability scope (the last is Decision B and includes the NashConv feasibility check).
- The context file can record the RQ set as DECIDED rather than DRAFTED, which removes the unconfirmed foundation under every downstream justification.

Prompt grounding requirement. Phase 1 does not just write the role prompts; it justifies them. The role prompts and state fragments must be grounded in prompting best-practice standards (clear role and task framing, an explicit structured-output schema, decision-relevant context only, and no leakage of the hidden fields from Decision A), with those standards cited rather than asserted. This carries the "researched, defined, justified, defensible" bar down to the prompt level.

Sign-off needed: confirm RQ1 to RQ4 and the benched sub-question as worded. Decision A is resolved. Decision B has a recommended target (NashConv at the tuned profile) plus one item for Dr Ferraro (whether to fund the mini double-oracle stretch).
