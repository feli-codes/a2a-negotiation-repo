# Settlement dominance in creditor reward

Generated 2026-08-31T21:30:49+00:00. Cost 0.00 USD, 0 API calls.

> **ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was made for this report. Every number is recomputed from cached records through reward.score. The DEVELOPMENT figures are train-pool tuning numbers; the TEST figures are re-scorings of the already-run sealed test evaluation's cached records, not a new unlock of the test split.**

How much of the variance in creditor reward is carried by whether the negotiation settled at all, as against how good the settlement was on delay, concessions and the relationship?

## Records behind every figure

| Corpus | Files scanned | Unsupported schema | Mock excluded | Violations excluded | Scored | Examiner not ran | No relationship score |
|---|---|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 13769 | 0 | 0 | 54 | 13715 | 0 | 3 |
| Test (test_eval_cache) | 2294 | 0 | 0 | 5 | 2289 | 0 | 0 |
| Pooled | 16063 | 0 | 0 | 59 | 16004 | 0 | 3 |

| Corpus | Resolutions before exclusions |
|---|---|
| Development (step1_cache + step2_cache) | protocol_violation 54, settled 11863, timeout 1852 |
| Test (test_eval_cache) | protocol_violation 5, settled 2025, timeout 264 |
| Pooled | protocol_violation 59, settled 13888, timeout 2116 |

Records with no examiner relationship score are scored with rel = 0, the existing reward.py convention; see the decisions block.

## Variance decomposition of creditor reward, w_rel = 0.3

METHOD: Shapley attribution of Var(U) over the four terms, with the coalition value v(S) = Var(sum of the terms in S). For an EXACT additive decomposition U = X1 + X2 + X3 + X4 the Shapley value collapses to phi_i = Var(X_i) + sum_{j != i} Cov(X_i, X_j) = Cov(X_i, U), so the share is Cov(X_i, U) / Var(U) and the four shares sum to exactly 1. The equivalence is proved on synthetic correlated data in tests/test_settlement_dominance.py. It is ORDERING INDEPENDENT, which is why it is used in preference to sequential sums of squares: a sequential attribution assigns the shared covariance to whichever term is entered first, so it would let the choice of ordering decide the headline. A covariance share CAN in principle be negative, when a term moves against the total; nothing in the method forbids it and none is suppressed here.

| Corpus | N | Var(U) | X1 base settled vs broken | X2 delay | X3 concession | X4 relationship | Sum |
|---|---|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 13715 | 0.073121 | 91.34% | -3.74% | -0.33% | 12.73% | 100.0000% |
| Test (test_eval_cache) | 2289 | 0.075913 | 90.91% | -3.27% | -0.29% | 12.65% | 100.0000% |
| Pooled | 16004 | 0.073586 | 91.22% | -3.67% | -0.32% | 12.77% | 100.0000% |

### Standalone ratios Var(X_i) / Var(U), sensitivity only

SENSITIVITY ONLY, not the attribution: Var(X_i) / Var(U) ignores the cross-covariances, so with correlated terms these ratios do NOT sum to 1. They are reported so the reader can see how much of each share is the term's own spread and how much is its covariance with the rest.

| Corpus | X1 base | X2 delay | X3 concession | X4 relationship | Sum (need not be 100%) |
|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 87.21% | 0.38% | 0.02% | 5.17% | 92.79% |
| Test (test_eval_cache) | 86.20% | 0.39% | 0.02% | 4.71% | 91.32% |
| Pooled | 86.99% | 0.38% | 0.02% | 5.15% | 92.54% |

## Policy-condition cells, w_rel = 0.3

A policy-condition cell is (config_hash, policy_hash, scenario.debtor_type): one evaluated policy under one configuration against one debtor type. Cells are formed WITHIN a corpus, pooling that corpus's cache roots.

| Corpus | Cells | Cell size min / median / max | Pearson r | OLS slope | Intercept | R squared |
|---|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 530 | 18 / 20.0 / 178 | 0.9528 | 0.8768 | 0.0380 | 0.9077 |
| Test (test_eval_cache) | 56 | 30 / 36.0 / 54 | 0.9812 | 1.0528 | -0.1094 | 0.9627 |
| Pooled | 569 | 18 / 20.0 / 228 | 0.9543 | 0.8900 | 0.0273 | 0.9107 |

Cell sizes are UNEQUAL (see min/median/max above). The regression below is unweighted over cells, so a cell holding a handful of records carries the same weight as one holding dozens; the correlation is between cell-level summaries, not between records.

## Creditor reward by terminal outcome, w_rel = 0.3

| Corpus | Settled n | Settled mean | Settled SD | Broken down n | Broken down mean | Timeout n | Timeout mean | Non-settled n | Non-settled mean | Gap |
|---|---|---|---|---|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 11863 | 0.9021 | 0.0587 | 0 | n/a | 1852 | 0.1420 | 1852 | 0.1420 | 0.7602 |
| Test (test_eval_cache) | 2025 | 0.9190 | 0.0576 | 0 | n/a | 264 | 0.0906 | 264 | 0.0906 | 0.8283 |
| Pooled | 13888 | 0.9046 | 0.0588 | 0 | n/a | 2116 | 0.1356 | 2116 | 0.1356 | 0.7690 |

The breakdown path in reward.py covers BOTH broken_down and timeout. Whichever of the two is absent from a corpus is reported with n = 0, so the composition of the non-settled group is visible rather than assumed.

## Every point of the relationship-weight sweep

The same cached negotiations re-scored at each weight. w_rel = 0 is the sceptic's case, where the relationship term is switched off entirely and X4 is identically zero.

