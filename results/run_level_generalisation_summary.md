# Run-level training signal against generalisation

Generated 2026-09-02T15:47:21+00:00. Cost 0.00 USD, 0 API calls.

> **ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was made for this report. The search curves are read from the tuning-run reports; every test-side score is recomputed from cached records. The sealed test SPLIT is never loaded and the unlock ledger is never written.**

Across the eight Bayesian-optimisation tuning runs, does a run that saw more spread in its objective during the search generalise better to the conditions it was not tuned on?

## Provenance

- Cell register: all non-violation cells of the named report rows, seeds {1, 2}.
- Seed set: {1, 2}. The cooperative column exists at two seeds only, so the whole figure is held at seeds {1, 2}; no column is mixed-seed.
- Weight: w_rel = 0.30, weights preregistered-2026-07-30.
- Estimator: seeds averaged within scenario, then the plain mean over scenarios (descriptive). Plain means are DESCRIPTIVE.
- Intervals: none anywhere in this report; eight points are a picture, not an estimate.
- Violations: protocol violations are excluded by analysis.rescore_records and counted per cell.
- Training signal: search.scores, the screen-tier candidate scores in evaluation order, 30 per run.
- Own-condition score: confirm.winner_score as recorded by the tuning run, the confirm-tier score of the selected winner on its own condition.
- Excluded: the 30 July staller pilot at E=35 is not among these eight; the spread statistic is only comparable at a matched budget.
- Figure: `results/figures/run_level_generalisation.svg`, hand-written SVG (matplotlib is not importable in this environment and no package was installed).
- Source reports: coop_cross = `phase_b_coop_cross_real_report.json`, s3 = `test_eval_real_s3_report.json`, two_seed = `test_eval_real_report.json`.

## The eight runs

| run | tuned on | x_range | x_sd | y_ooc (centred) | y_all (uncentred) | own-condition confirmation |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| bo_s1 | staller | 0.2498 | 0.0750 | +0.0174 | 0.8976 | 0.9119 |
| bo_s2 | staller | 0.3183 | 0.0737 | -0.0035 | 0.8562 | 0.9101 |
| bo_s3 | staller | 0.3653 | 0.0905 | -0.0024 | 0.8710 | 0.9082 |
| bo_d1 | distressed | 0.5477 | 0.1505 | +0.0054 | 0.8995 | 0.9141 |
| bo_d2 | distressed | 0.6313 | 0.1484 | +0.0083 | 0.8735 | 0.8885 |
| bo_d3 | distressed | 0.3974 | 0.1155 | +0.0223 | 0.9061 | 0.8883 |
| coop_20260821 | cooperative | 0.3190 | 0.0806 | +0.0336 | 0.8992 | 0.9375 |
| coop_20260822 | cooperative | 0.1645 | 0.0409 | -0.1188 | 0.7706 | 0.9172 |

### Test-side cells, descriptive plain means

| run | staller | distressed | cooperative | cells excluded as protocol violations |
| --- | ---: | ---: | ---: | --- |
| bo_s1 | 0.9201 | 0.8132 | 0.9595 | staller 0/36, distressed 0/30, cooperative 0/34 |
| bo_s2 | 0.8377 | 0.7698 | 0.9612 | staller 0/36, distressed 0/30, cooperative 0/34 |
| bo_s3 | 0.8799 | 0.7698 | 0.9633 | staller 0/36, distressed 0/30, cooperative 0/34 |
| bo_d1 | 0.8873 | 0.8679 | 0.9434 | staller 0/36, distressed 1/30, cooperative 0/34 |
| bo_d2 | 0.9100 | 0.7842 | 0.9264 | staller 0/36, distressed 0/30, cooperative 0/34 |
| bo_d3 | 0.9123 | 0.8539 | 0.9522 | staller 0/36, distressed 0/30, cooperative 0/34 |
| coop_20260821 | 0.9362 | 0.8037 | 0.9578 | staller 1/36, distressed 0/30, cooperative 0/34 |
| coop_20260822 | 0.7347 | 0.7002 | 0.8768 | staller 0/36, distressed 0/30, cooperative 0/34 |

Condition centres subtracted: staller 0.8773, distressed 0.7953, cooperative 0.9426 (the mean over all eight winners in that condition).

## Rank correlations

Spearman rank correlation, ties by average rank, implemented in this script. NO p-VALUES: with eight points a p-value would invite a significance reading the design does not intend.

- Panel (i), x_range against y_ooc: Spearman 0.3333 over n = 8. Leave-one-out range [0.0000, 0.5357].
  - by dropped run: bo_s1 0.5357, bo_s2 0.1429, bo_s3 0.3214, bo_d1 0.4286, bo_d2 0.4286, bo_d3 0.3214, coop_20260821 0.4643, coop_20260822 0.0000.
