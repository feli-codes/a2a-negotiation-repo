# Concept Bridge: Real-World Meaning to Constructed Role

A glossary that links each negotiation, legal, and economic concept in the thesis to its precise job in the simulator, the reward, the utility, or the optimiser. Each entry has two registers: "In the real world" and "In the construct". Use it to keep the plain-English meaning and the mathematical role distinct in the methods chapter.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually".

---

## 0. A note on the letter-number labels (A1, B3, D2, ...)

These are not concepts. They are index handles from the element inventory in the definition plan, grouped by family: A framing, B the game, C policies, D rewards and utilities, E measurement, F optimiser, G data, H models and compute, I protocol, J validation gates. So "D2" means "the second item in the rewards-and-utilities family", which is the creditor breakdown payoff. When a document says "D2 is resolved", it means that specific open question now has an answer.

---

## 1. Outcomes and alternatives

Breakdown.
- In the real world: the talks fail and no agreement is reached.
- In the construct: one of three terminal outcomes (accept, breakdown, timeout). It is reached when an agent issues walk_away. It routes both agents to their outside-option payoffs and is recorded on the Resolution axis as Broken-Down.

Outside option, also called BATNA (Best Alternative To a Negotiated Agreement).
- In the real world: what each side does if they do not agree. The creditor pursues a collection agency or the court; the debtor faces that process and gains delay. It is the source of bargaining power: how willing you are to walk depends on how good your alternative is.
- In the construct: the payoff assigned to the breakdown outcome in each agent's reward or utility. "Outside option", "BATNA", and "breakdown payoff" are the same construct seen from negotiation theory versus the reward sheet. It anchors the range of deals each agent will rationally accept.

Creditor breakdown payoff (decision D2, resolved by D5).
- In the real world: what the creditor walks away with if talks fail. Not zero, because it keeps the right to pursue the debt; its fallback is the expected net value of the court route.
- In the construct: the value the Recovery term takes on a breakdown episode, set to the expected court BATNA. If it were zero, the optimiser would rank every deal above walking away and the policy would over-concede. The grounded BATNA makes the policy accept only deals that beat the court route.

Debtor reservation (field debtor_reservation_days).
- In the real world: the debtor's bottom line on the timeline, the shortest extension it will accept before it prefers to let the matter go to court.
- In the construct: a hidden scenario field that acts as the debtor's acceptance threshold. The debtor accepts only offers at or beyond it; it is the point where the deal's value equals the outside option's value. With the creditor target it bounds the bargaining range, and it prevents a degenerate stall-forever strategy by giving the debtor a defined indifference point.

Creditor target (field creditor_target_days).
- In the real world: the timeline the creditor would ideally get paid on (fast).
- In the construct: the creditor's private ideal, the favourable end of the bargaining range. It is a reference for how good a settlement is, not a hard threshold.

ZOPA, the zone of possible agreement, or bargaining range.
- In the real world: the set of deals both sides prefer to walking away.
- In the construct: the overlap between what the creditor will accept (at or better than its BATNA and near its target) and what the debtor will accept (at or beyond its reservation). The court-cost structure is what guarantees this overlap exists and prevents degenerate stonewalling.

---

## 2. The creditor reward and the debtor utility

Creditor reward.

  R = 1.0 x Recovery - 0.2 x (days / d_max) - 0.1 x (conceded / chip_value) - w_rel x ((RelDamage - 1) / 4)

- Recovery.
  - Real world: how much of the money owed the creditor actually secures.
  - Construct: a fraction of principal recovered on a settlement, or the court-BATNA value on a breakdown. The dominant positive term.
- days / d_max (the time term, weight 0.2).
  - Real world: getting paid sooner is worth more (cash flow, time value).
  - Construct: a normalised penalty on the agreed timeline, days divided by the maximum horizon, so longer settlements score lower.
- conceded / chip_value (the chip term, weight 0.1).
  - Real world: waiving the statutory interest and costs you are owed is a real giveaway.
  - Construct: the share of the statutory chip the creditor surrendered, normalised by the chip's value, penalised so concessions are not free.
- w_rel x relationship damage (the relationship term).
  - Real world: pushing too hard can sour a commercial relationship, which has a cost.
  - Construct: the examiner's relationship-damage score (1 to 5), rescaled to 0 to 1, times the weight w_rel, swept over {0, 0.15, 0.3, 0.6} and reported with and without. It is a uniform conduct proxy, decoupled from firm size, and it is the optimiser's signal to use harsh states sparingly.

