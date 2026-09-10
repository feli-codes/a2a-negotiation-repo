# F2, F3/G2, F4: BO Mechanics, Fidelity Ladder, Matched-Budget Comparison

Status: specification, implementable as written. Date: 22 July 2026.
Scope: the fine mechanics of the Bayesian optimisation loop (F2), the multi-fidelity evaluation ladder inside the caching architecture (F3, with the inner-loop evaluation protocol G2), and the matched-budget protocol for the RQ1 optimiser comparison (F4). Upstream: C3 fixed the representation (20 unconstrained softmax logits per matrix) and BO-as-primary; C5 supplies the warm-start prior; G3/G4/I2 fixes the reporting statistics, which this document references rather than redefines.

Tags: **GROUNDED** (cited), **DERIVED** (follows arithmetically from the design), **DESIGN** (a chosen value, to be sensitivity-tested).

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; British spelling.

---

## 1. F2: The Bayesian Optimisation Loop

### 1.1 Search space

- Variables: the 20 free logits (4 per row, one reference logit per row fixed at 0 for identifiability), per C3. DERIVED.
- Box bounds: each free logit in **[-4, +4]**. This allows any single transition probability to reach roughly 0.98 against four competitors and to be suppressed below 0.001, which covers every plausible tactical policy, while keeping the GP on a compact set. DESIGN, sensitivity-test by checking whether any tuned logit sits within 0.2 of a bound; if so, widen and re-run one probe.
- Input transform: `Normalize` to the unit cube. Output transform: `Standardize` (zero mean, unit variance on the observed data). Both are standard BoTorch practice and matter for the fixed hyperparameter priors below. GROUNDED (Balandat et al. 2020; BoTorch model documentation).

### 1.2 GP surrogate

- Model: `SingleTaskGP`, **Matern-5/2 kernel with ARD** (one length-scale per input dimension, 20 in total).
- Why ARD at 20 dimensions: the dimensions are not exchangeable. Row S2 is exercised every negotiation (fixed opening state) while row S5 is reached rarely, so the objective is far more sensitive to some logits than others, which is exactly what ARD captures. The classical worry, that 20 length-scales overfit on a few dozen points, is addressed by the **dimension-scaled log-normal length-scale prior** of Hvarfner et al. (2024): scaling the prior location with log(d) keeps model complexity controlled and makes vanilla BO perform well up to and beyond this dimension. This prior, LogNormal(sqrt(2) + log(d)/2, sqrt(3)), is the current BoTorch default for `SingleTaskGP`, so the recommendation is to use library defaults, not to hand-roll. GROUNDED (Hvarfner et al. 2024; BoTorch `gpytorch_modules` source).
- Noise model: **homoskedastic Gaussian likelihood with inferred noise level** (BoTorch default log-normal noise prior). Do not use a noise-free interpolating GP: the objective is a Monte Carlo estimate over scenarios and seeds and is materially noisy. Inferring a single noise variance is the lean default. Upgrade path, only if the pilot shows the per-evaluation standard error is stable and worth exploiting: pass the empirical variance of each evaluation (the squared standard error of the mean over its scenario-by-seed batch) as `train_Yvar`, which the caching architecture makes free to compute. DESIGN (default) over GROUNDED machinery.
- Hyperparameter fitting: exact marginal-likelihood maximisation (`fit_gpytorch_mll`) after every evaluation batch. At 100 observations in 20 dimensions this costs seconds and is negligible against LLM cost. DERIVED.

### 1.3 Acquisition function: the noise decision

Plain Expected Improvement is inappropriate here and must not be used. EI plugs in the best observed value as the incumbent. Under observation noise the best observed value is optimistically biased (the maximum of noisy draws), so EI both chases lucky evaluations and stalls when the noise floor is reached; the kriging literature documents the failure directly. GROUNDED (Picheny, Wagner and Ginsbourger 2013; Letham et al. 2019).

Candidates considered:

