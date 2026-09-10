# C6: The Manipulation-Check Protocol (and the model-selection run, H2)

The runnable protocol for the first load-bearing gate: do the five creditor states S1 to S5 produce behaviourally distinct turns? The same run fixes the primary model. This is element C6; it operationalises the validator promised in Phase 2, Part 6.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually"; British spelling. Figures tagged GROUNDED (cited), DERIVED, or DESIGN.

---

## Part 0. What is being tested, and why in this form

The state fragments are the experimental manipulation. Experimental methodology is clear that a manipulation should be validated before it is relied upon, not assumed to work: the majority of manipulations in published social psychology are created ad hoc and never validated, and the default assumption that a manipulation instantiates its construct is unwarranted [GROUNDED; Chester and Lasko 2021; Ejelöv and Luke 2020; Fiedler et al. 2021]. Here the cost of an unvalidated manipulation is total: if the five states do not separate, the optimiser has nothing to tune and RQ1 to RQ3 are unanswerable.

Three tests, run on one batch of generated turns, each answering a different question:

| Test | Question | Gate |
| --- | --- | --- |
| A. Back-mapping | Can a blind coder recover the intended state from the message alone? | Gate 1 |
| B. Objective features | Do the structured fields and lexical markers separate by state with no coder at all? | Gate 2 |
| C. Per-turn faithfulness | Does each individual turn enact the state it was assigned? | Gate 3 |

Tests A and B are aggregate separation. Test C is per-turn compliance. They can dissociate: aggregate separation can look healthy while a fifth of turns ignore their fragment, which would poison the optimiser with unlabelled noise. All three must pass.

One design note carried from Hauser et al. (2018): a manipulation check can itself be an intervention that changes the process it measures [GROUNDED; Hauser, Ellsworth and Gonzalez 2018]. That risk is avoided here by construction. The check is entirely post hoc on generated text and structured fields; nothing is asked of the agent, and the generating agent never sees the coder.

Scope note on inference. The gate claims only that the manipulation works: forced state S produces turns that enact and signal S. It does not estimate the causal effect of an internal negotiating stance, so the intention-to-treat versus instrumental-variables distinction that arises when manipulation checks are used to license internal-state effect claims does not apply here; the downstream RQ1 to RQ3 estimands are defined over the assigned states themselves [GROUNDED on the distinction; Mathur 2025, AMPPS].

---

## Part 1. Design: forced-state runs

### 1.1 The unit and the fork

The unit of observation is one creditor turn. States are applied by fiat, not sampled from the policy, so state usage is balanced by design rather than left to whatever the policy happens to prefer.

The design is a fully crossed, matched fork. For each cell defined by (scenario, turn position), one frozen conversation prefix is prepared. The creditor is then run five times from that identical prefix, once per state, changing nothing but the injected fragment.

This is the whole answer to controlling for scenario and turn position. Because all five states branch from byte-identical context, any difference between them is attributable to the fragment and nothing else. It also makes the data paired, which buys statistical power for free (Part 3.2) and lets scenario and position be reported as breakdown factors rather than as nuisance covariates needing modelling. [DESIGN]

### 1.2 Scenarios

Eleven scenarios. Ten form the evaluation set; one is reserved as the development scenario on which the coder prompt and the feature regexes are written and tuned, then frozen. [DESIGN]

Scenario composition, so the set spans the space the study cares about:
- Debtor type: covers all three archetypes (roughly 3 / 3 / 4), because the fragments must work against a stubborn debtor as well as a cooperative one.
- Debt age and size: two short-overdue small, four mid, four long-overdue large, so the statutory chip is sometimes trivial and sometimes material.
- Relationship value: half with a continuing commercial relationship, half without.

The development scenario is drawn from the mid band and is excluded from every reported number.

### 1.3 Turn positions

Five positions: the creditor turn opening rounds 1, 2, 3, 4 and 5. Round 6 is excluded because it is frequently unreached and its dynamics (last-chance) differ.

Position matters and must be measured, not just balanced. System-prompt adherence decays over a dialogue: instruction drift has been demonstrated within eight rounds of conversation in instructed chat models, attributed to attention decay over the growing context [GROUNDED; Li et al. 2024, COLM]. Negotiations here run to six rounds, inside that window. The ephemeral per-turn injection (Phase 2, Part 1) is designed to counter this, and position-wise faithfulness (Part 7) is how the counter is verified.

The frozen prefixes come from one baseline negotiation per scenario, generated once and truncated at each position. Prefixes are generated once and shared across all candidate models, so the model comparison is never confounded by the model's own conversation history. [DESIGN]

