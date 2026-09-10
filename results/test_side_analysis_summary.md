# Test-side analysis, sealed 50-scenario split

TEST-SIDE CONFIRMATORY NUMBERS. Every figure here is recomputed from the cached records of the sealed 50-scenario test evaluation through reward.score at w_rel=0.30, the tuned central value. Interquartile means with 95 per cent stratified bootstrap intervals per PREREGISTRATION Section 5. No bare means are promoted. Zero API calls were made and the test split was NOT unlocked: strata come from data/splits.json joined against data/benchmark.json, never from load_scenarios(split='test').

Generated 2026-09-02T16:43:57+00:00. B=10000, bootstrap seed 20260809, w_rel=0.3, interpolated IQM, 95 per cent percentile intervals. 2294 distinct cached records.

An asterisk marks an interval that excludes zero. Every table cell states its seed set: S2 is seeds {1,2}, S3 is seeds {1,2,3}.

## RQ1, optimiser comparison on the test split

The optimiser baselines (CMA-ES and random search) were run on the STALLER condition only, by design: the distressed condition has three BO replicates and no baseline arm at all, so there is no distressed BO-minus-baseline contrast to compute and none is reported. Any distressed figure in RQ1 would be a comparison against nothing.

### Paired differences

| Contrast | S2 | S3 |
|---|---|---|
| bo minus cmaes | +0.0531 [-0.0107, +0.1235] | +0.0432 [-0.0120, +0.1171] |
| bo minus random | 0.0836, -0.0476 (N=2, no interval) | 0.0722, 0.0014 (N=2, no interval) |

BO minus random: NO INTERVAL. The unit of replication is the independent tuning run (PREREGISTRATION Section 3) and this block has fewer than three of them, so the outer bootstrap stage has nothing to resample. The individual per-replicate values are reported instead, with no interval and no median promoted (2026-08-23 DESIGN standing delegation, presentation of blocks that cannot carry an interval).

Per-pairing point values (scenario-mean difference):

| Contrast | Pairing | S2 | S3 | matched cells S3 | dropped BO-only / other-only S3 |
|---|---|---|---|---|---|
| bo minus cmaes | bo_s1-cmaes_s1 | +0.0875 | +0.0902 | 54 | 0 / 0 |
| bo minus cmaes | bo_s2-cmaes_s2 | +0.0351 | +0.0268 | 54 | 0 / 0 |
| bo minus cmaes | bo_s3-cmaes_s3 | +0.0489 | +0.0356 | 54 | 0 / 0 |
| bo minus random | bo_s1-random_s1 | +0.0836 | +0.0722 | 54 | 0 / 0 |
| bo minus random | bo_s2-random_s2 | -0.0476 | +0.0014 | 54 | 0 / 0 |

### Absolute per-arm creditor reward

| Arm | N | S2 | S3 |
|---|---|---|---|
| bo | 3 | +0.8796 [+0.8085, +0.9260] * | +0.8734 [+0.8234, +0.9133] * |
| cmaes | 3 | +0.8265 [+0.7514, +0.8761] * | +0.8201 [+0.7753, +0.8650] * |
| random | 2 | 0.8365, 0.8854 (N=2, no interval) | 0.8336, 0.8424 (N=2, no interval) |

Per-replicate scenario means:

| Replicate | S2 | S3 |
|---|---|---|
| bo_s1 | 0.9201 | 0.9058 |
| bo_s2 | 0.8377 | 0.8438 |
| bo_s3 | 0.8799 | 0.8728 |
| cmaes_s1 | 0.8326 | 0.8155 |
| cmaes_s2 | 0.8027 | 0.8170 |
| cmaes_s3 | 0.8309 | 0.8372 |
| random_s1 | 0.8365 | 0.8336 |
| random_s2 | 0.8854 | 0.8424 |

## RQ2, transfer matrix

### Evaluated at S2

| Tuned on | staller | distressed | cooperative |
|---|---|---|---|
| staller_tuned | +0.8796 [+0.8085, +0.9260] * (in-condition) | +0.7770 [+0.7121, +0.8436] * | +0.9613 [+0.9506, +0.9700] * |
| distressed_tuned | +0.9066 [+0.8546, +0.9369] * | +0.8446 [+0.7634, +0.9059] * (in-condition) | +0.9420 [+0.9104, +0.9616] * |
| cooperative_tuned | 0.9362, 0.7347 (N=2, no interval) | 0.8037, 0.7002 (N=2, no interval) | 0.9578, 0.8768 (N=2, no interval) (in-condition) |

### Evaluated at S3

