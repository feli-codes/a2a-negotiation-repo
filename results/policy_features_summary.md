# Tuned policies on the escalation frontier: matrix features

Generated 2026-09-02T17:04:05+00:00. Cost 0.00 USD, 0 API calls.

> **ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was made for this report. The policy matrices are decoded from the tuning-run reports and from the pre-committed hand-set modules; every reward is recomputed from cached records. The sealed test SPLIT is never loaded and the unlock ledger is never written.**

> **NO VERDICT.** NONE. The verdict rule was fixed in advance by the design layer and is applied by the human against the numbers below. Nothing in this file classifies or concludes.

## Provenance

- Cell register: results/matched_cells_register.json, VARIANT 1 (the 2026-09-02 exclusion ruling: a machinery fault means exclusion stands). Every reward here is recomputed from the cached records and checked cell by cell against the register's creditor_reward_w030 column.
- Weight: w_rel = 0.30, weights preregistered-2026-07-30.
- Estimator: seeds averaged within scenario, then the plain mean over scenarios (descriptive); no intervals anywhere in this report.
- Violations: protocol violations are excluded by analysis.rescore_records, which reads the flag stored in the record at negotiation time and never re-derives it.
- Seed sets: [S3] = seeds {1, 2, 3} for COOP, ESC and all eleven tuned winners, from `test_eval_real_s3_report.json`; [S2] = seeds {1, 2} for F10, F20 and F30, from `phase_b_steps12_real_report.json`.
- Seed choice: A CHOICE THE INSTRUCTION DID NOT SPECIFY. The instruction asked for three seeds; the frontier cells have no third seed, F10/F20/F30 having been run at seeds {1, 2} only. Each point is therefore taken at the largest seed block it was actually reported at, its seed set is printed beside it on the figure and stated in the caption, and the whole figure held at seeds {1, 2} is carried as a sensitivity in frontier_points_seed_1_2_sensitivity.
- Rows used: blocks A and B only for the tuned creditors, that is the tuned creditor against the fixed debtor on its own and on the cross condition. Block C and the robustness block pair the same creditor with a different debtor and are a different experiment, not another seed of this one.
- Horizon: T = 8. d_1 is the opener itself, so the opening move is the first of the eight turns and the hitting probability uses the exponent T - 1 = 7.
- Entropy base: bits (base two); a four-state row runs from 0 to 2.
- Figures: `results/figures/frontier_with_tuned.svg` and `results/figures/policy_feature_grid.svg`, hand-written SVG (matplotlib is not importable in this environment and no package was installed).
- Seal: splits.load_split_assignment only; load_scenarios is never called; 33 scenarios, all in the test split: True.

## B1. Decoding

The creditor is FOUR states {S2, S3, S4, S5} with a THREE-state opener over {S2, S3, S4}: twelve transition logits with the diagonal fixed at zero, plus two opener logits with S2 fixed at zero, fourteen free parameters. All eleven tuning-run reports, Bayesian optimisation, CMA-ES and random search alike, store the winner as a flat fourteen-float confirm.winner_theta; the baseline reports differ only in carrying optimiser/optimiser_config where a BO report carries bo_config, which analysis.load_run_report already handles. No special case was needed.

Every row and every opener of all 17 decoded policies sums to one within 1e-9. The COOP matrix imported from `scripts/run_differential_probe.py` equals the matrix `frontier_policies.py` anchors the frontier on.

The definition of m, quoted from src/negotiation/frontier_policies.py, module docstring:

> for escalation mass m, each row takes COOP's own S2/S3/S4 proportions scaled by (1 - m), with m placed in the S5 column:
> 
>     F(m)[i] = [(1-m)*COOP[i][0], (1-m)*COOP[i][1], (1-m)*COOP[i][2], m]

## B2 and B3. Features, and the implementation assertion

**IMPLEMENTATION ASSERTION, NOT EVIDENCE.** every row of F(m) carries S5 mass m and the opener carries none, so o(S5) = 0.875m and p = m exactly; the ordering is a property of the construction, not a measurement of it.

