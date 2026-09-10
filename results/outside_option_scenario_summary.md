# The debtor's outside option at scenario level

*Generated 2026-09-02T16:48:36+00:00. DESCRIPTIVE ONLY.*

## Provenance

- ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was made for this file. Every creditor reward is recomputed from cached records at w_rel = 0.30 under the pre-registered violation exclusion (variant 1). The sealed test SPLIT is never loaded and the unlock ledger is never written: scenario metadata comes from splits.load_split_assignment joined against the frozen benchmark.
- Register: results/matched_cells_register.json (variant 1: protocol violations excluded).
- Exclusion rule: analysis.rescore_records drops every cell whose stored resolution is protocol_violation (2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5); the 2026-09-02 ruling fixed variant 1 as final.
- Weights: config/weights.json (preregistered-2026-07-30), w_rel = 0.3.
- Rows read through `negotiation.test_eval_loader` from `results/test_eval_real_s3_report.json`; cache root `results/test_eval_cache`.
- Scoring: negotiation.analysis.rescore_records via negotiation.reward.score. Matching: negotiation.matching.matched_cells, drop_rule='both_sides' (pre-registered).
- Pooling convention: Creditor reward and settlement rate pooled over the BO winners evaluated on each pool, equal weight per winner, at w_rel = 0.30, variant 1 exclusion.
- Seed sets: staller pool seeds {1, 2, 3}; distressed pool seeds {1, 2, 3}; cooperative pool seeds {1, 2} (the optional cooperative block was only ever run at two seeds). Adaptation gap at seeds {1, 2, 3}.
- Seal: splits.load_split_assignment only; splits.load_scenarios(split='test') is NEVER called and results/test_set_ledger.md is never written.
- Labelling: DESCRIPTIVE ONLY. No p-values, no inference, no causal claim. The scenarios inside one d_D level share a type and an ability by construction and are not independent draws.
- API calls: 0. Repository commit `23fdab932c94f93a2ac999e61d6cb869bafc0263`.

- Register cross-check: 500 per-cell rewards compared to the variant 1 register, 0 mismatches, 0 cells absent from it. Agrees: True.

## C1. The outside option

`d_D = b_t(type) * t_court(type) - p_ccj(ability)`, with `t_court = batna_court_days[type] / horizon.d_max_days, exactly as reward.score computes it` and `d_max_days = 365`. Every constant is read from `config/weights.json`; none is retyped here.

12 (type, ability) combinations are possible. **5 are present in the test split**, because the benchmark's ability cascade ties ability to type:

| debtor type | ability to pay | n scenarios | b_t | t_court | p_ccj | d_D |
|---|---|---:|---:|---:|---:|---:|
| cooperative | healthy | 17 | 0.30 | 0.123288 | 0.30 | -0.263014 |
| staller | healthy | 5 | 0.60 | 0.410959 | 0.30 | -0.053425 |
| staller | temporary_disruption | 13 | 0.60 | 0.410959 | 0.20 | +0.046575 |
| distressed | serious_strain | 8 | 1.00 | 0.739726 | 0.10 | +0.639726 |
| distressed | near_insolvency | 7 | 1.00 | 0.739726 | 0.05 | +0.689726 |

## C2. Pooled outcomes per d_D level

| d_D | type | ability | n | mean creditor reward | settlement rate | adaptation gap | n with gap |
|---:|---|---|---:|---:|---:|---:|---:|
| -0.2630 | cooperative | healthy | 17 | 0.9510 | 0.9902 | n/a | 0 |
| -0.0534 | staller | healthy | 5 | 0.8309 | 0.8222 | -0.0771 | 5 |
| +0.0466 | staller | temporary_disruption | 13 | 0.8907 | 0.9487 | -0.0513 | 13 |
| +0.6397 | distressed | serious_strain | 8 | 0.8928 | 0.9722 | +0.0806 | 8 |
| +0.6897 | distressed | near_insolvency | 7 | 0.7780 | 0.8571 | +0.2838 | 7 |

### Rows pooled, per scenario pool

- **cooperative** (17 scenarios): optional cooperative block: all six BO winners, both trios, on the cooperative pool. Rows `bo_s1`, `bo_s2`, `bo_s3`, `bo_d1`, `bo_d2`, `bo_d3` from family `optional_cooperative` of `test_eval_real_s3_report.json`, seeds {1, 2}, 0 violation cell(s) excluded.
- **distressed** (15 scenarios): block A distressed: the three distressed-tuned BO winners on their own condition. Rows `bo_d1`, `bo_d2`, `bo_d3` from family `A` of `test_eval_real_s3_report.json`, seeds {1, 2, 3}, 1 violation cell(s) excluded.
- **staller** (18 scenarios): block A staller: the three staller-tuned BO winners on their own condition. Rows `bo_s1`, `bo_s2`, `bo_s3` from family `A` of `test_eval_real_s3_report.json`, seeds {1, 2, 3}, 0 violation cell(s) excluded.

- **adaptation gap, distressed**: bo_d2 against the fixed debtor MINUS bo_d2 against br_d1; both sides are block C rows sharing the same frozen creditor, so only the debtor differs; seeds {1, 2, 3}, drop rule `both_sides`, 45 matched cells, 0 dropped; seeds-averaged mean +0.1754.
- **adaptation gap, staller**: bo_s2 against the fixed debtor MINUS bo_s2 against br_s2; both sides are block C rows sharing the same frozen creditor, so only the debtor differs; seeds {1, 2, 3}, drop rule `both_sides`, 54 matched cells, 0 dropped; seeds-averaged mean -0.0585.

## C3. Rank correlation across scenarios

| panel | y | n scenarios | Spearman rho |
|---|---|---:|---:|
| (i) | mean creditor reward | 50 | -0.5782 |
| (ii) | settlement rate | 50 | -0.2796 |
| (iii) | adaptation gap | 33 | +0.4062 |

*Ties by average rank. No p-values: descriptive only, and d_D takes five values across fifty scenarios so the tie structure, not sampling, drives the coefficient.*

## Reading the panel

- DESCRIPTIVE ONLY. d_D is the debtor's breakdown payoff, identical term for term to the debtor utility reward.score returns on any non-settled record of that scenario.
- Creditor reward and settlement rate pooled over the BO winners evaluated on each pool, equal weight per winner, at w_rel = 0.30, variant 1 exclusion.
- Seed sets: staller pool seeds {1, 2, 3}; distressed pool seeds {1, 2, 3}; cooperative pool seeds {1, 2} (the optional cooperative block was only ever run at two seeds). Adaptation gap at seeds {1, 2, 3}.
- Adaptation gap = the block C frozen creditor (bo_s2 on staller, bo_d2 on distressed) against the fixed debtor MINUS the same creditor against a best-responding debtor (br_s2, br_d1), matched cells, both_sides rule. Positive means the debtor's adaptation cost the creditor.
- Cooperative scenarios have no block C cells, so panel (iii) covers the staller and distressed pools only.
- Horizontal spread inside a level is cosmetic: every point at a level shares one d_D. The heavy bar is the level mean. n at each level is printed on the axis so a many-level thin gradient is distinguishable from a few-level one.

Figure: `results/figures/outside_option_scenario.svg`. Data: `results/outside_option_scenario.json`.
