# Item 3 across the relationship-weight sweep

Fixed debtor versus best-responding debtor, for the frozen creditor, at
w_rel in [0.0, 0.15, 0.3, 0.6]. Zero API calls; pure re-scoring of cached
records. Every delta is FIXED MINUS BEST-RESPONDING, so a POSITIVE
creditor delta means the creditor LOSES to the debtor's adaptation.

## Provenance

- Source: `results/test_eval_real_s3_report.json`, block C; cache `/Users/feliciapreussneudorf/Claude/Projects/Feli Master Thesis/thesis-code-repo/results/test_eval_cache`.
- Cell register: `results/matched_cells_register.json` (2294 records, 5 violations).
- Primary variant: `1_matched_and_dropped_PREREGISTERED`.
- Superseded sensitivity (br_s1 only): `3_reclassify_as_timeout`.
- Seeds [1, 2, 3]. Seeds are AVERAGED WITHIN A SCENARIO and the scenario values are then averaged, for the promoted paired delta. Seeds are never replicates.
- Scoring: negotiation.reward.score via config.with_w_rel; matching: negotiation.matching.matched_cells, drop_rule='both_sides'.
- Seal: No ledger line is written and the test split is not unlocked. This module never calls splits.load_scenarios(split='test'); the only sanctioned split read is the pure splits.load_split_assignment, and the analysis does not need even that because every cached record carries its own scenario.
- Weights: `config/weights.json`. Git commit `23fdab932c94f93a2ac999e61d6cb869bafc0263`.

### The exclusion ruling: RULED 2026-09-02: VARIANT 1 IS FINAL

The 2026-09-02 exclusion review ruled between register variant 1 (the violated cell dropped from both sides, PRE-REGISTERED) and variant 3 (the violated record reclassified as a timeout and scored down the breakdown path), and VARIANT 1 IS FINAL. The flagged record is a MACHINERY FAULT, a negotiate_turn tool call that would not parse after two corrective retries; it aborted the negotiation in round 4 of 8 and so never reached the round cap, which is what the decision rule required for the exclusion to stand. The variant 1 rows are the FIGURES OF RECORD, for every adversary and every weight. The ruling is recorded in DEVIATIONS.md D7.

**What it moved.** NONE. This output already carried variant 1 as its primary convention, so not one figure moved with the ruling. What changed is only the label: the variant 3 rows on staller / br_s1 are now a SUPERSEDED SENSITIVITY block, retained for the record rather than pending a decision, and no other row family was ever affected, because br_s2, br_d1 and br_d2 carry no violation on their grids and the two variants coincide for them.
The disputed cell is (ukb2b_103, seed 2) on br_s1, staller, and the ruling is recorded in DEVIATIONS.md D7.

## Expectations, recorded before the numbers

Copied verbatim from the commissioning brief. Adjudicated below the tables.

- **E1.** delta settlement and delta debtor utility do not move across weights
- **E2.** the creditor sign for br_s2 (creditor gains) and br_d1, br_d2 (creditor loses) holds at every weight
- **E3.** the br_s1 creditor gap moves toward zero or below as the weight falls, because its conditional drop was relationship damage
- **E4.** the br_d1 loss should NOT shrink materially at w_rel 0 (about 97 per cent of it is closing), and if it does, say by how much

## Conventions, per column

- **`n_matched_cells`** CELL LEVEL. Cells scored on BOTH sides. 54 on staller (18 scenarios x 3 seeds) and 45 on distressed (15 x 3), less any cell the register variant removes.
- **`settlement_rate_fixed / settlement_rate_br`** CELL LEVEL. Share of the side's own cells whose derived resolution is 'settled'. Weight invariant by construction.
- **`delta_settlement_pp_fixed_minus_br`** CELL LEVEL, percentage points, FIXED MINUS BR. Note the ad hoc analysis/item3.txt printed the same movement in the opposite direction, as 'fixed% -> br%'. Weight invariant by construction and asserted identical across the four weights.
- **`delta_creditor_reward_seed_averaged_PROMOTED`** PRE-REGISTERED CONVENTION AND THE PROMOTED FIGURE. Seeds averaged within a scenario, then the paired per-scenario differences averaged.
- **`delta_creditor_reward_cell_pooled`** DESCRIPTIVE. Every cell weighted equally. This is the decomposition's native convention: the r * U_set identity is exact only here, because a mean of ratios is not a ratio of means. Nothing selects on it.
- **`delta_creditor_reward_both_settled`** CELL LEVEL, JOINTLY settled cells only, i.e. cells where BOTH sides closed a deal. A genuinely paired conditional. This is the ad hoc output's 'd U|both settled' and is NOT the same quantity as delta_creditor_reward_given_settled.
- **`delta_creditor_reward_given_settled`** CELL LEVEL. Each side's mean over ITS OWN settled cells, differenced. Two different cell sets. This is the dU_set that enters the decomposition identity.
- **`closing_channel / terms_channel / closing_share`** DESCRIPTIVE, CELL POOLED, symmetric (pair midpoint) weighting. closing = dr * mean_pair(U_set - U_uns); terms = mean_pair(r) * dU_set + mean_pair(1 - r) * dU_uns; the two sum to the cell-pooled paired delta exactly. The share is suppressed where the paired delta is inside +/- 0.02.
- **`value_of_a_lost_deal`** CELL LEVEL. mean_pair(U_settled - U_unsettled), the creditor reward a deal that does not close costs, averaged across the pair.
- **`delta_debtor_utility_cell_pooled / _seed_averaged`** The debtor's utility carries NO relationship term on either the settlement or the breakdown path, so it is weight invariant by construction and asserted identical across the four weights.
- **`mean_relationship_damage_fixed / _br`** CELL LEVEL. The examiner's 1-to-5 score, averaged. Diagnostic only: it is the channel the sweep exists to switch off.