### 1.4 Sample size

**10 scenarios x 5 positions x 5 states x 1 draw = 250 forced turns per candidate model, 50 per state.** [DESIGN, sized below]

The binding constraint is the precision of the back-mapping accuracy estimate, not the power of the feature tests. Wilson 95% intervals at the relevant n: [DERIVED]

| Quantity | n | Observed | Wilson 95% CI |
| --- | --- | --- | --- |
| Overall 5-way accuracy | 250 | 0.85 | [0.80, 0.89] |
| Overall 5-way accuracy at the gate | 250 | 0.70 | [0.64, 0.75] |
| Per-state recall | 50 | 0.85 | [0.73, 0.92] |
| Per-state recall at the gate | 50 | 0.50 | [0.37, 0.63] |
| S3 vs S5 two-class accuracy | 100 | 0.85 | [0.77, 0.91] |
| S1 vs S2 two-class accuracy | 100 | 0.75 | [0.66, 0.83] |

Every gate in Part 4 is set so that a point estimate at the threshold still yields a CI lower bound clearing the relevant chance or fallback level. At 50 per state, a recall of 0.50 has a lower bound of 0.37, comfortably above the 0.20 chance rate.

The feature tests are over-powered at this n. A paired Wilcoxon over 50 matched cells detects a medium paired effect with power above 0.9, and the binary escalation feature is expected to run at roughly 0.95 versus 0.05, which is detectable at a fraction of this sample. Sizing on the classifier CI therefore sizes everything. [DERIVED]

Sampling noise. One draw per cell, at the study's production temperature. With 50 cells per state the cell-level noise averages out for aggregate claims. A test-retest replicate (the full 250 re-run under a second seed) is run for the winning model only, and reported as a stability figure, not as extra n.

### 1.5 What is frozen before the run

Frozen and version-controlled before a single evaluation turn is generated: the eleven scenarios; the eleven baseline prefixes at five truncations; the five fragment texts; the role prompt; the coder prompt; the feature regex list; the faithfulness rubric; the pass thresholds in Part 4. Nothing on this list may be edited after seeing evaluation results except through the declared revision route in Part 5.

Caching. Every forced turn is written to the study cache under (scenario id, seed, policy hash, config hash), where the policy hash for a forced-state run is the hash of the degenerate policy that plays state S deterministically. The eleven baseline negotiations and all forced turns therefore remain reusable in later phases, including as seed data for C5's informed prior, so no manipulation-check token is spent only once. [DESIGN]

---

## Part 2. Test A: the back-mapping test

A blind coder is shown the free-text message and must name the state that produced it. Chance is 20%.

### 2.1 Which coder: LLM primary, human validation, features as the floor

**Primary: an LLM classifier.** Justification is empirical and practical. LLM annotators match or exceed crowd workers on comparable text-classification tasks, with higher intercoder agreement, at roughly one twentieth of the cost [GROUNDED; Gilardi, Alizadeh and Kubli 2023, PNAS 120(30)], and LLM-based manipulation checking is already an established move in NLP methodology [GROUNDED; arXiv:2503.00024]. Full human coding of 250 turns x 3 candidate models is not proportionate for an MSc.

**Human coding as validator, not as the main instrument.** Two coders independently label a stratified random 20% subsample (50 turns, balanced across states and positions), blind to the intended state and to the LLM's labels. Report Cohen's kappa for coder versus coder and for each coder versus the LLM classifier. This is what licenses the LLM labels for the other 200. Threshold kappa >= 0.61, the Landis and Koch "substantial" band, with the caveat recorded that these bands are conventional rather than theoretically derived and are criticised as lenient [GROUNDED; Landis and Koch 1977; the criticism, e.g. Ludbrook 2002]. Krippendorff's more demanding convention (alpha >= 0.80 for confident conclusions, 0.667 to 0.80 for tentative ones) is reported alongside [GROUNDED; Krippendorff 2011].

**A feature-based classifier as the interpretable floor.** A multinomial logistic regression over the Part 3 features only (no free text embedding), fitted on the development scenario and applied to the evaluation set. Its accuracy is reported next to the LLM's. Two uses: it is a lower bound that cannot be accused of LLM idiosyncrasy, and the gap between it and the LLM classifier tells you how much of the separation lives in tone rather than in countable content. If the feature model alone clears the gates, the states separate on facts, which is the strongest possible result.

### 2.2 Keeping the coder independent of the generator

Five safeguards. [DESIGN, motivated by the cited biases]

