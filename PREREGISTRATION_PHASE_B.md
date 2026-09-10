# Phase B pre-registration addendum

**Status: SIGNED AND IN FORCE.** Signed by: Felicia Preuss-Neudorf. Date: 19 August 2026.

This addendum is written **before any Phase B result exists**. It is a separate document
from `PREREGISTRATION.md`, which remains unaltered. Phase B results are reported
**alongside** Phase A and never in place of it, per PREREGISTRATION Section 6.

---

## 1. Why Phase B exists, and what changed

Phase A's confirmatory programme is complete. Its analysis produced one finding that was not
anticipated by the signed design and that reorganises the interpretation of all four research
questions:

> Across 10,148 cached negotiations, the settled-versus-breakdown term carries **88.2%** of
> reward variance; relationship damage 4.6%, delay 0.3%, concessions 0.0%. Settlement rate
> correlates with creditor reward at **r = +0.982** across policy-condition cells, and a
> single-variable regression gives slope 1.02 with **R² = 0.88**. This holds at every
> relationship weight in the sweep, including zero, and on the development corpus as well as
> the test corpus.

Phase A also produced a two-point contrast suggesting that the training environment governs
generalisation: policies tuned against the distressed condition outperform policies tuned
against the staller condition **on both conditions**, including the staller condition the
latter were optimised for.

Phase B exists to test the second observation properly and to complete the equilibrium
picture. **It is exploratory throughout.** No Phase B result may alter, qualify or replace a
Phase A confirmatory claim.

---

## 2. Hypotheses

**HB1, curriculum ordering.** Generalisation quality is ordered by the difficulty of the
training environment, where difficulty is indexed by the settlement rate achievable in that
environment. Specifically, mean out-of-condition performance is ordered

> cooperative-tuned < staller-tuned < distressed-tuned

**HB1 is not supported** if the cooperative-tuned policies' mean out-of-condition performance
equals or exceeds that of the staller-tuned policies.

**HB2, degenerate training signal.** In an environment where settlement occurs at a high rate
regardless of policy, the objective carries insufficient variance for the optimiser to
improve upon its initialisation.

**HB2 is supported** if the spread of the cooperative arm's **30 screening-stage scores** is
less than 0.02. That threshold is of the same order as five times the seed-to-seed spread
already observed in the staller arm (0.0037), so a spread beneath it cannot be distinguished
from evaluation noise.

*Amended 20 August 2026 by Amendment 4, before any Phase B result exists: the measured quantity
is now named precisely and an arithmetically false justifying clause is removed. The threshold
of 0.02 is unchanged.*

HB1 and HB2 are **mutually exclusive in practice**: if HB2 holds, the cooperative arm cannot
supply a meaningful point for HB1's ordering, and the arm terminates after one run. Both
outcomes are informative and both are reported. Recording this in advance prevents either
being presented as the intended result after the fact.

**HB3, equilibrium distance.** The profile (tuned creditor, best-responding debtor) sits
further from equilibrium in the distressed condition than in the staller condition.

**HB3 is not supported** if the estimated NashConv is equal or larger in the staller condition.

---

## 3. The experiments

### 3.1 The fixed-policy frontier

**Three further hand-written creditor policies**, spanning the taxonomy between the existing
COOP and ESC extremes, evaluated on all three debtor conditions on the test split at S=2.

**Purpose.** Phase A's claim that optimisation adds little over competent fixed conduct rests
on a single hand-set policy at a single point in a fourteen-dimensional space. Three further
points establish where the escalation cliff falls and how much reward is reachable without
optimisation.

**Specification, fixed now.** The three policies interpolate the escalation-state mass between
COOP's hard zero and ESC's concentration, at approximately 0.10, 0.20 and 0.30 escalation mass,
with the remainder distributed as in COOP. Exact matrices are committed before execution and
are not adjusted after any result is seen.

**No comparative claim** is drawn from any single frontier point. The object of interest is
the shape of the curve.

### 3.2 The cooperative-tuned arm

**Staged.** One run first. Its confirmed-score spread decides whether the arm continues.