## Validation against the design layer's ad hoc output

Source: analysis/item3.txt (read only, design layer ad hoc output).
Convention of the source: w_rel 0.30, seeds {1,2,3}, CELL POOLED, violation-flagged records reclassified and scored down the breakdown path (register variant 3 for br_s1; variants 1 and 3 coincide for br_s2, br_d1, br_d2).

Weighting forms that reproduce all four rows to 4 decimals: **symmetric**. The promoted form is `symmetric` and it DOES reproduce.

| adversary | variant | n | dU expected | dU got | closing exp | closing got | terms exp | terms got | share exp | share got |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| br_d1 | variant_1 | 45 | +0.1754 | +0.1754 | +0.1707 | +0.1707 | +0.0047 | +0.0047 | 97.3% | 97.3% |
| br_d2 | variant_1 | 45 | +0.0477 | +0.0477 | +0.0410 | +0.0410 | +0.0067 | +0.0067 | 86.0% | 86.0% |
| br_s1 | variant_3 | 54 | +0.0131 | +0.0131 | -0.0130 | -0.0130 | +0.0260 | +0.0260 | -99.0% | -99.0% |
| br_s2 | variant_1 | 54 | -0.0585 | -0.0585 | -0.0599 | -0.0599 | +0.0014 | +0.0014 | 102.4% | 102.4% |

Register cross-check (`rq4_staller_br_s1_creditor_gap`): **all figures agree** with the pinned variant 1 and variant 3 numbers at w_rel 0.3.

## The sweep

### distressed, frozen creditor `bo_d2`

#### vs `br_d1` -- 1_matched_and_dropped_PREREGISTERED -- PRIMARY (pre-registered, RULED FINAL 2026-09-02)

n = 45 cells over 15 scenarios. Settlement 88.9% (fixed) vs 71.1% (br_d1), delta +17.8pp (fixed minus br, weight invariant). Debtor utility delta -0.1038 cell pooled, -0.1038 seed averaged (weight invariant).

| w_rel | U cred fixed | U cred br | dU promoted | dU pooled | U both-settled fixed | U both-settled br | dU both-settled | closing | terms | closing share | lost-deal value | rel dmg fixed | rel dmg br |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.8569 | 0.6948 | +0.1621 | +0.1621 | 0.9556 | 0.9484 | +0.0072 | +0.1562 | +0.0059 | 96.4% | 0.8786 | 1.82 | 2.00 |
| 0.15 | 0.8261 | 0.6573 | +0.1687 | +0.1687 | 0.9272 | 0.9252 | +0.0020 | +0.1635 | +0.0053 | 96.9% | 0.9195 | 1.82 | 2.00 |
| 0.30 | 0.7952 | 0.6198 | +0.1754 | +0.1754 | 0.8987 | 0.9019 | -0.0032 | +0.1707 | +0.0047 | 97.3% | 0.9605 | 1.82 | 2.00 |
| 0.60 | 0.7336 | 0.5448 | +0.1887 | +0.1887 | 0.8418 | 0.8553 | -0.0135 | +0.1853 | +0.0034 | 98.2% | 1.0423 | 1.82 | 2.00 |

#### vs `br_d2` -- 1_matched_and_dropped_PREREGISTERED -- PRIMARY (pre-registered, RULED FINAL 2026-09-02)

n = 45 cells over 15 scenarios. Settlement 88.9% (fixed) vs 84.4% (br_d2), delta +4.4pp (fixed minus br, weight invariant). Debtor utility delta -0.0230 cell pooled, -0.0230 seed averaged (weight invariant).