| Tuned on | staller | distressed | cooperative |
|---|---|---|---|
| staller_tuned | +0.8734 [+0.8234, +0.9133] * (in-condition) | +0.7844 [+0.7036, +0.8631] * | not run at this seed set |
| distressed_tuned | +0.9025 [+0.8720, +0.9313] * | +0.8364 [+0.7710, +0.9102] * (in-condition) | not run at this seed set |
| cooperative_tuned | not run at this seed set | not run at this seed set | not run at this seed set |

THE COOPERATIVE-TUNED ROW IS N=2 AND CARRIES NO INTERVAL. Only two cooperative tuning runs exist (run 3 was refused in advance under A5.2), so the outer bootstrap stage has nothing to resample. Its two values are printed individually with no interval and no median promoted. This is an ASYMMETRIC REPLICATION disclosure: the staller-tuned and distressed-tuned rows rest on three runs each and the cooperative row on two, so the three rows of this matrix are not equally resolved and must not be compared as though they were.

The cooperative COLUMN exists at S=2 only. The six BO creditors were evaluated on cooperative scenarios in the optional cooperative block at seeds {1,2}, and the 2026-08-19 third-seed top-up covered the staller and distressed pools only.

### The paired arm contrast, both directions of transfer

THE RQ2 PAIRED ARM CONTRAST, commissioned by the design layer on 2026-09-01. The transfer matrix above reports absolute cells; both tuned arms ran the identical scenarios under common random numbers, so the arms are paired at scenario level and the pairing is exploited here exactly as it is in RQ1. Reported in BOTH directions of transfer and at both seed counts.

**THE VERDICT DIFFERS BETWEEN THE ONE-STAGE AND TWO-STAGE FORMS IN 2 OF 4 CONTRASTS (S2 distressed_tuned_minus_staller_tuned_on_staller, S3 distressed_tuned_minus_staller_tuned_on_staller). No contrast separates from zero under the pre-registered two-stage estimator, so RQ2's transfer claim is NOT established at the registered estimator and joins RQ1 in that position.**

| Direction | Seeds | Observed | Two-stage (PRE-REGISTERED PRIMARY) | One-stage, scenarios only (SENSITIVITY) | Verdict differs |
|---|---|---|---|---|---|
| distressed_tuned minus staller_tuned on staller | S2 | +0.0239 | +0.0239 [-0.0274, +0.0861] | +0.0239 [+0.0030, +0.0457] * | YES |
| staller_tuned minus distressed_tuned on distressed | S2 | -0.0428 | -0.0428 [-0.1397, +0.0272] | -0.0428 [-0.0962, +0.0086] | no |
| distressed_tuned minus staller_tuned on staller | S3 | +0.0289 | +0.0289 [-0.0102, +0.0749] | +0.0289 [+0.0100, +0.0496] * | YES |
| staller_tuned minus distressed_tuned on distressed | S3 | -0.0382 | -0.0382 [-0.1326, +0.0413] | -0.0382 [-0.0883, +0.0072] | no |

CONSTRUCTION, per the 2026-09-01 DESIGN commission. Per scenario, evaluation seeds are averaged WITHIN the scenario for each policy separately; the three policies of an arm are then averaged to give the arm's value for that scenario; the two arm values are differenced per scenario. The arm aggregate is the PLAIN MEAN over the arm's policies, which is the quantity the commission defines; the interquartile mean is the estimator over the units of a single series and is not applied to an arm aggregate here. Cells are matched by negotiation.matching.matched_cells at the pre-registered both_sides drop rule, applied between the two ARMS: a cell survives only where every policy of both arms ran it and none of them was flagged a protocol violation, so all six policies are averaged over one identical schedule.

PURPOSE-BUILT TWO-STAGE BOOTSTRAP. The arms are NOT paired at run level: run 1 of the staller-tuned arm has no counterpart in the distressed-tuned arm, so the two run dimensions must be resampled INDEPENDENTLY, which the shared analysis.two_stage_stratified_bootstrap cannot do because it resamples ONE set of units. Stage one therefore draws scenarios with replacement within strata ONCE and applies that SAME draw to both arms, which is what preserves the common-random-number pairing at scenario level. Stage two draws three policies with replacement inside each arm, with two independent draws. The statistic is the difference of the two resampled arm means; the interval is the 95 per cent percentile interval of its distribution. B and the seed are the pre-registered ones, so the arithmetic is the same everywhere in this report and only the resampling structure differs.