1. **Noisy Expected Improvement (NEI)**, which integrates the improvement over the posterior at the previously observed points rather than plugging in a noisy incumbent. Letham et al. (2019) show it outperforms plug-in EI variants on noisy problems and it is the basis of Meta's production Ax loops. GROUNDED.
2. **qLogNoisyExpectedImprovement (qLogNEI)**, the log-space reformulation of qNEI. Ament et al. (2023) show that EI-family acquisition values vanish numerically over large regions, that this worsens with dimension, and that the LogEI family removes the pathology with identical or better optima; the effect is largest in exactly our regime (20 dimensions, gradient-based acquisition optimisation). It natively supports batches (q greater than 1) and observation noise, via quasi-Monte Carlo integration. GROUNDED (Ament et al. 2023; Balandat et al. 2020).
3. **Knowledge gradient (qKG)**, the one-step Bayes-optimal value-of-information criterion, which is in principle the best-founded choice for noisy problems where the final answer is a recommended point rather than a sampled point (Frazier 2018; Wu and Frazier 2016). Its cost is a nested optimisation of the posterior mean inside every acquisition evaluation, roughly an order of magnitude more acquisition-time compute, more tuning surface, and more brittleness at 20 dimensions.

**Recommendation: qLogNoisyExpectedImprovement.** It is the noise-correct member of the EI family, numerically robust at this dimension, batch-native, and the BoTorch-recommended default; KG's theoretical edge does not justify its cost and fragility at MSc scale, and our screen-then-confirm stage (Section 2) already supplies the "recommend under noise" protection that is KG's main practical advantage. qKG is the named contingency if qLogNEI visibly stalls in the Week-1 probe (flat incumbent trace while the GP posterior still shows spread). DESIGN, grounded in the citations above.

Recommendation rule (which point is "the answer"): never the best noisy observation. Finalists are ranked by **GP posterior mean at observed points**, then confirmed at full fidelity per Section 2.3. Identification under noise is the step plug-in methods get wrong. GROUNDED (Letham et al. 2019).

### 1.4 Initial design

- **24 scrambled Sobol points plus the C5 informed-prior point, 25 evaluations in total.** Sobol over the unit cube is the BoTorch-standard space-filling initialiser and behaves at least as well as Latin hypercube at these sizes. GROUNDED (Balandat et al. 2020, quasi-MC and Sobol throughout).
- Size rationale: rules of thumb of 2d points (40 here) would spend 40 percent of a 100-evaluation budget before the surrogate does any work. With a warm start and the dimension-scaled prior making the GP sane at small n, roughly 1.2d is defensible. DESIGN: 25 of 100, sensitivity lever, not below 20.
- The prior point is included as an evaluated point, not only as a mean-function hint, so every optimiser sees the same warm-start information (Section 3.2).

### 1.5 Acquisition optimisation settings

- `optimize_acqf` with multi-start L-BFGS-B: **num_restarts = 10, raw_samples = 512**, MC integration with **128 quasi-MC (Sobol) base samples**. These are the BoTorch reference-tutorial settings; raising to 20/1024 is cheap insurance if the Week-1 probe shows acquisition-optimisation variance (different restarts proposing very different points). DESIGN, per BoTorch practice (Balandat et al. 2020; Wilson et al. 2018 for the maximisation of MC acquisition functions).
- Batch construction uses BoTorch's sequential-greedy mode, which outperforms joint optimisation for q greater than 1. GROUNDED (Wilson et al. 2018).

### 1.6 Batch size q

**Recommend q = 4.** Each acquisition step proposes 4 policies; their evaluation batches (Section 2.2) run concurrently against the API, cutting wall-clock per outer iteration by roughly the parallelism factor while costing little in sample efficiency at this budget (parallel EI/KG variants lose only a few percent of sequential performance at small q). GROUNDED for the mechanism (Wu and Frazier 2016; Balandat et al. 2020); q = 4 itself is DESIGN, matched to the API rate cap measured in the pilot. With q = 4 the loop is 25 initial evaluations plus about 19 acquisition steps. Fall back to q = 2 if rate limits bind; q = 1 only if the probe shows batch proposals clustering.

