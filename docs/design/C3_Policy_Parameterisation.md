# C3 / F1: Policy Parameterisation and the Primary Optimiser

How to represent and search the creditor's row-stochastic 5 by 5 transition policy, and whether Bayesian optimisation holds at that size or CMA-ES is the safer primary. This settles C3 (representation) and the F1 half of the optimiser choice; the fine BO mechanics (F2) and multi-fidelity (F3) follow separately.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually". Figures tagged GROUNDED (cited), DERIVED, or DESIGN.

---

## REVISION NOTE (29 July 2026): this document's dimensionality is SUPERSEDED

Parts 1 and 3 below describe a five-state, 20-parameter policy with a fixed S2 opener. That is no longer the object being optimised. Two later decisions changed it: S1 was merged into S2 after the manipulation check found the Yielding posture unreachable at two model tiers, and the opening state was made tunable. The current specification is:

- Transition matrix over FOUR states, S2, S3, S4 and S5, row-stochastic, 4 rows x 3 free parameters = 12 parameters.
- Initial-state distribution over THREE states, S2, S3 and S4, = 2 free parameters. S5 is excluded from the opener support on realism grounds (see C5); it remains fully reachable from position 2 onward through the transition matrix.
- Total 14 free parameters, softmax-reparameterised as before.

The four-state informed prior, derived from the C5 default by folding the S1 column into S2 (rows already summed to 1, so no renormalisation is required):

| From \ To | S2 | S3 | S4 | S5 |
|---|---:|---:|---:|---:|
| S2 | 0.55 | 0.20 | 0.20 | 0.05 |
| S3 | 0.25 | 0.30 | 0.25 | 0.20 |
| S4 | 0.33 | 0.12 | 0.45 | 0.10 |
| S5 | 0.10 | 0.15 | 0.30 | 0.45 |

Opener prior: S2 0.55, S3 0.28, S4 0.17. The per-type tilts described in C5 apply to the four-state default as the same mass-shifts.

Everything else in this document stands: the softmax reparameterisation, Bayesian optimisation as the primary method, the matched-budget baselines, and the contingency ladder. The search budget is fixed separately in the compute-constrained protocol.

## Part 1. The object being optimised

The creditor policy is a row-stochastic 5 by 5 transition matrix over the states S1 to S5. Each of the 5 rows is a probability vector over the 5 next-states, so each row has 4 free parameters (the fifth is fixed by the sum-to-one constraint). That is 20 free parameters. [DERIVED]

Two clarifications that keep the dimensionality honest:
- Per-type granularity does not raise the dimensionality of a single optimisation. Step 1 tunes three matrices, one per debtor type, but each is optimised separately as its own 20-dimensional problem, not jointly as a 60-dimensional one.
- The opening state is fixed (creditor S2), so no initial-state distribution is tuned, holding the count at 20 rather than 24.

---

## Part 2. Representation: softmax reparameterisation

Represent each row by unconstrained real logits and map to the simplex with a softmax. Fixing one logit per row for identifiability gives 4 free logits per row, 20 in total, and the softmax guarantees every row stays a valid probability distribution. [GROUNDED, standard reparameterisation; Jang et al. 2017; Maddison et al. 2017]

Why this over the alternatives:
- It turns a constrained problem on the simplex into an unconstrained continuous one, which both BO and CMA-ES handle natively, so the optimiser choice is not entangled with constraint handling.
- The alternative used by EmoDebt, Dirichlet perturbation of the current rows, is really a local, perturbative search rather than a representation; it is a candidate-generation trick, and the trust-region method in Part 4 is its principled generalisation.
- Specialised simplex-native BO (information-geometry Matern kernels on the simplex) exists but adds machinery for little gain at this size; noted as an option, not the default.

---

## Part 3. The optimiser: BO primary, justified by the budget

The decisive fact is the evaluation budget, not the raw dimension. Each evaluation is an expensive batch of LLM negotiations, so the budget is tight (low hundreds of evaluations per matrix). The evidence is consistent that at tight budgets Bayesian optimisation beats CMA-ES, and CMA-ES only overtakes once the budget is large (roughly 800-plus evaluations). [GROUNDED; Santoni et al. 2024 BBOB comparison; low-budget comparison 2023] So BO is the right primary here.

On the dimensionality worry: 20 variables sits just at the conventional boundary where high-dimensional BO becomes hard (the curse of dimensionality bites above about 20). [GROUNDED; high-dimensional BO surveys] But two things keep it comfortable:
- EmoDebt tuned 42 free parameters in this exact problem class with a Gaussian-process, Expected-Improvement loop and got strong results, so 20 is well inside what has worked here. [GROUNDED; Long et al., AAMAS 2026. The 42 figure is confirmed by the released implementation: a 7-state row-stochastic emotional transition matrix, 7 x 6 = 42 free parameters.]
- Recent evidence is that well-configured vanilla BO performs better in higher dimensions than its reputation suggests, especially with a good prior and a sensible length-scale setup. [GROUNDED; Hvarfner et al. 2024]