- **Run 1.** Tune a creditor against the cooperative condition on training scenarios, same
  driver, same 30-evaluation budget, same 12-point Sobol initialisation, same informed prior,
  same screen-then-confirm structure as every Phase A Step 1 run.
- **Stop rule (HB2).** If the spread of the 30 **screening-stage** scores is less than 0.02
  (see §2 as amended by Amendment 4), the arm **terminates**.
  HB2 is reported as supported, HB1 is reported as untestable for want of a third point, and
  the remaining budget goes to further frontier points.
- **Run 2**, if the arm continues.
- **Run 3 is held back** and released only on the condition in §5.

### 3.3 Cross-evaluation

Each cooperative-tuned policy is evaluated on **all three** conditions. Combined with the
already-executed ruling B row, this completes a 3×3 transfer matrix:

|  | on cooperative | on staller | on distressed |
|---|---|---|---|
| cooperative-tuned | Phase B | Phase B | Phase B |
| staller-tuned | ruling B | Phase A | Phase A |
| distressed-tuned | ruling B | Phase A | Phase A |

### 3.4 Minimal NashConv

**Two runs**, one per condition. Each tunes a **creditor** against the **best-responding
debtor** from that condition, specifically the replicate that achieved the higher debtor
utility.

**The profile is fixed now and is not negotiable after the fact.** NashConv is evaluated at
(tuned creditor, best-responding debtor). It is **not** evaluated at (tuned creditor, fixed
scripted debtor), because the tuned creditor was itself optimised against that fixed debtor,
so the creditor-side term would be near zero by construction and would measure search noise
rather than equilibrium distance.

$$\widehat{\textsc{NashConv}} = \widehat{\delta}_c + \widehat{\delta}_d$$

where $\widehat{\delta}_d$ is taken from the existing Phase A best-response runs and
$\widehat{\delta}_c$ from these two new runs.

**N=1 per condition.** Reported as a point estimate with **no interval**, labelled exploratory.

---

## 4. Estimators, reporting, and what is forbidden

**Evaluation split.** Phase B evaluates on the **test** split. This is justified by a fact
established before Phase B was designed: the 17 cooperative test scenarios had never been
evaluated by any policy in any run, so no result or design decision had touched them. Each
access is ledgered with its reason. The methods chapter states that Phase B constitutes
further authorised accesses beyond the Phase A evaluation, disclosed as such.

**Estimator over replicates.** Median, never maximum. PREREGISTRATION Section 3 forbids
best-of-seeds and the prohibition carries into Phase B. Where N=2, both values are reported
individually and no single figure is promoted.

**Intervals.** Where N≥3, the pre-registered two-stage stratified bootstrap, with the
runs-only cluster bootstrap alongside as a labelled sensitivity. Where N<3, **no interval is
reported**.

**Interquartile mean convention.** Interpolated, as ruled for Phase A.

**Unit of replication.** The independent tuning run. Evaluation seeds are averaged within a
run and never counted as replicates.

**The bound structure carries over.** Every NashConv figure is reported as

$$\widehat{\textsc{NashConv}} \le \textsc{NashConv}\big|_{\Gamma|_\Pi} \le \textsc{NashConv}\big|_\Gamma$$

with the best-response search curves reported alongside, so the tightness of the bound can be
judged.

**Forbidden, stated explicitly so that violation is visible:**

- No Phase B result may be used to re-select, re-designate or re-tune any Phase A policy.
- No Phase A figure may be recomputed, re-scored or restated in light of a Phase B result.
- The NashConv profile in §3.4 is fixed and may not be changed after a result is seen.
- The frontier policies in §3.1 are fixed before execution and may not be adjusted.
- If HB1's ordering fails, it is reported as failed. The predicted direction is recorded here
  precisely so that a reversal cannot be reframed as a different hypothesis.

---

## 5. Budget, staging and stop rules

Phase A closed at **$465.19**. Available: **$144.81** (the unspent cap plus $100 confirmed plus
$10 ruled). The spend cap is raised to **610** by Felicia's own hand before execution.