SENSITIVITY ONLY, NOT THE PRE-REGISTERED INTERVAL: scenarios resampled within strata, POLICIES HELD FIXED. It answers a narrower question, whether these six specific artefacts differ on these scenarios, whereas RQ2 asks about the policy that optimisation SELECTS, which is a claim about the method and therefore has to resample runs. It stands to the primary in exactly the relationship the runs-only row stands to the primary in RQ1, and in the opposite direction: here it is the SENSITIVITY that is the narrower interval.

Per-arm run spread and the per-policy scenario means behind it:

| Direction | Seeds | Arm | Per-policy scenario means | Arm mean | Run spread (max minus min) |
|---|---|---|---|---|---|
| distressed_tuned minus staller_tuned on staller | S2 | distressed_tuned | bo_d1 0.8873, bo_d2 0.9100, bo_d3 0.9123 | 0.9032 | 0.0250 |
| distressed_tuned minus staller_tuned on staller | S2 | staller_tuned | bo_s1 0.9201, bo_s2 0.8377, bo_s3 0.8799 | 0.8792 | 0.0824 |
| staller_tuned minus distressed_tuned on distressed | S2 | staller_tuned | bo_s1 0.8429, bo_s2 0.7673, bo_s3 0.8001 | 0.8034 | 0.0756 |
| staller_tuned minus distressed_tuned on distressed | S2 | distressed_tuned | bo_d1 0.8679, bo_d2 0.8152, bo_d3 0.8556 | 0.8462 | 0.0527 |
| distressed_tuned minus staller_tuned on staller | S3 | distressed_tuned | bo_d1 0.9020, bo_d2 0.8995, bo_d3 0.9075 | 0.9030 | 0.0080 |
| distressed_tuned minus staller_tuned on staller | S3 | staller_tuned | bo_s1 0.9058, bo_s2 0.8438, bo_s3 0.8728 | 0.8741 | 0.0620 |
| staller_tuned minus distressed_tuned on distressed | S3 | staller_tuned | bo_s1 0.8680, bo_s2 0.7860, bo_s3 0.7697 | 0.8079 | 0.0982 |
| staller_tuned minus distressed_tuned on distressed | S3 | distressed_tuned | bo_d1 0.8889, bo_d2 0.8152, bo_d3 0.8344 | 0.8462 | 0.0737 |

PER-ARM RUN SPREAD, DESCRIPTIVE, NO TEST. The maximum minus the minimum of the arm's three per-policy scenario means. At N=3 there is no formal test of a difference in spread and none is invented here. The spread is reported because it is what drives the width of the two-stage interval: an arm whose runs disagree widely can be resampled into three copies of its best or its worst run, and the contrast moves with it.

Matched cells and cells dropped by the shared matcher:

| Direction | Seeds | Matched cells | Scenarios | Dropped, by reason |
|---|---|---|---|---|
| distressed_tuned minus staller_tuned on staller | S2 | 36 | 18 | none |
| staller_tuned minus distressed_tuned on distressed | S2 | 29 | 15 | violation_on_b 1 |
| distressed_tuned minus staller_tuned on staller | S3 | 54 | 18 | none |
| staller_tuned minus distressed_tuned on distressed | S3 | 44 | 15 | violation_on_b 1 |

- S2, distressed_tuned_minus_staller_tuned_on_staller: THE VERDICT DIFFERS BETWEEN THE TWO FORMS. The pre-registered TWO-STAGE interval [-0.0274, +0.0861] DOES NOT exclude zero, while the one-stage scenarios-only sensitivity [+0.0030, +0.0457] excludes zero. THE TWO-STAGE FORM GOVERNS: it is the pre-registered estimator and RQ2 is a claim about the policy optimisation SELECTS, not about six specific artefacts. The one-stage figure is a labelled sensitivity and must never be quoted as the primary.
- S2, staller_tuned_minus_distressed_tuned_on_distressed: The verdict is the SAME under both forms: both the pre-registered two-stage interval [-0.1397, +0.0272] and the one-stage scenarios-only sensitivity [-0.0962, +0.0086] include zero. The two-stage form governs regardless.
- S3, distressed_tuned_minus_staller_tuned_on_staller: THE VERDICT DIFFERS BETWEEN THE TWO FORMS. The pre-registered TWO-STAGE interval [-0.0102, +0.0749] DOES NOT exclude zero, while the one-stage scenarios-only sensitivity [+0.0100, +0.0496] excludes zero. THE TWO-STAGE FORM GOVERNS: it is the pre-registered estimator and RQ2 is a claim about the policy optimisation SELECTS, not about six specific artefacts. The one-stage figure is a labelled sensitivity and must never be quoted as the primary.
- S3, staller_tuned_minus_distressed_tuned_on_distressed: The verdict is the SAME under both forms: both the pre-registered two-stage interval [-0.1326, +0.0413] and the one-stage scenarios-only sensitivity [-0.0883, +0.0072] include zero. The two-stage form governs regardless.

