# G3, G4, I2: Reporting Set, Held-Out Protocol, Primary Metric

Status: specification, ready for pre-registration. Date: 22 July 2026.
Scope: what is tuned where, what is reported where, which opponent licenses which claim, and how results are aggregated given a small number of noisy runs.

Tags used throughout: **GROUNDED** (value or practice supported by a cited source), **DERIVED** (follows arithmetically from the design), **DESIGN** (a chosen value, defensible but ours).

---

## 0. Notation

| Symbol | Meaning |
| --- | --- |
| `S_train` | 150 training scenarios (stratified by debtor type, invoice band, days-overdue band) |
| `S_test` | 50 held-out test scenarios, same stratification |
| `S_dev` | internal validation subset carved out of `S_train` (see G3) |
| `w_s` | population weight of scenario `s` (re-weights the balanced benchmark to the real-world distribution) |
| `pi_c0` | unguided-LLM creditor baseline (posture-neutral prompt, no tuned policy) |
| `pi_d0` | fixed baseline debtor used as the Step 1 frozen opponent |
| `pi_c*n` | creditor policy from independent tuning run `n` (Step 1, tuned against `pi_d0`) |
| `pi_dBR(n)` | debtor best response to `pi_c*n` (Step 2) |
| `pi_cBR(n)` | creditor best response to `pi_dBR(n)` (Step 3, one extra run per ability condition) |
| `H` | held-out common adversary set (debtor policies never tuned against any evaluated creditor) |
| `n = 1..N` | independent tuning runs (the unit of statistical replication) |
| `k = 1..K` | evaluation seeds inside a fixed common-random-number block |
| `U_c`, `U_d` | creditor and debtor utilities per the D1/D3/D4 specification |

Per-scenario evaluation score, averaged over the evaluation seed block:

```
Ubar_c(pi_c, pi_d; s) = (1/K) * sum_k U_c(pi_c, pi_d; s, k)
```

---

## 1. G3: The Final Reporting Set

### 1.1 Split roles, stated once

| Split | Size | Used for |
| --- | --- | --- |
| `S_train` minus `S_dev` | 120 scenarios (DESIGN) | Bayesian optimisation of the creditor (Step 1), of the debtor best response (Step 2), and of the extra creditor best response (Step 3); inner-loop subsampling (F3) draws from here only |
| `S_dev` | 30 scenarios (DESIGN), stratified identically | Every design decision that involves looking at numbers: optimiser choice, BO budget, acquisition settings, restart count, prompt or fragment revisions, `w_rel` central value, seed count, degenerate-policy repair, sanity checks |
| `S_test` | 50 scenarios | Final reported numbers only, evaluated once, after freeze |

Rule: **nothing is ever optimised, selected, tuned, repaired, or compared on `S_test`.** All three optimisation steps, including the Step 2 debtor best response and the Step 3 creditor best response, run on the training portion only. This matters more than it looks: if the best-response debtor were tuned on `S_test`, the reported exploitability gap would be an in-sample adversary fit and not an out-of-sample robustness estimate.

### 1.2 May the test set be touched more than once?

Once per pre-registered table, in a single batch, after the design is frozen. In practice that is **one unlock event** covering all conditions, all policies, all opponents, and all seeds simultaneously.

The threat is not a single peek; it is the cumulative adaptivity of the many decisions already made (split design, action set, termination rule, payoff weights, fragment wording, policy parameterisation, optimiser). Each look at a held-out set followed by a design change spends part of its validity, and the resulting estimates lose their nominal coverage (Dwork et al. 2015; Recht et al. 2019 show how a re-used benchmark test set drifts even under careful replication; Patterson et al. 2024 treat this as experimenter bias rather than a statistical technicality). GROUNDED.

### 1.3 The discipline (recommended, lean)

Five rules, all cheap:

1. **Pre-registration document, signed off before unlock.** One page listing: primary metric and its exact formula, the ordered secondary metrics, the aggregation and interval method, the number of tuning runs and evaluation seeds, the held-out adversary set, and the directional hypotheses. Once written, the analysis code runs unchanged on `S_test`. Gorsane et al. (2022) show that ad hoc evaluation protocol drift is the main driver of unreproducible multi-agent claims, and recommend fixing the protocol in advance. GROUNDED.
2. **Dev-split proxy.** `S_dev` is the only surface for iteration. Every figure and table that will later appear in the thesis is first produced on `S_dev`, in full, including intervals. If a plot looks wrong, it is fixed on dev.
3. **Test-set ledger.** An appendix table with one row per test evaluation: date, git commit, what was run, what changed afterwards. If the ledger has one row, the reported intervals mean what they claim. If it has more, that fact is reported next to the headline number and the later rounds are labelled exploratory. This is the honest-cost version of the reusable holdout: budget the looks and disclose them.
4. **Seed hygiene.** Common random numbers are shared **across conditions within a comparison** (Law 2015), but the test evaluation uses a **seed block disjoint from every seed used during tuning or dev iteration** (DESIGN). Otherwise a policy can be tuned to specific dialogue realisations rather than to the scenario distribution.
5. **No post hoc metric substitution.** If the primary metric gives a null result, the null is the result. Secondary metrics are reported in the pre-registered order and framed as descriptive.

### 1.4 What is reported on `S_test`

Only these, per ability condition:

- Primary metric (Section 3.1) with interval estimate.
- Ordered secondary metrics (Section 3.2) with interval estimates.
- Performance profiles over pooled test run-scores.
- One population-weighted row alongside each unweighted headline row (Section 3.6).

Optimisation traces, BO convergence curves, `w_rel` sweeps, ablations, and the manipulation check stay on train/dev and are reported as such.

---

## 2. G4: Held-Out Scenarios and Held-Out Opponents

### 2.1 The distinction that carries the robustness claim

Two different objects are easily confused, and confusing them invalidates the comparison.

**(a) Per-creditor best-response debtor, `pi_dBR(n)`.** Tuned specifically against creditor `pi_c*n`. Its purpose is to answer: *how much value does this particular creditor lose when its opponent adapts to it?* This is a **within-creditor** quantity. It is what Step 2 produces and what NashConv needs.

It **cannot rank creditors.** Each creditor faces a different, individually adapted opponent, so an apparent robustness advantage may reflect a weaker best-response search (unlucky BO run, harder search landscape, budget exhaustion) rather than a more robust policy. Lanctot et al. (2017) make exactly this point for independent multi-agent learning: policies overfit to the opponents they trained against, and measured performance is a property of the opponent set as much as of the policy. Balduzzi et al. (2018) formalise the corollary, that agent evaluation is meaningless without specifying the population it is relative to. GROUNDED.

**(b) Held-out common adversary set, `H`.** A small fixed set of debtor policies, none of which was tuned against any evaluated creditor, applied **identically to every creditor being compared**. This is a **between-creditor** quantity, and it is the only basis on which creditors may be ranked. It is the negotiation analogue of cross-play against held-out partners (Hu et al. 2020; Davidson et al. 2024 apply the same self-play versus cross-play separation to LLM negotiation specifically). GROUNDED.

**One-line rule for the thesis:**

> Any claim of the form "policy A loses `x` when its opponent adapts" is computed against A's own best-response debtor. Any claim of the form "policy A is more robust than policy B" is computed against the identical held-out adversary set `H`, with common random numbers.

### 2.2 Composition of `H` (DESIGN, kept deliberately small)

Three opponents, four at most:

| Member | What it is | What it probes |
| --- | --- | --- |
| `h1` | the fixed baseline debtor `pi_d0` | the reference condition (also used in Step 1) |
| `h2` | a transfer adversary: the best-response debtor tuned against a **different** creditor (a creditor from a held-out tuning seed, or the CMA-ES / random-search creditor) | does adaptation transfer across creditors, or is it creditor-specific? |
| `h3` | a hand-specified worst-case debtor: maximal stalling weight in the D-state transition matrix, no tuning | a coarse lower bound on creditor performance |
| `h4` (optional) | a debtor of the *other* ability condition | ability-condition transfer |

`h2` must come from a creditor that never appears in the ranking table, otherwise it is not held out for that creditor. Wellman (2006) frames this as the standard empirical game-theoretic discipline of specifying the strategy set before drawing strategic conclusions. GROUNDED.

### 2.3 The four cells of seen/unseen scenario by seen/unseen opponent