- o(S5) monotone COOP < F10 < F20 < F30: **True**; ESC above F30: **True**.
- Closed form o(S5) = 0.875m and p = m reproduced at every level: **True**.
- Along the frontier line, occupancy and persistence are perfectly collinear (o(S5) = 0.875m and p = m exactly), so the line varies how often the creditor escalates and how long it stays at once as a single quantity; the tuned policies are the only points where the two can come apart, which is why both are reported.
- The frontier is a ONE-DIMENSIONAL slice through the taxonomy anchored at COOP with the opener held at S2, not a path from COOP to ESC. ESC differs from COOP in three respects at once, its S5 mass, its S2/S3/S4 shape and its opener, so it does not lie on the line these four points trace.

### All policies, headline features

| policy | kind | o(S2) | o(S3) | o(S4) | o(S5) | h | p | 1/(1-p) | return | P[S2->S5] | P[S3->S5] | rho(S2) | rho(S3) | rho(S4) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `bo_s1` | bo/staller | 0.4718 | 0.0204 | 0.4686 | **0.0392** | 0.2618 | **0.0713** | 1.077 | 0.7884 | 0.0306 | 0.3077 | 0.6552 | 0.0831 | 0.2617 |
| `bo_s2` | bo/staller | 0.2917 | 0.0838 | 0.6072 | **0.0172** | 0.1302 | **0.0180** | 1.018 | 0.9817 | 0.0320 | 0.0780 | 0.0178 | 0.0092 | 0.9730 |
| `bo_s3` | bo/staller | 0.2127 | 0.0480 | 0.7269 | **0.0124** | 0.0920 | **0.0530** | 1.056 | 0.9461 | 0.0074 | 0.0038 | 0.3702 | 0.1311 | 0.4987 |
| `bo_d1` | bo/distressed | 0.4553 | 0.0459 | 0.4960 | **0.0028** | 0.0223 | **0.0100** | 1.010 | 0.9895 | 0.0043 | 0.0003 | 0.0180 | 0.0003 | 0.9817 |
| `bo_d2` | bo/distressed | 0.8264 | 0.0264 | 0.0842 | **0.0631** | 0.4238 | **0.0091** | 1.009 | 0.9908 | 0.0765 | 0.0006 | 0.8913 | 0.0923 | 0.0163 |
| `bo_d3` | bo/distressed | 0.3153 | 0.0116 | 0.6422 | **0.0309** | 0.2255 | **0.0129** | 1.013 | 0.9868 | 0.0494 | 0.9326 | 0.9460 | 0.0366 | 0.0173 |
| `cmaes_s1` | cmaes/staller | 0.3591 | 0.1647 | 0.3641 | **0.1120** | 0.4882 | **0.4325** | 1.762 | 0.3719 | 0.0314 | 0.0973 | 0.6811 | 0.2033 | 0.1157 |
| `cmaes_s2` | cmaes/staller | 0.4686 | 0.1439 | 0.2856 | **0.1020** | 0.4756 | **0.3607** | 1.564 | 0.5429 | 0.0452 | 0.1646 | 0.6044 | 0.1815 | 0.2141 |
| `cmaes_s3` | cmaes/staller | 0.4338 | 0.1556 | 0.2895 | **0.1212** | 0.4797 | **0.4996** | 1.998 | 0.2430 | 0.0558 | 0.1479 | 0.6278 | 0.1757 | 0.1965 |
| `random_s1` | random/staller | 0.4866 | 0.1925 | 0.2763 | **0.0445** | 0.3027 | **0.0438** | 1.046 | 0.7674 | 0.0075 | 0.0412 | 0.0326 | 0.9645 | 0.0029 |
| `random_s2` | random/staller | 0.4819 | 0.2060 | 0.2558 | **0.0563** | 0.3886 | **0.0289** | 1.030 | 0.3229 | 0.0073 | 0.0013 | 0.9084 | 0.0218 | 0.0698 |
| `PRIOR` | prior | 0.3961 | 0.2037 | 0.2753 | **0.1249** | 0.5191 | **0.4500** | 1.818 | 0.4000 | 0.0500 | 0.2000 | 0.5500 | 0.2800 | 0.1700 |
| `COOP` | handset | 0.6216 | 0.0457 | 0.3327 | **0.0000** | 0.0000 | **0.0000** | 1.000 | 0.9500 | 0.0000 | 0.0000 | 1.0000 | 0.0000 | 0.0000 |
| `F10` | handset | 0.5746 | 0.0410 | 0.2969 | **0.0875** | 0.5217 | **0.1000** | 1.111 | 0.8550 | 0.1000 | 0.1000 | 1.0000 | 0.0000 | 0.0000 |
| `F20` | handset | 0.5271 | 0.0362 | 0.2617 | **0.1750** | 0.7903 | **0.2000** | 1.250 | 0.7600 | 0.2000 | 0.2000 | 1.0000 | 0.0000 | 0.0000 |
| `F30` | handset | 0.4789 | 0.0316 | 0.2270 | **0.2625** | 0.9176 | **0.3000** | 1.429 | 0.6650 | 0.3000 | 0.3000 | 1.0000 | 0.0000 | 0.0000 |
| `ESC` | handset | 0.0477 | 0.4618 | 0.0457 | **0.4448** | 0.9822 | **0.6000** | 2.500 | 0.1000 | 0.4000 | 0.4500 | 0.0000 | 1.0000 | 0.0000 |