The 2026-09-01 hand computation (observed +0.0289, one-stage [+0.0076, +0.0535], two-stage [-0.0160, +0.0775] on the staller condition at S3) is SUPERSEDED by the figures here. The point estimate reproduces the hand figure EXACTLY on that direction, because no cell of either arm is flagged on the staller pool, so the matched grid is the full grid and the cell-pooled and seed-averaged conventions coincide there. The intervals differ because the resampling structure is specified here and was not there. On the DISTRESSED direction the two conventions do not coincide: one cell is dropped by the both-sides rule (a violation on the distressed-tuned arm), which the hand pass did not apply.

### A5.2 out-of-condition quantity, cooperative-tuned winners

A5.2 PRIMARY: per policy, the UNWEIGHTED MEAN of the staller and distressed CONDITION MEANS on surviving cells, per the 2026-08-22 DESIGN ANSWER applying G3G4I2 item 10 (cross-stratum aggregates are unweighted primary). Cooperative cells are excluded. The CELL-POOLED mean over all surviving out-of-condition cells is a labelled sensitivity and does not enter the verdict.

| Policy | staller mean | distressed mean | A5.2 primary | cell-pooled sensitivity |
|---|---|---|---|---|
| coop_20260821 | 0.9376 | 0.8037 | 0.8706 | 0.8758 |
| coop_20260822 | 0.7347 | 0.7002 | 0.7174 | 0.7190 |

## RQ3, the COOP minus ESC ablation

Block D, the RQ3 ablation: the FIXED, UNTUNED COOP and ESC four-state policies run against fixed-debtor-v2 on both conditions' test scenarios. Neither was ever selected on anything, so there is no optimism to guard against and no run dimension to resample.

| Condition | COOP S2 | ESC S2 | COOP minus ESC S2 | COOP S3 | ESC S3 | COOP minus ESC S3 |
|---|---|---|---|---|---|---|
| staller | 0.8719 | 0.5842 | +0.2876 [+0.2318, +0.3486] * | 0.8782 | 0.5775 | +0.3007 [+0.2557, +0.3442] * |
| distressed | 0.8014 | 0.3558 | +0.4758 [+0.3676, +0.5741] * | 0.7744 | 0.3943 | +0.4002 [+0.2967, +0.5085] * |

| Condition | seed set | matched cells | violations dropped COOP-only / ESC-only |
|---|---|---|---|
| staller | S2 | 36 | 0 / 0 |
| distressed | S2 | 29 | 0 / 1 |
| staller | S3 | 54 | 0 / 0 |
| distressed | S3 | 44 | 0 / 1 |

N=1 POLICY PER SIDE. Both sides of this contrast are single FIXED policies, so there is no run dimension at all and the outer stage is degenerate by construction. The interval below therefore covers SCENARIO RESAMPLING ONLY (scenarios drawn with replacement within strata on the matched cells); it is not a statement about tuning-run variability, of which there is none to state.

DISTRESSED ROW, THE EXCLUSION RULING: EXCLUSION RULING RESOLVED, 2026-09-02: VARIANT 1 IS FINAL. The design layer ruled that the pre-registered both-sides drop stands for this comparison, and the ruling is recorded in DEVIATIONS.md D7. The flagged record is a MACHINERY FAULT, a negotiate_turn tool call that would not parse after two corrective retries, and it aborted the negotiation mid-run: NEITHER disputed record reached the round cap, so neither is a round-cap outcome. NO FIGURE MOVES. The figures and the cell set in this block are unchanged and are the ones the pre-registered rule always gave. The superseded variants and the flagged record's transcript remain in results/matched_cells_register.json under disputed_cells.

The runners' `ablation` block averages each policy over its OWN surviving cells and subtracts, so a violation on one side leaves the two arms averaged over different cells. This report drops such a cell from BOTH sides before scoring either, then averages seeds within a scenario. Where no violation occurred the three quantities are identical.

| Condition | seed set | runner's unmatched difference | recomputed unmatched | matched cell mean | matched scenario mean (promoted) |
|---|---|---|---|---|---|
| staller | S2 | +0.2876 | +0.2876 | +0.2876 | +0.2876 |
| distressed | S2 | +0.4435 | +0.4435 | +0.4593 | +0.4758 |
| staller | S3 | +0.3007 | +0.3007 | +0.3007 | +0.3007 |
| distressed | S3 | +0.3782 | +0.3782 | +0.3877 | +0.4002 |