| | **Seen opponent** (tuned against, i.e. `pi_d0` in Step 1 or `pi_dBR(n)` in Step 2) | **Unseen opponent** (member of `H`, never tuned against this creditor) |
| --- | --- | --- |
| **Seen scenarios** (`S_train`) | **Cell 1: the optimisation objective.** Reports optimiser progress only. Never a headline. Upward-biased on both axes. | **Cell 2: opponent generalisation, in-distribution scenarios.** A diagnostic. Isolates opponent overfitting from scenario overfitting, because the scenarios are held constant. |
| **Unseen scenarios** (`S_test`) | **Cell 3: scenario generalisation.** Legitimate for the effectiveness claim (RQ1) and for the exploitability claim (RQ4), because exploitability is *defined* relative to an adapted opponent. Not legitimate for ranking creditors. | **Cell 4: the robustness cell.** The only cell that supports "this creditor policy is robust" or "creditor A beats creditor B out of sample". Both axes held out. |

Reading of the design:

- The **RQ4 headline** lives in Cell 3, because the whole point is to measure loss against an opponent that adapted to this creditor. Its validity comes from the scenarios being held out and from the adversary having been tuned on train scenarios only.
- The **ranking and robustness claims** live in Cell 4.
- The difference **Cell 1 minus Cell 3** is the scenario-generalisation gap. The difference **Cell 1 minus Cell 2** is the opponent-generalisation gap. Reporting both separates the two failure modes, which is the diagnostic value of the 2x2. Cobbe et al. (2020) established the train/test level split as the standard for the scenario axis; the opponent axis is the multi-agent addition. GROUNDED.
- Cell 2 is cheap (no new tuning, only evaluation) and is worth one small table.

### 2.4 Protocol for any robustness claim

1. Freeze the creditor policies (all `N` tuning runs per condition).
2. Construct `H`; verify by construction that no member was tuned against any creditor in the comparison.
3. Evaluate every creditor against every member of `H`, on `S_test`, with an identical CRN evaluation seed block (Law 2015: common random numbers make the comparison paired and cut variance in the difference, which matters with a small `N`). GROUNDED.
4. Aggregate per Section 3.4, report intervals, report per-adversary breakdown alongside the pooled figure so that a single easy adversary cannot carry the result.
5. State the adversary set explicitly wherever a robustness number appears. A robustness number without its opponent set is not interpretable.

---

## 3. I2: Primary Metric and Reporting Statistics

### 3.1 Primary metric (one, named)

**Creditor Exploitability Gap (CEG).** The drop in the frozen creditor's own utility when the debtor adapts to it, measured out of sample.

For tuning run `n` and test scenario `s`:

```
CEG(n, s) = Ubar_c(pi_c*n, pi_d0; s) - Ubar_c(pi_c*n, pi_dBR(n); s)
```

Headline figure, per ability condition:

```
CEG_IQM = InterquartileMean over the pooled set { CEG(n, s) : n = 1..N, s in S_test }
```

reported with a 95% stratified bootstrap confidence interval.

Properties and rationale:

- Units are creditor utility, which is already anchored at "full recovery, immediately, at zero concession = 1" by the D1/D3/D4 payoff design, so no additional cross-scenario normalisation is needed and the metric is comparable across scenarios by construction. DERIVED.
- It is a **difference under common random numbers**, so the paired structure removes most scenario-level and prompt-level noise. GROUNDED (Law 2015).
- It answers the headline question directly and in the language a practitioner uses: how much of the tuned creditor's advantage survives an opponent that learns.
- Sign convention: larger CEG means more exploitable. Report the two ability conditions and, crucially, the **paired difference** `CEG(high ability) - CEG(low ability)` with its own interval, since that contrast is the RQ4 comparative claim.

Why CEG rather than NashConv as primary: NashConv sums two *best-response gains* and is a game-theoretic diagnostic; CEG is the creditor's *realised loss*, is directly interpretable, needs one fewer optimisation run to compute, and is the quantity the thesis narrative is about. NashConv stays as the first secondary because it is the object with the game-theoretic pedigree.

### 3.2 Secondary metrics, in reporting order

**S1. NashConv at the tuned profile, decomposed by player.** For profile `sigma_n = (pi_c*n, pi_dBR(n))`:

```
delta_d(n, s) = Ubar_d(pi_c*n, pi_dBR(n); s) - Ubar_d(pi_c*n, pi_d0;     s)     [debtor best-response gain]
delta_c(n, s) = Ubar_c(pi_cBR(n), pi_dBR(n); s) - Ubar_c(pi_c*n, pi_dBR(n); s)   [creditor best-response gain]
NashConv(n, s) = delta_d(n, s) + delta_c(n, s)
```

Reported as three IQMs with intervals (`delta_c`, `delta_d`, and the sum), **explicitly labelled a lower bound** because both best responses are approximate (finite BO budget over a 20-dimensional logit space). Two caveats to state in the text: (i) the per-scenario values are a decomposition of an aggregate best-response gain, not per-scenario best responses, since one transition matrix is tuned per debtor type across the scenario distribution; (ii) a small NashConv is evidence of approximate equilibrium only up to the strength of the best-response oracle. GROUNDED framing (Lanctot et al. 2017; Wellman 2006).

**S2. Held-out adversary score (HAS).** `IQM` of `Ubar_c(pi_c*n, h; s)` pooled over `n`, `s in S_test`, `h in H`, plus the per-adversary breakdown. This is the **ranking metric** for the creditor optimiser comparison (BO versus CMA-ES versus random search versus unguided baseline).

**S3. Baseline-relative uplift.** `IQM` of `Ubar_c(pi_c*n, pi_d0; s) - Ubar_c(pi_c0, pi_d0; s)`, the RQ1 effectiveness claim against the unguided-LLM creditor, on `S_test`, paired under CRN.

**S4. Probability of improvement.** `P(A > B)` per Agarwal et al. (2021), for each pairwise optimiser comparison and for the ability-condition contrast. Reports how likely an improvement is, without asserting its size. GROUNDED.

**S5. Outcome descriptors (face validity, never a headline).** Settlement rate; recovered fraction of principal `kappa`; rounds to settlement; breakdown-or-timeout rate; distribution over the five tactical states visited. Reported as weighted means with intervals. These make the utility numbers legible to a non-technical examiner and act as a sanity check on the simulator.

### 3.3 Reporting statistics

| Quantity | Choice | Tag |
| --- | --- | --- |
| Point estimate | **Interquartile mean (IQM)**: discard the bottom and top 25% of the pooled run-scores and take the mean of the middle 50% (equivalently, the 25% trimmed mean) | GROUNDED (Agarwal et al. 2021) |
| Interval estimate | **95% stratified bootstrap percentile confidence interval**, `B = 10,000` resamples | GROUNDED (method), DESIGN (`B`) |
| Distributional view | **Performance profiles** as run-score distributions: fraction of runs exceeding threshold `tau`, with pointwise bootstrap bands | GROUNDED (Agarwal et al. 2021; concept from Dolan and Moré 2002) |
| Pairwise comparison | Paired differences under CRN, plus probability of improvement | GROUNDED |
| Significance testing | **None.** Report intervals and effect sizes, not p-values | GROUNDED (Agarwal et al. 2021 explicitly advise against dichotomous significance tests in this regime) |
| Forbidden | Bare means, bare medians, standard deviations without intervals, best-of-seeds, maximum-during-tuning scores | GROUNDED (Agarwal et al. 2021 show maximum-based protocols invalidate cross-paper comparison) |

Justification for IQM over the obvious alternatives, stated compactly for the methods chapter: the sample mean over scenarios is dominated by outlier scenarios (a single distressed case that breaks down can move it); the sample median is a biased estimator of the true median in the few-run regime, is insensitive to the magnitude of scores except at the middle, and needs roughly 50 to 100 runs on Atari 100k before its interval becomes usable. IQM sits between the two: robust to outliers, far more statistically efficient than the median, and demonstrably able to detect a given improvement with far fewer runs. GROUNDED (Agarwal et al. 2021).

The bootstrap procedure, spelled out (two stages, because the scenarios are themselves a sample):

1. **Scenario stage.** Within each stratum, resample scenarios with replacement to the original stratum size. Include this stage whenever the claim generalises to the scenario *population*.
2. **Run stage.** Within each resampled scenario, resample the `N` tuning runs with replacement.
3. Recompute the statistic; repeat `B` times; take the 2.5th and 97.5th percentiles.

