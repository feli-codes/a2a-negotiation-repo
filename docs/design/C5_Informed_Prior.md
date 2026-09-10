# C5 Informed Prior: Creditor Transition Matrix (BO Warm Start)

## Purpose

This element supplies the informed prior for the creditor strategy in the three-agent late-payment negotiation simulator. The creditor strategy is a row-stochastic 5x5 transition matrix over five legal-tactical states. Each row gives the probability of moving to each next state given the current state. The creditor opens each six-round negotiation in a fixed state S2 (Cooperative-Firm).

The matrix below is the warm start for the Bayesian optimisation (BO) loop in element C3. It encodes a defensible, theory-grounded creditor strategy so that BO begins from a sensible region rather than a random point. It is not a fitted or empirical object.

**Every number below is DESIGN.** These are starting points, not grounded quantities. BO will refine them, and they can be sensitivity-tested. The synthetic scenarios mean the prior only needs to be reasonable, not precise.

The five states:

- **S1 Cooperative-Soft (Yielding):** low own-concern, high other-concern; accommodating, flexible on terms.
- **S2 Cooperative-Firm (Problem-solving):** high own-concern, high other-concern; firm on the debt, collaborative on a route to payment. Opening state.
- **S3 Statutory-Invoking (Contending, lower rung):** cites the Late Payment of Commercial Debts (Interest) Act 1998 (statutory interest, fixed-sum compensation, cost recovery) as leverage, still short of legal action.
- **S4 Concession-Trading (Compromising):** exchanges concessions to close, for example a discount or an instalment plan against a firm commitment.
- **S5 Legal-Threatening (Contending, upper rung):** signals formal recovery, a statutory demand or court proceedings.

## Initial-state distribution (ADDED 28 July 2026; the opening state is now tuned, not fixed)

Supersedes the fixed-S2-opener rule. The creditor's opening state is drawn from a tuned initial distribution over the four active states, warm-started from the prior below. This adds 3 free parameters (4 states summing to 1).

| Opening state | Prior probability |
|---|---:|
| S2 Cooperative-Firm | 0.55 |
| S3 Statutory-Invoking | 0.28 |
| S4 Concession-Trading | 0.17 |

S5 is excluded from the opener support (revised 28 July 2026). A creditor's first contact on an overdue invoice realistically states the position and asks for payment; opening by threatening court is a posture one escalates to, not one anyone opens with. It also removed the main source of collisions with the mandatory opening-offer guard. S5 remains fully available from position 2 onward, so the escalation channel that H3 depends on is unaffected.

Rationale. With negotiations running only about three creditor turns, a fixed opener removed roughly a third of the policy's expressive choices, which is the dominant constraint on how much the policy can differentiate at all. At four states the policy is 12 free parameters, so 3 more is cheap and buys expressiveness exactly where it is scarcest. It is also arguably more realistic than the fixed opener: on a long-overdue invoice a creditor may well open by asserting the statutory position rather than warmly, and the prior keeps an outright opening threat rare at 0.05. Every number is DESIGN and will be refined by the optimiser.

Consequence to handle, flagged for CODE. The earlier exclusion of position 1 from the C6 gate metrics was justified on the grounds that the creditor always opens in S2, so no other state ever occupies position 1 in a real negotiation. That justification no longer holds. It does not require a re-run: the position-1 diagnostic was already computed and set aside, and position 1 is if anything the easier case for separation, since there is no dialogue history to dilute the fragment (parse rate was 1.000 and the opening-offer collision rate 0.000). Report the position-1 separation figures from the existing artefacts as supporting evidence that the states separate at the opening turn too. Only if those figures show position 1 failing does a re-run arise.

## Default prior matrix (DESIGN)

Rows are the current state, columns the next state. Each row sums to 1.

| From \ To | S1 Soft | S2 Firm | S3 Statutory | S4 Trading | S5 Legal |
|-----------|--------:|--------:|-------------:|-----------:|---------:|
| **S1 Soft**      | 0.30 | 0.45 | 0.10 | 0.13 | 0.02 |
| **S2 Firm**      | 0.10 | 0.45 | 0.20 | 0.20 | 0.05 |
| **S3 Statutory** | 0.05 | 0.20 | 0.30 | 0.25 | 0.20 |
| **S4 Trading**   | 0.08 | 0.25 | 0.12 | 0.45 | 0.10 |
| **S5 Legal**     | 0.02 | 0.08 | 0.15 | 0.30 | 0.45 |

## Per-row rationale (DESIGN)