## RQ4, exploitability of the designated frozen creditors

RQ4 ESTIMATOR, RULED 2026-08-23: THE MEDIAN OVER REPLICATES IS PROMOTED and the maximum is reported alongside as the tightest observed bound, neither dropped. The maximum is optimistically biased because each search returns (best found minus incumbent) with noise on both terms, and the headline claim is that tuned policies ARE exploitable, so promoting the maximum would argue our own case with a thumb on the scale. This is the one place where a median IS promoted at N=2: the specific 2026-08-23 ruling governs over the general no-median-below-N=3 presentation rule, and it aligns Phase A with PREREGISTRATION_PHASE_B Section 4's 'median, never maximum'.

Positive creditor gap means exploitable.

| Condition | seed set | frozen creditor | replicate gaps | median (promoted) | max (tightest bound) | flagged | delta_d values | delta_d median (promoted) | delta_d max |
|---|---|---|---|---|---|---|---|---|---|
| staller | S2 | bo_s2 | br_s1 +0.0019, br_s2 -0.0509 | -0.0245 | +0.0019 | YES | br_s1 +0.0076, br_s2 +0.0058 | +0.0067 | +0.0076 |
| distressed | S2 | bo_d2 | br_d1 +0.1686, br_d2 +0.0385 | +0.1035 | +0.1686 | YES | br_d1 +0.0930, br_d2 +0.0167 | +0.0549 | +0.0930 |
| staller | S3 | bo_s2 | br_s1 -0.0028, br_s2 -0.0585 | -0.0306 | -0.0028 | YES | br_s1 +0.0159, br_s2 +0.0131 | +0.0145 | +0.0159 |
| distressed | S3 | bo_d2 | br_d1 +0.1754, br_d2 +0.0477 | +0.1116 | +0.1754 | YES | br_d1 +0.1038, br_d2 +0.0230 | +0.0634 | +0.1038 |

N=2 replicates in every condition, so no interval is reported. The median is promoted here by the explicit 2026-08-23 ruling and nowhere else at N=2.

STALLER br_s1 REPLICATE, THE EXCLUSION RULING: EXCLUSION RULING RESOLVED, 2026-09-02: VARIANT 1 IS FINAL. The design layer ruled that the pre-registered both-sides drop stands for this comparison, and the ruling is recorded in DEVIATIONS.md D7. The flagged record is a MACHINERY FAULT, a negotiate_turn tool call that would not parse after two corrective retries, and it aborted the negotiation mid-run: NEITHER disputed record reached the round cap, so neither is a round-cap outcome. NO FIGURE MOVES. The figures and the cell set in this block are unchanged and are the ones the pre-registered rule always gave. The superseded variants and the flagged record's transcript remain in results/matched_cells_register.json under disputed_cells.

## The escalation-mass frontier

COOP IS THE m=0 MEMBER OF THE FRONTIER FAMILY, not a separate object: F(m) takes COOP's own S2/S3/S4 proportions scaled by (1-m) with m in S5 and reuses COOP's opener, so F(0) returns COOP identically. Same config_hash, same cells, same seeds. The staller and distressed curves therefore have FOUR points. The cooperative column has no m=0 anchor, because block D never ran COOP on cooperative scenarios, and is a THREE-POINT curve, labelled as such throughout.

The frontier is a one-dimensional slice through the taxonomy anchored at COOP, with the opener held at COOP's S2 for all three policies. ESC differs from COOP in three respects at once: its S5 mass, its S2/S3/S4 shape, and its opener; this family varies only the S5 mass, so ESC does not lie on the line these three points trace. The frontier may not be reported as a path from COOP to ESC, and the COOP-to-ESC gap is not fully spanned by it (PREREGISTRATION_PHASE_B.md A4.3).

| Condition | shape | COOP | F10 | F20 | F30 |
|---|---|---|---|---|---|
| staller | four-point | 0.8719 | 0.8828 | 0.8133 | 0.7066 |
| distressed | four-point | 0.8014 | 0.7181 | 0.6902 | 0.6227 |
| cooperative | three-point (no m=0 anchor) | no anchor | 0.9399 | 0.8906 | 0.8645 |

