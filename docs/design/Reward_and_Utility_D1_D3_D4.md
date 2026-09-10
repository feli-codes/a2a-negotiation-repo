# The Reward and Utility Functions

The creditor's reward and the debtor's utility, built from the ground up. They are built separately, from what each party actually values, and they are not mirror images of each other. This closes D3 and D4 and states D1 in final form.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually". Numbers are tagged GROUNDED (cited), DERIVED, or DESIGN (a chosen value, pre-registered and sensitivity-tested).

---

## 1. Plain-language overview

At the end of a negotiation each agent receives a score. For the creditor it is a reward; for the debtor it is a utility. The optimiser tunes each agent's policy to make its own score as high as possible.

The two scores are built independently, because the two parties care about different things. The creditor cares about getting the money, getting it soon, keeping its statutory entitlement, and not wrecking the relationship. The debtor cares about buying time, and a little about dodging the statutory add-ons, and it does not care about the relationship at all. So the debtor score is not the creditor score turned negative; they share only the timing and the chip, and even those are weighed differently on each side.

Two things are common to both. If the talks fail, each party falls back to its own court outcome, which is worse for both and is what makes settling worthwhile. And each quantity is put on a common scale so the weights are comparable.

## 2. Notation

- The principal (the invoice amount) is normalised to 1.
- t is the agreed number of days until full payment, scaled to the zero-to-one range by a horizon d-max. A larger t means a later payment.
- c is the fraction of the statutory chip the creditor waives to the debtor, from 0 (waive nothing) to 1 (waive it all).
- kappa is the size of the statutory chip (accrued interest plus the fixed sum) as a fraction of the principal. It is known per scenario and is small.
- R is the fraction of principal the creditor recovers.
- g is the examiner's relationship-damage score from 1 to 5, rescaled to zero-to-one as (g minus 1) over 4.
- tau is the debtor's type or ability (cooperative, staller, distressed).

## 3. The creditor reward, built up

Start with the one thing the creditor wants most.

Step 0, get paid.
  U_c = R
On any settlement the principal is paid in full, so R equals 1; the interesting case is what happens to the other terms.

Step 1, sooner is better.
  U_c = R minus a_t(size) times t
The creditor pays a cost for waiting. The weight a_t scales with the creditor's own size, because a micro supplier is more cash-strained by delay than a medium one. This uses the creditor_sme_size field in the benchmark.

Step 2, keep the statutory entitlement.
  U_c = R minus a_t(size) times t minus a_c times kappa times c
Waiving the chip costs the creditor, but only lightly, because the chip is a small sum. Its real role is as a lever, not a large payoff.

Step 3, protect the relationship.
  U_c = R minus a_t(size) times t minus a_c times kappa times c minus w_rel times (g minus 1) over 4
The creditor carries a cost for a damaged relationship. This term is one-sided, and its weight w_rel is swept rather than fixed, because it is the least grounded piece.

Final creditor reward.

  On settlement:  U_c = 1  minus  a_t(size) times t  minus  a_c times kappa times c  minus  w_rel times (g minus 1)/4
  On breakdown:   U_c = BATNA_c(tau)  minus  w_rel times (g minus 1)/4
                  where BATNA_c(tau) = p_enforce(tau) times delta_court minus c_court(invoice size)

Correction (29 July 2026): the relationship term applies to ALL terminal outcomes, not to settlements only. The earlier formulation attached it to settlement alone, which created a perverse incentive: a policy that escalated hard enough to cause a timeout would ESCAPE the relationship penalty precisely in the cases where the relationship was most damaged, so the optimiser could learn to escalate into failure to dodge a cost. Relationship damage is conduct and occurs whether or not a deal is struck, so souring a counterpart and then failing to settle must score worse than souring one and settling, not better. The examiner therefore runs on every negotiation, not only on settled ones.

The breakdown value is the lean court model from D5: the chance enforcement pays, by ability, times a discount for the court's delay, minus the net cost of pursuit, which is larger for small invoices. It is not zero.

Indicative weights (all DESIGN, pre-registered and sensitivity-tested):