| w_rel | U cred fixed | U cred br | dU promoted | dU pooled | U both-settled fixed | U both-settled br | dU both-settled | closing | terms | closing share | lost-deal value | rel dmg fixed | rel dmg br |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.8569 | 0.8225 | +0.0344 | +0.0344 | 0.9559 | 0.9544 | +0.0015 | +0.0384 | -0.0040 | 111.6% | 0.8631 | 1.82 | 2.00 |
| 0.15 | 0.8261 | 0.7850 | +0.0411 | +0.0411 | 0.9294 | 0.9202 | +0.0092 | +0.0397 | +0.0014 | 96.7% | 0.8933 | 1.82 | 2.00 |
| 0.30 | 0.7952 | 0.7475 | +0.0477 | +0.0477 | 0.9029 | 0.8860 | +0.0169 | +0.0410 | +0.0067 | 86.0% | 0.9234 | 1.82 | 2.00 |
| 0.60 | 0.7336 | 0.6725 | +0.0611 | +0.0611 | 0.8500 | 0.8176 | +0.0324 | +0.0437 | +0.0173 | 71.6% | 0.9837 | 1.82 | 2.00 |

### staller, frozen creditor `bo_s2`

#### vs `br_s1` -- 1_matched_and_dropped_PREREGISTERED -- PRIMARY (pre-registered, RULED FINAL 2026-09-02)

n = 53 cells over 18 scenarios. Settlement 86.8% (fixed) vs 90.6% (br_s1), delta -3.8pp (fixed minus br, weight invariant). Debtor utility delta -0.0161 cell pooled, -0.0159 seed averaged (weight invariant).

| w_rel | U cred fixed | U cred br | dU promoted | dU pooled | U both-settled fixed | U both-settled br | dU both-settled | closing | terms | closing share | lost-deal value | rel dmg fixed | rel dmg br |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.8937 | 0.9034 | -0.0097 | -0.0100 | 0.9710 | 0.9675 | +0.0035 | -0.0242 | +0.0142 | not reported (denominator near zero) | 0.6415 | 1.68 | 1.79 |
| 0.15 | 0.8680 | 0.8742 | -0.0063 | -0.0057 | 0.9466 | 0.9422 | +0.0044 | -0.0254 | +0.0196 | not reported (denominator near zero) | 0.6724 | 1.68 | 1.79 |
| 0.30 | 0.8423 | 0.8451 | -0.0028 | -0.0015 | 0.9222 | 0.9169 | +0.0052 | -0.0265 | +0.0250 | not reported (denominator near zero) | 0.7032 | 1.68 | 1.79 |
| 0.60 | 0.7909 | 0.7867 | +0.0042 | +0.0070 | 0.8733 | 0.8663 | +0.0070 | -0.0289 | +0.0359 | not reported (denominator near zero) | 0.7650 | 1.68 | 1.79 |

#### vs `br_s1` -- 3_reclassify_as_timeout -- SUPERSEDED SENSITIVITY, retained for the record

n = 54 cells over 18 scenarios. Settlement 87.0% (fixed) vs 88.9% (br_s1), delta -1.9pp (fixed minus br, weight invariant). Debtor utility delta -0.0156 cell pooled, -0.0156 seed averaged (weight invariant).

| w_rel | U cred fixed | U cred br | dU promoted | dU pooled | U both-settled fixed | U both-settled br | dU both-settled | closing | terms | closing share | lost-deal value | rel dmg fixed | rel dmg br |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.8938 | 0.8904 | +0.0034 | +0.0034 | 0.9710 | 0.9675 | +0.0035 | -0.0119 | +0.0153 | not reported (denominator near zero) | 0.6426 | 1.67 | 1.80 |
| 0.15 | 0.8688 | 0.8605 | +0.0082 | +0.0082 | 0.9466 | 0.9422 | +0.0044 | -0.0124 | +0.0207 | not reported (denominator near zero) | 0.6712 | 1.67 | 1.80 |
| 0.30 | 0.8438 | 0.8307 | +0.0131 | +0.0131 | 0.9222 | 0.9169 | +0.0052 | -0.0130 | +0.0260 | not reported (denominator near zero) | 0.6998 | 1.67 | 1.80 |
| 0.60 | 0.7938 | 0.7710 | +0.0228 | +0.0228 | 0.8733 | 0.8663 | +0.0070 | -0.0140 | +0.0368 | -61.5% | 0.7571 | 1.67 | 1.80 |

#### vs `br_s2` -- 1_matched_and_dropped_PREREGISTERED -- PRIMARY (pre-registered, RULED FINAL 2026-09-02)

n = 54 cells over 18 scenarios. Settlement 87.0% (fixed) vs 96.3% (br_s2), delta -9.3pp (fixed minus br, weight invariant). Debtor utility delta -0.0131 cell pooled, -0.0131 seed averaged (weight invariant).

