# Pre-registration

Fixed before the first paid tuning run and not revised afterwards. Anything decided after data are seen is reported separately as exploratory, never as confirmatory. Deviations from this document are recorded in COMMS_LOG.md with their reason and disclosed in the write-up.

Status: **SIGNED AND IN FORCE.** Signed by: Felicia Preuss-Neudorf. Date: 30 July 2026.

From this point the parameters, environment, optimiser configuration, replication counts, analysis plan and split discipline recorded below are fixed. Any subsequent change is a deviation, not an amendment: it is recorded in COMMS_LOG.md with its reason at the time it is made, and disclosed in the written report. The confirmatory experiments begin after this signature and not before.

---

## 1. What is being tested

A three-agent simulator of UK business-to-business late-payment negotiation. A creditor agent and a debtor agent negotiate repayment of an overdue invoice; an independent examiner scores conduct. The creditor's strategy is a policy over four legally grounded tactical postures, tuned by Bayesian optimisation. The study asks whether such a tuned policy is effective, whether it depends on the debtor, what escalating statutory leverage costs, and how much of its performance survives an opponent that adapts to it.

### Research questions and hypotheses

**RQ1, effectiveness.** Does a Bayesian-optimised policy over the tactical states achieve higher creditor reward than cheaper search at a matched evaluation budget? H1: it does.

**RQ2, type-dependence.** Does the optimal policy differ between the high-ability and low-ability debtor conditions? H2: it does.

**RQ3, statutory leverage.** Does escalating statutory leverage help against high-ability stallers and harm against low-ability distressed debtors? H3: the effect is an interaction, positive for stallers and negative for the distressed.

**RQ4, exploitability.** When the debtor is optimised to best-respond against the frozen creditor, how far does the creditor's performance fall? H4: the gap is material and differs by ability condition.

### Directional predictions, stated in advance

- Escalation raises examiner-scored relationship damage relative to a cooperative policy.
- Escalation reduces the agreed payment delay among settled negotiations.
- Escalation raises the rate of non-settlement.
- The creditor's payoff loss from escalation is larger against distressed debtors than against stallers, because failure routes to a court fallback whose value falls with debtor solvency.

### What would falsify each hypothesis

H1 is not supported if the optimiser's confirmed score does not exceed the baselines' at matched budget. H2 is not supported if the two tuned policies neither differ in state usage nor in cross-evaluated performance. H3 is not supported if escalation's cost does not differ by debtor type; on present evidence from two hand-set-policy probes this is the most likely outcome, and it will be reported as a null that contradicts the hypothesis. H4 is not supported if the best-responding debtor fails to reduce the creditor's payoff.

---

## 2. Fixed parameters

All values are fixed at those in `config/weights.json`, whose version string is stamped at sign-off and not modified thereafter. They are design choices, not measured quantities. What follows states what each parameter does, what value it takes, and on what basis, so that a reader can judge each independently.

### 2.1 The common scale

Every quantity is normalised so that recovering the full principal on a settlement scores 1. Each weight therefore reads as a fraction of the value of getting paid, which is what makes the levels interpretable and arguable: a time weight of 0.20 asserts that waiting the full horizon costs a fifth of the value of recovery. Delays are expressed as a fraction of a 365-day horizon, and the statutory sum is expressed as a fraction of the principal, so that a policy is not rewarded or penalised differently merely because an invoice is large or small.

### 2.2 Creditor reward

The creditor's score on a settlement is the principal recovered, less penalties for delay, for waiving the statutory sum, and for damaging the relationship.

| Parameter | Value | What it does | Basis |
|---|---|---|---|
| Time weight, by creditor size | 0.25 micro, 0.20 small, 0.15 medium | Penalises the agreed payment date, scaled by horizon | Ordering grounded: a smaller supplier is more cash-strained by delay, consistent with the bargaining-power evidence in Chapter 2. Levels are design choices. |
| Concession weight | 0.10 | Penalises waiving the statutory interest and fixed sum, expressed as a fraction of that sum | Deliberately light. The statutory sum is small in money terms on most invoices, so its role in the study is strategic rather than monetary; it is the instrument RQ3 concerns. A heavier weight would overstate its cash value; a zero weight would make concession free and remove the trade-off. |
| Relationship weight | Swept over 0, 0.15, 0.30, 0.60; tuning uses 0.30 | Penalises the examiner-scored relationship damage | The least grounded parameter in the study, which is why it is swept rather than fixed. Every result is reported at all four values, and the zero condition shows what the study concludes if relationship damage is disregarded entirely. |