| policy | mean row entropy (bits) | mean row TV from prior | opener TV from prior |
|---|---|---|---|
| `bo_s1` | 0.9029 | 0.5834 | 0.1969 |
| `bo_s2` | 0.6192 | 0.6229 | 0.8030 |
| `bo_s3` | 0.6378 | 0.5253 | 0.3287 |
| `bo_d1` | 0.5364 | 0.6544 | 0.8117 |
| `bo_d2` | 0.9253 | 0.4762 | 0.3413 |
| `bo_d3` | 0.7183 | 0.5710 | 0.3960 |
| `cmaes_s1` | 1.7285 | 0.1154 | 0.1311 |
| `cmaes_s2` | 1.6978 | 0.1071 | 0.0985 |
| `cmaes_s3` | 1.7236 | 0.0984 | 0.1043 |
| `random_s1` | 1.1694 | 0.4510 | 0.6845 |
| `random_s2` | 1.0066 | 0.5488 | 0.3584 |
| `PRIOR` | 1.7831 | 0.0000 | 0.0000 |
| `COOP` | 1.2267 | 0.3300 | 0.4500 |
| `F10` | 1.5730 | 0.2625 | 0.4500 |
| `F20` | 1.7033 | 0.2525 | 0.4500 |
| `F30` | 1.7400 | 0.2762 | 0.4500 |
| `ESC` | 1.5432 | 0.4700 | 0.7200 |

## B4. The frontier figure

`results/figures/frontier_with_tuned.svg`, two panels, x = o(S5), y = mean creditor reward at w_rel = 0.30 on the variant 1 register. The numbers behind it:

### Evaluated on staller scenarios

| policy | seed set | o(S5) | mean creditor reward | scenarios | cells | violations excluded |
|---|---|---|---|---|---|---|
| `COOP` | S3 | 0.0000 | 0.8782 | 18 | 54 | 0 |
| `F10` | S2 | 0.0875 | 0.8828 | 18 | 36 | 0 |
| `F20` | S2 | 0.1750 | 0.8133 | 18 | 36 | 0 |
| `F30` | S2 | 0.2625 | 0.7066 | 18 | 36 | 1 |
| `ESC` | S3 | 0.4448 | 0.5775 | 18 | 54 | 0 |
| `cmaes_s1` | S3 | 0.1120 | 0.8155 | 18 | 54 | 0 |
| `cmaes_s2` | S3 | 0.1020 | 0.8170 | 18 | 54 | 0 |
| `cmaes_s3` | S3 | 0.1212 | 0.8372 | 18 | 54 | 0 |
| `random_s1` | S3 | 0.0445 | 0.8336 | 18 | 54 | 0 |
| `random_s2` | S3 | 0.0563 | 0.8424 | 18 | 54 | 0 |
| `bo_s1` | S3 | 0.0392 | 0.9058 | 18 | 54 | 0 |
| `bo_s2` | S3 | 0.0172 | 0.8438 | 18 | 54 | 0 |
| `bo_s3` | S3 | 0.0124 | 0.8728 | 18 | 54 | 0 |
| `bo_d1` | S3 | 0.0028 | 0.9020 | 18 | 54 | 0 |
| `bo_d2` | S3 | 0.0631 | 0.8995 | 18 | 54 | 0 |
| `bo_d3` | S3 | 0.0309 | 0.9075 | 18 | 54 | 0 |

### Evaluated on distressed scenarios

