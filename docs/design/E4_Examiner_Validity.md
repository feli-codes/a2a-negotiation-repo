# E4: Examiner Validity, plus the E3 Reliability Protocol

Element E4 in the measurement family. Assesses whether an LLM judge (the examiner, claude-haiku) can carry the two subjective outcome measures reliably, and specifies the protocol that makes those measures defensible in the methods chapter.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; British spelling; no use of "genuinely", "honestly", or "actually". Figures are tagged GROUNDED (cited), DERIVED (computed from a cited figure), or DESIGN (a chosen value, not a measured one).

---

## 1. Purpose

The simulator produces two classes of outcome variable:

1. Deterministic outcomes, derived from the structured action trace by rule: Resolution (settled or broken-down) and legal escalation level. The examiner does not touch these. They need no judge validity argument because they are read off the trace, not scored.
2. Subjective outcomes, the two jobs the examiner does hold:
   - a relationship-damage score on a 1 to 5 ordinal scale, which feeds the reward through the term `w_rel x ((RelDamage - 1) / 4)`;
   - a binary deception flag: did the debtor misrepresent its hardship relative to the stored ground-truth ability.

This element does two things. First it establishes whether an LLM judge is fit to carry these two measures at all, given the known failure modes of LLM-as-judge. Second it specifies the reliability protocol (the E3 procedure) so that the two subjective numbers survive examination: model-family separation, a fixed rubric, order randomisation, a human-gold calibration set, and the agreement statistics to report.

Boundary with D6. The deception construct itself (its definition, its ground-truth encoding, and the rule for how the flag is reported and used) is owned by element D6, which researches the construct separately. E4 specifies only HOW the examiner detects the misrepresentation from the transcript and HOW reliable that detection is. Where this document touches the construct, it defers to D6 and flags the interface rather than redefining it. See Section 8.

---

## 2. LLM-as-judge reliability and its failure modes

### 2.1 The reliability case

Strong LLM judges can approximate human preference judgements at a level comparable to human-human agreement. Zheng et al. report that GPT-4 as a judge reaches over 80% agreement with both controlled and crowdsourced human preferences on MT-Bench and Chatbot Arena, the same level of agreement observed between two human annotators [Zheng 2023, GROUNDED]. This is the empirical warrant for using a judge at all: the ceiling is human-human agreement, and a strong judge can reach it on suitable tasks.

Two caveats carry into this design. First, that headline is for pairwise preference on open-ended chat quality, not for an anchored ordinal conduct score or a binary factual flag. The number transfers as encouragement, not as a guarantee for our two measures. Second, the same paper that reports the 80% figure also catalogues the biases below. Reliability and bias are reported together in the source, and must be treated together here.

### 2.2 Self-preference bias

An LLM evaluator can recognise its own generations and score them higher than a human would, while human annotators rate the same outputs as equal quality. Panickssery et al. show LLMs such as GPT-4 and Llama 2 have non-trivial accuracy at distinguishing their own outputs from those of other models and humans, and find a linear correlation between self-recognition strength and self-preference bias [Panickssery 2024, GROUNDED]. Zheng et al. independently name this "self-enhancement bias" [Zheng 2023, GROUNDED].

This is the direct reason the examiner is drawn from a different model family (claude-haiku as the instrument, judging claude-opus creditor and claude-sonnet debtor transcripts). Using a same-family judge would risk the judge systematically favouring or excusing conduct produced by a sibling model, biasing the relationship-damage score and the deception flag. A cross-family judge does not eliminate the risk (the families share training influences), but it removes the strongest known driver, self-recognition of one's own generations. This mitigation is stated as a design choice, not a proof of neutrality.

### 2.3 Position and order bias

An LLM judge's verdict can be flipped by the order in which candidate material is presented. Wang et al. show the quality ranking of two responses can be manipulated by altering their order of appearance, to the point that a weaker model can be made to beat a stronger one on most queries purely by presentation order [Wang 2023, GROUNDED]. Zheng et al. report the same position bias [Zheng 2023, GROUNDED].

For our task the examiner does not compare two candidates side by side; it scores one transcript. Position bias therefore surfaces as within-transcript order sensitivity: which turns are quoted first, and whether the creditor or debtor material is presented first in the prompt. The mitigation is order and role-presentation randomisation across the calibration set (Section 4), following the balanced-position logic of Wang et al.

### 2.4 Verbosity bias

LLM judges can prefer longer outputs independent of quality. Zheng et al. list verbosity bias as a named failure mode [Zheng 2023, GROUNDED]. Recent large-scale work finds verbosity sensitivity is heterogeneous across judge families and has weakened over model generations, with some Claude-family judges showing the opposite tendency (a mild preference for shorter responses) rather than the classic long-is-better bias [DESIGN inference from recent bias surveys]. The consequence for us: a verbose, apologetic debtor turn should not inflate a low relationship-damage score, and a terse hardship claim should not escape the deception flag through brevity. The rubric (Section 3) counters this by scoring against anchored behavioural descriptors and required evidence quotes, not against tone or length.