**How the sweep operates.** Because the reward is a pure function over stored negotiation records, scoring is separable from running. Tuning is carried out once, at a relationship weight of 0.30. Results are then reported at all four values by recomputing the score over the same cached negotiations, so the sweep runs no additional negotiations and costs nothing. The examiner therefore scores every negotiation regardless of the weight in force, because the raw relationship-damage score must be recorded for later re-scoring to be possible.

**What re-scoring does and does not establish.** Re-scoring is sensitivity of the METRIC, not of the OPTIMUM. It answers how a given policy's score changes if relationship damage is valued differently; it does not answer whether a different weight would have selected a different policy. Two conclusions do follow from it legitimately. First, because every candidate policy is re-scored at every weight, the stability of their RANKING can be assessed: if the optimised policy outperforms the baselines at zero and at 0.60, that conclusion is weight-independent. Second, the zero condition is the sceptic's case, showing what the study concludes if relationship damage is disregarded entirely, which matters because the examiner is the least directly validated instrument in the design.

**A second tuning condition at weight zero.** Because re-scoring alone cannot show whether the optimum moves, one additional condition is pre-registered: the creditor policy is tuned a second time with the relationship weight set to zero, at three independent runs, and the resulting policy is compared against the policy tuned at 0.30 on state usage and on cross-evaluated performance. This is a two-point test at the extremes of the plausible range rather than a full Pareto front, which the budget does not fund, but it converts the weight analysis from pure metric sensitivity into a direct test of whether the ungrounded parameter influences policy selection at all. If the two tuned policies differ materially, that is reported as a dependence of the result on the weight; if they do not, the weight is shown to be inert for selection and the conclusions are correspondingly stronger.

Reported claims are therefore of two kinds, and are not to be confused: score movements across the sweep, obtained by re-scoring; and the presence or absence of a policy shift, obtained from the two tuned conditions and stated only between those two weights.

The relationship penalty applies to **every** terminal outcome, settlement and failure alike. Attaching it to settlements only would have created a perverse incentive, since a policy that escalated hard enough to prevent agreement would then escape the conduct penalty precisely in the cases where the relationship was most damaged.

### 2.3 Debtor utility

The debtor is not scored as the mirror image of the creditor. It has no recovery term, because it is managing an obligation rather than collecting one, and no relationship term, because it is modelled as a worst-case adversary.

| Parameter | Value | What it does | Basis |
|---|---|---|---|
| Delay value, by debtor type | 0.30 cooperative, 0.60 staller, 1.00 distressed | Rewards the extension the debtor secures | The central asymmetry of the study. Ordering grounded: for a firm in genuine difficulty, delay is liquidity and possibly survival; for a staller it is opportunistic free financing; for a cooperative debtor it is worth little. Levels are design choices. |
| Chip-avoided weight | 0.10 | Rewards any statutory sum the creditor waives | Small but deliberately non-zero. If the debtor placed no value on the statutory sum, the creditor's concession-trading posture would have nothing to offer and that state would become inert. |
| Relationship weight | 0 | — | Worst-case adversary framing: the debtor is not assumed to value the commercial relationship, so the study does not credit itself with the debtor's restraint. |

**Reading the delay value correctly.** These coefficients are RATES, not realised payoffs. The delay term is the rate multiplied by the agreed extension expressed as a fraction of the 365-day horizon, so a distressed debtor that secures seventy days scores approximately 0.19, not 1.00. A coefficient of 1.00 would yield a payoff of 1.00 only if the debtor obtained the entire horizon, which no observed negotiation approaches.

Setting the distressed rate at 1.00 makes a deliberate scale claim: for a firm in genuine financial difficulty, a full year's forbearance is worth roughly what recovering the principal is worth to the creditor. The purpose is to place the two parties' payoffs on a comparable scale, which matters because the equilibrium-distance measure sums both players' best-response gains; were one side's utility an order of magnitude larger, that sum would combine incommensurable quantities.