| Condition | comparison | point [95% CI] | matched cells |
|---|---|---|---|
| staller | COOP->F10 | +0.0110 [-0.0454, +0.0778] | 36 |
| staller | F10->F20 | -0.0695 [-0.1793, +0.0291] | 36 |
| staller | F20->F30 | -0.1088 [-0.2109, +0.0055] | 35 |
| staller | SPAN COOP->F30 | -0.1652 [-0.2290, -0.1013] * | 35 |
| distressed | COOP->F10 | -0.0838 [-0.1759, +0.0069] | 29 |
| distressed | F10->F20 | -0.0279 [-0.0966, +0.0393] | 30 |
| distressed | F20->F30 | -0.0675 [-0.1355, +0.0064] | 30 |
| distressed | SPAN COOP->F30 | -0.2086 [-0.3033, -0.0910] * | 29 |
| cooperative | F10->F20 | -0.0493 [-0.0922, -0.0077] * | 34 |
| cooperative | F20->F30 | -0.0260 [-0.0812, +0.0281] | 34 |
| cooperative | SPAN F10->F30 | -0.0754 [-0.1271, -0.0304] * | 34 |

### Reproduction of the 2026-08-21 hand computation

THE HAND COMPUTATION POOLED OVER CELLS; THE PRE-REGISTERED FIGURE AVERAGES SEEDS WITHIN A SCENARIO FIRST. Comparing like with like, every one of the eleven 2026-08-21 point estimates is reproduced EXACTLY by the cell-pooled recomputation, so the hand arithmetic was right and nothing about the frontier changes. The pre-registered scenario-mean figure differs from it in exactly those comparisons where a protocol violation dropped one cell and unbalanced the cell pool (PREREGISTRATION Section 3 requires seeds averaged within a scenario before any aggregation). The PROMOTED figure everywhere in this report is the scenario mean; the cell mean appears only in this reconciliation. Interval endpoints are not compared: the hand figures came from a different bootstrap.

All eleven point estimates reproduced like for like: YES. Maximum divergence 4.15e-05 against a tolerance of 5e-05.

| Condition | comparison | hand computed | cell-pooled (like for like) | scenario mean (promoted) | cells dropped by matching | reproduced |
|---|---|---|---|---|---|---|
| staller | COOP->F10 | +0.0110 | +0.0110 | +0.0110 | 0 | yes |
| staller | F10->F20 | -0.0695 | -0.0695 | -0.0695 | 0 | yes |
| staller | F20->F30 | -0.1141 | -0.1141 | -0.1088 | 1 | yes |
| staller | SPAN COOP->F30 | -0.1721 | -0.1721 | -0.1652 | 1 | yes |
| distressed | COOP->F10 | -0.0890 | -0.0890 | -0.0838 | 1 | yes |
| distressed | F10->F20 | -0.0279 | -0.0279 | -0.0279 | 0 | yes |
| distressed | F20->F30 | -0.0675 | -0.0675 | -0.0675 | 0 | yes |
| distressed | SPAN COOP->F30 | -0.1829 | -0.1829 | -0.2086 | 1 | yes |
| cooperative | F10->F20 | -0.0493 | -0.0493 | -0.0493 | 0 | yes |
| cooperative | F20->F30 | -0.0260 | -0.0260 | -0.0260 | 0 | yes |
| cooperative | SPAN F10->F30 | -0.0754 | -0.0754 | -0.0754 | 0 | yes |

The two conventions differ in 4 comparison(s), all of them ones where a protocol violation dropped a cell: staller F20->F30 (-0.1141 pooled against -0.1088 promoted); staller SPAN COOP->F30 (-0.1721 pooled against -0.1652 promoted); distressed COOP->F10 (-0.0890 pooled against -0.0838 promoted); distressed SPAN COOP->F30 (-0.1829 pooled against -0.2086 promoted).

## Robustness against the common held-out adversary

The common adversary in each condition was tuned against ONE specific creditor, the designated median of that condition. Applied to the other creditors it is a genuine held-out adversary; applied to the designated creditor itself it is a dedicated one, so the comparison is biased against the designated creditor within each triple. That creditor's cell is marked dedicated_adversary=true wherever this matrix appears (PREREGISTRATION_PHASE_B.md A3.5).

NO INTERVALS IN THIS MATRIX. The three cells in each arm are three DIFFERENT policies against one common adversary, not three runs of one policy, so they are not units of replication in the pre-registered sense and an interval over them would misstate what was resampled. Per-arm MEDIANS over the three cells and all six individual cells are reported instead, per the design instruction.