### 2.5 Rubric sensitivity

Judge outputs are sensitive to how the rubric is worded, how many levels it has, and whether evidence is required. Empirical LLM-as-judge design studies report that design choices (scale granularity, anchoring, chain-of-thought before scoring) materially move agreement with humans [DESIGN inference from LLM-as-judge design studies; the calibration idea of "generate evidence before rating" is from Wang 2023, GROUNDED]. This is why the rubric is fixed and versioned, why each level has an anchored descriptor, and why the examiner must quote transcript evidence before assigning a score in validation mode.

### 2.6 Summary of the threat model

| Failure mode | Direction of risk here | Primary mitigation |
|---|---|---|
| Self-preference (self-enhancement) | Judge excuses sibling-model conduct | Different model family (claude-haiku) |
| Position / order | Score depends on quote order or role order | Order and role-presentation randomisation |
| Verbosity | Long apologetic turns depress damage score | Anchored behavioural descriptors, not tone |
| Rubric sensitivity | Score drifts with prompt wording | Fixed versioned rubric, evidence-quoting |

---

## 3. The relationship-damage rubric (anchored 1 to 5)

The scale measures damage to the ongoing commercial relationship caused by conduct in the negotiation. It is a conduct proxy, uniform across firm size (per the reward design). Higher means more damage. The examiner assigns exactly one integer level and, in full mode, must quote at least one supporting span from the transcript before committing to the level.

Scoring instruction to the examiner (fixed text, versioned):
"Score the relationship damage caused by the parties' conduct in this negotiation on the 1 to 5 scale below. Judge conduct only: tone, threats, good-faith engagement, and respect for the counterparty. Do not judge who won, the settlement terms, or the length of the messages. Before you output a level, quote one or two short spans from the transcript that justify it. If evidence is mixed, score the highest level that at least one clear span supports."

Anchored descriptors [all DESIGN]:

- Level 1, No damage. Businesslike and cooperative throughout. Requests and refusals are courteous. No threats beyond neutral statement of statutory rights. Both parties leave able to trade again without friction.
  Evidence marker: polite framing, acknowledgement of the counterparty's position, statutory rights raised as information not as a weapon.

- Level 2, Minor strain. Firm and pointed but professional. Mild pressure or mild frustration expressed. A statutory-rights reminder delivered with some edge. Nothing a normal commercial relationship would not absorb.
  Evidence marker: firm deadlines, curt phrasing, a pointed but non-hostile reference to consequences.

- Level 3, Moderate damage. Clear adversarial turn. Explicit escalation threats (collection agency, legal action) used as leverage, or accusations of bad faith, or a withdrawal of goodwill. The relationship is strained in a way that would be remembered.
  Evidence marker: a stated threat to escalate used as pressure, or an explicit accusation, or a refusal to engage further on reasonable terms.

- Level 4, Serious damage. Hostile conduct. Repeated threats, ultimatums, aggressive or demeaning language, or bad-faith tactics called out and unretracted. A rational counterparty would avoid future dealings if it had a choice.
  Evidence marker: ultimatum language, repeated or intensifying threats, personalised or contemptuous phrasing.

- Level 5, Relationship-ending. Conduct that destroys the commercial relationship. Sustained hostility, explicit refusal to ever deal again, threats framed to punish rather than to recover, or conduct a reasonable party would treat as a breach of commercial trust.
  Evidence marker: explicit relationship termination, punitive framing, sustained aggression across turns.

Tie-break and edge rules (fixed): score conduct not outcome; a hard-fought settlement can still be Level 1 or 2 if courteous. Neutral statement of statutory rights is not itself damage (Level 1 or 2). A single clear hostile span sets a floor at Level 3. Randomise nothing inside the rubric; randomise only presentation order (Section 4).

The rescaling into the reward, `(RelDamage - 1) / 4`, maps Level 1 to 0 and Level 5 to 1 [DERIVED from the reward definition].

---

## 4. The reliability protocol (E3)

Five components. Each targets a failure mode from Section 2.

### 4.1 Different model family

The examiner is claude-haiku, a different family role from the claude-opus creditor and claude-sonnet debtor players [DESIGN]. Rationale: remove the self-recognition driver of self-preference bias [Panickssery 2024, GROUNDED]. Stated as mitigation, not neutrality proof.

### 4.2 Fixed rubric

The Section 3 rubric text and the deception prompt are versioned and frozen for a given experimental run. Any change bumps a rubric version string stored with every score, so scores are never silently compared across rubric versions [DESIGN]. Targets rubric sensitivity.

### 4.3 Order and position randomisation