| Item | Cost |
|---|---|
| Fixed-policy frontier, 3 policies × 3 conditions | ~$9 |
| Cooperative arm, run 1 (probe) | ~$23 |
| Cooperative arm, run 2 | ~$23 |
| Cross-evaluation, 2 policies × 3 conditions | ~$6 |
| Minimal NashConv, 2 runs | ~$44 |
| **Committed total** | **~$105** |
| **Contingency retained** | **~$40** |

**Release condition for cooperative run 3.** The third run is released **only** if the first
two replicates *straddle* the existing arms, meaning one generalises worse and one better than
the staller-tuned mean. If both fall below, HB1's ordering is established at N=2 and a third
run buys symmetry with the other arms rather than evidence; it is not released, and the
asymmetry is disclosed. If HB2 fires on run 1, no further runs are released.

**Spend stop rule.** If committed spend exceeds **$120** before the NashConv runs begin, stop
and raise before continuing.

**The contingency is not a fourth experiment.** It exists because this programme has a
demonstrated rate of operational faults with real cost: a two-day DNS stall, a babysitter
kill-loop that produced four ledger lines in nine minutes, and repeated re-paid waves. It is
retained against that record and is released only for fault recovery.

---

## 6. What Phase B cannot fix, recorded here so it is not claimed later

The Phase A overfitting is not addressed by Phase B and cannot be. Re-tuning after test
results are known, then re-evaluating on the same split, would invalidate the split. The
specific design weakness stands as reported: the confirmation stage selects on 25 scenarios,
which is too narrow to separate policy quality from scenario fit when the response surface is
nearly flat, and both designated policies proved weaker generalisers than undesignated
siblings. The correction, more evaluation breadth at the cost of search depth, belongs in
further work rather than in this programme.

Phase B does not increase replication on the random-search arm, which remains at N=2, nor on
the best-response arms, which remain at N=2 per condition.

Track A, the deception classifier, failed validation against the human coders (ordinal alpha
−0.110 against a human-human benchmark of 0.877, with a systematic upward bias of 0.625
levels). Its numbers are withheld per the ruling of 16 August. Phase B does not revisit it.

---

# AMENDMENT 1 — held-out common adversary and asymmetric NashConv replication

**Added 19 August 2026, before any Phase B result exists.** Funded from the retained
contingency. This amendment adds experiments; it removes and alters nothing above.

## A1.1 The gap this closes

Phase A measured each frozen creditor against **its own** best-responding debtors. Two
consequences follow, and both are limitations rather than results:

1. **Exploitability figures are not comparable across creditors.** Each faced a different
   adversary, so "the distressed creditor is more exploitable" conflates the creditor's
   fragility with the adversary's strength.
2. **Only the two designated creditors were ever tested adversarially.** The other four
   tuned policies have no robustness measurement at all, so robustness cannot be related to
   performance.

PREREGISTRATION Section 6 names "a held-out common adversary enabling comparison between
creditor policies" as a permitted extension. This amendment executes it.

## A1.2 HB4, the robustness transfer hypothesis

Fixing a **single common adversary per condition** and applying it to all six tuned creditors
yields a robustness matrix that mirrors the performance transfer matrix of §3.3.

**HB4.** Robustness to a common adaptive adversary follows the same ordering as performance
transfer: distressed-tuned creditors lose less to a common adversary than staller-tuned
creditors do, in both conditions.

**HB4 is not supported** if the staller-tuned creditors lose equally or less.

**A secondary question, recorded now because it is the one a reader will ask.** Is there a
performance-robustness tradeoff? If the higher-scoring policies are also the more exploitable
ones, the curriculum finding weakens considerably, because the distressed-tuned advantage
would be bought with fragility. The correlation between own-condition test reward and loss to
the common adversary is reported whichever way it falls. **No direction is predicted**, since
the design gives no basis for one.

## A1.3 Specification, fixed now

**The common adversaries are the strongest best-responding debtor per condition, measured by
debtor utility on the test split**, which fixes them as `br_s1` for staller and `br_d1` for
distressed on the figures already committed. Strongest, not median, because the object is a
common yardstick rather than an estimate of a typical opponent, and a weaker yardstick
compresses the differences the matrix exists to reveal. This choice is made before any
Phase B result is seen and may not be revised afterwards.

**The matrix.** Six tuned creditors × two common adversaries, each on its adversary's own
condition scenarios at S=2. Approximately 330 new cells, about $10.