### 1.7 Iteration budget

**E = 100 policy evaluations per matrix per run** (25 initial plus 75 acquisition-driven). This sits in the low-budget regime where BO demonstrably beats CMA-ES (the crossover in BBOB comparisons is around 800 evaluations, far above us), and matches the "low hundreds per matrix" envelope set in C3. GROUNDED for the regime (Santoni et al. 2024; low-budget BBOB comparison 2023); E = 100 is DESIGN and is the primary pilot-gated number: E = floor(stage allocation / cost per evaluation), Section 4.
- Staged spending: because every negotiation is cached and the GP is refit from data, a BO run is **resumable at any point**. The lean stage runs E = 60; if credits arrive, the same runs extend to E = 100 with no waste. Checkpoint budgets at E in {60, 100} are pre-registered so any stage is reportable (Section 3.4).

---

## 2. F3 and G2: Fidelity Ladder and Inner-Loop Evaluation

### 2.1 Architectural frame (decided upstream, restated for closure)

Every negotiation is an atomic persisted record keyed by (scenario id, seed, policy hash, config hash). Any reward over any subset is an aggregation over cached records; nothing is ever paid twice. Fidelity levels are stratified subsets of the type's training pool, so a low-fidelity score is an unbiased, noisier estimate of the full-pool score, and a higher-fidelity score for a candidate that was screened is only a **top-up** (the missing scenario-seed cells). Mock mode is fidelity zero. A per-call cost logger with hard spend caps supplies the measured per-negotiation cost c.

Per-type arithmetic: the tuning pool is 120 train scenarios, 40 per debtor type (S_dev excluded, per G3). Each per-type optimisation sees only its own 40 scenarios. DERIVED.

### 2.2 The ladder (two paid tiers only)

| Tier | Name | Composition | Negotiations per evaluation | Used for |
| --- | --- | --- | --- | --- |
| F0 | Mock | Scripted responses, zero API cost | 0 paid | Pipeline and cache tests only; never enters the GP data |
| F1 | Screen | **12 scenarios**, stratified proportionally across the invoice-band by overdue-band cells within the type, **3 seeds** (CRN block, seeds 1 to 3) | **36** | Every optimiser-driven evaluation: BO loop, CMA-ES, random search |
| F2 | Confirm | Full 40-scenario type pool, **5 seeds** (seeds 1 to 5, a superset of the screen block) | 200, of which 36 are cached for a screened candidate, so **top-up 164** | Finalists only, before a creditor is frozen for Step 2 |

- F1 size: 12 of 40 is 30 percent of the pool; with a 3-by-3 band cross that is one scenario per cell plus one extra per invoice band. DESIGN. Floor is 9 (one per cell); escalate to 18 (two per cell) only if the pilot variance decomposition shows scenario-to-scenario variance dominating seed variance so badly that F1 rankings are unstable. Fidelity-by-subset is the standard cheap proxy in the literature. GROUNDED for the mechanism (Klein et al. 2017).
- F1 seeds: 3, per the reporting spec (G3G4I2 Section 3.5). Spend marginal budget on scenarios before seeds: between-scenario variance is the larger component in stratified designs, and the confirm stage rescues seed noise. DESIGN.
- Making the confirm seed block a superset of the screen block is what makes the cached 36 records count toward the 200. DERIVED from the caching key.

### 2.3 Screen-then-confirm schedule