- **S1 Soft:** Mass sits on returning to problem-solving (S2, 0.45), with limited persistence in yielding and near-zero jump to legal threat. A soft posture should not collapse into contention; it recovers to firm collaboration. Grounded in the Dual Concern Model's preference for problem-solving when both concerns are held (Pruitt, Rubin and Kim, 1994).
- **S2 Firm:** The opening and modal state persists (0.45) and keeps escalation graduated: equal, moderate weight on statutory invocation (0.20) and concession-trading (0.20), only a small weight on legal threat (0.05). This enacts the principled-negotiation stance of opening cooperatively and holding firm on substance while staying flexible on the route (Fisher and Ury, 1991).
- **S3 Statutory:** A pivot row. Sizeable weight de-escalates toward trading (0.25) and problem-solving (0.20) if the debtor reciprocates, with a matched readiness to escalate to legal threat (0.20). This is graduated reciprocity: respond to cooperation with cooperation and to non-cooperation with a measured firmer move (Axelrod, 1984; Lewicki, Barry and Saunders, 2020).
- **S4 Trading:** A closing state that persists (0.45) to keep exchanging, with a strong path back to problem-solving (0.25) and only modest escalation. Compromising is used to close deals, not to open hostilities (Lewicki, Barry and Saunders, 2020).
- **S5 Legal:** Firm persistence (0.45) but a deliberate off-ramp: the largest exit weight goes to concession-trading (0.30). A threat should preserve a face-saving route to settlement rather than lock in escalation (Pruitt, Rubin and Kim, 1994; Fisher and Ury, 1991).

Design constraints encoded across all rows: no row places large mass on S5 except S5 itself (no jumping straight to threats); escalation is monotone-friendly (S2 to S3 to S5) rather than skipping rungs; every contending state retains a visible de-escalation path (reversibility).

## Per-type tilts (DESIGN)

One default prior is given above. For the three debtor types, shift mass rather than restructure:

- **Cooperative debtor:** use the default, or nudge slightly toward de-escalation. In S2 and S3, move roughly 0.05 from the statutory or legal columns into S2 and S4. Cooperation is being reciprocated, so escalation is less warranted.
- **Staller:** greater readiness to escalate. In S2, shift about 0.05 to 0.10 from S2 or S1 into S3; in S3, shift about 0.10 from the de-escalation columns into S5. Delay tactics call for earlier, firmer statutory leverage to create a payment deadline.
- **Distressed debtor:** more caution about escalation, since pressure can push a truly struggling debtor into default or insolvency and backfire on recovery. In S3 and S5, shift about 0.10 from S5 into S4 and S2, favouring instalment-style concession-trading over legal threat.

These tilts are directional priors only. BO tunes each per-type matrix from its own warm start.

## How it plugs into C3 and BO

- The matrix is the **warm-start point** for the BO loop in C3. BO is warm-started from this informed prior rather than initialised at random, which concentrates early sampling near a plausible strategy.
- Provide one warm start per debtor type, applying the tilts above to the default before the BO run for that type.
- The row-stochastic constraint must be preserved by whatever parameterisation C3 uses (for example a per-row softmax or simplex mapping). The prior should be passed as the pre-image under that mapping, or as the initial simplex point, so the warm start lands exactly on the values in the table.
- The fixed opening state S2 means row S2 is exercised every negotiation and dominates early-round behaviour, so it carries the most weight in the objective. Reconcile the state indexing (S1 to S5) and the row or column orientation with C3 before wiring, so the warm-started matrix is not silently transposed.

## Limitations

- All values are DESIGN. They are theory-informed guesses, not estimates from data, and should be reported as such.
- The prior assumes escalation dynamics are Markovian in the five states and ignores round number and debtor history beyond the current state, which the true optimal policy might use.
- The tilts are coarse. If per-type behaviour matters, the tilts should be treated as hypotheses to test, not as settled quantities.
- The five-state abstraction compresses real UK debt-recovery practice (letters before action, statutory demands, mediation) into single states; mapping fidelity is a modelling assumption, not a claim of legal completeness.
- Sensitivity analysis is advised: perturb the prior and confirm BO outcomes are not artefacts of the warm start.

## References

- Axelrod, R. (1984). *The Evolution of Cooperation*. New York: Basic Books.
- Fisher, R. and Ury, W., with Patton, B. (1991). *Getting to Yes: Negotiating Agreement Without Giving In*, 2nd edn. New York: Penguin Books. (First edition Houghton Mifflin, 1981.)
- Late Payment of Commercial Debts (Interest) Act 1998, c. 20. United Kingdom. Available at: https://www.legislation.gov.uk/ukpga/1998/20/contents
- Lewicki, R. J., Barry, B. and Saunders, D. M. (2020). *Negotiation*, 8th edn. New York: McGraw-Hill Education.
- Pruitt, D. G., Rubin, J. Z. and Kim, S. H. (1994). *Social Conflict: Escalation, Stalemate, and Settlement*, 2nd edn. New York: McGraw-Hill.