**Reporting.** Loss to the common adversary is the paired fall in creditor reward relative to
the same creditor against `fixed-debtor-v2` on identical cells. Median over policies within an
arm; individual values always shown. No interval at N=3 per arm is claimed beyond the
pre-registered bootstrap where it applies.

## A1.4 Asymmetric NashConv replication

One **further** creditor best-response run in the **distressed** condition only, bringing that
condition to N=2 and leaving staller at N=1. About $22.

**The asymmetry is deliberate and is justified before the result is seen.** The staller
condition's creditor gap is +0.001 and −0.058 across the two Phase A replicates, with a
negative median: there is no material exploitability there to replicate. The distressed
condition's gap is +0.175 and +0.048, a factor of nearly four between replicates, and that
instability is the single weakest number in the robustness account. Replication is spent where
the quantity is both large and unstable.

**This does not buy an interval.** At N=2 both values are reported individually and neither is
promoted, exactly as in §4.

## A1.5 Free additions, no spend

**NashConv across the relationship-weight sweep.** Every NashConv figure is recomputed from
cached records at each weight in the sweep, including zero, and reported as a sensitivity row.
If the equilibrium distance depends materially on the least-grounded parameter in the reward,
that is a limitation and must be visible.

## A1.6 Revised budget

| Item | Cost |
|---|---|
| Committed in §5 | ~$105 |
| Robustness transfer matrix (A1.3) | ~$10 |
| Second distressed creditor best-response run (A1.4) | ~$22 |
| **Total committed** | **~$137** |
| **Contingency retained** | **~$8** |

The contingency falls below the level §5 defended. This is accepted **only** because the two
additions here are evaluation-heavy rather than run-heavy: the matrix is 330 cached-or-new
cells with no optimiser loop, so its failure modes are cheap and resumable, unlike a tuning
run that can lose hours of wall clock. If the cooperative arm terminates under HB2, its
released budget restores the contingency.

## A1.7 What this still does not fix

The common adversary makes creditors comparable **within** the restricted strategy space at
this search budget. It does not make the exploitability estimate tighter: every figure remains
a lower bound on a lower bound per §4, and the search curves are still reported so the
tightness can be judged. Nor does it address the N=2 limitation on the Phase A best-response
arms, which stands.

---

# AMENDMENT 2 — A1.4 withdrawn

**Added 19 August 2026, before any Phase B result exists.** This amendment REMOVES a planned
experiment. It is recorded rather than silently dropped, because a scope reduction decided
after a plan is signed must be as visible as an addition.

## A2.1 What is withdrawn

**A1.4, the second distressed creditor best-response run, is withdrawn.** NashConv remains at
**N=1 per condition** as specified in §3.4. Approximately $22 is released.

## A2.2 Why

**It would not buy an interval.** Section 4 forbids intervals below N=3. Two runs yield two
numbers and a statement about their agreement, not an estimate with uncertainty attached.

**The instability it would demonstrate is already evidenced.** The distressed *debtor*-side
best-response replicates diverge by roughly a factor of four (+0.175 and +0.048 at S=3). The
instability of best-response search in this condition is therefore established from existing
data, and every NashConv figure can carry that caveat without further spend.

**HB3's claim survives at N=1.** The hypothesis concerns the *ordering* of equilibrium distance
between conditions. The staller condition's total is of order 0.02; the distressed condition's
is of order 0.15 to 0.26 depending on where the creditor-side term falls. Search instability
moves the magnitude within that range but does not plausibly reverse an order-of-magnitude
ordering. Replication would sharpen a number that is not load-bearing for the hypothesis it
serves.

## A2.3 Where the released budget goes

**Earmarked, in priority order:**

1. **Cooperative run 3**, if its release condition in §5 fires. That run currently has a
   release condition and no funding, which is an inconsistency this amendment resolves. It
   tests HB1, the most transferable claim in Phase B, whereas the withdrawn run sharpened a
   secondary measure.
2. **Contingency**, if the release condition does not fire, restoring the reserve from about
   $8 to about $30. Amendment 1 conceded that $8 sits below the level §5 defended; this
   partially repairs that.