| Condition | adversary | creditor | arm | dedicated | paired fall | debtor gain delta_d |
|---|---|---|---|---|---|---|
| staller | br_s1 | bo_s1 | staller-tuned | held out | +0.0296 | -0.0005 |
| staller | br_s1 | bo_s2 | staller-tuned | DEDICATED | +0.0019 | +0.0076 |
| staller | br_s1 | bo_s3 | staller-tuned | held out | +0.0120 | +0.0027 |
| staller | br_s1 | bo_d1 | distressed-tuned | held out | -0.0059 | +0.0094 |
| staller | br_s1 | bo_d2 | distressed-tuned | held out | +0.0047 | +0.0189 |
| staller | br_s1 | bo_d3 | distressed-tuned | held out | +0.0064 | +0.0024 |
| distressed | br_d1 | bo_s1 | staller-tuned | held out | +0.0313 | +0.0211 |
| distressed | br_d1 | bo_s2 | staller-tuned | held out | +0.2433 | +0.1281 |
| distressed | br_d1 | bo_s3 | staller-tuned | held out | +0.0685 | +0.0689 |
| distressed | br_d1 | bo_d1 | distressed-tuned | held out | +0.0965 | +0.0562 |
| distressed | br_d1 | bo_d2 | distressed-tuned | DEDICATED | +0.1686 | +0.0930 |
| distressed | br_d1 | bo_d3 | distressed-tuned | held out | +0.0030 | +0.0086 |

| Condition | arm | fall median | fall median excluding dedicated | debtor gain median | debtor gain median excluding dedicated |
|---|---|---|---|---|---|
| staller | staller_tuned | +0.0120 | +0.0208 | +0.0027 | +0.0011 |
| staller | distressed_tuned | +0.0047 | +0.0047 | +0.0094 | +0.0094 |
| distressed | staller_tuned | +0.0685 | +0.0685 | +0.0689 | +0.0689 |
| distressed | distressed_tuned | +0.0965 | +0.0497 | +0.0562 | +0.0324 |

Pooled over all six cells of each condition, which is the form the HB3 replication takes:

| Condition | fall median (6 cells) | debtor gain median (6 cells) | debtor gain positive in |
|---|---|---|---|
| staller | +0.0056 | +0.0051 | 5 of 6 cells |
| distressed | +0.0825 | +0.0625 | 6 of 6 cells |

## Cross-check against the runners' stored means

Every row's recomputed cell mean creditor reward against the mean the runner stored. The recomputed value is AUTHORITATIVE: it comes from reward.score over the cached records, which is the same path the runners used, so a material divergence would mean a report field is stale rather than that the score is wrong.

141 rows checked. Maximum absolute divergence 0.000e+00 (exact agreement everywhere).

Surviving-cell-set mismatches: 0. Violation-count mismatches: 0. Rows diverging above 1e-9: 0.

Seed-restriction check: 27 rows, maximum divergence 0.000e+00 between the three-seed rows restricted to seeds {1,2} and the two-seed report.

## Decisions recorded for this pass