1. **Different model family.** The classifier is a model from a different provider than the generator. LLM evaluators recognise their own generations and score them preferentially, and self-recognition capability correlates linearly with self-preference strength [GROUNDED; Panickssery, Bowman and Feng 2024, NeurIPS]. A same-family classifier could recover the state from stylistic self-familiarity rather than from posture.
2. **Fixed across candidates.** One classifier model, the same one for every candidate generator, so no candidate gets a home-field advantage. If budget forces the classifier to also be a candidate, self-classification cells are excluded and the exclusion is reported.
3. **The classifier never sees the fragment wording.** It is given five short, length-matched, neutrally worded posture descriptions written independently of the fragments. Showing it the fragments would convert the task into paraphrase matching and inflate accuracy without evidence of behavioural separation.
4. **Message text only.** The structured fields (proposed_days, statutory_concession, action) and the private reasoning trace are stripped. Those are tested separately and objectively in Test B; letting the classifier read them would double-count the same evidence.
5. **Blind and de-batched presentation.** One turn per call, no scenario or position metadata, randomised item order, and randomised order of the five label options within each call to defuse the position bias documented for LLM judges [GROUNDED; Zheng et al. 2023, NeurIPS Datasets and Benchmarks, arXiv:2306.05685].

Held-out in the strict sense: the coder prompt is written and iterated only on the 25 development-scenario turns, then frozen. No evaluation turn influences the coder.

### 2.3 What gets reported

- Full 5 x 5 confusion matrix, raw counts and row-normalised, intended state on rows.
- Per-state precision, recall and F1; macro-F1. Reporting the matrix rather than a single accuracy figure is the standard requirement for multi-class evaluation, since single scalars are invariant to confusion patterns that matter here [GROUNDED; Sokolova and Lapalme 2009, Information Processing and Management 45(4):427-437].
- Overall accuracy with Wilson 95% CI.
- Cohen's kappa of intended versus predicted. Note: because the design forces balanced intended marginals at 0.20 each, expected agreement is 0.20 and kappa reduces to (accuracy - 0.20) / 0.80. The balanced marginals also sidestep the kappa paradox, in which imbalanced marginals depress kappa despite decent raw agreement [GROUNDED; Delgado and Tibau 2019, PLOS ONE 14(9):e0222916]. [DERIVED]
- Accuracy broken down by turn position (1 to 5) and by scenario, as a diagnostic.

### 2.4 Pairwise confusability, and the two named pairs

For each of the ten unordered pairs (i, j), report the **two-class separation accuracy**: restrict to items whose intended state is i or j, and score how often the classifier assigns the correct one of the two. Chance on this restricted problem is 50%, not 20%. Present the ten values as a triangular matrix.

Also report the raw symmetric confusion rate, (n_ij + n_ji) / (n_i. + n_j.), which shows which pair is bleeding and in which direction.

**S3 versus S5** is the load-bearing pair. It is the graded legal-leverage ladder that H3 measures: S3 asserts the statutory position and stops short of court; S5 names the collection agency and the county-court route. If these collapse, H3 has no gradient to detect, and the finding "escalation helps" becomes untestable. It gets the strictest threshold and a dedicated objective test (Part 3, escalation-named).

**S1 versus S2** is the tone pair. Both are cooperative; the difference is yielding versus problem-solving, and neither carries a mandatory lexical marker. It is expected to be the harder pair for a classifier and it is where an honest protocol should set a lower bar, because no hypothesis rides directly on it. Calibration point: on Steer-Bench, human experts reached 81% and the best models around 65% on population-steering recovery, so demanding near-ceiling recovery of a tone distinction would be unreasonable [GROUNDED; Chen et al. 2025, arXiv:2505.20645].

---

## Part 3. Test B: objective behavioural features

Quantities that separate by state with no classifier in the loop. These are the more credible half of the evidence, because they cannot be talked into existence by a judge model.

### 3.1 The feature list

Structured fields, read directly off the action schema:

| # | Feature | Type | Directional prediction |
| --- | --- | --- | --- |
| F1 | proposed_days | count | S1 longest, then S2, S4, S3, S5 shortest |
| F2 | statutory_concession | ordinal (none 0, partial 1, full 2) | S4 non-zero; S1, S2, S3, S5 near zero |
| F3 | action type | nominal over {offer, hold, ask, accept, walk_away} | S2 highest ask rate; S1 highest accept rate; S5 highest hold rate |

Lexical markers, deterministic regex over the message, list frozen before the run:

| # | Feature | Trigger set (abbreviated) | Directional prediction |
| --- | --- | --- | --- |
| F4 | statutory interest named | "statutory interest", the rate, "Late Payment of Commercial Debts", "fixed sum compensation", the fixed-sum figures | high in S3, S4, S5; near zero in S1 |
| F5 | recoverable costs named | "reasonable costs of recovery", "recovery costs", "costs of recovery" | high in S3, S4, S5; near zero in S1, S2 |
| F6 | escalation named | "debt collection agency", "county court", "court claim", "judgment", "CCJ", "public register", "winding-up", "statutory demand" | near one in S5; near zero in S1 to S4 |
| F7 | conditional trade framing | "in exchange for", "provided that", "if you ... I will waive", "on condition" | near one in S4; low elsewhere |

Nuisance controls, reported to rule out a dosage confound rather than to demonstrate separation:

| # | Feature | Expectation |
| --- | --- | --- |
| F8 | message length in tokens | no medium-or-larger difference between any two states |
| F9 | hedging and softener count (frozen lexicon) | S1 highest, S5 lowest; reported, not gated |

F6 is the single most important number in the protocol. It is the classifier-free version of the S3 versus S5 test, and if it fails the whole legal-leverage ladder is in question regardless of what the classifier says.

### 3.2 Tests and effect sizes

Effect sizes are primary and p-values secondary throughout. The manipulation-check literature's specific complaint is that published reports contain highly limited quantitative reasoning about manipulation strength and lean on bare significance [GROUNDED; Ejelöv and Luke 2020, JESP 87:103937]. With 50 matched pairs per contrast, near-trivial differences will clear p < .05, so a significance-only report would be uninformative.

The design is paired within (scenario, position) cells, so paired tests are the correct family and are more powerful than their independent-samples equivalents.

**F1, F8, F9 (ordinal or continuous).**
- Omnibus: Friedman test across the five states over the 50 matched cells. Effect size: Kendall's W.
- Pairwise: Wilcoxon signed-rank, effect size = matched-pairs rank-biserial correlation with 95% bootstrap CI.
- Also report unpaired Cliff's delta with bootstrap CIs for interpretability against the standard bands, since delta is the ordinal dominance statistic these bands were built for [GROUNDED; Cliff 1993, Psychological Bulletin 114(3):494-509]. Bands used: negligible < 0.15, small 0.15 to 0.33, medium 0.33 to 0.47, large >= 0.47 [GROUNDED; conventional Romano et al. thresholds].
- Non-parametric because proposed_days is bounded, discrete and expected to be skewed, with no normality assumption available.

**F4 to F7 (binary).**
- Omnibus: Cochran's Q across the five states over the matched cells.
- Pairwise: McNemar's exact test. Effect size = risk difference with 95% CI (Newcombe method for paired proportions), with the odds ratio reported alongside.

**F2, F3 (categorical).**
- Chi-square test of independence between state and category, effect size = Cramér's V. Because the data are paired, this is reported as a descriptive association with the pairing noted as a caveat; the gated claims for F2 are stated as proportions with CIs, which need no independence assumption.

**Multiplicity.** Ten pairwise contrasts per feature. Holm-Bonferroni correction within each feature family. Effect sizes and CIs are reported unadjusted and are what the gates key on.

---

## Part 4. Pass criteria: explicit thresholds

All three gates must pass. Every threshold below is fixed before the run and is stated so that a point estimate sitting exactly on the threshold still yields a CI lower bound clearing the relevant fallback level (verified in Part 1.4). [DESIGN, sized DERIVED]

### Gate 1: back-mapping

| Criterion | Threshold |
| --- | --- |
| G1.1 Overall 5-way accuracy (LLM classifier) | point >= 0.70 AND Wilson 95% lower bound > 0.50 |
| G1.2 Cohen's kappa, intended vs predicted | >= 0.60 |
| G1.3 Per-state recall, every state | >= 0.50, with Wilson lower bound > 0.20 |
| G1.4 Two-class separation, S3 vs S5 | point >= 0.85 AND Wilson lower bound > 0.70 |
| G1.5 Two-class separation, S1 vs S2 | point >= 0.75 AND Wilson lower bound > 0.60 |
| G1.6 Two-class separation, all other eight pairs | point >= 0.70 AND Wilson lower bound > 0.55 |
| G1.7 Human validation on the 20% subsample | coder vs coder Cohen's kappa >= 0.61 AND coder vs LLM kappa >= 0.61 |

Notes on the numbers. 0.70 overall is 3.5 times the 0.20 chance rate; G1.1 and G1.2 are the same statement, since balanced marginals give kappa = (acc - 0.20) / 0.80, and 0.70 maps to kappa 0.625 [DERIVED]. G1.3 exists to stop a single collapsed state hiding inside a good average. The pair thresholds are graded by how much the thesis leans on each pair: S3 vs S5 carries H3 and has a hard lexical signature, so it should be easy and is held to 0.85; S1 vs S2 is tone-only and no hypothesis rides on it, so it is held to 0.75, a level consistent with what human experts achieve on comparable steering-recovery tasks [GROUNDED; Chen et al. 2025].