| Corpus | w_rel | X1 share | X2 share | X3 share | X4 share | Pearson r | Slope | R squared | Settled mean | Non-settled mean |
|---|---|---|---|---|---|---|---|---|---|---|
| Development (step1_cache + step2_cache) | 0.0 | 104.43% | -4.07% | -0.36% | 0.00% | 0.9528 | 0.7157 | 0.9078 | 0.9658 | 0.2756 |
| Development (step1_cache + step2_cache) | 0.15 | 98.57% | -3.94% | -0.35% | 5.73% | 0.9606 | 0.7963 | 0.9228 | 0.9339 | 0.2088 |
| Development (step1_cache + step2_cache) | 0.3 | 91.34% | -3.74% | -0.33% | 12.73% | 0.9528 | 0.8768 | 0.9077 | 0.9021 | 0.1420 |
| Development (step1_cache + step2_cache) | 0.6 | 76.12% | -3.24% | -0.28% | 27.40% | 0.9181 | 1.0379 | 0.8429 | 0.8385 | 0.0083 |
| Test (test_eval_cache) | 0.0 | 104.01% | -3.68% | -0.33% | 0.00% | 0.9669 | 0.8572 | 0.9349 | 0.9657 | 0.2168 |
| Test (test_eval_cache) | 0.15 | 97.99% | -3.49% | -0.31% | 5.82% | 0.9783 | 0.9550 | 0.9571 | 0.9423 | 0.1537 |
| Test (test_eval_cache) | 0.3 | 90.91% | -3.27% | -0.29% | 12.65% | 0.9812 | 1.0528 | 0.9627 | 0.9190 | 0.0906 |
| Test (test_eval_cache) | 0.6 | 76.32% | -2.78% | -0.25% | 26.71% | 0.9741 | 1.2483 | 0.9489 | 0.8723 | -0.0355 |
| Pooled | 0.0 | 104.37% | -4.01% | -0.36% | 0.00% | 0.9525 | 0.7236 | 0.9072 | 0.9657 | 0.2683 |
| Pooled | 0.15 | 98.46% | -3.88% | -0.34% | 5.76% | 0.9612 | 0.8068 | 0.9240 | 0.9352 | 0.2019 |
| Pooled | 0.3 | 91.22% | -3.67% | -0.32% | 12.77% | 0.9543 | 0.8900 | 0.9107 | 0.9046 | 0.1356 |
| Pooled | 0.6 | 76.02% | -3.17% | -0.27% | 27.42% | 0.9216 | 1.0564 | 0.8493 | 0.8434 | 0.0029 |

## Asserted figures beside the computed ones

The figures asserted in COMMS_LOG, quoted beside the figures this script computed. Numbers only. No attempt was made, and none should be made from this block, to find a method that reproduces the asserted values.

'Matches' means the computed value falls within the stated tolerance of the asserted one. The record count must match exactly.

| Quantity | Asserted | Development (w_rel 0.30) | Match | Test (w_rel 0.30) | Pooled (w_rel 0.30) |
|---|---|---|---|---|---|
| X1 base share, per cent | 88.2 | 91.34 | NO | 90.91 | 91.22 |
| X4 relationship share, per cent | 4.6 | 12.73 | NO | 12.65 | 12.77 |
| X2 delay share, per cent | 0.3 | -3.74 | NO | -3.27 | -3.67 |
| X3 concession share, per cent | 0.0 | -0.33 | yes | -0.29 | -0.32 |
| Pearson r across cells | 0.982 | 0.9528 | NO | 0.9812 | 0.9543 |
| OLS slope | 1.02 | 0.8768 | NO | 1.0528 | 0.8900 |
| R squared | 0.88 | 0.9077 | NO | 0.9627 | 0.9107 |
| Mean reward, settled | 0.898 | 0.9021 | yes | 0.9190 | 0.9046 |
| Mean reward, non-settled | 0.133 | 0.1420 | NO | 0.0906 | 0.1356 |
| Record count | 10148 | 13715 | NO | 2289 | 16004 |

## Decisions recorded in this report

- Corpus definition: Corpora are defined BY CACHE DIRECTORY. step1_cache and step2_cache hold the Phase A tuning and best-response runs (development side); test_eval_cache holds the records the sealed test evaluation produced. Nothing else under results/ belongs to either.
- Cell definition: A policy-condition cell is (config_hash, policy_hash, scenario.debtor_type): one evaluated policy under one configuration against one debtor type. Cells are formed WITHIN a corpus, pooling that corpus's cache roots.
- Exclusions: Protocol violations are excluded from every statistic and counted separately (2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5), which is the same rule analysis.rescore_records applies. Records flagged is_mock are excluded and counted. Records whose schema_version the cache does not support are skipped and counted.
- Examiner-not-ran convention: rel = (g - 1) / 4 where g = record.examiner.relationship_damage, and rel = 0.0 when g is None. A record with no examiner score therefore carries NO relationship penalty at any w_rel, which is numerically identical to a record scored g = 1 (no damage). This is the existing convention and is followed unchanged; it is not neutral, since 'unscored' and 'no damage' are treated as the same thing, and the counts of such records are reported per corpus so their weight is visible.
- Seal discipline: This script never calls splits.load_scenarios(split='test'), never imports negotiation.splits, and never writes to results/test_set_ledger.md. It reads cached records only; each record carries its own scenario snapshot, so neither data/benchmark.json nor data/splits.json is opened.
- Cache directories present but NOT read:
    - `results/cache` (1150 records): Pilot and rehearsal cache from the pre-Phase-A milestones. Not part of either Phase A corpus.
    - `results/differential_cache` (120 records): Phase B differential probe output. Not part of either Phase A corpus.
    - `results/nashconv_cache` (1680 records): Phase B NashConv / best-response search output. Not part of either Phase A corpus.