**These parameters score behaviour; they do not produce it.** Neither agent observes its own utility function. The debtor's conduct in dialogue is driven by its role prompt and its private reservation floor, so a distressed debtor holds out for a longer extension because its prompt gives it a long floor, not because its delay coefficient is high. The coefficients determine how the resulting outcomes are valued, and therefore what the optimiser learns to prefer, but they do not enter the negotiation itself.

### 2.4 The court fallback, and why it carries RQ3

If negotiation fails, neither party receives zero. Each falls back to its own court outcome, and because those outcomes move in opposite directions with the debtor's solvency, this is where the hypothesised type-dependence enters the payoff structure.

| Parameter | Value | What it does | Basis |
|---|---|---|---|
| Enforcement probability, by ability | 0.65 healthy, 0.40 temporary disruption, 0.20 serious strain, 0.10 near insolvency | Probability the court route actually yields payment; scales the creditor's fallback | Creditor side of the RQ3 mechanism. Ordering grounded: enforcement against a solvent debtor recovers more than against an insolvent one. Levels are anchored to a range, not a point (see 2.6). |
| Judgment penalty, by ability | 0.30 healthy, 0.20 temporary disruption, 0.10 serious strain, 0.05 near insolvency | Cost to the debtor of an adverse judgment; reduces the debtor's fallback | Debtor side of the same mechanism. Ordering grounded: a judgment on the public register impairs access to finance, which matters more to a solvent firm that wants credit than to one already in difficulty. |
| Court delay discount | 0.80 | Discounts the creditor's court recovery for the months it takes to arrive | Captures that court payment is late payment. Set from the civil-procedure timeline below through the creditor's own time weight. |
| Pursuit cost, by invoice band | 0.05 small, 0.03 medium, 0.02 large | Net cost of pursuing, as a fraction of principal | Larger for small invoices, which is what makes pursuit irrational for the smallest debts and reproduces the realistic micro-creditor position. Anchored to the published court fee scale. |
| Court-route duration, by type | 45, 150, 270 days | Time the court process takes, and therefore the delay it grants the debtor | Grounded in civil-procedure timelines: weeks to a default judgment if undefended, months if defended. |

Together these two ability-conditional parameters are the whole of the type-dependence in the payoff structure. If RQ3's interaction appears, this is the channel through which it must act, since the same failure is worth much less to a creditor facing an insolvent debtor than one facing a solvent one.

### 2.5 Horizon and normalisers

The 365-day horizon is a scaling constant with no theoretical content: it exists so that the delay penalty lies on the same zero-to-one scale as everything else. It is not a claim that negotiations run for a year.

### 2.6 What is grounded and what is not

Two classes of parameter must be distinguished, and the distinction is the honest basis on which the study's conclusions rest.

**Orderings are grounded.** That distressed debtors value delay more than stallers, that enforcement works better against solvent debtors, that judgments deter solvent firms more, and that smaller creditors feel delay more keenly, all follow from the evidence reviewed in Chapter 2. These orderings do the analytical work.

**Levels are design choices.** No source supplies the exchange rate between a day of delay and a pound recovered. Levels were set by anchoring everything to recovery equal to one, preserving the grounded orderings, and keeping values simple and evenly spaced, since false precision on synthetic scenarios buys nothing.

One anchor requires explicit qualification. The enforcement-probability levels were originally described as anchored to the proportion of county court judgments ultimately satisfied. On verification, published estimates of that proportion vary between roughly five and fifteen per cent depending on source and reference period, and the underlying figures are not consistently traceable to a primary publication. The least-solvent condition is therefore anchored at the low end of that range rather than to a point estimate. All four values are sensitivity-tested and no conclusion may rest on their exact levels.

The ability vocabulary throughout is the benchmark's: healthy, temporary_disruption, serious_strain, near_insolvency.

### 2.7 Environment

Four creditor tactical states; an eight-round cap, where one round is a creditor message and a debtor reply; the fixed opponent policy version `fixed-debtor-v2`; a tuned opening distribution over three states, the escalation state being excluded from the opening because a first contact does not realistically open by threatening enforcement; the debtor's type, ability and reservation hidden from the creditor; both firms' sizes visible to both parties.

### 2.8 Optimiser