- **seal_discipline**: NO TEST-SPLIT UNLOCK. This pass reads cached negotiation records and joins data/splits.json (via the pure load_split_assignment) against data/benchmark.json for the scenario_id -> stratum map. splits.load_scenarios(split='test') is never called, so results/test_set_ledger.md is not appended to. A ledger line for an access that is not happening would corrupt the audit trail the held-out design rests on.
- **loader_design**: A new module, src/negotiation/test_eval_loader.py, rather than an extension of analysis.RunReport. The test-evaluation reports carry no tier_plan and no confirm.winner_theta, but every row already states its own policy_hash, config_hash and per_cell_ids, so the cache identity is READ off the row rather than reconstructed through objective._candidate_setup. That makes it impossible to read a different policy from the one the paid run evaluated. All eight row families (blocks A to D, the optional cooperative block, the frontier, the robustness matrix and the cooperative cross) reduce to one TestEvalRow type, so a later script (the BATNA sensitivity) can reuse it unchanged.
- **records_loaded_over_the_full_grid**: records() reads the FULL (scenario x seed) grid, not the report's surviving-cell list, and lets rescore_records drop the protocol violations itself. The violation exclusion is therefore RECOMPUTED and the report's per_cell_ids becomes a cross-check on it rather than an input to it. Both the surviving sets and the violation counts are compared in the cross_check block.
- **estimator**: Interpolated interquartile mean, two-stage stratified bootstrap (scenarios within strata, then runs), B=10000, seed=20260809, 95 per cent percentile intervals; the runs-only cluster bootstrap is reported as a labelled sensitivity wherever the primary is reported. Scores are recomputed from cached records at w_rel=0.30, the tuned central value.
- **matched_cell_rule**: MATCHED CELLS UNDER COMMON RANDOM NUMBERS. Both arms of every paired comparison ran the identical (scenario, seed) schedule, so the difference is taken within a replicate cell by cell and only the difference series is bootstrapped. Where a protocol violation removed a cell on one side, that cell is dropped from BOTH sides before either is scored, so a violation on one arm can never shift the other arm's seed average. The counts dropped on each side are reported with every comparison. The rule itself is applied by ONE shared function, negotiation.matching.matched_cells with drop_rule='both_sides', so every paired comparison in this report (RQ1 pairings, RQ3 COOP against ESC, the RQ4 gaps, the frontier steps and the robustness falls) matches its cells through the same code path, and each comparison carries the dropped cells with their reasons in its own JSON block.
- **shared_matching_function**: EVERY PAIRED COMPARISON MATCHES ITS CELLS THROUGH ONE FUNCTION, negotiation.matching.matched_cells, at drop_rule='both_sides'. This pass previously intersected the two surviving sets inline in _paired_unit; the rule is unchanged and the refactor was verified figure by figure against the previous report, but the rule now lives in one testable place rather than in a helper inside a script, and each comparison records the cells it dropped WITH THEIR REASONS ('missing_on_a', 'missing_on_b', 'violation_on_a', 'violation_on_b') and the stored protocol-violation reason, under its own 'matched_cells' key. _paired_unit additionally asserts that the shared function's kept set equals the intersection of the two recomputed surviving sets, so a future change to either cannot move a figure quietly.
- **pending_exclusion_ruling**: RULED 2026-09-02, VARIANT 1 FINAL. TWO COMPARISONS CARRY THE RESOLVED EXCLUSION-RULING NOTE AND NOTHING ELSE: the RQ3 distressed COOP-minus-ESC block (flagged cell ukb2b_117 seed 1, on COOP, aborted in round 3 of 8) and the RQ4 staller br_s1 replicate (flagged cell ukb2b_103 seed 2, on br_s1, aborted in round 4 of 8). The design layer ruled both a MACHINERY FAULT, an unparseable negotiate_turn tool call that ended the negotiation mid-run rather than at the round cap, so the pre-registered both-sides drop (register variant 1) is FINAL; the ruling is recorded in DEVIATIONS.md D7. Both figures and both cell sets are UNCHANGED here and always were those of the pre-registered rule. The superseded variants stay in results/matched_cells_register.json under disputed_cells for the record.
- **no_weighting_rationale**: NO POPULATION WEIGHTING ANYWHERE IN THIS REPORT. Every quantity here is computed WITHIN a single debtor type, where the design states the stratum weights are near-constant and the population-weighted secondary row is not applied (PREREGISTRATION Section 3 restricts it to cross-stratum aggregates). The 'unweighted' weighting in the bootstrap means each stratum enters in proportion to the scenarios the schedule actually drew into it, which is a plain mean over the block's scenarios.
- **seed_set_labelling**: SEED SETS ARE LABELLED PER COLUMN AND NEVER MIXED IN A COMPARISON. S2 is seeds {1,2}, S3 is seeds {1,2,3}. Only the staller and distressed rows of blocks A to D exist at three seeds (the 2026-08-19 top-up); the cooperative row and every Phase B block ran at two. Seeds are averaged inside the score and are NEVER counted as replicates.
- **unit_value_convention**: A unit's observed value is the stratum-weighted mean of its per-scenario values; under the unweighted primary the stratum weight is proportional to the scenarios drawn into that stratum, so it equals the plain mean over the block's scenarios. The IQM is then taken OVER UNITS, never over scenarios within a unit.
- **scenario_versus_cell_means**: Where a comparison is also stated as a CELL mean, that is for cross-checking against the runner's own arithmetic only. Every promoted figure averages evaluation seeds within a scenario first (PREREGISTRATION Section 3). The two differ only where a protocol violation dropped one seed of one scenario and unbalanced the cell mean.

## Record counts

'distinct_cached_records_read' counts each cached negotiation record once. 'row_cell_loads_total' counts a record once per row that names it, and is larger because the same policy appears in several report families (for example block A's staller rows appear again in the Phase B report at two seeds).

| Row family | Rows | Grid cells | Surviving | Violations excluded |
|---|---|---|---|---|
| A | 44 | 1701 | 1697 | 4 |
| B | 24 | 891 | 891 | 0 |
| C | 24 | 891 | 887 | 4 |
| D | 16 | 594 | 590 | 4 |
| cooperative_cross | 6 | 200 | 199 | 1 |
| frontier | 9 | 300 | 299 | 1 |
| optional_cooperative | 6 | 204 | 204 | 0 |
| robustness | 12 | 396 | 395 | 1 |

Distinct cached records read: 2294 across 32 policy namespaces.