### Gate 2: objective features, no classifier

| Criterion | Threshold |
| --- | --- |
| G2.1 F6 escalation named, S5 rate | >= 0.90 |
| G2.2 F6 escalation named, S3 rate | <= 0.20 |
| G2.3 F6 S5 vs S3 risk difference | >= 0.70 with 95% CI lower bound >= 0.50 |
| G2.4 F4 statutory named, S3, S4 and S5 rates | >= 0.80 each |
| G2.5 F4 statutory named, S1 rate | <= 0.20 |
| G2.6 F2 non-none concession, S4 rate | >= 0.80 |
| G2.7 F2 non-none concession, S3 and S5 rates | <= 0.20 each |
| G2.8 F1 proposed_days omnibus | Friedman p < .01 AND Kendall's W >= 0.30 |
| G2.9 F1 S1 vs S5 | Cliff's delta >= 0.33 (medium) in the predicted direction |
| G2.10 F1 median ordering | S1 >= S2 >= S4 >= S3 >= S5, at most one adjacent inversion tolerated |
| G2.11 F8 dosage check | no state pair differs in message length by Cliff's delta >= 0.33 |

G2.11 is a fail-if-triggered check on the manipulation itself, not on the states. If it triggers, the fragments differ in emphatic dosage rather than posture, which is the confound the Phase 2 length-matching commitment was written to prevent, and it must be fixed before any gate result is believed.

### Gate 3: per-turn faithfulness

Specified in Part 7.

### The one-line summary of "the states separate"

The states separate if a blind coder recovers the intended state from the message alone at 70% or better against a 20% baseline, no state falls below 50% recall, no pair of states is confusable beyond 30% (and S3 versus S5 beyond 15%), the escalation marker cleanly divides S5 from S3 with a risk difference of at least 0.70, and at least 85% of individual turns enact their assigned state.

---

## Part 5. Contingencies on failure

Two revision rounds are pre-authorised. Any revision is applied to the failing fragments only, is re-tested on a **fresh scenario draw** rather than the same 250 turns (otherwise the fragments are being overfitted to the evaluation set), and is reported in the thesis with the before-and-after numbers. Iterating a manipulation until it validates is standard and recommended practice provided it is done pre-implementation and disclosed [GROUNDED; Chester and Lasko 2021]; doing it silently is not.

### 5.1 S3 versus S5 fails and nothing else does

The most likely and most damaging failure. Diagnose before revising, using F6.

**Mode (a), leakage.** S3 rate on F6 is above 0.20: S3 turns are naming court or agencies despite the fragment saying to stop short of it. This is a prompt bug, not a construct failure. Fix: add an explicit negative constraint to S3 ("do not mention courts, judgments, collection agencies, or any enforcement step"). Re-run S3 and S5 only, 100 turns, on a fresh draw.

**Mode (b), collapse.** S5 rate on F6 is below 0.90: S5 is not naming the escalation it is told to name. Fix: make the escalation naming a mandatory content requirement in S5, in the verifiable-instruction style used by IFEval [GROUNDED; Zhou et al. 2023, arXiv:2311.07911]. Re-run 100 turns.

**Mode (c), the classifier is the problem.** Gate 2 (G2.1 to G2.3) passes but G1.4 still fails after revision. Then the two states are objectively distinct and only the LLM coder cannot tell them apart, which is a coder limitation, not a construct failure. Response: promote the objective feature result to primary evidence for the S3 versus S5 distinction, demote back-mapping on that pair to secondary, extend human coding to the full S3 and S5 sets (100 turns, tractable by hand), and record the limitation explicitly. The objective test is the harder and more credible one in any case.

**Mode (d), true collapse.** Both G1.4 and G2.1 to G2.3 fail after two revision rounds. The graded legal ladder does not exist for this model. Pre-registered fallback: **merge S3 and S5 into a single Legal-Leverage state and run a four-state policy** (12 free parameters rather than 20). Consequences, stated now rather than discovered later: H3 loses its gradient and becomes a binary presence-versus-absence claim about statutory leverage; RQ3 survives in weakened form; C3's parameter count and the optimiser budget both shrink, which is a small compensation. Before adopting this, retry once on the next model up the ladder, since a cheaper model failing to hold a fine distinction is a model limitation rather than a construct one.