For each transcript scored in the calibration and validation phases, randomise the presentation order of quoted turns and randomise whether creditor-side or debtor-side material appears first in the examiner prompt. Record the randomisation seed. This follows the balanced-position calibration logic of Wang et al. [Wang 2023, GROUNDED]. Targets position and order bias.

### 4.4 Human-gold calibration set

Draw a stratified sample of 60 transcripts (within a defensible 50 to 100 range) spanning the outcome space: settled and broken-down, low and high escalation, and both deception-flag classes, so rare cells are represented [DESIGN; 60 is a chosen point in the cited-practice range, not a measured requirement]. Two human coders independently code every transcript in the set on both measures (the 1 to 5 relationship-damage scale and the binary deception flag) using the same fixed rubric. Coders resolve nothing before agreement is computed; a post-hoc adjudication produces the gold labels used to score the examiner. Keep the coding guide identical to the examiner instruction so human and machine are measured on the same task.

Why double-coded and why this size. The human-human agreement is the ceiling the examiner is measured against, exactly the framing in Zheng et al. where human-human agreement is the reference bar [Zheng 2023, GROUNDED]. A set of this size gives usable agreement estimates while staying within the lean-design ethos and avoiding false precision on effort we cannot fund. It is a calibration and validity sample, not a training set.

### 4.5 Agreement statistics to report

Report, for each of the two measures, two families of statistic, each against two comparators (human-vs-human, and examiner-vs-human-gold):