| w_rel | U cred fixed | U cred br | dU promoted | dU pooled | U both-settled fixed | U both-settled br | dU both-settled | closing | terms | closing share | lost-deal value | rel dmg fixed | rel dmg br |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.00 | 0.8938 | 0.9467 | -0.0529 | -0.0529 | 0.9713 | 0.9683 | +0.0030 | -0.0547 | +0.0018 | 103.4% | 0.5909 | 1.67 | 1.59 |
| 0.15 | 0.8688 | 0.9244 | -0.0557 | -0.0557 | 0.9493 | 0.9471 | +0.0022 | -0.0573 | +0.0016 | 102.9% | 0.6188 | 1.67 | 1.59 |
| 0.30 | 0.8438 | 0.9022 | -0.0585 | -0.0585 | 0.9273 | 0.9259 | +0.0013 | -0.0599 | +0.0014 | 102.4% | 0.6467 | 1.67 | 1.59 |
| 0.60 | 0.7938 | 0.8578 | -0.0640 | -0.0640 | 0.8832 | 0.8835 | -0.0003 | -0.0651 | +0.0010 | 101.6% | 0.7026 | 1.67 | 1.59 |

## Were the expectations met

### E1 -- MET

> delta settlement and delta debtor utility do not move across weights

Criterion: both deltas identical across w_rel to within 1e-12 in every (condition, adversary, variant) family.

| condition | adversary | variant | delta settle (pp) | spread | delta debtor | spread |
|---|---|---|---:|---:|---:|---:|
| distressed | br_d1 | variant_1 | +17.7778 | 0.0e+00 | -0.1038 | 0.0e+00 |
| distressed | br_d2 | variant_1 | +4.4444 | 0.0e+00 | -0.0230 | 0.0e+00 |
| staller | br_s1 | variant_1 | -3.7736 | 0.0e+00 | -0.0161 | 0.0e+00 |
| staller | br_s1 | variant_3 | -1.8519 | 0.0e+00 | -0.0156 | 0.0e+00 |
| staller | br_s2 | variant_1 | -9.2593 | 0.0e+00 | -0.0131 | 0.0e+00 |

### E2 -- MET

> the creditor sign for br_s2 (creditor gains) and br_d1, br_d2 (creditor loses) holds at every weight

Criterion: the paired delta keeps its expected sign at all four weights, under both the promoted and the cell-pooled convention, register variant 1.

| adversary | expected | dU at 0.00 | 0.15 | 0.30 | 0.60 | holds |
|---|---|---:|---:|---:|---:|---|
| br_d1 | creditor loses (positive) | +0.1621 | +0.1687 | +0.1754 | +0.1887 | yes |
| br_d2 | creditor loses (positive) | +0.0344 | +0.0411 | +0.0477 | +0.0611 | yes |
| br_s2 | creditor gains (negative) | -0.0529 | -0.0557 | -0.0585 | -0.0640 | yes |

### E3 -- MET

> the br_s1 creditor gap moves toward zero or below as the weight falls, because its conditional drop was relationship damage

Criterion: the br_s1 paired delta is monotone non-decreasing in w_rel (so it moves toward zero or below as the weight falls), under both register variants.

| variant | dU at 0.00 | 0.15 | 0.30 | 0.60 | monotone | <=0 at w=0 |
|---|---:|---:|---:|---:|---|---|
| variant_1 | -0.0097 | -0.0063 | -0.0028 | +0.0042 | yes | yes |
| variant_3 | +0.0034 | +0.0082 | +0.0131 | +0.0228 | yes | no |

### E4 -- MET

> the br_d1 loss should NOT shrink materially at w_rel 0 (about 97 per cent of it is closing), and if it does, say by how much

Criterion: the br_d1 loss at w_rel 0 retains at least 90% of its value at w_rel 0.3.

- br_d1 paired delta at w_rel 0.3: +0.1754; at w_rel 0: +0.1621.
- It shrinks by 0.0133, i.e. 7.6 per cent of its value at w_rel 0.3; 92.4 per cent of the loss survives with the relationship channel switched off.
- Closing share at w_rel 0: 96.4% (at w_rel 0.3: 97.3%).

## Self-checks

- Weight invariance: 25 assertions, all identical to within 1e-12.
- Decomposition identity: worst residual across all 20 rows is 1.49e-16.
- `score_cells` versus `analysis.rescore_records`: 8 violation-free cell sets, worst disagreement 0.00e+00.
- Closing share suppressed on 7 of 20 rows, where the paired delta is inside +/- 0.02: br_s1/variant_1/w=0.00, br_s1/variant_1/w=0.15, br_s1/variant_1/w=0.30, br_s1/variant_1/w=0.60, br_s1/variant_3/w=0.00, br_s1/variant_3/w=0.15, br_s1/variant_3/w=0.30.

