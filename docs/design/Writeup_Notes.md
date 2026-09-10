# Notes for the Written Report

Arguments and justifications that must survive into the thesis. Each entry records a decision, why it was taken, and the objection it answers, so the reasoning is not reconstructed from memory months later. Points are written in the form they should appear in the report rather than as shorthand.

---

## 1. Why the relationship weight is swept, and why a second tuning condition was added

**Where it belongs:** Methodology (parameter justification) and Evaluation (robustness).

**The problem.** The relationship weight is the least grounded parameter in the study. No source supplies an exchange rate between a unit of relationship damage and a pound recovered, and the quantity it multiplies is produced by a language-model judge rather than read from the action trace. A single fixed value would leave every conclusion resting on an unjustifiable number.

**The first response, and its limit.** Because the reward is a pure function over stored negotiation records, any policy can be re-scored at any weight without running further negotiations. Results are therefore reported across four weights at no marginal cost. This is worth having, but it must be described precisely: it is sensitivity of the METRIC, not of the OPTIMUM. It answers how a given policy's score changes when the weight changes; it does not answer whether a different weight would have produced a different policy. Presenting re-scoring alone as a robustness analysis would overstate it, and a reader will notice.

Two things do follow legitimately from re-scoring. Because every candidate policy is re-scored at every weight, the stability of their ranking can be assessed, so a finding that the optimised policy beats the baselines at every weight is genuinely weight-independent. And the zero condition functions as the sceptic's case: if a conclusion survives with relationship damage weighted at nothing, it does not depend on the least directly validated instrument in the design.

**The second response.** In multi-objective work, a swept weight conventionally implies re-solving at each value, because the question of interest is whether the optimum moves. Where the weight is genuinely unknown rather than merely uncertain, the recommended treatment is a set of solutions rather than one. A full Pareto front is beyond the compute budget, so a two-point approximation is pre-registered instead: the creditor policy is tuned a second time at a weight of zero, at three runs, and compared against the policy tuned at the central value on state usage and cross-evaluated performance. Cost is approximately seventy dollars.

**How to report it.** Distinguish the two claim types explicitly and never merge them. Score movements across the sweep come from re-scoring and are descriptive. The presence or absence of a policy shift comes from the two tuned conditions and is stated only between those two weights. If the tuned policies differ materially, the result depends on the weight and that dependence is the finding; if they do not, the parameter is shown to be inert for selection and the conclusions are correspondingly stronger.

**The objection this answers.** "You swept a parameter but only re-scored, so you have not shown your conclusions are robust to it." The honest answer is that re-scoring establishes ranking stability and the zero-weight case, and the two-point tuning condition establishes whether selection is affected. Neither is a Pareto front, and the report says so.

---

## 2. Orderings are grounded; levels are not

**Where it belongs:** Methodology (parameter justification) and Limitations.

Two classes of parameter must be distinguished throughout. Orderings are grounded in the reviewed evidence: distressed debtors value delay more than stallers, enforcement recovers more against solvent debtors, judgments deter solvent firms more, smaller creditors feel delay more keenly. These do the analytical work. Levels are design choices, set by anchoring every quantity to recovery equal to one, preserving those orderings, and keeping values simple, since false precision on synthetic scenarios buys nothing. Every level is sensitivity-tested.

One anchor requires explicit qualification in the report. The enforcement-probability levels were initially described as anchored to the proportion of county court judgments ultimately satisfied. On verification for the background chapter, published estimates of that proportion vary between roughly five and fifteen per cent depending on source and reference period, and the underlying figures are not consistently traceable to a primary publication. The least-solvent condition is therefore anchored at the low end of a range rather than to a point estimate, and the report states this rather than citing a figure it cannot support. The well-evidenced claims about enforcement weakness are used instead: that ninety-four per cent of county court judgments are entered in default, that enforcement-related applications have declined since 2009 with the Ministry of Justice attributing this to claimants preferring other methods, and that recording satisfaction requires an affirmative step and a fee.

---

## 3. Parameters score behaviour; they do not produce it

**Where it belongs:** Methodology, and returned to in Discussion.

Neither agent observes its own utility function. Behaviour in dialogue is driven entirely by the role prompt, the injected tactical posture, and the private scenario fields the agent can see. The reward and utility functions determine how the resulting outcomes are valued, and therefore what the optimiser learns to prefer, but they never enter the negotiation itself.

This has a consequence that generalises beyond this study and should be stated as such: a mechanism encoded only in the payoff function is inert with respect to behaviour. If a type-dependence exists only in the reward, agents cannot act on it and no type-differential outcome will arise for the reward to score. Economic structure must reach the agents' information, not merely the scoring, or it does nothing. This was discovered empirically when a hypothesised interaction failed to appear, and it is one of the study's methodological contributions.

---

## 4. The manipulation check as a reported result, not a preliminary

**Where it belongs:** Evaluation, as its own section.

The validation sequence produced findings in its own right and should be reported rather than compressed into a sentence. Three in particular.