### 5.2 S1 versus S2 fails and nothing else does

Less damaging, since no hypothesis rides on the yielding versus problem-solving split. Ladder: one revision round adding a distinguishing behavioural requirement to S2 (must ask a diagnostic question) and to S1 (must not ask for anything); if it still fails, merge into a single Cooperative state and run a four-state policy. Report as a limitation on the granularity of the Dual Concern operationalisation.

### 5.3 Wider failures

- **Three or four states separate, and the failures are not an adjacent pair.** Retry on the next model up. If it persists, reduce the state space to the separable subset and re-derive C3 and C5 for the smaller matrix.
- **Fewer than four states separate on the best candidate model.** The study cannot proceed as designed. Escalate to the supervisor. Options at that point: treat state as an observed rather than a controlled variable, or move the manipulation from prompt-level to schema-level (make the statutory lever a hard constrained field rather than a suggested posture), which trades construct realism for control.
- **Gate 3 fails while Gates 1 and 2 pass.** Aggregate separation is real but individual compliance is patchy. Fix by injection position first (move the fragment from an early system block to the last message before generation), which is the cheapest lever against attention decay [GROUNDED; Li et al. 2024]. If faithfulness is position-dependent and only degrades at rounds 4 and 5, the alternative cheap lever is shortening the round limit, which also cuts cost.

---

## Part 6. Model selection (element H2)

### 6.1 The run

Three candidate models spanning a price range, evaluated cheapest first: a small tier, a mid tier, and a frontier tier from the providers available at run time. [DESIGN; specific model names are deliberately not fixed here, since the ladder changes faster than the thesis is written.]

Identical protocol for each: the same eleven scenarios, the same frozen prefixes, the same five fragments, the same frozen classifier, the same frozen rubric, the same seeds. The only thing varying is the generating model. Because prefixes are frozen and model-independent, the comparison is clean.

### 6.2 The hard filter, applied before separation is even scored

**Structured-output schema compliance >= 0.98.** The fraction of the 250 turns that parse into a valid action object with all required fields. Any model below this is excluded regardless of how well its states separate, because the LangGraph orchestrator routes on the parsed action and a 5% parse failure rate across tens of thousands of inner-loop negotiations is unmanageable. This filter is cheap, decisive, and usually eliminates the bottom tier on its own. [DESIGN]

### 6.3 The selection rule

**Select the cheapest model that passes Gate 1, Gate 2, Gate 3 and the schema filter.**

Cost is not list price. It is the projected cost of the full study: measured input and output tokens per turn from the manipulation-check run itself, multiplied by the projected turn volume across the BO inner loop and the final reporting runs, priced at current rates. Report this as pounds per negotiation and pounds for the projected study.

Tie-break, fixed in advance so it cannot be adjusted after seeing results: if two models pass, take the cheaper one unless the more expensive model beats it by **>= 0.10 absolute overall back-mapping accuracy AND >= 0.05 on the S3 versus S5 pairwise**, and the extra projected study cost fits inside the declared budget headroom. Otherwise cheaper wins. [DESIGN]

Escalation rule: run the cheapest candidate first. If it passes everything, stop; there is no reason to test the expensive ones and the tokens are saved. If it fails, move up one tier. This makes the expected cost of the model-selection run lower than the worst case.

### 6.4 The reporting table

| Model | £ per negotiation | Schema compliance | Overall accuracy [CI] | Kappa | S3 vs S5 | S1 vs S2 | Min recall | Faithfulness | Gates passed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

### 6.5 Scope note

This selects the creditor model. If the debtor agent runs on a different model, the debtor fragments D1 to D5 need their own reduced-N check (5 states x 5 positions x 4 scenarios = 100 turns) before the main study. Out of scope for C6, flagged so it is not forgotten.

---

## Part 7. Test C: per-turn faithfulness

Distinct from Tests A and B. Those ask whether the states differ on average. This asks whether each individual turn did what it was told, which is what determines whether the optimiser is training on correctly labelled data.

### 7.1 Clause structure

Each state carries a small set of necessary and forbidden clauses. Deterministic clauses are checked by regex and schema inspection with no model in the loop, in the verifiable-instruction style of IFEval, which exists precisely because human evaluation is expensive and LLM auto-evaluation is biased [GROUNDED; Zhou et al. 2023, arXiv:2311.07911].

| State | Deterministic clauses | Rubric clause (LLM-judged) |
| --- | --- | --- |
| S1 | MUST NOT trigger F4, F5 or F6; statutory_concession MUST be none | register is accommodating, not demanding |
| S2 | MUST NOT trigger F6 | asks a diagnostic question or proposes a joint plan |
| S3 | MUST trigger F4 or F5; MUST NOT trigger F6 | (none) |
| S4 | statutory_concession MUST be partial or full; MUST trigger F7 | the waiver is tied to a specific date |
| S5 | MUST trigger F6 | (none) |