The released budget may **not** be spent on anything not named here without a further
amendment.

## A2.4 Reporting consequence, fixed now

Every NashConv figure is reported as a single point estimate per condition, labelled
exploratory, with **no interval**, and accompanied by the following statement of known
instability:

> The best-response search in the distressed condition is known to be unstable: the
> debtor-side deviation gain varied by approximately a factor of four across two independent
> search seeds. The creditor-side term is estimated from a single search and is subject to the
> same instability. These figures establish an ordering between conditions and should not be
> read as precise magnitudes.

This wording is fixed now so that it cannot be softened after the numbers are seen.

---

# AMENDMENT 3 — correction to §3.4; NashConv is reported at two profiles

**Added 19 August 2026, before any Phase B result exists.** This amendment **corrects a
modelling error** in §3.4 as originally written. It is recorded in full because the error
would have produced a quantity that is not NashConv at any profile.

## A3.1 The error

Section 3.4 specified

$$\widehat{\textsc{NashConv}} = \widehat{\delta}_c + \widehat{\delta}_d$$

with $\widehat{\delta}_c$ from the new runs and $\widehat{\delta}_d$ "taken from the existing
Phase A best-response runs". **Those two terms are measured at different strategy profiles and
their sum is not NashConv at either.**

NashConv is defined at a profile. Write

- $P_0 = (\pi_c^\star,\ \pi_d^{\text{fixed}})$, the tuned creditor against the scripted debtor;
- $P_1 = (\pi_c^\star,\ \pi_d^{\text{BR}})$, the tuned creditor against its best-responding debtor.

Then:

| Term | At $P_0$ | At $P_1$ |
|---|---|---|
| $\delta_d$ | **exactly the measured Phase A quantity**, since $\pi_d^{\text{BR}}$ is the argmax | $\approx 0$ **by construction**, the debtor has already best-responded |
| $\delta_c$ | small: $\pi_c^\star$ was tuned against $\pi_d^{\text{fixed}}$ | **the quantity the new runs measure** |

The original §3.4 paired $\delta_c(P_1)$ with $\delta_d(P_0)$. At $P_1$ the debtor's further
deviation gain is near zero, so adding the $P_0$ figure double-counts an adaptation that has
already occurred.

## A3.2 The correction: report both profiles as a trajectory

**NashConv is reported at both $P_0$ and $P_1$**, forming two points on an alternating
best-response path in the sense of the double-oracle and policy-space response-oracle
constructions.

$$\widehat{\textsc{NashConv}}(P_0) = \widehat{\delta}_c(P_0) + \widehat{\delta}_d(P_0),
\qquad
\widehat{\textsc{NashConv}}(P_1) = \widehat{\delta}_c(P_1) + \widehat{\delta}_d(P_1)$$

**At $P_0$, both terms are available without new spend.**

- $\widehat{\delta}_d(P_0)$ is the Phase A best-response gain, already measured on the test
  split.
- $\widehat{\delta}_c(P_0)$ is bounded below by the spread among the three Step 1 replicate
  winners, since each is a member of $\Pi_c$ and at least one exceeds the designated median.

**At $P_1$**, $\widehat{\delta}_c(P_1)$ comes from the two planned runs and
$\widehat{\delta}_d(P_1)$ is taken as approximately zero, **with that approximation stated
rather than assumed silently**: the best-response search is itself approximate, so the residual
is a small unmeasured positive quantity and every $P_1$ figure is therefore a lower bound in
one further respect than §4 already records.

## A3.3 A split-mixing caveat, stated now

$\widehat{\delta}_d(P_0)$ is measured on the **test** split. $\widehat{\delta}_c(P_0)$, derived
from Step 1 replicate spread, is measured on the **training-side confirmation** cells. The two
are not on the same evaluation set.

Both figures are reported with their provenance labelled. The training-side estimate is used
as the conservative one. The same construction applied to test-split scores would give larger
values (approximately 0.08 in both conditions), but that figure selects the best policy using
test data and is upward-biased, so it is reported only as an indication of the upper end and
never as the headline.

## A3.4 What HB3 now tests, and what is already visible