Agarwal et al. resample runs only, because their task suite *is* the benchmark. Here the 50 test scenarios are a stratified sample from a designed population, so the scenario stage is required for population-level claims. Report the run-only interval as well when the claim is about this benchmark specifically; the run-only interval will be the narrower of the two, and the difference is itself informative. DERIVED from GROUNDED method.

Stratification variable for the bootstrap: **debtor type** (three levels). Invoice-size and overdue bands are not used as bootstrap strata because 50 test scenarios across the full 3 x 3 x 3 cross gives roughly two scenarios per cell, which is too thin to resample. They enter through the population weights instead. DESIGN.

### 3.4 Aggregation across scenarios and seeds: what counts as a run

This is the decision that determines what the confidence interval covers, so it is stated explicitly.

- **The unit of replication is the independent tuning run `n`**, not the evaluation seed. Each `n` is a complete, independently seeded BO run producing its own tuned policy. This is what makes the interval a statement about *the method*, rather than about one lucky policy.
- **Evaluation seeds `k` are averaged inside the score**, using a fixed CRN block shared by every policy and every opponent. Per-dialogue LLM sampling noise is therefore averaged out, not treated as replication. Inflating `N` by counting evaluation seeds as runs would be pseudo-replication and would produce intervals that are too narrow.
- The pooled set for IQM and for performance profiles is the `N x |S_test|` matrix of run-scores. With `N = 5` and 50 test scenarios that is 250 values, comfortably enough for a stable trimmed mean and for a bootstrap. DERIVED.

### 3.5 How many seeds

| Quantity | Recommendation | Tag |
| --- | --- | --- |
| Independent tuning runs `N`, per ability condition, per creditor optimiser | **5 minimum, 8 to 10 preferred for the headline conditions** | DESIGN, supported by GROUNDED evidence |
| Evaluation seeds `K` per policy-opponent-scenario cell at test time | **10** | DESIGN |
| Inner-loop BO evaluation seeds | **3, with CRN and F3 scenario subsampling** | DESIGN |

Reasoning. Agarwal et al. (2021) find that percentile stratified bootstrap intervals reach acceptable coverage from about `N = 10` runs for IQM, that 3 to 10 runs is the prevailing regime in deep RL, and that IQM detects a given improvement with far fewer runs than the median. Colas et al. (2018) give the complementary power-analysis view: the required `N` scales with the ratio of run-to-run standard deviation to the effect size, so the honest move is to *report* the observed spread and the interval rather than to assert a fixed number. Patterson et al. (2024) make the same point about the trade-off between number of runs and number of conditions. GROUNDED.

The practical lever is that the two seed budgets have very different costs. A tuning run is a full BO loop, so `N` is the expensive dimension. Evaluating a frozen policy on 50 test scenarios is a single pass, so `K = 10` at test time is cheap and buys a large reduction in the within-score noise. Prioritise `N >= 5` with CRN pairing, spend the residual budget on `N` before `K`, and if budget forces `N = 5`, say so plainly and let the intervals be wide. Wide honest intervals are a defensible result; narrow intervals from pseudo-replication are not.

### 3.6 Population weights: whether, where, and to what

The benchmark is balanced by design; the weights re-weight to the real-world distribution. Recommendation:

**Do not weight the tuning objective.** Bayesian optimisation runs against the **unweighted, balanced** train objective. Two reasons: the balanced design is what gives comparable statistical power across debtor types, which is what RQ2 and RQ3 need; and weighting inside the inner loop would let a heavily weighted stratum dominate the search while shrinking the effective sample size, which is the last thing a tight budget can afford. DESIGN.

**Report both, with the unweighted as primary.** Every headline table gets two rows:

- *Benchmark (unweighted)*: the primary row. Describes the designed benchmark, matches what was optimised, and is the basis for the RQ4 and RQ1 claims.
- *Population-weighted*: a pre-registered secondary row. Describes the expected effect under the real-world mix.

**Which quantities get weighted.** Weights apply only to quantities aggregated **across** strata:

| Quantity | Weighted? | Note |
| --- | --- | --- |
| CEG, NashConv, HAS, uplift, aggregated across all scenarios | Yes, as the secondary row | Design-weighted estimator in the Horvitz and Thompson (1952) sense |
| The same quantities reported **within** a debtor type | No | Weights are near-constant within a stratum, so they cancel; weighting adds variance and no information |
| Outcome descriptors (settlement rate, recovery fraction, days to settle) | Yes | These are the quantities a practitioner would want at population scale |
| Performance profiles | No | Report unweighted, labelled as benchmark-level descriptions; a weighted ECDF is defensible but adds machinery for little gain |
| Optimisation traces, dev-split diagnostics | No | Internal quantities |

**Weighted estimator, kept simple.** Compute the IQM within each debtor type, then combine across types with the normalised population weights:

```
StratumWeightedIQM = sum_over_types  W_type * IQM_within_type
```

where `W_type` is the population share of that debtor type. This keeps the robustness of the trimmed mean inside the stratum (roughly 17 test scenarios x `N` runs per type, enough to trim) while applying the design weights at the level where they carry meaning. A directly weighted trimmed mean over the pooled set is not well defined without extra assumptions, so this two-level form is the lean answer. DERIVED. Confidence intervals for the weighted row use the same two-stage stratified bootstrap, recomputing the weighted combination inside each bootstrap replicate.

Within-type residual weight variation (from invoice-size and overdue bands) is applied as a weighted mean inside the type only if the within-type weight range exceeds a factor of two; otherwise ignore it and say so. DESIGN.

---

## 4. What Is Reported Where

| Item | Tuned on | Evaluated on | Opponent | Statistic | Headline? |
| --- | --- | --- | --- | --- | --- |
| BO convergence, optimiser diagnostics | train | train | `pi_d0` | traces, no intervals needed | No |
| Design decisions, prompt or fragment revisions, `w_rel` central value | train | `S_dev` | as relevant | IQM + CI on dev | No |
| **CEG (primary)** | train | `S_test` | `pi_dBR(n)` versus `pi_d0`, paired | IQM + 95% two-stage stratified bootstrap CI, per ability condition, plus the paired ability contrast | **Yes** |
| NashConv, decomposed by player | train | `S_test` | `pi_dBR(n)`, `pi_cBR(n)` | IQM + CI, labelled lower bound | Supporting |
| Held-out adversary score (HAS), creditor ranking | train | `S_test` | `H` (identical for all creditors) | IQM + CI, pooled and per adversary | Supporting |
| Effectiveness uplift over unguided baseline (RQ1) | train | `S_test` | `pi_d0` | IQM + CI, paired under CRN | Supporting |
| Probability of improvement | train | `S_test` | as per comparison | `P(A > B)` with CI | Supporting |
| Opponent-generalisation gap (Cell 2 minus Cell 1) | train | `S_train` | `H` | IQM + CI | Diagnostic |
| Scenario-generalisation gap (Cell 3 minus Cell 1) | train | `S_test` versus `S_train` | `pi_d0` | IQM + CI | Diagnostic |
| Outcome descriptors | train | `S_test` | `pi_d0` and `H` | weighted mean + CI | Descriptive |
| Performance profiles | train | `S_test` | `pi_d0` and `H` | run-score distribution + bootstrap bands | Figure |
| Population-weighted row | train | `S_test` | as per row | stratum-weighted IQM + CI | Secondary row |
| `w_rel` re-tuning sweep (RQ3 only) | train | `S_dev`, final point on `S_test` | `pi_d0` | IQM + CI | Supporting |

---

## 5. Ten-Line Summary for the Methods Chapter

1. Tune everything on 120 train scenarios; iterate on a 30-scenario dev split; touch the 50 test scenarios once, after freeze, per a pre-registered plan, and keep a test-set ledger.
2. The Step 2 debtor best response and the Step 3 creditor best response are tuned on train scenarios only, so the reported gap is out of sample.
3. Primary metric: Creditor Exploitability Gap, the paired drop in creditor utility from the baseline debtor to that creditor's own best-response debtor, on test scenarios.
4. Secondary, in order: NashConv decomposed by player (lower bound), held-out adversary score, baseline uplift, probability of improvement, outcome descriptors.
5. A per-creditor best-response debtor measures that creditor's exploitability and may never be used to rank creditors.
6. Ranking and robustness claims use a held-out common adversary set of three or four debtors, none tuned against any evaluated creditor, applied identically with common random numbers.
7. Report the 2 x 2 of seen/unseen scenario by seen/unseen opponent; only the unseen/unseen cell supports a robustness claim.
8. Aggregate with the interquartile mean over the pooled tuning-run by scenario matrix, with 95% two-stage stratified bootstrap percentile intervals (`B = 10,000`), stratified by debtor type.
9. The unit of replication is the independent tuning run (5 minimum, 8 to 10 preferred); evaluation seeds (10) are averaged inside the score, not counted as runs.
10. Tune unweighted on the balanced benchmark; report an unweighted primary row and a population-weighted secondary row (stratum-weighted IQM) for every cross-stratum aggregate.