Bayesian optimisation with a Gaussian-process surrogate and a noisy-observation acquisition function, appropriate because each evaluation is a Monte-Carlo estimate rather than an exact measurement. Sixteen quasi-random initialisation points plus the informed prior, then thirty-five evaluations per run. Screening on ten scenarios by two seeds; confirmation on twenty-five scenarios by three seeds over three finalists, with selection always made on confirmed rather than screening scores. Baselines are an evolution strategy and random search at an identical budget, identical prior start and identical common random numbers, so that the comparison is paired.

At this budget and dimensionality the optimiser performs local refinement from an informed prior rather than global search, and no claim implies otherwise. This is the practically relevant regime when each evaluation is a batch of expensive language-model negotiations.

### 2.9 Replication

Five independent runs for each first-step condition, which carry the comparative claims and therefore need replication; three for each best-response condition, whose primary quantity is paired within creditor and so better powered at lower replication; two for each equilibrium-distance condition, which is a secondary measure; three for the weight-zero tuning condition described in Section 2.2. Where the budget forces a choice, replication is protected and search depth is reduced, because interval estimates depend on the number of independent runs rather than the length of any one.

---

## 3. Analysis plan

Primary metric: the **creditor exploitability gap**, the paired fall in creditor reward when the frozen tuned creditor faces its own best-responding debtor instead of the fixed opponent, computed on the sealed test scenarios, per ability condition.

Secondary, in order: the equilibrium-distance measure decomposed by player and reported as a lower bound; performance against a held-out adversary; uplift over baselines; outcome descriptors (settlement, non-settlement, agreed delay, relationship damage, deception incidence).

Reporting: interquartile means with 95 per cent stratified bootstrap intervals, resampling scenarios within strata and then runs, 10,000 resamples. No bare means, no best-of-seeds, no p-values as a decision rule. The unit of replication is the independent tuning run; evaluation seeds are averaged within a run and never counted as replicates. Results are reported unweighted, with a population-weighted secondary row for cross-stratum aggregates only.

Per question. RQ1: confirmed scores across the three optimisers at matched budget, counted in unique charged negotiations, reported with learning curves. RQ2: cross-evaluation of each tuned policy on both conditions, plus a state-usage comparison. RQ3: a fixed-policy ablation contrasting an escalating and a cooperative policy across both debtor types, reporting relationship damage, non-settlement, agreed delay and expected reward, with the interaction as the quantity of interest. RQ4: the exploitability gap as above, with the best-response search curve reported so the tightness of the bound can be judged.

The relationship-weight sweep is reported by re-scoring recorded negotiations at each weight. No claim is made that the optimal policy shifts with that weight, because that would require re-optimisation, which is not funded.

---

## 4. Data and discipline

Scenarios: 200 generated cases, split 120 training, 30 development, 50 test, stratified. Tuning and all development use training and development scenarios only. The test set is unlocked exactly once, in a single batch, after this document is signed, and every access is recorded in a ledger reported as an appendix.

Instruments: the agents under study run on one Anthropic model, fixed by the manipulation check and not changed thereafter. All measurement instruments run on a different provider. The examiner version and its human-calibration agreement statistics are reported; no confirmatory result rests on an uncalibrated instrument.

Human calibration: two independent coders, blind to the intended condition, on a stratified subsample; agreement reported for both the posture assignment and the conduct score. Reduced from the original specification to 30 condensed transcripts on reading-time grounds; disclosed.

---

## 5. Known limitations, declared in advance

Search is local refinement from an informed prior rather than global optimisation: 35 evaluations cannot cover 14 dimensions, and no claim implies otherwise. Replication is modest, so intervals are wide and differences smaller than those intervals are not treated as established. Baselines run on one debtor type. Type-dependence is a two-way contrast, not a gradient. Exploitability is a lower bound because the adversary is found by search. Negotiations are single-shot, so failure routes immediately to the court fallback, whereas a real creditor could continue chasing. The relationship measure is an instrument-scored proxy for a construct that is genuinely inter-temporal.

---

## 6. Phase B contingency

If further compute becomes available, extensions are pre-registered as a separate addendum and reported alongside, never in place of, the results above: additional replication reported as interval tightening, a held-out common adversary enabling comparison between creditor policies, the completed re-tuned weight sweep, a short alternating best-response sequence, and an explicitly labelled transfer test on a second model. Any second unlocking of the test set is disclosed in the ledger.