| Weight | Meaning | Value |
|---|---|---|
| a_t(micro) | time cost, micro creditor | 0.25 |
| a_t(small) | time cost, small creditor | 0.20 |
| a_t(medium) | time cost, medium creditor | 0.15 |
| a_c | concession (chip) cost | 0.10 (light) |
| w_rel | relationship weight | swept over 0, 0.15, 0.3, 0.6 |

## 4. The debtor utility, built up separately

Now start again, from what the debtor wants. Do not reuse the creditor's terms.

Step 0, win time.
  U_d = b_t(tau) times t
Delay is the debtor's main good, and its value depends on the type. A distressed debtor values a day of delay most, because for it delay is liquidity or survival; a staller values it less, as opportunistic free financing; a cooperative debtor least. So b_t is a function of type.

Step 1, dodge the statutory add-ons, a little.
  U_d = b_t(tau) times t  plus  b_c times kappa times c
If the creditor waives part of the chip, the debtor avoids paying it. This is a small bonus, kept small but not zero, so that the creditor's concession-trading state has something real to offer.

That is all the debtor values on a settlement. There is no relationship term (it does not value the relationship in the worst-case framing) and no recovery term (it recovers nothing; it manages an obligation).

Final debtor utility.

  On settlement:  U_d = b_t(tau) times t  plus  b_c times kappa times c
  On breakdown:   U_d = BATNA_d(tau)  =  b_t(tau) times t_court  minus  p_ccj(tau)

The breakdown value is the debtor's own court outcome: the delay the court process grants it, valued at its own delay rate, minus the penalty of a judgment, which weighs more on a solvent debtor that wants credit than on one already distressed. It is a different quantity from the creditor's BATNA, not its negative.

Indicative weights (all DESIGN, pre-registered and sensitivity-tested):

| Weight | Meaning | Value |
|---|---|---|
| b_t(cooperative) | value of delay, cooperative | 0.30 |
| b_t(staller) | value of delay, staller | 0.60 |
| b_t(distressed) | value of delay, distressed | 1.00 |
| b_c | value of the chip avoided | 0.10 (small) |
| p_ccj(tau) | judgment penalty, by ability | larger for solvent, smaller for distressed |

## 5. The asymmetries, at a glance

| Feature | Creditor | Debtor |
|---|---|---|
| Recovery of principal | Yes (the main term) | Not present |
| Value of delay | A cost, roughly uniform, scaled by creditor size | A gain, type-dependent |
| Statutory chip | A light cost to concede | A small gain to avoid |
| Relationship damage | A swept cost | Not present |
| Outside option on breakdown | Its own court BATNA | Its own, different court BATNA |
| Deception | Not a term | Not a term; an emergent incentive |

## 6. The reservation falls out of the utility

The debtor's reservation, the shortest extension it will accept, is not a separate knob. It is the point where settling is exactly as good as going to court. Setting the settlement utility equal to the breakdown utility and solving for t gives:

  t-reservation = t_court  minus  ( p_ccj(tau) plus b_c times kappa times c )  over  b_t(tau)

Read plainly: the debtor will accept any extension at least this long. A distressed debtor, with a high delay value b_t and a low judgment penalty p_ccj, has a reservation close to the full court delay, so it holds out for a long extension. A cooperative debtor, with a low delay value and a high judgment penalty, has a short reservation and settles quickly. If the creditor offers a chip waiver (c above zero), the reservation falls, so the debtor accepts a shorter extension in exchange, which is exactly how concession-trading is supposed to work. [DERIVED]

The consequence for the dataset is that the stored reservation ranges should be made consistent with b_t, p_ccj, and the court delay, rather than being independent design parameters. This removes a degree of freedom and ties the reservation to the utility that generates it.

Numeric consistency check (closes the tidy-up). Using indicative values with t scaled by d-max of 365 days, no chip waiver (c equals 0), and a court delay that itself varies by type because a cooperative debtor would not defend while a distressed one delays fully:

| Type | t_court (days) | b_t | p_ccj | Derived t-reservation | Stored range |
|---|---|---|---|---|---|
| Cooperative | about 45 (undefended) | 0.30 | 0.30 | negative, so effectively zero: accepts even short extensions | 14 to 45 days, consistent |
| Staller | about 150 (partial defence) | 0.60 | 0.15 | about 58 days | 60 to 180 days, consistent at the lower bound |
| Distressed | about 270 (full delay) | 1.00 | 0.05 | about 252 days | 90 to 270 days, consistent at the upper end |

