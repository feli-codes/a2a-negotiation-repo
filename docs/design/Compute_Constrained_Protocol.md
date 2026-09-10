# The Compute-Constrained Experimental Protocol

Methodology-ready record of how the experimental programme was sized to a fixed compute budget, what was reduced, what each reduction costs scientifically, and which claims remain supported. Written so it can be lifted into the methods and limitations chapters.

Standing constraints: no em-dashes or en-dashes as punctuation; British spelling; figures tagged GROUNDED (measured or cited), DERIVED (computed), or DESIGN (a chosen value).

---

## 1. How the constraint arose

The study runs on a fixed budget of 1,000 USD of API credit, with no possibility of extension within the project timeline. Two measurements set the problem.

The milestone 3 pilot measured 0.028 USD per negotiation raw, 0.014 batch-adjusted, at a six-round cap and a 512-token output budget. [GROUNDED, measured]

The environment was subsequently widened for reasons of construct validity, not convenience: the pilot environment settled every one of forty negotiations with zero variance in outcome, which left the central hypothesis with nothing to register in. The widening raised the round cap to eight, made the fixed opponent more resistant, freed the creditor's opening state, and raised the output-token budget to 1,024 after truncation was found to be aborting long escalation turns. Each change is justified separately in the design record. Together they raised the measured unit cost to 0.081 USD raw, 0.040 batch-adjusted, roughly a factor of three. [GROUNDED, measured]

At 0.040 USD per negotiation the programme as originally specified, about 105,000 negotiations, forecast approximately 4,200 USD, over four times the ceiling. The widening was retained and the programme was resized instead. This ordering matters and is stated deliberately: validity was fixed first, and cost was accommodated afterwards.

---

## 2. The allocation principle

Where a fixed budget must be split between the number of independent optimisation runs and the length of each search, the allocation follows the claim being made.

For comparative claims, where the question is which of several methods performs better, the unit of replication is the independent run, and interval estimates depend on the number of runs rather than on the quality of any single one. Replication is therefore prioritised over search depth. This follows the reliability literature on reporting results from small numbers of stochastic runs [GROUNDED; Agarwal et al. 2021].

For best-found claims, where the question is how good the best discovered policy is, search depth matters more, because a truncated search understates the achievable optimum. Search depth is therefore prioritised over replication.

Applied here: the optimiser comparison and the type-dependence test receive more runs at a shorter search; the exploitability measurement, which rests on how good an adversary can be found, receives fewer runs at the same search depth, and reports its search curve so the reader can judge whether the bound is tight.

---

## 3. The reductions, and what each costs

Reductions are listed in the order applied. The first two carry no scientific cost and account for most of the saving.

**R1. Prompt-cache recovery.** No scientific cost. Caching had been inoperative because the model requires a 2,048-token minimum and the role prompt rendered to about 1,500. The widening lengthened prompts so that the accumulating role-plus-history prefix crosses the threshold from roughly the second turn, making the discount available where it was not before. Implementation places the cache breakpoint on the accumulating prefix rather than on the role block alone.

**R2. Relationship-weight sweep by re-scoring rather than re-tuning.** Cost: one claim, not one result. Because the reward is a pure function over persisted negotiation records, the full sweep of SCORES across the weight values is obtainable at zero marginal cost by re-scoring. What is forgone is the stronger claim that the OPTIMAL POLICY shifts as the weight changes, which would require re-running the optimisation at each value. The sweep is reported; the policy-shift claim is not made.

**R3. Tuning restricted to two debtor types.** Cost: a gradient becomes a contrast. The high-ability and low-ability conditions are tuned; the intermediate cooperative type is evaluated descriptively using the tuned policies but is not itself a tuning condition. This aligns the first experimental step with the two ability conditions already used in the bilateral steps, so it is a structural simplification rather than an omission, and the two retained types are the extremes, where any type-dependence should be largest. The study can state that the optima for high- and low-ability debtors differ; it cannot characterise how policy varies across the full ability range.