1. **Screen**: the whole optimisation run (all E evaluations) executes at F1. No mid-run fidelity switching.
2. **Finalists**: at the end of a run, take the **top 5 candidates by GP posterior mean** at observed points (for CMA-ES and random search: top 5 by observed F1 mean). Always include the best-observed point as one of the 5 if the posterior-mean ranking excludes it, as a cheap hedge. M = 5 is DESIGN.
3. **Confirm**: score all finalists on F2 (top-up 164 negotiations each, 820 per run). Select the argmax of the F2 score. Freeze that creditor for Step 2. The confirm stage is always full fidelity because **selection is the noise-sensitive step**: picking the max of M noisy screens is biased upward exactly like plain EI's incumbent, and the confirm stage removes that bias at 19 percent of one run's screen cost. DERIVED (820 against 3,600).
4. **Optional mid-run sanity confirm**: once per run, at evaluation 50, confirm the current incumbent (164 negotiations) and log the F1-to-F2 gap. Diagnostic only; it never redirects the optimiser. DESIGN, droppable under the lean budget.

Step-up rule: there is no within-run step-up. The ladder is stepped across stages of the project instead: pilot at F0/F1, lean runs at E = 60, extension to E = 100, confirm always at F2. This is where the staged-spending requirement is honoured.

### 2.4 Formal multi-fidelity BO: assessed and declined