Debtor utility (relationship weight zero, the worst-case adversary).
- Delay achieved.
  - Real world: the debtor benefits from paying later, keeping cash longer.
  - Construct: a positive term rising with the days it secures.
- Chip avoided.
  - Real world: the debtor benefits from any statutory interest and costs the creditor waives.
  - Construct: a positive term for the share of the chip conceded to it.
- Court BATNA.
  - Real world: the value of its outside option, forcing the court route.
  - Construct: the breakdown reference point in its utility, the same court-BATNA quantity from the debtor's side.

---

## 3. The legal levers and the grounding parameters

The chip (action statutory_concession in {none, partial, full}; field chip_value_gbp).
- In the real world: the statutory interest plus the fixed compensation (and recoverable costs) the creditor is legally owed on top of the principal, which it can waive as a sweetener.
- In the construct: a transactable lever. chip_value_gbp is its size; the action sets how much is traded. It is what makes the negotiation more than timing alone, and surrendering it is what the chip term in the reward penalises.

Statutory interest (11.75% as of June 2026, base 3.75% plus 8%).
- In the real world: the interest the Act entitles the creditor to on a late commercial debt.
- In the construct: a grounded input to the chip value and to the court-BATNA recovery. Confirmed current, validating the benchmark's hardcoded rate.

p_enforce(ability).
- In the real world: the chance the court route actually results in payment, which is low in aggregate (about 80.7% of judgments go unsatisfied) and depends on debtor solvency.
- In the construct: a parameter scaling the creditor's court-BATNA recovery by the likelihood of success, conditioned on ability. A design parameter anchored to the aggregate floor, to be sensitivity-tested. It is the creditor-side half of the RQ3 mechanism: high for a solvent staller, low for a near-insolvent debtor.

ccj_penalty(ability).
- In the real world: the cost to the debtor of a County Court Judgment, namely impaired access to finance and winding-up risk, which weighs more on a solvent firm that wants credit.
- In the construct: a term reducing the debtor's court-BATNA value, conditioned on ability. A design parameter and the debtor-side half of the RQ3 mechanism.

Court costs and enforcement fees.
- In the real world: issue and hearing fees (EX50), High Court Enforcement Officer staged fees, and the creditor's own time.
- In the construct: a cost term in the creditor BATNA, large relative to small invoices and small relative to large ones, which is why pursuit is irrational for sub-£1,000 debts.

---

## 4. Policy, optimisation, and game-theory terms

Tactical states (S1 to S5 for the creditor, D1 to D5 for the debtor).
- In the real world: postures a negotiator can adopt, from cooperative-soft through statutory-invoking to legal-threatening, grounded in the Dual Concern Model.
- In the construct: discrete states; each carries a prompt fragment that sets the turn's posture. They are the vocabulary the policy operates over.

Policy (the transition matrix).
- In the real world: a negotiator's strategy, how it moves between postures as the conversation unfolds.
- In the construct: a row-stochastic 5 by 5 matrix over the states, 20 free parameters, that governs which state the agent occupies each turn. This matrix is the object the optimiser tunes and the independent variable of the study.

Bayesian optimisation.
- In the real world: a sample-efficient way to search for a good strategy when each trial is expensive and you have no gradient.
- In the construct: the tuner that adjusts the transition matrix to maximise the reward over the scenarios, using a surrogate model and an acquisition rule rather than brute-force search.

Best response.
- In the real world: the strategy that does best against a fixed opponent.
- In the construct: the policy the optimiser finds for one agent when the other is frozen. Step 1 best-responds the creditor to a fixed debtor; Step 2 best-responds the debtor to the frozen creditor.

Exploitability gap.
- In the real world: how much a fixed strategy can be taken advantage of once the opponent adapts to it.
- In the construct: the drop in the creditor's payoff when the debtor is optimised to best-respond against it, the headline RQ4 quantity, reported as a lower bound because the best response is approximate.

NashConv.
- In the real world: how far a pair of strategies is from a stable equilibrium where neither side wants to deviate.
- In the construct: the sum of both players' best-response gains at the tuned profile. Step 2 gives the debtor's gain; one extra best-response run gives the creditor's; their sum is NashConv, decomposed by player and reported as a lower bound.

---

## 5. One-line summary of the chain

The scenario sets the facts and the hidden type; the policy picks states; the states drive the dialogue; the dialogue produces an outcome (accept, breakdown, timeout); the outcome and the examiner score feed the reward and the utility; breakdown routes to the court BATNA grounded in D5; and the optimiser tunes the policy against that reward. Every real-world concept above is one link in that chain.