**R4. Optimiser baselines on a single debtor type.** Cost: external validity of the comparison. The matched-budget comparison between the Bayesian optimiser and the cheaper search baselines is run on one type rather than all, and this is disclosed with each reported figure.

**R5. Reduced search budget and confirmation tier.** Cost: precision, and a looser bound on exploitability. Fewer evaluations per run and a smaller confirmation set widen interval estimates and mean the best policy found is less likely to be the best policy available. The confirmation stage itself is retained at full fidelity, because selecting a policy on the noisy screening tier alone would risk freezing an inferior policy; only its size is reduced.

**R6. Hypothesis three tested by fixed-policy ablation rather than by tuned policies.** Cost: none, and arguably a gain. The hypothesis concerns whether escalating statutory leverage helps against one debtor type and harms another. A controlled contrast between a fixed escalating policy and a fixed cooperative policy isolates that effect directly. Reading the same effect off tuned policies would confound it with whatever else the optimiser discovered. The ablation also requires no optimisation, so it is inexpensive and its sample size can be raised where the tuned programme cannot.

**R7. Held in reserve, not applied: a message-length instruction.** Output tokens dominate marginal cost and the agents write at length, so instructing concision would save materially. It is not applied, because it is the only reduction that could alter the behaviour being measured: a terse escalation may inflict less relational damage than a verbose one, which is the very quantity the study measures. If it is later required, the differential probe must be re-run to confirm the main effects survive, and that re-run is counted as part of the lever's cost.

---

## 4. What remains supported, and what does not

Supported. All four research questions remain testable. The environment, the benchmark, the state taxonomy, the legal grounding, the pre-registration and the manipulation-check evidence are untouched by the resizing, since none of them scales with the number of tuning runs.

Qualified. Interval estimates throughout are wider than the reporting protocol's preferred replication would give. The optimiser comparison is disclosed as running on one debtor type. The type-dependence result is a two-way contrast rather than a three-way gradient. The exploitability figure is a lower bound whose tightness depends on how well the adversary was optimised, and the adversary's search curve is reported alongside it so that the reader can judge this rather than take it on trust.

Not supported, and not claimed. That the optimal policy shifts with the relationship weight. That policy varies systematically across the full debtor-ability range. Any claim of statistical significance that the achieved replication cannot carry.

---

## 5. Limitations passage (write-up ready)

> The experimental programme was sized to a fixed compute budget that could not be extended within the project timeline, and that constraint shaped the design in ways that should be read alongside the results. The environment was first widened for construct validity, because the initial configuration produced no variance in negotiation outcomes and therefore could not register the hypothesised effect; this roughly tripled the cost of each simulated negotiation. Rather than reverse the widening, the programme was resized around it, prioritising the number of independent optimisation runs over the length of each search wherever the claim was comparative, and the reverse where the claim concerned the quality of the best policy found. The resulting limitations are: interval estimates are wider than the reporting protocol's preferred replication would produce, so differences smaller than those intervals are not treated as established; the optimiser comparison was run on a single debtor type, disclosed with each figure; policy type-dependence is tested as a two-way contrast between the high- and low-ability conditions rather than as a gradient across all three; the relationship-weight sensitivity is reported by re-scoring recorded negotiations rather than by re-optimising at each weight, so no claim is made that the optimal policy itself shifts with that weight; and the reported exploitability is a lower bound whose tightness depends on the adversary search budget, for which the search curve is reported. None of these limits which research questions can be answered. They limit the precision of the answers and the breadth of two of them, and each is addressable by additional runs within the identical design, since the experimental architecture is additive and no result reported here would require recomputation.

---

## 6. Operational rules

- The unit cost is re-measured after the caching change, and the search budget, tier sizes and replication counts are set from that measurement rather than fixed in advance.
- Spending is checkpointed: no experimental stage begins until the preceding stage's measured cost is recorded and the remaining forecast is confirmed to fit.
- The confirmation stage is never reduced to zero, and policy selection never occurs on the screening tier alone.
- Reductions are applied in the order given in Part 3, and any reduction beyond R6 is raised as a design decision rather than taken as an implementation choice.