---

## References

- Agarwal, R., Schwarzer, M., Castro, P.S., Courville, A., Bellemare, M.G. (2021). Deep Reinforcement Learning at the Edge of the Statistical Precipice. *Advances in Neural Information Processing Systems 34 (NeurIPS 2021)*, Outstanding Paper Award. arXiv:2108.13264. Library: `rliable`.
- Balduzzi, D., Tuyls, K., Perolat, J., Graepel, T. (2018). Re-evaluating Evaluation. *Advances in Neural Information Processing Systems 31 (NeurIPS 2018)*. arXiv:1806.02643.
- Cobbe, K., Hesse, C., Hilton, J., Schulman, J. (2020). Leveraging Procedural Generation to Benchmark Reinforcement Learning. *Proceedings of the 37th International Conference on Machine Learning (ICML 2020)*, PMLR 119. arXiv:1912.01588.
- Colas, C., Sigaud, O., Oudeyer, P.-Y. (2018). How Many Random Seeds? Statistical Power Analysis in Deep Reinforcement Learning Experiments. arXiv:1806.08295.
- Davidson, T.R., Veselovsky, V., Kosinski, M., West, R. (2024). Evaluating Language Model Agency through Negotiations. *International Conference on Learning Representations (ICLR 2024)*. arXiv:2401.04536.
- Dolan, E.D., Moré, J.J. (2002). Benchmarking Optimization Software with Performance Profiles. *Mathematical Programming*, 91(2), 201-213.
- Dwork, C., Feldman, V., Hardt, M., Pitassi, T., Reingold, O., Roth, A. (2015). The Reusable Holdout: Preserving Validity in Adaptive Data Analysis. *Science*, 349(6248), 636-638.
- Gorsane, R., Mahjoub, O., de Kock, R., Dubb, R., Singh, S., Pretorius, A. (2022). Towards a Standardised Performance Evaluation Protocol for Cooperative MARL. *Advances in Neural Information Processing Systems 35 (NeurIPS 2022)*. arXiv:2209.10485.
- Horvitz, D.G., Thompson, D.J. (1952). A Generalization of Sampling Without Replacement from a Finite Universe. *Journal of the American Statistical Association*, 47(260), 663-685.
- Hu, H., Lerer, A., Peysakhovich, A., Foerster, J. (2020). "Other-Play" for Zero-Shot Coordination. *Proceedings of the 37th International Conference on Machine Learning (ICML 2020)*, PMLR 119. arXiv:2003.02979.
- Lanctot, M., Zambaldi, V., Gruslys, A., Lazaridou, A., Tuyls, K., Perolat, J., Silver, D., Graepel, T. (2017). A Unified Game-Theoretic Approach to Multiagent Reinforcement Learning. *Advances in Neural Information Processing Systems 30 (NeurIPS 2017)*. arXiv:1711.00832.
- Law, A.M. (2015). *Simulation Modeling and Analysis*, 5th edition. McGraw-Hill. Chapters on comparing alternative system configurations and variance-reduction techniques (common random numbers).
- Patterson, A., Neumann, S., White, M., White, A. (2024). Empirical Design in Reinforcement Learning. *Journal of Machine Learning Research*, 25. arXiv:2304.01315.
- Recht, B., Roelofs, R., Schmidt, L., Shankar, V. (2019). Do ImageNet Classifiers Generalize to ImageNet? *Proceedings of the 36th International Conference on Machine Learning (ICML 2019)*, PMLR 97, 5389-5400.
- Wellman, M.P. (2006). Methods for Empirical Game-Theoretic Analysis. *Proceedings of the 21st National Conference on Artificial Intelligence (AAAI 2006)*, 1552-1556.