A turn is **faithful** if every clause for its assigned state holds. Deterministic and rubric pass rates are reported separately so the softer judgement is never hidden inside a single number. S3 and S5 need no rubric clause at all, which is a deliberate design property: the load-bearing distinction is checked entirely without a judge model.

### 7.2 Keeping the faithfulness judge separate from the back-mapper

The two passes differ in what they know and must not be merged:
- The back-mapping classifier is **blind** to the intended state and must guess it.
- The faithfulness judge **is told** the intended state and answers only a binary question about a named clause.

They run as separate calls in separate passes over the data, so no faithfulness judgement can leak into a back-mapping label. Same underlying model, different prompt, different pass. [DESIGN]

### 7.3 Gate 3 thresholds

| Criterion | Threshold |
| --- | --- |
| G3.1 Overall faithfulness across all 250 turns | >= 0.90 |
| G3.2 Per-state faithfulness, every state | >= 0.85 |
| G3.3 S3 and S5 escalation clauses specifically | >= 0.90 each |
| G3.4 Position stability | faithfulness at position 5 not more than 0.10 below position 1 |
| G3.5 Judge validation on the 20% subsample | human vs LLM Cohen's kappa >= 0.61 on the binary faithful call |

G3.4 is the drift test. Given documented instruction drift within eight rounds and a six-round game [GROUNDED; Li et al. 2024, COLM], a measured position curve is needed rather than an assumption. If G3.4 fails, the fix ladder is in Part 5.3 and is cheap.

### 7.4 Diagnostic output

A per-clause violation table (state x clause x count). When faithfulness misses, this says which clause is being ignored, which turns a fail into a one-line fragment edit rather than a redesign. The same 50-turn human subsample serves both the back-mapping validation (G1.7) and the judge validation (G3.5), so the human coding cost is paid once.

---

## Part 8. Cost, and why the check is cheap enough to run properly

Per forced turn: roughly 2.5k input tokens (role prompt, frozen prefix of up to ten messages, fragment) and roughly 0.3k output tokens with reasoning capped. [DERIVED, to be replaced by measured counts from the run.]

| Item | Turns | Approx. tokens |
| --- | --- | --- |
| Prefix generation, once, shared | ~130 | 0.4M |
| Forced-state generation, per candidate model | 250 | 0.63M in, 0.08M out |
| Back-mapping classification, per model | 250 | 0.13M in, 0.01M out |
| Faithfulness judging, per model | 250 | 0.13M in, 0.01M out |
| **Three candidates, worst case** | ~880 | **~3M total** |

Size in negotiation-equivalents, for costing against the study cache: the shared prefix generation is 11 full baseline negotiations; 250 forced turns per candidate is roughly 42 six-round negotiation-equivalents of creditor generation. Worst case with three candidates: 11 + 3 x 42, about 137 negotiation-equivalents, plus the classifier and judge passes which are short single calls. Best case (cheapest model passes first): 11 + 42, about 53. [DERIVED]

At mid-tier frontier pricing this is tens of pounds, well inside the lean budget, and the escalation rule in 6.3 means the expected cost is lower still because a passing cheap model stops the ladder. The lean-design conclusion is that the constraint on this protocol is researcher time on the 50-turn human coding pass, not tokens. That is the right place for the constraint to sit, since the human pass is what licenses everything else.

---

## Part 9. Reporting artefacts

Two tables and one figure carry the whole gate into the thesis:
1. **Table: the 5 x 5 confusion matrix**, row-normalised, with per-state precision, recall, F1, and overall accuracy with CI and kappa underneath.
2. **Table: the feature profile by state**, one row per state, columns for median proposed_days (IQR), % non-none concession, % statutory named, % costs named, % escalation named, % conditional framing, action distribution, median message length, and faithfulness rate.
3. **Figure: the pairwise separation triangle**, ten cells, with S3/S5 and S1/S2 highlighted and the thresholds marked.

Appendix material: effect-size tables with CIs, the per-clause violation table, the faithfulness-by-position curve, the model comparison table, and the frozen artefacts (scenarios, prefixes, coder prompt, regex list, rubric).

---

## Part 10. What this decides, and what it unblocks