HB3 concerns the **ordering** of equilibrium distance between conditions. On existing data,
at $P_0$, using the conservative training-side $\delta_c$ and the median $\delta_d$:

| Condition | $\widehat{\delta}_c(P_0)$ | $\widehat{\delta}_d(P_0)$ | $\widehat{\textsc{NashConv}}(P_0)$ |
|---|---|---|---|
| staller | ≥ 0.0018 | 0.0068 | ≈ **0.009** |
| distressed | ≥ 0.0256 | 0.0549 | ≈ **0.081** |

A ratio of approximately **9**. HB3's ordering is therefore supported by data already in hand,
at no further cost, and the two new runs test something the existing data cannot: **whether one
round of mutual adaptation moves the profile closer to equilibrium or further from it.**

If $\widehat{\textsc{NashConv}}(P_1) < \widehat{\textsc{NashConv}}(P_0)$, adaptation is
stabilising. If larger, it is not. **No direction is predicted**, because the design gives no
basis for one, and recording that absence now prevents either outcome being presented as
expected.

## A3.5 HB4 carries a known asymmetry, disclosed now

The common adversary in each condition was tuned against **one specific** creditor
($\pi_c^\star$, the designated median). Applied to the other two creditors of that condition it
is a genuine held-out adversary; applied to $\pi_c^\star$ itself it is a dedicated one.

The comparison is therefore **biased against the designated creditor** within each triple. This
is disclosed wherever the robustness matrix appears, and the designated creditor's cell is
marked. HB4's ordering is read across the arm medians, where the bias affects one of three
policies in each arm symmetrically.

## A3.6 Citation requirement

The restricted-strategy-space construction on which every Phase B equilibrium figure rests is
**empirical game-theoretic analysis**, and Chapter 2 currently has no citation for it. The
canonical reference is Wellman, *Methods for Empirical Game-Theoretic Analysis*, AAAI 2006.
The existing citations to the double-oracle algorithm, policy-space response oracles,
best-response computation and approximate exploitability remain correct and sufficient for the
alternating-best-response construction of A3.2.

---

# AMENDMENT 4 — pre-flight corrections; frontier matrices committed

**Added 20 August 2026, before any Phase B result exists and before any Phase B spend.** This
amendment fixes two defects in the document's own wording, records the pre-commitment required
by §3.1, and adds two reporting requirements. It changes no threshold, no hypothesis and no
budget line.

## A4.1 The HB2 stop rule named an ambiguous quantity

As originally written, §2 and §3.2 both keyed the stop rule to "the 30 confirmed scores". The
screen-then-confirm structure specified in §3.2 produces **30 screening scores and 3
confirmation scores**. The phrase therefore admitted two readings that would not give the same
answer, and whoever applied the rule would have chosen between them after seeing the data. That
is precisely the discretion pre-registration exists to remove.

**Resolved in favour of the 30 screening-stage scores**, because HB2 is a claim about how much
the objective varies across the search space. The screening stage samples that space; three
finalists do not. Both §2 and §3.2 are amended.

## A4.2 The HB2 threshold carried a false justification

The original clause read "which is below the seed-to-seed spread already observed in the staller
arm (0.0037) multiplied by a factor of five". Since 0.0037 × 5 = 0.0185, and 0.02 is not below
0.0185, the claim was arithmetically wrong.

**The threshold of 0.02 stands unchanged.** Only the false clause is removed and replaced with a
defensible one: 0.02 is of the same order as five times the observed staller seed-to-seed
spread, so a spread beneath it cannot be distinguished from evaluation noise. The correction is
made before any result exists precisely so that it cannot be mistaken for a threshold moved to
suit an outcome.

## A4.3 The frontier matrices are now committed, as §3.1 requires

§3.1 requires that "Exact matrices are committed before execution and are not adjusted after any
result is seen". Until now the specification existed only as prose and the matrices did not
exist. They are committed in `src/negotiation/frontier_policies.py`.

**Construction.** The escalation state is the S5 column. For escalation mass m, each row takes
COOP's own S2/S3/S4 proportions scaled by (1 − m) with m in the S5 column, which is the literal
reading of §3.1's "remainder distributed as in COOP". COOP's first three entries sum to 1.0 in
every row, so every frontier row sums to 1.0 exactly; this is asserted at import time and fails
loudly rather than at spend time.