| policy | seed set | o(S5) | mean creditor reward | scenarios | cells | violations excluded |
|---|---|---|---|---|---|---|
| `COOP` | S3 | 0.0000 | 0.7744 | 15 | 45 | 1 |
| `F10` | S2 | 0.0875 | 0.7181 | 15 | 30 | 0 |
| `F20` | S2 | 0.1750 | 0.6902 | 15 | 30 | 0 |
| `F30` | S2 | 0.2625 | 0.6227 | 15 | 30 | 0 |
| `ESC` | S3 | 0.4448 | 0.3943 | 15 | 45 | 0 |
| `bo_d1` | S3 | 0.0028 | 0.8889 | 15 | 45 | 1 |
| `bo_d2` | S3 | 0.0631 | 0.7952 | 15 | 45 | 0 |
| `bo_d3` | S3 | 0.0309 | 0.8336 | 15 | 45 | 0 |
| `bo_s1` | S3 | 0.0392 | 0.8478 | 15 | 45 | 0 |
| `bo_s2` | S3 | 0.0172 | 0.7768 | 15 | 45 | 0 |
| `bo_s3` | S3 | 0.0124 | 0.7510 | 15 | 45 | 0 |

## B5. Per feature, four facts and no verdict

The exact p is computed by complete enumeration of the C(6,3) = 20 ways to label three of the six Bayesian-optimisation winners as the distressed arm. The attainable floor is 1/20 = 0.05 for a ONE-SIDED statistic, attained only when the observed labelling is the single most extreme of the twenty, and 2/20 = 0.10 for the TWO-SIDED absolute-difference statistic, because the twenty labellings come in mirror pairs and a partition and its complement carry the same absolute difference. That floor bounds everything this block can establish: no feature, however cleanly it separates, can produce a p below it.

**Criteria 2 and 3 of the human verdict rule are not independent: a narrow distressed range makes 2 easier and 3 harder, so both firing is one observation, not two.**

Statistics, chosen deliberately. SEPARATION uses the absolute difference of arm means, two-sided, counting labellings whose |difference| is at least the observed one. The one-sided count in the observed direction is carried alongside, because only a one-sided statistic can reach the 1/20 floor. DISPERSION uses the staller-to-distressed within-arm range ratio, counting labellings whose ratio is at least the observed one; it is one-sided by construction because the verdict rule's dispersion question names a direction. A ratio rather than a difference keeps the statistic scale-free across sixteen features on very different scales.

| feature | separates completely | direction | two-sided exact p | one-sided exact p | staller range | distressed range | ratio | ratio exact p | bo_s1 inside distressed range |
|---|---|---|---|---|---|---|---|---|---|
| occupancy o(S5) | no | interleaved | 0.70 | 0.35 | 0.0268 | 0.0602 | 0.44 | 0.90 | yes |
| persistence p = P[S5->S5] | **yes** | distressed-tuned lower | 0.10 | 0.05 | 0.0533 | 0.0038 | 13.86 | 0.05 | no (above) |
| hitting probability h | no | interleaved | 0.70 | 0.35 | 0.1698 | 0.4015 | 0.42 | 0.90 | yes |
| occupancy o(S2) | no | interleaved | 0.30 | 0.15 | 0.2591 | 0.5110 | 0.51 | 0.55 | yes |
| occupancy o(S3) | no | interleaved | 0.40 | 0.20 | 0.0634 | 0.0343 | 1.85 | 0.30 | yes |
| occupancy o(S4) | no | interleaved | 0.50 | 0.25 | 0.2583 | 0.5580 | 0.46 | 0.65 | yes |
| expected sojourn 1/(1-p) | **yes** | distressed-tuned lower | 0.10 | 0.05 | 0.058 | 0.004 | 14.86 | 0.05 | no (above) |
| return split P[S5->S2] + P[S5->S4] | **yes** | staller-tuned lower | 0.10 | 0.05 | 0.1933 | 0.0039 | 49.35 | 0.05 | no (below) |
| entry P[S2->S5] | no | interleaved | 0.50 | 0.25 | 0.0246 | 0.0723 | 0.34 | 0.95 | yes |
| entry P[S3->S5] | no | interleaved | 1.00 | 0.50 | 0.3040 | 0.9323 | 0.33 | 0.80 | yes |
| opener rho(S2) | no | interleaved | 0.50 | 0.25 | 0.6373 | 0.9281 | 0.69 | 0.85 | yes |
| opener rho(S3) | no | interleaved | 0.60 | 0.30 | 0.1219 | 0.0920 | 1.32 | 0.35 | yes |
| opener rho(S4) | no | interleaved | 0.60 | 0.30 | 0.7113 | 0.9654 | 0.74 | 0.80 | yes |
| mean row entropy (bits) | no | interleaved | 1.00 | 0.50 | 0.2837 | 0.3888 | 0.73 | 0.75 | yes |
| mean row TV from the prior | no | interleaved | 0.90 | 0.45 | 0.0976 | 0.1782 | 0.55 | 0.90 | yes |
| opener TV from the prior | no | interleaved | 0.50 | 0.25 | 0.6061 | 0.4704 | 1.29 | 0.40 | no (below) |

