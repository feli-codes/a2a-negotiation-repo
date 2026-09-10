# Outcome and utility by policy, sealed 50-scenario test split

OUTCOME / UTILITY TABLE, DESCRIPTIVE. Per policy and per evaluation condition: how many cells ran, how often the negotiation SETTLED, and the creditor reward conditional on settling, conditional on failing, and overall. Plain means over surviving cells at w_rel=0.30, the tuned central value. NO INTERVALS AND NO TESTS: the pre-registered interquartile means with two-stage stratified bootstrap intervals are in results/test_side_analysis_report.json and nothing here supersedes them. Zero API calls were made and the test split was NOT unlocked.

Generated 2026-09-02T16:06:57+00:00. w_rel=0.3, 2063 distinct cached records over 48 policy-by-condition rows. Zero API calls, zero spend.

THIS FILE SUPERSEDES THE AD HOC PIPELINE. The 2026-09-02 out-of-repository scripts analysis/outcome_utility.py and analysis/decomp.py printed the same table by globbing results/test_eval_cache directly and mapping policy hashes to labels through a hand-written table. They applied NO PROTOCOL-VIOLATION EXCLUSION, so five flagged records entered their means; they also carried no cooperative-tuned policies, because their label table had no hash for them. Every figure here is loaded through negotiation.test_eval_loader (so a row's cache identity is read off the evaluation report that paid for it, not reconstructed) and scored through analysis.rescore_records (so the exclusion is the pre-registered one). The five rows the exclusion touches are reconciled against the ad hoc figures in the ad_hoc_reconciliation block; every other row is unaffected and reproduces the ad hoc arithmetic exactly.

DESCRIPTIVE, CELL LEVEL, NO INTERVALS. The unit here is the evaluated CELL, a (scenario, seed) pair, which is what makes 'settlement rate' a rate. The pre-registered aggregation averages evaluation seeds within a scenario first (PREREGISTRATION Section 3) and reports an interquartile mean with a two-stage stratified bootstrap interval; that is a different quantity and it lives in results/test_side_analysis_report.json. Where the two disagree the pre-registered figure governs, and no difference in this file may be quoted as a result.

## Per policy, per condition

PROTOCOL VIOLATIONS ARE EXCLUDED, per analysis.rescore_records (the 2026-07-23 ruling re-affirmed 2026-07-30 ruling 5): a flagged record leaves the reward mean and every outcome statistic, so it is counted neither in N nor in the settlement denominator. Five records of the 2,294 in the sealed test evaluation are flagged, and the count excluded is stated on every row it touches.

### staller scenarios

| Policy | N | Settlement | U given settled | U given failed | U overall | Violations excluded |
|---|---|---|---|---|---|---|
| bo_s1 | 54 | 96.3% | 0.9269 | 0.3575 | 0.9058 | 0 |
| bo_s2 | 54 | 87.0% | 0.9267 | 0.2871 | 0.8438 | 0 |
| bo_s3 | 54 | 90.7% | 0.9265 | 0.3460 | 0.8728 | 0 |
| cmaes_s1 | 54 | 87.0% | 0.9006 | 0.2443 | 0.8155 | 0 |
| cmaes_s2 | 54 | 87.0% | 0.9053 | 0.2236 | 0.8170 | 0 |
| cmaes_s3 | 54 | 88.9% | 0.9149 | 0.2158 | 0.8372 | 0 |
| random_s1 | 54 | 88.9% | 0.9069 | 0.2475 | 0.8336 | 0 |
| random_s2 | 54 | 88.9% | 0.9106 | 0.2967 | 0.8424 | 0 |
| bo_d1 | 54 | 94.4% | 0.9431 | 0.2033 | 0.9020 | 0 |
| bo_d2 | 54 | 96.3% | 0.9287 | 0.1400 | 0.8995 | 0 |
| bo_d3 | 54 | 96.3% | 0.9315 | 0.2825 | 0.9075 | 0 |
| COOP | 54 | 92.6% | 0.9309 | 0.2200 | 0.8782 | 0 |
| ESC | 54 | 57.4% | 0.8517 | 0.2080 | 0.5775 | 0 |
| F10 | 36 | 94.4% | 0.9249 | 0.1675 | 0.8828 | 0 |
| F20 | 36 | 86.1% | 0.9106 | 0.2100 | 0.8133 | 0 |
| F30 | 35 | 74.3% | 0.8852 | 0.1611 | 0.6990 | 1 |
| br_s1 | 53 | 90.6% | 0.9151 | 0.1470 | 0.8427 | 1 |
| br_s2 | 54 | 96.3% | 0.9264 | 0.2725 | 0.9022 | 0 |
| coop_20260821 | 35 | 100.0% | 0.9376 | n/a | 0.9376 | 1 |
| coop_20260822 | 36 | 77.8% | 0.8850 | 0.2088 | 0.7347 | 0 |
| fixed-debtor-v2 | 54 | 87.0% | 0.9267 | 0.2871 | 0.8438 | 0 |

### distressed scenarios

| Policy | N | Settlement | U given settled | U given failed | U overall | Violations excluded |
|---|---|---|---|---|---|---|
| bo_s1 | 45 | 93.3% | 0.9139 | -0.0767 | 0.8478 | 0 |
| bo_s2 | 45 | 84.4% | 0.9213 | -0.0071 | 0.7768 | 0 |
| bo_s3 | 45 | 82.2% | 0.9170 | -0.0169 | 0.7510 | 0 |
| bo_d1 | 44 | 95.5% | 0.9363 | -0.0950 | 0.8894 | 1 |
| bo_d2 | 45 | 88.9% | 0.9023 | -0.0610 | 0.7952 | 0 |
| bo_d3 | 45 | 91.1% | 0.9247 | -0.1000 | 0.8336 | 0 |
| COOP | 44 | 84.1% | 0.9200 | -0.0071 | 0.7725 | 1 |
| ESC | 45 | 51.1% | 0.8317 | -0.0630 | 0.3943 | 0 |
| F10 | 30 | 80.0% | 0.9072 | -0.0383 | 0.7181 | 0 |
| F20 | 30 | 80.0% | 0.8763 | -0.0542 | 0.6902 | 0 |
| F30 | 30 | 73.3% | 0.8573 | -0.0225 | 0.6227 | 0 |
| br_d1 | 45 | 71.1% | 0.8965 | -0.0612 | 0.6198 | 0 |
| br_d2 | 45 | 84.4% | 0.8850 | 0.0014 | 0.7475 | 0 |
| coop_20260821 | 30 | 86.7% | 0.9368 | -0.0612 | 0.8037 | 0 |
| coop_20260822 | 30 | 80.0% | 0.8767 | -0.0058 | 0.7002 | 0 |
| fixed-debtor-v2 | 45 | 88.9% | 0.9023 | -0.0610 | 0.7952 | 0 |

### cooperative scenarios

| Policy | N | Settlement | U given settled | U given failed | U overall | Violations excluded |
|---|---|---|---|---|---|---|
| bo_s1 | 34 | 100.0% | 0.9595 | n/a | 0.9595 | 0 |
| bo_s2 | 34 | 100.0% | 0.9612 | n/a | 0.9612 | 0 |
| bo_s3 | 34 | 100.0% | 0.9633 | n/a | 0.9633 | 0 |
| bo_d1 | 34 | 97.1% | 0.9594 | 0.4150 | 0.9434 | 0 |
| bo_d2 | 34 | 97.1% | 0.9425 | 0.3950 | 0.9264 | 0 |
| bo_d3 | 34 | 100.0% | 0.9522 | n/a | 0.9522 | 0 |
| F10 | 34 | 100.0% | 0.9399 | n/a | 0.9399 | 0 |
| F20 | 34 | 94.1% | 0.9250 | 0.3400 | 0.8906 | 0 |
| F30 | 34 | 94.1% | 0.8970 | 0.3450 | 0.8645 | 0 |
| coop_20260821 | 34 | 100.0% | 0.9578 | n/a | 0.9578 | 0 |
| coop_20260822 | 34 | 97.1% | 0.8928 | 0.3500 | 0.8768 | 0 |

## Arm aggregates

The arm aggregates the ad hoc script printed, plus the arms this port can compute and it could not. An arm pools the CELLS of its member policies and takes the same plain means, so a policy with more cells carries more weight; that is the ad hoc convention and it is kept so the two tables are comparable. It is NOT the pre-registered aggregation, which averages seeds within a scenario and then policies within an arm.

| Arm | In the ad hoc table | N | Settlement | U given settled | U given failed | U overall |
|---|---|---|---|---|---|---|
| BO (staller-tuned) @staller | yes | 162 | 91.4% | 0.9267 | 0.3182 | 0.8741 |
| CMA-ES @staller | yes | 162 | 87.7% | 0.9070 | 0.2285 | 0.8232 |
| random @staller | yes | 108 | 88.9% | 0.9087 | 0.2721 | 0.8380 |
| BO (distressed-tuned) @staller | yes | 162 | 95.7% | 0.9344 | 0.2079 | 0.9030 |
| BO (staller-tuned) @distressed | yes | 135 | 86.7% | 0.9172 | -0.0231 | 0.7919 |
| BO (distressed-tuned) @distressed | yes | 134 | 91.8% | 0.9213 | -0.0814 | 0.8390 |
| COOP @staller | yes | 54 | 92.6% | 0.9309 | 0.2200 | 0.8782 |
| ESC @staller | yes | 54 | 57.4% | 0.8517 | 0.2080 | 0.5775 |
| COOP @distressed | yes | 44 | 84.1% | 0.9200 | -0.0071 | 0.7725 |
| ESC @distressed | yes | 45 | 51.1% | 0.8317 | -0.0630 | 0.3943 |
| BO (staller-tuned) @cooperative | new here | 102 | 100.0% | 0.9614 | n/a | 0.9614 |
| BO (distressed-tuned) @cooperative | new here | 102 | 98.0% | 0.9514 | 0.4050 | 0.9407 |
| cooperative-tuned @staller | new here | 71 | 88.7% | 0.9142 | 0.2088 | 0.8347 |
| cooperative-tuned @distressed | new here | 60 | 83.3% | 0.9079 | -0.0280 | 0.7519 |
| cooperative-tuned @cooperative | new here | 68 | 98.5% | 0.9258 | 0.3500 | 0.9173 |

## Reconciliation against the ad hoc pipeline

THE ONLY ROWS WHERE THIS FILE AND THE AD HOC PIPELINE CAN DISAGREE. Five records of the sealed test evaluation are flagged protocol violations, each on a different policy row. Everywhere else the two pipelines score the identical cells and agree to floating point. Here the pre-registered figure is stated, the ad hoc convention (the flagged record kept and scored as it stands) is reproduced, and the difference is quantified. THE PRE-REGISTERED FIGURE IS THE ONE THAT STANDS.

CELL REGISTER: results/matched_cells_register.json, which carries one row per cached record of the sealed test evaluation with its protocol-violation flag, its derived outcome and its creditor reward at w_rel=0.30. The exclusion applied here is VARIANT 1 of that register's disputed_cells block, '1_matched_and_dropped_PREREGISTERED', which is the authoritative rule; variants 2 and 3 exist there for the 2026-09-02 exclusion review and are not used by any figure in this file.

| Row | Flagged cell | N here / N ad hoc | Settlement here / ad hoc | U overall here / ad hoc | Delta U overall |
|---|---|---|---|---|---|
| staller/F30 | ukb2b_103 seed 1 | 35 / 36 | 74.3% / 72.2% | 0.6990 / 0.6871 | +0.0119 |
| staller/br_s1 | ukb2b_103 seed 2 | 53 / 54 | 90.6% / 88.9% | 0.8427 / 0.8307 | +0.0120 |
| distressed/COOP | ukb2b_117 seed 1 | 44 / 45 | 84.1% / 82.2% | 0.7725 / 0.7550 | +0.0175 |
| distressed/bo_d1 | ukb2b_169 seed 1 | 44 / 45 | 95.5% / 93.3% | 0.8894 / 0.8687 | +0.0207 |
| staller/coop_20260821 | ukb2b_161 seed 1 | 35 / 36 | 100.0% / 97.2% | 0.9376 / 0.9175 | +0.0201 |

Against the figures the ad hoc pipeline actually printed:

| Row | Ad hoc source | Reproduced to |
|---|---|---|
| staller/F30 | analysis/outcomes_utility_report.json | 1.11e-16 |
| staller/br_s1 | analysis/item3.txt | 3.53e-05 |
| distressed/COOP | analysis/outcomes_utility_report.json | 1.11e-16 |
| distressed/bo_d1 | analysis/outcomes_utility_report.json | 1.11e-16 |
| staller/coop_20260821 | no ad hoc figure printed | n/a |

- **staller/F30**: the flagged record leaves N (36 to 35), the settlement rate moves +0.0206 and U overall moves +0.0119.
- **staller/br_s1**: the flagged record leaves N (54 to 53), the settlement rate moves +0.0168 and U overall moves +0.0120.
- **distressed/COOP**: the flagged record leaves N (45 to 44), the settlement rate moves +0.0187 and U overall moves +0.0175.
- **distressed/bo_d1**: the flagged record leaves N (45 to 44), the settlement rate moves +0.0212 and U overall moves +0.0207.
- **staller/coop_20260821**: the flagged record leaves N (36 to 35), the settlement rate moves +0.0278 and U overall moves +0.0201.

## Provenance

NO TEST-SPLIT UNLOCK. This pass reads cached negotiation records and joins data/splits.json (via the pure load_split_assignment) against data/benchmark.json. splits.load_scenarios(split='test') is never called, so results/test_set_ledger.md is not appended to.

CELL REGISTER: results/matched_cells_register.json, which carries one row per cached record of the sealed test evaluation with its protocol-violation flag, its derived outcome and its creditor reward at w_rel=0.30. The exclusion applied here is VARIANT 1 of that register's disputed_cells block, '1_matched_and_dropped_PREREGISTERED', which is the authoritative rule; variants 2 and 3 exist there for the 2026-09-02 exclusion review and are not used by any figure in this file.

| Report | Family | Seeds |
|---|---|---|
| test_eval_real_report.json | A | {1, 2} |
| test_eval_real_report.json | B | {1, 2} |
| test_eval_real_report.json | C | {1, 2} |
| test_eval_real_report.json | D | {1, 2} |
| test_eval_real_s3_report.json | A | {1, 2, 3} |
| test_eval_real_s3_report.json | B | {1, 2, 3} |
| test_eval_real_s3_report.json | C | {1, 2, 3} |
| test_eval_real_s3_report.json | D | {1, 2, 3} |
| test_eval_real_s3_report.json | optional_cooperative | {1, 2} |
| phase_b_steps12_real_report.json | A | {1, 2} |
| phase_b_steps12_real_report.json | B | {1, 2} |
| phase_b_steps12_real_report.json | C | {1, 2} |
| phase_b_steps12_real_report.json | D | {1, 2} |
| phase_b_steps12_real_report.json | frontier | {1, 2} |
| phase_b_coop_cross_real_report.json | A | {1, 2} |
| phase_b_coop_cross_real_report.json | B | {1, 2} |
| phase_b_coop_cross_real_report.json | C | {1, 2} |
| phase_b_coop_cross_real_report.json | D | {1, 2} |
| phase_b_coop_cross_real_report.json | cooperative_cross | {1, 2} |

Row families covered: A, B, C, D, optional_cooperative, frontier, cooperative_cross. Excluded: robustness (creditor-against-adversary pairings, not a policy on its condition's pool; pooling them under a policy label would mix two debtors in one row).