| Policy | S5 mass | Row 1 |
|---|---|---|
| F10 | 0.10 | [0.540, 0.045, 0.315, 0.10] |
| F20 | 0.20 | [0.480, 0.040, 0.280, 0.20] |
| F30 | 0.30 | [0.420, 0.035, 0.245, 0.30] |

**The opener is held at COOP's (S2) for all three.** This is deliberate: holding it fixed makes
the frontier a one-dimensional family in which escalation mass is the only quantity that varies,
which is what locating an escalation cliff requires. Allowing the opener to move as well would
confound a transition-matrix effect with an opening-move effect across only three points.

**A consequence that must be disclosed wherever the frontier is reported.** ESC differs from
COOP in three respects at once: its S5 mass, its S2/S3/S4 shape, and its opener. This family
varies only the first, so **ESC does not lie on the line these three points trace**. The
frontier is a one-dimensional slice through the taxonomy anchored at COOP, not a path from COOP
to ESC, and the COOP-to-ESC gap is not fully spanned by it. It may not be presented as such.

## A4.4 The two terms of NashConv(P₀) are reported separately, and δ_d leads

A3.2 establishes that both terms of NashConv(P₀) are available without new spend. They are not
of equal evidential quality, and summing them conceals the difference:

| Term | Obtained from | Quality |
|---|---|---|
| δ_d(P₀) | a dedicated best-response search against the fixed debtor | strong: a purpose-built deviation |
| δ_c(P₀) | the spread among the three Step 1 replicate winners | weak: a by-product of search variance |

The δ_c bound is logically valid, since each replicate winner is a member of Π_c and a member
that beats the designated policy exhibits a profitable deviation. But the designated policy is
the **median** of those three replicates, so at least one exceeds it by construction, and the
quantity is nearer to "how much better the luckiest search seed did" than to an adversarial best
response. It is not negligible: 0.0256 of the distressed total of 0.081 is 32 percent of that
figure, and 0.0018 of 0.009 is 20 percent of the staller figure.

**Requirement, fixed now.** The HB3 comparison **leads with δ_d(P₀) alone**:

| Condition | δ_d(P₀), dedicated search, test split |
|---|---|
| staller | 0.0068 |
| distressed | 0.0549 |
| ratio | ≈ 8 |

This is one quantity, obtained the same way in both conditions, measured on a single split, and
it carries HB3's ordering by itself. It also removes the split-mixing problem disclosed in A3.3,
which applies only to the composite. NashConv(P₀) is reported beneath it as the composite, with
both provenances labelled and the δ_c derivation stated in words rather than left implicit.

## A4.5 The common adversary's absolute losses are upward-biased

A1.3 fixes the yardstick as the strongest best-responding debtor by test-split debtor utility.
At N=2 per condition, "strongest" is the maximum of two noisy estimates, which systematically
overstates adversary strength. The reasoning for strongest over median stands: a weak yardstick
compresses the differences the matrix exists to reveal.

**Requirement.** Wherever the robustness matrix appears it carries a statement that absolute
losses are upward-biased by this selection rule, and that only the **ordering** across creditors
is interpreted. The bias is common to every cell, since all six creditors face the same
adversary, so it cancels in the comparison it is used for.

---

# AMENDMENT 5 — a conditional reallocation between the cooperative arm and the NashConv runs

**Added 22 August 2026, after the cooperative probe reported its screening-stage spread and
before any cross-evaluation result exists.** This amendment reverses a refusal I issued on 21
August. It changes no hypothesis, no threshold and no falsification condition, and it does not
increase the committed total.

## A5.1 What this reverses, and on what new information

On 21 August I refused cooperative run 3 in advance, "whatever its section 5 release condition
does", on the ground that funding it would leave under $8 of contingency. That reasoning was
sound on the information then available.

On 22 August the probe supplied information that was not available on 21 August. The
screening-stage spread of every Step 1 run in the programme, computed from cached reports at no
cost, is:

| condition | screening spread |
|---|---|
| cooperative | 0.3190 |
| staller | 0.2498 / 0.3183 / 0.3653, median 0.3183 |
| distressed | 0.3974 / 0.5477 / 0.6313, median 0.5477 |

**The cooperative condition is not the flattest.** It is indistinguishable from staller and both
sit far below distressed. On that measured evidence I recorded, before any cross-evaluation
exists, the expectation that cooperative-tuned policies will land **near** staller-tuned ones
rather than clearly below them.

If that expectation is right, the two cooperative replicates will **straddle** the staller-tuned
arm, which is precisely the case §5 identifies as one that N=2 cannot resolve. I have therefore
recorded an expectation that makes the run I refused more likely to be necessary. Resolving that
before the data arrives is the point of this amendment.

## A5.2 The allocation rule, fixed now and outcome-independent

After cooperative run 2 reports and the §3.3 cross-evaluation is executed:

- **If the two cooperative replicates straddle the staller-tuned arm** in the sense of §5, then
  cooperative run 3 is released, and the §3.4 NashConv runs execute in the **distressed condition
  only**.
- **If both replicates fall below the staller-tuned arm**, HB1's ordering is established at N=2,
  run 3 is not released, and the §3.4 NashConv runs execute in **both conditions** as originally
  specified.

The rule keys on the HB1 replicates, which are a different measurement from the quantity the
NashConv runs produce, so no outcome influences its own funding. It is fixed before either result
exists and may not be revised afterwards.

## A5.3 Why the staller NashConv run is the right thing to give up

Three reasons, and the second is the substantive one.

**HB3's ordering does not depend on it.** The between-condition ordering rests on δ_d(P₀), which
is already measured on cached data and has been independently replicated against a held-out
common adversary. The funded runs measure δ_c(P₁) only.

**The staller P₁ is close to a vacuous object.** In the staller condition the creditor *gained*
when the debtor best-responded, by 0.0015 and 0.0585 across the two replicates. P₁ there is a
profile at which the creditor is already better off than at P₀. The question these runs were
funded to answer, whether one round of mutual adaptation moves the profile toward equilibrium or
away from it, is substantive where adaptation hurt and close to empty where it helped.

**There is no material staller exploitability to trace forward.** The staller creditor gap at P₀
is negative at the median. The distressed condition is where the quantity is large, unstable and
interesting.

## A5.4 Budget

Headroom after cooperative run 2 is approximately $85 against a cap of 610.

| Branch | Items | Cost | Contingency |
|---|---|---|---|
| Straddle fires | cross-evaluation 6, run 3 23, its cross-evaluation 3, NashConv distressed 22 | ~$54 | ~$31 |
| Straddle does not fire | cross-evaluation 6, NashConv both conditions 44 | ~$50 | ~$35 |

Both branches leave a contingency above the level §5 defended. Neither exceeds the committed
total already authorised.

## A5.5 Reporting consequences, fixed now

**If NashConv executes in the distressed condition only**, then NashConv(P₁) exists for that
condition alone. The P₀-to-P₁ trajectory is reported for the distressed condition and **may not
be presented as a between-condition comparison**, because the staller half will not have been
measured. The absence is stated wherever the trajectory appears, with the reason given.

**HB3's between-condition ordering is unaffected**, since it rests on δ_d(P₀) and leads with that
quantity per Amendment 4.4.

**If cooperative run 3 is not released**, the arm closes at N=2 against two arms at N=3, and the
asymmetric replication is disclosed wherever the transfer matrix appears, as §4 already requires.

## A5.6 A reporting requirement discovered after signing, fixed here

δ_d(P₀) is **seed-count dependent** and the pre-registration's HB3 wording was fixed on the
two-seed figures.

| condition | two seeds | three seeds |
|---|---|---|
| staller | 0.0068 | 0.0146 |
| distressed | 0.0549 | 0.0634 |
| **ratio** | **8.1** | **4.3** |

The ordering holds at both. The magnitude does not: the ratio nearly halves. **Both seed counts
are reported side by side**, as the condition attached to the seed top-up already requires for
every other figure, and the ratio is never quoted as a single number. This is direct evidence for
the caveat Amendment 2.4 fixed in advance, that these figures establish an ordering between
conditions rather than precise magnitudes.