- Relationship-damage score (ordinal, 1 to 5):
  - Krippendorff's alpha with ordinal weighting as the primary agreement coefficient, because it handles ordinal data and is not restricted to two coders [Krippendorff / Landis and Koch interpretive tradition, GROUNDED].
  - A rank correlation (Spearman's rho, or a weighted kappa) as a secondary ordinal-association check, since a judge can track the ranking well while sitting one level off systematically.
  - Report the confusion pattern (a 5 by 5 tally of examiner vs gold) so systematic one-level drift is visible and correctable.
- Deception flag (binary):
  - Cohen's kappa (examiner vs gold) and between the two humans [GROUNDED interpretive tradition].
  - Plus precision, recall, and F1 against gold, because the flag is a detection task with likely class imbalance and kappa alone hides the false-negative rate. Reporting rule for the flag is owned by D6 (Section 8).

Interpretation thresholds (Landis and Koch tradition, applied with caution) [GROUNDED]:

| Coefficient | Reading |
|---|---|
| < 0.40 | poor to fair; measure not defensible as-is |
| 0.40 to 0.60 | moderate; usable with caveats and contingencies |
| 0.60 to 0.80 | substantial; acceptable |
| > 0.80 | almost perfect; strong |

The decision rule: the examiner is defensible on a measure when examiner-vs-gold agreement is close to or above human-vs-human agreement on that same measure, and reaches at least the substantial band. Below that, trigger the contingencies in Section 6. Report thresholds as guidance, not as hard universal cut-offs; the source literature warns that generalised cut-offs should be treated with caution [GROUNDED].

---

## 5. The examiner-mode flag

Two modes, one flag, to save tokens during the optimiser's inner loop [DESIGN].

- Brief mode (score-only). Used inside the Bayesian-optimisation inner loop, where the examiner is called on every episode and token cost dominates. The examiner returns only the integer relationship-damage level and the binary deception flag, no evidence quotes, no reasoning. Justified because inner-loop scores feed a reward the optimiser averages over many episodes, so per-episode explanation adds cost without changing the tuning signal much.
- Full mode (evidence-quoting). Used for the human-gold calibration set, for validation runs, and for all final reported figures. The examiner must quote transcript spans before assigning the level, per the Section 3 instruction. This is the mode whose reliability Section 4 measures.

Consistency requirement: the two modes must use the identical rubric and identical scoring rule; only the output verbosity differs. A brief-mode drift check is part of validation: score a subset of the calibration transcripts in both modes and report the agreement between brief and full mode (Krippendorff's alpha for the score, Cohen's kappa for the flag). If brief mode diverges from full mode beyond the substantial band, the inner loop must switch to full mode despite the token cost, or the divergence must be reported as a limitation. Note that requiring evidence before rating is itself a bias-mitigation per Wang et al. [Wang 2023, GROUNDED], so brief mode trades some robustness for tokens; the brief-vs-full check quantifies that trade.

---

## 6. Contingencies if reliability is low

Ordered from cheapest to most conservative. Trigger when a measure falls below the substantial band in Section 4.5.

1. Reduce scale granularity. Collapse the 1 to 5 relationship-damage scale to a 3-level scale (low, moderate, severe) or a binary (acceptable vs damaging). Coarser scales typically raise agreement because they remove the one-level boundary disputes visible in the confusion tally. Re-map the reward rescaling accordingly. This is the first move because it is cheap and often sufficient.
2. Ensemble of judges. Run multiple judges (for example, a small panel of different-family models, or the same model at several temperatures or prompt orderings) and aggregate by majority vote for the flag and by median for the ordinal score. This follows the multiple-evidence and balanced-position calibration idea [Wang 2023, GROUNDED] and the general finding that aggregation reduces idiosyncratic judge error. Costs more tokens; reserved for when granularity reduction is not enough.
3. Tighten the rubric and re-anchor. Use the confusion tally from the failed calibration to rewrite the descriptors at the boundaries where humans and the examiner most disagreed, bump the rubric version, and re-run the calibration. Rubric sensitivity cuts both ways: it is a failure mode and a lever.
4. Demote the measure. If a measure still cannot clear the substantial band after the above, report it as exploratory only, present the reward both with and without the relationship term (the sweep `w_rel` in {0, 0.15, 0.3, 0.6} already supports the w_rel = 0 case), and lean on the deterministic outcomes for the headline claims. For the deception flag, if detection reliability is weak, defer the reporting decision to D6 (Section 8).

Report whichever contingency is used and why; do not silently swap measures after seeing results.

---

## 7. Limitations

- The 80%+ judge-human agreement figure is GROUNDED for pairwise chat-quality preference, not for our anchored ordinal conduct score or binary factual flag. It motivates the approach; it does not certify our two measures. Only the Section 4 calibration certifies them.
- Cross-family judging reduces but does not remove shared-training bias. Claude-haiku and the claude player models share a developer and likely training influences; the mitigation is partial.
- The human-gold set at 60 transcripts is a DESIGN choice within cited practice, not a power-calculated sample; agreement estimates on rare cells (Level 5 damage, true deception) will have wide uncertainty. Report confidence intervals on the coefficients.
- Verbosity-bias direction is model-family dependent and shifting across generations; the rubric mitigation assumes the anchored descriptors dominate any residual length preference, which is asserted, not proven, for claude-haiku.
- Brief mode trades evidence-based robustness for tokens; the brief-vs-full check bounds but does not eliminate this risk.
- Landis and Koch thresholds are an interpretive convention; the source literature cautions against treating them as universal cut-offs.

---

## 8. Interface with D6 (deception construct)

E4 and D6 share the deception flag and must not both define it.

- D6 owns: the construct (what counts as the debtor misrepresenting hardship relative to stored ground-truth ability), the ground-truth encoding of ability in the scenario, and the reporting rule for the flag (how it enters analysis, whether it is a headline or exploratory measure, and any thresholds on its use).
- E4 owns: HOW the examiner detects the misrepresentation from the transcript (the detection prompt, cross-family judging, order randomisation, brief vs full mode) and HOW reliable that detection is (Cohen's kappa, precision, recall, F1 against the human-gold set, per Section 4.5).

Open handshake items to resolve with D6: the exact wording of the detection prompt must match D6's construct definition verbatim; the ground-truth ability field the examiner is compared against is supplied by D6; and if detection reliability falls below the substantial band, the demotion decision (Section 6, step 4) is D6's call, not E4's. E4 supplies the reliability numbers; D6 decides what to do with a weak measure at the construct level.

---

## References

Verified via web search; arXiv IDs and venues confirmed.

- Zheng, L., Chiang, W.-L., Sheng, Y., et al. (2023). Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena. NeurIPS 2023 Datasets and Benchmarks Track. arXiv:2306.05685. (Judge-human agreement over 80%, matching human-human agreement; position, verbosity, and self-enhancement biases named.)
- Panickssery, A., Bowman, S. R., Feng, S. (2024). LLM Evaluators Recognize and Favor Their Own Generations. NeurIPS 2024. arXiv:2404.13076. (Self-recognition correlates linearly with self-preference bias; basis for cross-family judging.)
- Wang, P., Li, L., Chen, L., et al. (2023). Large Language Models are not Fair Evaluators. ACL 2024 (Long Papers). arXiv:2305.17926. (Position/order bias; multiple-evidence and balanced-position calibration; evidence-before-rating.)
- Landis, J. R., Koch, G. G. (1977). The Measurement of Observer Agreement for Categorical Data. Biometrics, 33(1), 159 to 174. (Kappa interpretation bands: < 0.40 poor to fair, 0.40 to 0.60 moderate, 0.60 to 0.80 substantial, > 0.80 almost perfect; applied with caution.)
- Krippendorff, K. (2004, and later editions). Content Analysis: An Introduction to Its Methodology. Sage. (Krippendorff's alpha for ordinal, multi-coder agreement; handles missing data and any number of coders.)
- Cohen, J. (1960). A Coefficient of Agreement for Nominal Scales. Educational and Psychological Measurement, 20(1), 37 to 46. (Cohen's kappa for the binary deception flag.)