- Panel (iii), x_sd against y_ooc: Spearman 0.4048. Leave-one-out range [0.1071, 0.5714].
- Panel (ii), x_range against the own-condition confirmation score: Spearman -0.5238. Diagnostic only, and not part of the classification rule: it asks whether spread merely tracks winner quality.

## Within-arm orderings

- **staller_arm**: bo_s3 > bo_s2 > bo_s1 on spread; bo_s1 > bo_s3 > bo_s2 on generalisation. Within-arm Spearman -0.5000; strict verdict mixed, sign-of-correlation verdict reversed.
- **distressed_arm**: bo_d2 > bo_d1 > bo_d3 on spread; bo_d3 > bo_d2 > bo_d1 on generalisation. Within-arm Spearman -0.5000; strict verdict mixed, sign-of-correlation verdict reversed.
- **cooperative_pair**: coop_20260821 > coop_20260822 on spread; coop_20260821 > coop_20260822 on generalisation. Within-arm Spearman 1.0000; strict verdict matches, sign-of-correlation verdict matches.

## Classification

The pre-fixed rule: MECHANISM if the Spearman coefficient is positive with every leave-one-out coefficient positive AND the within-arm ordering matches in at least one three-run arm with the other not reversed; CANDIDATE if the Spearman coefficient is positive overall but the within-arm orderings are flat or mixed; CONTRADICTED if the Spearman coefficient is at or below zero or the within-arm orderings are reversed in both arms.

- Applied under the STRICT reading of the ordering verdicts, the rule outputs **CANDIDATE**.
- Applied under the LOOSE reading, the rule outputs **CONTRADICTED**.

'matches' and 'reversed' admit two mechanical readings on a three-run arm and the two readings disagree on this data. STRICT reads the ordering as the whole permutation: matches means the generalisation ordering IS the spread ordering, reversed means it is exactly that ordering read backwards, and a partial agreement is mixed. LOOSE reads the sign of the within-arm rank correlation. Both outputs are reported unreconciled; which the rule intends is the design layer's to settle.

Clause by clause, strict reading:
- spearman_positive: True
- every_leave_one_out_positive: False
- at_least_one_three_run_arm_matches: False
- the_other_three_run_arm_not_reversed: False
- both_three_run_arms_reversed: False

The category is the rule's output on the numbers, not a judgement; final wording is the design layer's.

## Known in advance

The cooperative within-arm comparison was known before this plot was made and is not a result of it.

| run | spread | out-of-condition mean, as asserted (cell mean) | recomputed, cell mean | recomputed, scenario mean (this report) |
| --- | ---: | ---: | ---: | ---: |
| coop_20260821 | 0.3190 | 0.8706 | 0.8706 | 0.8699 |
| coop_20260822 | 0.1645 | 0.7174 | 0.7174 | 0.7174 |

The asserted figures are the CELL mean; this report's estimator is the SCENARIO mean, and the two differ only where a protocol violation unbalances one scenario's seeds (coop_20260821 on staller). Both are shown; neither is adjusted to the other.

## Secondary panel for CMA-ES and random search

Requested: a secondary panel for the three CMA-ES and two random-search runs.
Condition for drawing it: every one of the five runs must have test cells on at least one evaluation condition it was not tuned on.
Condition met: False. Drawn: False.

Reason for the exclusion: the CMA-ES and random-search winners were test-evaluated on the staller condition only, which is their training condition, so none of the five has an out-of-condition score and no out-of-condition axis exists to plot them against.

| run | evaluation conditions with test cells |
| --- | --- |
| cmaes_s1 | staller |
| cmaes_s2 | staller |
| cmaes_s3 | staller |
| random_s1 | staller |
| random_s2 | staller |

## Checks

- Known cooperative spreads reproduced: True (coop_20260821 expected 0.3190, computed 0.3190, coop_20260822 expected 0.1645, computed 0.1645). Policy: a mismatch is reported, never adjusted to.
- Staller BO screen curves against `analysis_report.json`: identical True, spread ordering agrees True (step1_staller_20260806_real > step1_staller_20260805_real > step1_staller_20260804_real).
- Blocks A and B, two-seed report against the S=3 report: 17 rows checked, hashes agree True. blocks A and B carry identical policy_hash/config_hash pairs in the two-seed finals report and the S=3 report, so reading them from the two-seed report is a change of seed block only.
- Split membership: 50 scenario ids, all in the test split True. Ledger written: False. splits.load_split_assignment only; load_scenarios is never called.