Formal methods (MF-GP-UCB and BOCA with continuous fidelity spaces, Kandasamy et al. 2017; trace-aware knowledge gradient, Wu et al. 2019; FABOLAS's cost-aware dataset-size fidelity, Klein et al. 2017) earn their complexity when (i) the fidelity space is rich or continuous, (ii) the cost ratio between rungs is large (often 100x or more), and (iii) the loop must decide per iteration what fidelity to buy. None of the three holds here: we have two paid tiers with a fixed, known cost ratio of about 5.6 (200 against 36), and the expensive risk is mis-selection, not exploration. A fixed two-stage allocation is the degenerate but sufficient form of successive halving, whose effectiveness at exactly this screen-many-confirm-few task is well established. GROUNDED (Jamieson and Talwalkar 2016; Li et al. 2018). Verdict: **simple two-tier screen-then-confirm**, no fidelity-aware kernel, no cost model in the acquisition. The literature supports the simple option at this rung count; the formal machinery is named as future work, not a contingency.

### 2.5 Common random numbers

Within a tuning run, the F1 scenario subsample and the seed block are **fixed and shared across every candidate and every optimiser in the comparison**, so all comparisons are paired and the variance of differences collapses. GROUNDED (Law 2015). Two protections against overfitting to the fixed subsample:

- The confirm stage scores finalists on the full pool, so a subsample-artefact candidate loses at selection.
- Each of the N independent runs (Section 3.3) draws its **own** stratified F1 subsample and seed block, so no single subsample biases the method-level conclusion; subsample luck shows up as run-to-run variance, where the reporting statistics already live. DESIGN.

Test-time evaluation uses a disjoint seed block, per G3G4I2 Section 1.3 rule 4.

---

## 3. F4: Matched-Budget Comparison (RQ1)

### 3.1 Definition of equal budget

Two optimisers are at equal budget if and only if they are charged the same number of **unique negotiation records** (cache key: scenario id, seed, policy hash, config hash) across search plus selection, per matrix, per run: initial design, all screens, and confirm top-ups included. Cache hits are free for any optimiser; since continuous proposals almost never collide across optimisers, the only shared records in practice are the prior point and confirm overlaps. DERIVED from the caching architecture.

Per-run budget at the full stage:

```
B = E x 36 (screens) + 5 x 164 (confirm top-ups) = 3,600 + 820 = 4,420 negotiations
```

with E = 100. At the lean stage (E = 60), B = 2,980. DERIVED.

### 3.2 Why count negotiations, not iterations or wall-clock

- **Not optimiser iterations.** A CMA-ES generation costs lambda evaluations, a BO step costs q evaluations plus surrogate overhead, and a random-search "iteration" is undefined. Iteration counts do not equalise spend across algorithm families; function-evaluation counts do, which is why the COCO/BBOB benchmarking methodology uses evaluations as its algorithm-independent, machine-independent cost measure. GROUNDED (Hansen et al. 2021).
- **Not wall-clock.** Wall-clock here is dominated by API latency, rate limits, and the parallelism setting, none of which is a property of the optimiser, and it is not reproducible across runs or machines. GROUNDED (same source, which rejects CPU time for the analogous reason).
- **Negotiations rather than policy evaluations**, because the confirm top-ups are not whole evaluations and negotiations are the atomic paid-and-cached unit; the two units are mutually convertible since every optimiser uses the identical fidelity schedule. Money maps linearly onto negotiations via the measured cost c, so this is also the budget the spend caps enforce. DERIVED.
- Optimiser-internal compute (GP fitting, CMA-ES updates) is excluded as negligible against LLM cost; the pilot verifies this with the cost logger. DESIGN, verify.

### 3.3 Putting the three optimisers on the same footing

| Footing element | BO (primary) | CMA-ES | Random search |
| --- | --- | --- | --- |
| Search space | identical: 20 logits in [-4, 4], softmax mapping | identical | identical |
| Warm start | prior point evaluated in the initial design | initial mean x0 = prior logits, **sigma0 = 0.2** in unit-cube coordinates (DESIGN, per the tutorial guidance of roughly 0.2 to 0.3 of the range when a good centre is known; Hansen 2016) | prior point is the first sample; remainder scrambled Sobol over the box |
| Evaluations | E at F1, ask/tell | E at F1, pycma ask/tell, default lambda = 12 for d = 20 (Hansen 2016; pycma), partial final generation allowed | E at F1 |
| Noise handling | qLogNEI plus inferred GP noise | rank-based selection averages noise over lambda; no extra machinery (lean default; UH-CMA-ES noted as contingency only) | none needed |
| Selection | top 5 by posterior mean, F2 confirm | top 5 by observed F1 mean, F2 confirm | top 5 by observed F1 mean, F2 confirm |
| CRN | same F1 subsample and seed block within a run | same | same |
| Repetitions | N runs, matched run indices | N runs | N runs |

The identical confirm stage matters: without it, BO would be compared on an inferred recommendation while baselines are compared on lucky noisy maxima, biasing the comparison in either direction. DESIGN.

### 3.4 Repetitions and reporting

- **N = 5 independent runs per optimiser minimum, 8 to 10 preferred for the headline conditions**, matching the replication policy in G3G4I2 Section 3.5, which is the governing document; the unit of replication is the tuning run. Referenced, not redefined.
- **Learning curves**: incumbent quality against cumulative negotiations charged, one curve per optimiser, aggregated across the N runs. Incumbent quality is the F1 CRN score of the current recommendation (cheap, already cached); the curve is a train-side diagnostic, per G3 it is never a headline. Pre-registered checkpoints at the lean and full budgets (Section 1.7) make any funded stage reportable, in the spirit of anytime performance assessment. GROUNDED for the anytime framing (Hansen et al. 2021).
- **Final comparison**: confirmed policies evaluated on S_test against pi_d0 (uplift, S3 in the reporting spec) and against the held-out adversary set H (HAS, S2), with IQM, two-stage stratified bootstrap intervals, and probability of improvement exactly as specified in G3G4I2 Section 3. Referenced, not redefined.
- **Diagnostic**: report each optimiser's screen-to-confirm gap (F1 score minus F2 score of the selected finalist). A large gap flags selection noise; systematic differences between optimisers flag subsample overfitting. DESIGN.

---

## 4. Recommended Configuration Table

| Parameter | Value | Tag |
| --- | --- | --- |
| Search space | 20 free logits, box [-4, +4] each | DESIGN |
| Input / output transforms | Normalize to unit cube / Standardize | GROUNDED |
| Surrogate | SingleTaskGP, Matern-5/2, ARD | GROUNDED |
| Length-scale prior | dimension-scaled LogNormal (BoTorch default, Hvarfner et al. 2024) | GROUNDED |
| Noise model | inferred homoskedastic Gaussian likelihood; `train_Yvar` upgrade only if pilot SEMs are stable | DESIGN |
| Acquisition | qLogNoisyExpectedImprovement, 128 QMC base samples | GROUNDED choice, DESIGN sample count |
| Acquisition optimiser | optimize_acqf, sequential-greedy, num_restarts 10, raw_samples 512, L-BFGS-B | DESIGN per BoTorch practice |
| Batch size q | 4 (fallback 2) | DESIGN |
| Initial design | 24 scrambled Sobol + 1 informed-prior point | DESIGN |
| Evaluations per run E | 100 full stage, 60 lean stage, resumable | DESIGN, pilot-gated |
| Fidelity F1 (screen) | 12 stratified scenarios x 3 seeds = 36 negotiations per evaluation | DESIGN |
| Fidelity F2 (confirm) | full 40-scenario type pool x 5 seeds; top-up 164 for screened candidates | DESIGN / DERIVED |
| Finalists M | 5 (posterior mean for BO, observed mean for baselines; best-observed always included) | DESIGN |
| Per-run budget B | 4,420 negotiations (E = 100); 2,980 (E = 60) | DERIVED |
| CMA-ES | pycma, lambda 12, x0 = prior logits, sigma0 = 0.2 (unit cube), same F1/F2/CRN | DESIGN, GROUNDED defaults |
| Random search | prior point + scrambled Sobol over the box, same F1/F2/CRN | DESIGN |
| Repetitions N | 5 minimum, 8 to 10 preferred (per G3G4I2) | referenced |
| Budget unit | unique negotiation records charged (cache key: scenario, seed, policy hash, config hash) | DERIVED |
| CRN policy | fixed subsample + seed block per run, shared across candidates and optimisers; fresh draw per run; disjoint test block | DESIGN, GROUNDED mechanism |

Programme-scale formula (for the budget document, not decided here): total Step 1 negotiations = (number of optimisers) x 3 types x N x B. At 3 x 3 x 5 x 4,420 that is about 199,000 negotiations; at 3 x 3 x 5 x 2,980 (lean) about 134,000. Whether that fits the lean or full envelope depends entirely on the measured cost c per negotiation. DERIVED arithmetic, pilot-gated feasibility.

---

## 5. Gated by the Pilot

1. **Per-negotiation cost c** (the cost logger's number). Sets E via E = floor(stage allocation / 36c) and decides whether N is 5 or 8 to 10. Every other count in this document scales through c.
2. **Variance decomposition** of the objective (scenario versus seed component, from the pilot's crossed sample). Decides F1 size (9 / 12 / 18) and whether 3 seeds is enough at screen.
3. **F1-to-F2 rank agreement** on a probe set of policies. If screening ranks disagree badly with confirmed ranks, raise F1 to 18 before touching anything else.
4. **API throughput** under q = 4. Decides q.
5. **Acquisition-optimisation stability** at 20 dimensions (Week-1 probe, per C3). Decides whether to raise restarts/raw samples, and is the trigger for the qKG or TuRBO contingencies (Eriksson et al. 2019, per the C3 ladder).
6. **Optimiser-overhead check**: confirm GP fit plus acquisition time is under a few percent of wall-clock, validating the negotiations-only budget definition.

Priority order of levers if the lean envelope binds: cut E (100 to 60), then F1 (12 to 9), then drop the mid-run sanity confirm, then reduce the baseline comparison to N = 5 while keeping BO at N = 8, disclosing the asymmetry. Never cut the confirm stage; it is the cheapest protection the design has. DESIGN.

---

## References

- Ament, S., Daulton, S., Eriksson, D., Balandat, M., Bakshy, E. (2023). Unexpected Improvements to Expected Improvement for Bayesian Optimization. *NeurIPS 2023* (spotlight). arXiv:2310.20708.
- Balandat, M., Karrer, B., Jiang, D.R., Daulton, S., Letham, B., Wilson, A.G., Bakshy, E. (2020). BoTorch: A Framework for Efficient Monte-Carlo Bayesian Optimization. *NeurIPS 2020*. arXiv:1910.06403.
- Eriksson, D., Pearce, M., Gardner, J., Turner, R., Poloczek, M. (2019). Scalable Global Optimization via Local Bayesian Optimization (TuRBO). *NeurIPS 2019*. arXiv:1910.01739.
- Frazier, P.I. (2018). A Tutorial on Bayesian Optimization. arXiv:1807.02811.
- Hansen, N. (2016). The CMA Evolution Strategy: A Tutorial. arXiv:1604.00772.
- Hansen, N., Akimoto, Y., Baudis, P. (2019). CMA-ES/pycma. Zenodo. doi:10.5281/zenodo.2559634.
- Hansen, N., Auger, A., Ros, R., Mersmann, O., Tušar, T., Brockhoff, D. (2021). COCO: A Platform for Comparing Continuous Optimizers in a Black-Box Setting. *Optimization Methods and Software*, 36(1), 114-144. arXiv:1603.08785.
- Hvarfner, C., Hellsten, E.O., Nardi, L. (2024). Vanilla Bayesian Optimization Performs Great in High Dimensions. *ICML 2024*, PMLR 235, 20793-20817. arXiv:2402.02229.
- Jamieson, K., Talwalkar, A. (2016). Non-stochastic Best Arm Identification and Hyperparameter Optimization. *AISTATS 2016*, PMLR 51. arXiv:1502.07943.
- Kandasamy, K., Dasarathy, G., Schneider, J., Póczos, B. (2017). Multi-fidelity Bayesian Optimisation with Continuous Approximations (BOCA). *ICML 2017*, PMLR 70. arXiv:1703.06240.
- Klein, A., Falkner, S., Bartels, S., Hennig, P., Hutter, F. (2017). Fast Bayesian Optimization of Machine Learning Hyperparameters on Large Datasets (FABOLAS). *AISTATS 2017*, PMLR 54. arXiv:1605.07079.
- Law, A.M. (2015). *Simulation Modeling and Analysis*, 5th edition. McGraw-Hill. Common random numbers and comparison of alternatives.
- Letham, B., Karrer, B., Ottoni, G., Bakshy, E. (2019). Constrained Bayesian Optimization with Noisy Experiments. *Bayesian Analysis*, 14(2), 495-519. arXiv:1706.07094.
- Li, L., Jamieson, K., DeSalvo, G., Rostamizadeh, A., Talwalkar, A. (2018). Hyperband: A Novel Bandit-Based Approach to Hyperparameter Optimization. *JMLR*, 18(185), 1-52. arXiv:1603.06560.
- Picheny, V., Wagner, T., Ginsbourger, D. (2013). A Benchmark of Kriging-Based Infill Criteria for Noisy Optimization. *Structural and Multidisciplinary Optimization*, 48(3), 607-626.
- Santoni, M.L., et al. (2024). Comparison of High-Dimensional Bayesian Optimization Algorithms on BBOB. *ACM TELO*. arXiv:2303.00890.
- Optimizing with Low Budgets: a Comparison on the BBOB Suite and OpenAI Gym (2023). arXiv:2310.00077.
- Wilson, J.T., Hutter, F., Deisenroth, M.P. (2018). Maximizing Acquisition Functions for Bayesian Optimization. *NeurIPS 2018*. arXiv:1805.10403.
- Wu, J., Frazier, P.I. (2016). The Parallel Knowledge Gradient Method for Batch Bayesian Optimization. *NeurIPS 2016*. arXiv:1606.04414.
- Wu, J., Toscano-Palmerin, S., Frazier, P.I., Wilson, A.G. (2019). Practical Multi-fidelity Bayesian Optimization for Hyperparameter Tuning. *UAI 2019*. arXiv:1903.04703.

Companion documents: C3_Policy_Parameterisation.md (representation, optimiser choice, contingency ladder), C5_Informed_Prior.md (warm start), G3G4I2_Reporting_and_Heldouts.md (IQM, stratified bootstrap, N and K policy, test discipline).