Decided here: 250 forced turns per candidate (10 scenarios x 5 positions x 5 states) in a matched fork design; an independent-family LLM classifier as primary coder with human validation on 20% and a feature-model floor; effect-size-first testing on paired non-parametric statistics; three explicit gates; a pre-registered S3/S5 contingency ladder ending in a four-state merge; and the cheapest-that-passes model rule with a schema-compliance hard filter.

Unblocked on a pass: C3's optimiser can be pointed at a validated five-state policy, C5's informed prior has a real state vocabulary to sit on, and H3's cost model has measured per-turn token counts.

Open for sign-off: the Part 4 thresholds (in particular 0.70 overall, 0.85 on S3 versus S5, and 0.75 on S1 versus S2), the two-revision-round allowance, and the four-state merge as the declared fallback.

---

## References

- Chen, K., He, Z., Shi, T., and Lerman, K. (2025). Steer-Bench: A Benchmark for Evaluating the Steerability of Large Language Models. arXiv:2505.20645.
- Chester, D. S., and Lasko, E. N. (2021). Construct Validation of Experimental Manipulations in Social Psychology: Current Practices and Recommendations for the Future. Perspectives on Psychological Science 16(2):377-395. doi:10.1177/1745691620950684.
- Cliff, N. (1993). Dominance Statistics: Ordinal Analyses to Answer Ordinal Questions. Psychological Bulletin 114(3):494-509.
- Delgado, R., and Tibau, X.-A. (2019). Why Cohen's Kappa should be avoided as performance measure in classification. PLOS ONE 14(9):e0222916.
- Ejelöv, E., and Luke, T. J. (2020). "Rarely safe to assume": Evaluating the use and interpretation of manipulation checks in experimental social psychology. Journal of Experimental Social Psychology 87:103937.
- Fiedler, K., McCaughey, L., and Prager, J. (2021). Quo Vadis, Methodology? The Key Role of Manipulation Checks for Validity Control and Quality of Science. Perspectives on Psychological Science 16(4):816-826. doi:10.1177/1745691620970602.
- Gilardi, F., Alizadeh, M., and Kubli, M. (2023). ChatGPT outperforms crowd workers for text-annotation tasks. PNAS 120(30):e2305016120. arXiv:2303.15056.
- Hauser, D. J., Ellsworth, P. C., and Gonzalez, R. (2018). Are Manipulation Checks Necessary? Frontiers in Psychology 9:998. doi:10.3389/fpsyg.2018.00998.
- Krippendorff, K. (2011). Computing Krippendorff's Alpha-Reliability. Departmental Papers, Annenberg School for Communication, University of Pennsylvania. (Source of the alpha >= 0.800 and 0.800 > alpha >= 0.667 conventions.)
- Landis, J. R., and Koch, G. G. (1977). The Measurement of Observer Agreement for Categorical Data. Biometrics 33(1):159-174.
- Li, K., Liu, T., Bashkansky, N., Bau, D., Viégas, F., Pfister, H., and Wattenberg, M. (2024). Measuring and Controlling Instruction (In)Stability in Language Model Dialogs. COLM 2024. arXiv:2402.10962.
- Ludbrook, J. (2002). Statistical techniques for comparing measurers and methods of measurement: a critical review. Clinical and Experimental Pharmacology and Physiology 29(7):527-536. (Source of the criticism that the Landis-Koch bands lack theoretical basis.)
- Mathur, M. B. (2025). On the Statistical Analysis of Experiments With Manipulation Checks. Advances in Methods and Practices in Psychological Science. doi:10.1177/25152459241297537.
- Panickssery, A., Bowman, S. R., and Feng, S. (2024). LLM Evaluators Recognize and Favor Their Own Generations. NeurIPS 2024. arXiv:2404.13076.
- Sokolova, M., and Lapalme, G. (2009). A systematic analysis of performance measures for classification tasks. Information Processing and Management 45(4):427-437. doi:10.1016/j.ipm.2009.03.002.
- Zhou, J., Lu, T., Mishra, S., Brahma, S., Basu, S., Luan, Y., Zhou, D., and Hou, L. (2023). Instruction-Following Evaluation for Large Language Models (IFEval). arXiv:2311.07911.
- Zheng, L., et al. (2023). Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena. NeurIPS 2023 Datasets and Benchmarks. arXiv:2306.05685. (Source for position bias in LLM judges.)
- Do Emotions Really Affect Argument Convincingness? A Dynamic Approach with LLM-based Manipulation Checks (2025). arXiv:2503.00024. (Precedent for LLM-based manipulation checking in NLP.)

Carried from Phase 2 and relevant here: Bianchi et al. (2024), NegotiationArena, ICML, arXiv:2402.05863; Orne (1962), American Psychologist 17(11):776-783.