The one-sided p is in the direction the observed labelling actually went, which is named per feature in the JSON as `enumeration_difference.one_sided_direction`.

### Per-feature detail

**occupancy o(S5)** (PRIMARY feature of the verdict rule)

- Staller-tuned: `bo_s1` 0.0392, `bo_s2` 0.0172, `bo_s3` 0.0124. Distressed-tuned: `bo_d1` 0.0028, `bo_d2` 0.0631, `bo_d3` 0.0309.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.70 (14/20); one-sided, distressed-tuned higher, 0.35 (7/20). Observed arm-mean difference -0.0093.
- (3) Dispersion: staller range 0.0268, distressed range 0.0602, ratio 0.44, exact p 0.90 (18/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.0392, distressed arm spans 0.0028 to 0.0631: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.543. DESCRIPTIVE ONLY, no p-value, six points.

**persistence p = P[S5->S5]** (SECONDARY feature)

- Staller-tuned: `bo_s1` 0.0713, `bo_s2` 0.0180, `bo_s3` 0.0530. Distressed-tuned: `bo_d1` 0.0100, `bo_d2` 0.0091, `bo_d3` 0.0129.
- (1) Separation: complete, distressed-tuned lower.
- (2) Exact p by enumeration: two-sided 0.10 (2/20); one-sided, staller-tuned higher, 0.05 (1/20). Observed arm-mean difference +0.0367.
- (3) Dispersion: staller range 0.0533, distressed range 0.0038, ratio 13.86, exact p 0.05 (1/20). Distressed range at most half the staller range: True.
- (4) `bo_s1` at 0.0713, distressed arm spans 0.0091 to 0.0129: outside, above.
- Spearman against the condition-centred out-of-condition score: -0.086. DESCRIPTIVE ONLY, no p-value, six points.

**hitting probability h**

- Staller-tuned: `bo_s1` 0.2618, `bo_s2` 0.1302, `bo_s3` 0.0920. Distressed-tuned: `bo_d1` 0.0223, `bo_d2` 0.4238, `bo_d3` 0.2255.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.70 (14/20); one-sided, distressed-tuned higher, 0.35 (7/20). Observed arm-mean difference -0.0625.
- (3) Dispersion: staller range 0.1698, distressed range 0.4015, ratio 0.42, exact p 0.90 (18/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.2618, distressed arm spans 0.0223 to 0.4238: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.543. DESCRIPTIVE ONLY, no p-value, six points.

**occupancy o(S2)**

- Staller-tuned: `bo_s1` 0.4718, `bo_s2` 0.2917, `bo_s3` 0.2127. Distressed-tuned: `bo_d1` 0.4553, `bo_d2` 0.8264, `bo_d3` 0.3153.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.30 (6/20); one-sided, distressed-tuned higher, 0.15 (3/20). Observed arm-mean difference -0.2069.
- (3) Dispersion: staller range 0.2591, distressed range 0.5110, ratio 0.51, exact p 0.55 (11/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.4718, distressed arm spans 0.3153 to 0.8264: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.543. DESCRIPTIVE ONLY, no p-value, six points.

**occupancy o(S3)**

- Staller-tuned: `bo_s1` 0.0204, `bo_s2` 0.0838, `bo_s3` 0.0480. Distressed-tuned: `bo_d1` 0.0459, `bo_d2` 0.0264, `bo_d3` 0.0116.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.40 (8/20); one-sided, staller-tuned higher, 0.20 (4/20). Observed arm-mean difference +0.0228.
- (3) Dispersion: staller range 0.0634, distressed range 0.0343, ratio 1.85, exact p 0.30 (6/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.0204, distressed arm spans 0.0116 to 0.0459: INSIDE.
- Spearman against the condition-centred out-of-condition score: -1.000. DESCRIPTIVE ONLY, no p-value, six points.

**occupancy o(S4)**

- Staller-tuned: `bo_s1` 0.4686, `bo_s2` 0.6072, `bo_s3` 0.7269. Distressed-tuned: `bo_d1` 0.4960, `bo_d2` 0.0842, `bo_d3` 0.6422.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.50 (10/20); one-sided, staller-tuned higher, 0.25 (5/20). Observed arm-mean difference +0.1935.
- (3) Dispersion: staller range 0.2583, distressed range 0.5580, ratio 0.46, exact p 0.65 (13/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.4686, distressed arm spans 0.0842 to 0.6422: INSIDE.
- Spearman against the condition-centred out-of-condition score: -0.257. DESCRIPTIVE ONLY, no p-value, six points.

**expected sojourn 1/(1-p)** (a strictly increasing transform of p, so it separates exactly as p does)

- Staller-tuned: `bo_s1` 1.077, `bo_s2` 1.018, `bo_s3` 1.056. Distressed-tuned: `bo_d1` 1.010, `bo_d2` 1.009, `bo_d3` 1.013.
- (1) Separation: complete, distressed-tuned lower.
- (2) Exact p by enumeration: two-sided 0.10 (2/20); one-sided, staller-tuned higher, 0.05 (1/20). Observed arm-mean difference +0.040.
- (3) Dispersion: staller range 0.058, distressed range 0.004, ratio 14.86, exact p 0.05 (1/20). Distressed range at most half the staller range: True.
- (4) `bo_s1` at 1.077, distressed arm spans 1.009 to 1.013: outside, above.
- Spearman against the condition-centred out-of-condition score: -0.086. DESCRIPTIVE ONLY, no p-value, six points.

**return split P[S5->S2] + P[S5->S4]**

- Staller-tuned: `bo_s1` 0.7884, `bo_s2` 0.9817, `bo_s3` 0.9461. Distressed-tuned: `bo_d1` 0.9895, `bo_d2` 0.9908, `bo_d3` 0.9868.
- (1) Separation: complete, staller-tuned lower.
- (2) Exact p by enumeration: two-sided 0.10 (2/20); one-sided, distressed-tuned higher, 0.05 (1/20). Observed arm-mean difference -0.0836.
- (3) Dispersion: staller range 0.1933, distressed range 0.0039, ratio 49.35, exact p 0.05 (1/20). Distressed range at most half the staller range: True.
- (4) `bo_s1` at 0.7884, distressed arm spans 0.9868 to 0.9908: outside, below.
- Spearman against the condition-centred out-of-condition score: 0.086. DESCRIPTIVE ONLY, no p-value, six points.

**entry P[S2->S5]**

- Staller-tuned: `bo_s1` 0.0306, `bo_s2` 0.0320, `bo_s3` 0.0074. Distressed-tuned: `bo_d1` 0.0043, `bo_d2` 0.0765, `bo_d3` 0.0494.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.50 (10/20); one-sided, distressed-tuned higher, 0.25 (5/20). Observed arm-mean difference -0.0201.
- (3) Dispersion: staller range 0.0246, distressed range 0.0723, ratio 0.34, exact p 0.95 (19/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.0306, distressed arm spans 0.0043 to 0.0765: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.371. DESCRIPTIVE ONLY, no p-value, six points.

**entry P[S3->S5]**

- Staller-tuned: `bo_s1` 0.3077, `bo_s2` 0.0780, `bo_s3` 0.0038. Distressed-tuned: `bo_d1` 0.0003, `bo_d2` 0.0006, `bo_d3` 0.9326.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 1.00 (20/20); one-sided, distressed-tuned higher, 0.50 (10/20). Observed arm-mean difference -0.1814.
- (3) Dispersion: staller range 0.3040, distressed range 0.9323, ratio 0.33, exact p 0.80 (16/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.3077, distressed arm spans 0.0003 to 0.9326: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.486. DESCRIPTIVE ONLY, no p-value, six points.

**opener rho(S2)**

- Staller-tuned: `bo_s1` 0.6552, `bo_s2` 0.0178, `bo_s3` 0.3702. Distressed-tuned: `bo_d1` 0.0180, `bo_d2` 0.8913, `bo_d3` 0.9460.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.50 (10/20); one-sided, distressed-tuned higher, 0.25 (5/20). Observed arm-mean difference -0.2707.
- (3) Dispersion: staller range 0.6373, distressed range 0.9281, ratio 0.69, exact p 0.85 (17/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.6552, distressed arm spans 0.0180 to 0.9460: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.886. DESCRIPTIVE ONLY, no p-value, six points.

**opener rho(S3)**

- Staller-tuned: `bo_s1` 0.0831, `bo_s2` 0.0092, `bo_s3` 0.1311. Distressed-tuned: `bo_d1` 0.0003, `bo_d2` 0.0923, `bo_d3` 0.0366.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.60 (12/20); one-sided, staller-tuned higher, 0.30 (6/20). Observed arm-mean difference +0.0314.
- (3) Dispersion: staller range 0.1219, distressed range 0.0920, ratio 1.32, exact p 0.35 (7/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.0831, distressed arm spans 0.0003 to 0.0923: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.086. DESCRIPTIVE ONLY, no p-value, six points.

**opener rho(S4)**

- Staller-tuned: `bo_s1` 0.2617, `bo_s2` 0.9730, `bo_s3` 0.4987. Distressed-tuned: `bo_d1` 0.9817, `bo_d2` 0.0163, `bo_d3` 0.0173.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.60 (12/20); one-sided, staller-tuned higher, 0.30 (6/20). Observed arm-mean difference +0.2394.
- (3) Dispersion: staller range 0.7113, distressed range 0.9654, ratio 0.74, exact p 0.80 (16/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.2617, distressed arm spans 0.0163 to 0.9817: INSIDE.
- Spearman against the condition-centred out-of-condition score: -0.657. DESCRIPTIVE ONLY, no p-value, six points.

**mean row entropy (bits)**

- Staller-tuned: `bo_s1` 0.9029, `bo_s2` 0.6192, `bo_s3` 0.6378. Distressed-tuned: `bo_d1` 0.5364, `bo_d2` 0.9253, `bo_d3` 0.7183.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 1.00 (20/20); one-sided, distressed-tuned higher, 0.50 (10/20). Observed arm-mean difference -0.0067.
- (3) Dispersion: staller range 0.2837, distressed range 0.3888, ratio 0.73, exact p 0.75 (15/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.9029, distressed arm spans 0.5364 to 0.9253: INSIDE.
- Spearman against the condition-centred out-of-condition score: 0.600. DESCRIPTIVE ONLY, no p-value, six points.

**mean row TV from the prior**

- Staller-tuned: `bo_s1` 0.5834, `bo_s2` 0.6229, `bo_s3` 0.5253. Distressed-tuned: `bo_d1` 0.6544, `bo_d2` 0.4762, `bo_d3` 0.5710.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.90 (18/20); one-sided, staller-tuned higher, 0.45 (9/20). Observed arm-mean difference +0.0100.
- (3) Dispersion: staller range 0.0976, distressed range 0.1782, ratio 0.55, exact p 0.90 (18/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.5834, distressed arm spans 0.4762 to 0.6544: INSIDE.
- Spearman against the condition-centred out-of-condition score: -0.257. DESCRIPTIVE ONLY, no p-value, six points.

**opener TV from the prior**

- Staller-tuned: `bo_s1` 0.1969, `bo_s2` 0.8030, `bo_s3` 0.3287. Distressed-tuned: `bo_d1` 0.8117, `bo_d2` 0.3413, `bo_d3` 0.3960.
- (1) Separation: none, interleaved.
- (2) Exact p by enumeration: two-sided 0.50 (10/20); one-sided, distressed-tuned higher, 0.25 (5/20). Observed arm-mean difference -0.0735.
- (3) Dispersion: staller range 0.6061, distressed range 0.4704, ratio 1.29, exact p 0.40 (8/20). Distressed range at most half the staller range: False.
- (4) `bo_s1` at 0.1969, distressed arm spans 0.3413 to 0.8117: outside, below.
- Spearman against the condition-centred out-of-condition score: -0.314. DESCRIPTIVE ONLY, no p-value, six points.

### The centred out-of-condition score used above

Read from `results/run_level_generalisation.json`, field `runs[].y_ooc`: `bo_d1` +0.0054, `bo_d2` +0.0083, `bo_d3` +0.0223, `bo_s1` +0.0174, `bo_s2` -0.0035, `bo_s3` -0.0024.

DESCRIPTIVE ONLY. With six points any coefficient is driven by one or two of them, so the Spearman is reported without a p-value and is not part of the verdict. The instruction anticipated bo_s1 as the top centred score; on run_level_generalisation.json the top y_ooc among the six is bo_d3 (+0.0223), with bo_s1 at +0.0174. bo_s1 IS the top-scoring run of the staller arm, which is the sense in which it is the best-transferring staller-tuned run.

## Staller winners only: Bayesian optimisation against CMA-ES

BO's one interval-excluding advantage over CMA-ES is relationship damage, 1.55 against 1.80. A separation toward less time in escalating states is its behavioural counterpart.

Scope: staller winners only; CMA-ES was tuned and test-evaluated on the staller condition alone.

| feature | BO range | CMA-ES range | separates completely | direction |
|---|---|---|---|---|
| occupancy o(S5) | 0.0124 to 0.0392 | 0.1020 to 0.1212 | **yes** | BO lower |
| hitting probability h | 0.0920 to 0.2618 | 0.4756 to 0.4882 | **yes** | BO lower |
| persistence p = P[S5->S5] | 0.0180 to 0.0713 | 0.3607 to 0.4996 | **yes** | BO lower |
| occupancy o(S3) | 0.0204 to 0.0838 | 0.1439 to 0.1647 | **yes** | BO lower |

Per-winner values are in the JSON under `bo_vs_cmaes_staller_only.per_feature`. No enumeration p is quoted here: this contrast is between two optimisers on one condition, not between the two training arms, and the twenty-labelling enumeration above is defined for the arm contrast.

## Realised per-turn state frequencies against model-implied occupancy

Observed creditor-turn state shares on the variant 1 register, read from transcript[i].state, which the orchestrator writes at negotiation time. STATES ARE NEVER INFERRED FROM MESSAGE TEXT.

The realised share is not the same object as the model-implied occupancy and the two are reported side by side, not reconciled. A negotiation ends when it settles, so the realised run is shorter than the eight-turn horizon the occupancy averages over; the realised sequence is one sampled path per cell rather than the distribution; and the debtor's replies do not enter the transition model at all.

Rows used: block A, each winner on its own tuning condition, seeds {1, 2, 3}.

| winner | source | mean creditor turns | realised S2 / S3 / S4 / S5 | implied o(S2) / o(S3) / o(S4) / o(S5) |
|---|---|---|---|---|
| `bo_s1` | staller block A, seeds {1, 2, 3} | 5.09 | 0.498 / 0.029 / 0.451 / 0.022 | 0.472 / 0.020 / 0.469 / 0.039 |
| `bo_s2` | staller block A, seeds {1, 2, 3} | 5.39 | 0.271 / 0.089 / 0.622 / 0.017 | 0.292 / 0.084 / 0.607 / 0.017 |
| `bo_s3` | staller block A, seeds {1, 2, 3} | 5.31 | 0.216 / 0.052 / 0.718 / 0.014 | 0.213 / 0.048 / 0.727 / 0.012 |
| `bo_d1` | distressed block A, seeds {1, 2, 3} | 5.02 | 0.430 / 0.027 / 0.543 / 0.000 | 0.455 / 0.046 / 0.496 / 0.003 |
| `bo_d2` | distressed block A, seeds {1, 2, 3} | 5.51 | 0.863 / 0.024 / 0.060 / 0.052 | 0.826 / 0.026 / 0.084 / 0.063 |
| `bo_d3` | distressed block A, seeds {1, 2, 3} | 5.22 | 0.345 / 0.030 / 0.574 / 0.051 | 0.315 / 0.012 / 0.642 / 0.031 |

## Checks

- Rows and openers sum to one within 1e-9 for all 17 policies: passed.
- COOP anchor agreement: True.
- Register cross-check: 1257 cells matched, 0 reward mismatches, 0 violation-flag disagreements.
- Split membership: 33 scenarios, all in the test split: True; ledger written: False.