Primary choice: Bayesian optimisation in BoTorch, a Gaussian-process surrogate with a Matern-5/2 kernel and Expected Improvement, over the 20 unconstrained logits, warm-started from the informed prior matrix (C5) rather than a random start. The warm start matters most in higher dimensions, since it spends the scarce budget refining a sensible policy rather than mapping empty space. [DESIGN, grounded in the above]

---

## Part 4. Contingency ladder if the pilot shows BO stalling

The Week-1 probe (J3) is the go or no-go test. If global BO stalls at 20 dimensions, escalate in this order rather than abandoning BO:
1. Trust-region local BO (TuRBO). It keeps a local surrogate in an adaptive trust region and is built for exactly this regime, outperforming both global BO and CMA-ES in high dimensions; it is also the principled version of EmoDebt's perturbative search. [GROUNDED; Eriksson et al. 2019, NeurIPS]
2. Reduce the representation to a small set of interpretable dials (for example escalation propensity and cooperativeness) that generate the matrix, cutting dimensionality at the cost of expressiveness. This is a last resort because it constrains the policy space that RQ2 and RQ3 need.

---

## Part 5. CMA-ES and random search as the RQ1 baselines

CMA-ES and random search are not discarded; they are the matched-budget baselines that RQ1 requires. Running all three at an equal evaluation budget does two useful things at once: it answers RQ1 (does the tuned structured policy beat cheaper search), and it settles the BO-versus-CMA-ES question empirically for this problem rather than by assertion. BO is designated primary on the budget evidence above; CMA-ES is the evolutionary comparator (cheap internally, competitive only at larger budgets); random search is the floor. [DESIGN]

This is the clean resolution of the open question: you do not have to prove BO is best a priori, you report the matched-budget comparison, with BO as the pre-registered primary.

---

## Part 6. What this decides, and what is deferred

Decided here:
- Representation: softmax reparameterisation of the row-stochastic matrix, 20 unconstrained logits.
- Primary optimiser: BoTorch BO (GP, Matern-5/2, Expected Improvement), warm-started from the informed prior, one 20-dimensional problem per type.
- Baselines: CMA-ES and random search at matched budget (RQ1).
- Contingency: TuRBO, then reduced dials, gated by the Week-1 probe.

Deferred to their own elements:
- F2, the fine BO mechanics (batch size, acquisition-optimisation restarts, noise handling for the stochastic objective, parallel evaluation).
- F3, multi-fidelity (subsampling scenarios in the inner loop), which is the main lever for making the budget fit.
- C5, the informed prior matrix that provides the warm start.

Open for sign-off: the softmax representation and BO-as-primary with CMA-ES and random as the RQ1 baselines, and the contingency ladder.

---

## References

- Balandat, M., et al. (2020). BoTorch: A Framework for Efficient Monte-Carlo Bayesian Optimization. NeurIPS 2020.
- Eriksson, D., Pearce, M., Gardner, J., Turner, R., and Poloczek, M. (2019). Scalable Global Optimization via Local Bayesian Optimization (TuRBO). NeurIPS 2019.
- Hansen, N. (2016). The CMA Evolution Strategy: A Tutorial. arXiv:1604.00772.
- Hvarfner, C., Hellsten, E., and Nardi, L. (2024). Vanilla Bayesian Optimization Performs Great in High Dimensions. ICML 2024. arXiv:2402.02229.
- Jang, E., Gu, S., and Poole, B. (2017). Categorical Reparameterization with Gumbel-Softmax. ICLR 2017.
- Maddison, C., Mnih, A., and Teh, Y. W. (2017). The Concrete Distribution. ICLR 2017.
- Long, Y., Liu, Y., Xu, L., and Brintrup, A. (2026). EmoDebt: Bayesian-Optimized Emotional Intelligence for Strategic Agent-to-Agent Debt Recovery. AAMAS 2026, Paphos, Cyprus. arXiv:2503.21080. [Accepted at AAMAS 2026; previously cited here as a 2025 preprint. Note that arXiv:2503.21080 was rewritten in place and its early version was a different paper, EQ-Negotiator.]
- Long, Y., Zhao, H., Beckenbauer, L., Xu, L., and Brintrup, A. (2026). EmoDistill: Offline Emotion Skill Distillation for Language Model Agents in Adversarial Negotiation. arXiv:2605.26785.
- Long, Y., Xu, L., Beckenbauer, L., Liu, Y., and Brintrup, A. (2025). EvoEmo: Towards Evolved Emotional Policies for Adversarial LLM Agents in Multi-Turn Price Negotiation. arXiv:2509.04310.
- Santoni, M. L., et al. (2024). Comparison of High-Dimensional Bayesian Optimization Algorithms on BBOB. ACM TELO. arXiv:2303.00890.
- Optimizing with Low Budgets: a Comparison on the BBOB Suite and OpenAI Gym (2023). arXiv:2310.00077.
- Survey on high-dimensional Gaussian-process modelling for Bayesian optimization. arXiv:2111.05040.