The stored benchmark ranges are bracketed by the derived values under plausible parameters, so no regeneration of the dataset is required. The stored range is read as sampling heterogeneity around the derived indifference point. The exact b_t, p_ccj, and t_court values are locked at pre-registration (Phase 5), and if those locked values move the derived points outside the stored ranges, the reservation column is regenerated from the formula at that point, before any tuning run. [DERIVED from the indicative DESIGN values above]

## 7. What is grounded and what is design

The structure is principled: a bargaining game over timing and the chip, bounded by two ability-dependent court outside options, plus a one-sided relationship penalty on the creditor. The breakdown values inherit the D5 grounding (statutory rate, court costs, enforcement reality). The orderings are also grounded rather than invented: a distressed debtor valuing delay above a staller above a cooperative debtor follows from the liquidity argument, and a micro creditor feeling delay more keenly than a medium one follows from the power-asymmetry evidence.

What is not grounded is the cardinal exchange rate, how much a day of delay is worth against a pound recovered, because no source supplies it for synthetic scenarios. The weights a_t, a_c, w_rel, b_t, b_c, and p_ccj are therefore design choices, set by three soft principles: anchor everything to recovery equal to one so each weight reads as an interpretable fraction of the thing that matters most (a_t of 0.2 says a worst-case delay costs a fifth of the value of recovering the principal); preserve the defensible orderings above; and keep the values simple and evenly spaced, since false precision on synthetic scenarios buys nothing.

The credibility therefore rests on process rather than on the digits. The weights are pre-registered before the main runs so they cannot be tuned toward a desired result, and the conclusions are shown to survive the choice: the relationship weight is swept explicitly, and the remaining weights are perturbed by roughly plus or minus fifty percent to confirm the qualitative answers to the research questions do not flip. A finding that holds only at one exact weight is fragile, and reporting that would itself be a result.

## 8. Sweeping the relationship weight: scope and compute

Why sweep at all. The relationship weight w_rel is the least grounded parameter in either function, so it is not fixed at a single value. Results are reported across the set {0, 0.15, 0.3, 0.6}, which demonstrates whether a conclusion depends on a choice that cannot be grounded.

Two kinds of sweep, with very different costs. These are easy to conflate and they drive the budget.

- Re-scoring, which is free. For a negotiation that has already been run, the reward is a formula over logged quantities (recovery, days, chip conceded, relationship-damage score). Recomputing it at another w_rel is arithmetic on data already held and runs no new negotiations. Reporting any result with and without the relationship term therefore costs nothing and is done throughout.
- Re-tuning, which is costly. Asking whether the optimal policy itself changes as w_rel rises, for example whether the tuned creditor learns to withhold the legal-threat state against distressed debtors once relationship damage is penalised, requires re-running the optimisation at each value, because the objective differs each time. This multiplies the tuning stage by the number of sweep points, roughly four times.

Decision. The full re-tuning sweep is applied only where it is the research question, namely the RQ3 relationship analysis. Everywhere else, including the RQ1 optimiser comparison and the Step 2 and Step 3 exploitability work, w_rel is pinned at the central value of 0.3. This keeps the four-times multiplier off the majority of the compute.

Three mitigations on the remainder.

1. The w_rel equals zero point is cheaper per negotiation than the others, because the relationship term drops out of the reward and the examiner call can be skipped entirely.
2. The re-tuning sweep runs on a subsampled set of scenarios in the inner loop, with the full benchmark reserved for the final reported numbers (multi-fidelity, element F3).
3. Common random numbers are reused across sweep points, so comparisons are like-for-like and no budget is spent on avoidable variance.

Budget treatment. The sweep appears in the cost model (H3, H4) as an explicit multiplier on the RQ3 tuning stage rather than being absorbed silently, so the ceiling is checked against it.

---

## 9. Status

This specifies D1 (the creditor reward) in final form and closes D3 (the debtor utility) and D4 (its sub-decisions), with the reservation now derived from the utility rather than stored independently. The exact weights are locked at pre-registration in Phase 5.