Posture separation improved monotonically across three rounds as contamination was removed from the invariant portion of the prompt, with agreement rising from 0.196 to 0.363 to 0.425. The lesson generalises: text in the constant layer that carries posture suppresses the measured effect of the manipulated layer, because it applies to every condition equally.

The yielding posture proved unreachable at two model tiers and was merged into problem-solving. The explanation is theoretical rather than a capability limit: the Dual Concern Model was developed for general conflict, where yielding means conceding substance, whereas in undisputed debt recovery there is no substance to yield, since the principal is owed regardless. A yielding creditor can only be flexible about timing, which is what the problem-solving posture already does. The pole therefore collapses in a legally determinate single-issue domain, which is a substantive observation about instantiating a general conflict taxonomy under a statutory claim.

Restraint proved partially promptable. An explicit enumerated prohibition suppressed court and enforcement language in the statutory-assertion state from 0.80 to 0.00, and reduced unwanted concession there from 0.80 to 0.19, but the same clause reduced concession in the escalation state only to 0.47. Discrete, nameable prohibitions are achievable; diffuse ones are not. Report the confound honestly: two configuration changes landed between the two runs, so the comparison is live configuration against gate-era configuration rather than a clean single-variable test, and only the large movement supports a qualitative conclusion.

---

## 5. Budget as a design constraint, reported not concealed

**Where it belongs:** Methodology (experimental protocol) and Limitations.

The environment was widened for construct validity after the initial configuration produced no variance in outcomes and therefore could not register the hypothesised effect. That widening roughly tripled the cost of each simulated negotiation. The programme was resized around it rather than the widening being reversed, and the ordering matters: validity was fixed first and cost accommodated afterwards. The allocation principle was to protect replication over search depth where claims are comparative, and the reverse where the claim concerns the quality of the best policy found.

State plainly that at the achieved budget and dimensionality the optimiser performs local refinement from an informed prior rather than global search. This is not a defect to bury; it is the practically relevant regime when each evaluation is a batch of expensive language-model negotiations, and the matched-budget comparison remains fair because every optimiser receives the identical budget and prior start. If the three prove indistinguishable at this budget, that is a finding about sample efficiency at realistic budgets rather than a failed experiment.

---

## 6. Corrections to source material found during verification

**Where it belongs:** Background (as correct figures), and worth a sentence in Limitations about evidence quality in this field.

Three corrections emerged from verifying the background chapter and should not be silently absorbed.

High Court enforcement fees changed on 1 May 2026, superseding the 2014 scale that almost all existing literature and practitioner guidance still quotes. The current figures are used.

The frequently cited claim that late payment causes fifty thousand small-business closures annually traces to a 2016 policy report whose original publication is no longer retrievable, and has been superseded by an official estimate of approximately fourteen thousand. The official figure is used and the divergence noted.

Widely reported aggregate estimates of the sum owed differ by a factor of four between official and vendor sources, the latter covering a narrower population and lacking published methodology. The official figure is used throughout. That a literature exhibits this spread is itself worth a sentence, because it bears on how much weight any single headline number can carry.

## Methods-chapter sentence that must not drop out (ruling 1 as amended, 2026-08-09)

The formal test-set ledger records real evaluation accesses only (Felicia's
reversal to option b). The methods chapter therefore MUST carry this one
sentence, verbatim or equivalent: "One accidental, inert access to the test
split occurred during regression testing on 2026-08-04 (approximately 0.51
USD of partially generated negotiations, none of which completed, was scored,
was cached or was retained); it is disclosed in the project log and in
results/incident_20260804_note.json." Both sides' reasoning on the ledger
treatment is preserved in COMMS_LOG at the 2026-08-09 ruling and amendment.

## Methods-chapter sentence that must not drop out (ruling A, 2026-08-16)

The pre-registered third-seed top-up was exercised AFTER the S=2 test result
was known, and the methods chapter MUST say so in one sentence, verbatim or
equivalent: "The pre-registered contingency of a third evaluation seed
(named in advance as first call on surviving margin, 2026-08-03 ruling 1) was
exercised on 2026-08-17, after the S=2 figures were known; the decision to
collect more data was therefore data-dependent, but the extra seed enters
every cell of every policy uniformly and the estimator, interval and
reporting rules were fixed before it ran." Binding reporting conditions from
the same ruling: (1) the results chapter reports the S=2 and S=3 figures side
by side, never S=3 alone; (2) if any qualitative conclusion moves between
S=2 and S=3, that movement is itself reported prominently as a finding about
measurement noise at S=2; (3) the top-up must not be presented as rescuing
the weakened BO-versus-random comparison, whose real limitation is N=2
independent runs on the random arm, which no seed count can fix.

## Cooperative row framing (ruling B, 2026-08-16)

The cooperative descriptive row (BO policies on the 17 cooperative test
scenarios, S=2) is DESCRIPTIVE ONLY: no hypothesis attached, no comparative
claim drawn from it, no replication behind it. It exists to answer the
examiner's first question about the third debtor archetype in the benchmark.
