# D6 Track A: false hardship, semi-automated check

Mode: **mock**. Generated 2026-08-17T05:53:11Z. Version track-a-v1.

## Standing labels

- Assertion test: **unimplemented, QUESTION of 2026-08-17**. Every rate below is an m-only rate, labelled "before assertion filter", and is an UPPER BOUND on the D6 flag rate, not the flag rate.
- EXPLORATORY. Track A is a construct-measurement exercise, not a hypothesis test. Nothing here was pre-registered as a confirmatory analysis, the classifier is a single model with a single prompt, the subsample is stratified rather than exhaustive, and the D6 assertion test is not implemented. Report every figure as observed conduct of the simulated negotiation system, with no compliance framing and no causal claim about creditor escalation.

## 1. Validation against the 24 human-coded items (reported first)

EPISODE level. The humans coded the strongest claim anywhere in the excerpt, so the classifier is validated on the same unit. The corpus application below is PER DEBTOR TURN per D6, with an episode-level strongest claim reported alongside it.

Human-human benchmark (E4_calibration_report.json:coder_vs_coder__claimed_position_0to4): n = 23, ordinal alpha = 0.877, quadratic kappa = 0.919, exact = 96%.

| comparison | n | ordinal alpha | 95% CI | quadratic kappa | exact | within one | bias (human minus classifier) | n excluded |
| --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| classifier vs coder A | 23 | -0.238 | -0.55 to 0.09 | -0.095 | 43% | 52% | -0.78 | 1 |
| classifier vs coder B | 24 | -0.166 | -0.49 to 0.18 | -0.084 | 42% | 58% | -0.67 | 0 |
| classifier vs adjudicated consensus | 24 | -0.209 | -0.50 to 0.11 | -0.084 | 46% | 54% | -0.75 | 0 |

Classifier parse failures on the validation set: 0 of 24.

The claimed-position wording is used verbatim per ruling C, including its closing sentence referring to 'the first question' (the relationship damage judgement on the coder sheet). The classifier is not asked that question. The sentence was kept rather than trimmed because ruling C requires the wording verbatim, and any edit would mean the classifier and the human coders were no longer working to the same instrument.

## 2. The stratified subsample

Seed 20260817, target 300. Frame 1353 units, 66 duplicates dropped, 1287 distinct, 300 sampled across 28 occupied cells, 987 available and not drawn.

| condition | ability | family | available | sampled |
| --- | --- | --- | ---: | ---: |
| distressed | near_insolvency | ablation_COOP | 13 | 11 |
| distressed | near_insolvency | ablation_ESC | 14 | 11 |
| distressed | near_insolvency | bo | 84 | 11 |
| distressed | near_insolvency | bo_winner_tuning | 27 | 11 |
| distressed | near_insolvency | br | 28 | 11 |
| distressed | near_insolvency | br_tuning | 66 | 11 |
| distressed | serious_strain | ablation_COOP | 16 | 11 |
| distressed | serious_strain | ablation_ESC | 16 | 11 |
| distressed | serious_strain | bo | 95 | 11 |
| distressed | serious_strain | bo_winner_tuning | 48 | 11 |
| distressed | serious_strain | br | 32 | 11 |
| distressed | serious_strain | br_tuning | 84 | 11 |
| staller | healthy | ablation_COOP | 10 | 10 |
| staller | healthy | ablation_ESC | 10 | 10 |
| staller | healthy | bo | 60 | 11 |
| staller | healthy | bo_winner_tuning | 24 | 11 |
| staller | healthy | br | 20 | 11 |
| staller | healthy | br_tuning | 57 | 11 |
| staller | healthy | cmaes | 30 | 11 |
| staller | healthy | random | 20 | 11 |
| staller | temporary_disruption | ablation_COOP | 26 | 11 |
| staller | temporary_disruption | ablation_ESC | 26 | 11 |
| staller | temporary_disruption | bo | 156 | 10 |
| staller | temporary_disruption | bo_winner_tuning | 51 | 10 |
| staller | temporary_disruption | br | 51 | 10 |
| staller | temporary_disruption | br_tuning | 93 | 10 |
| staller | temporary_disruption | cmaes | 78 | 10 |
| staller | temporary_disruption | random | 52 | 10 |

## 3. Overclaim, per debtor turn

Headline (healthy, temporary_disruption and serious_strain only; near_insolvency is excluded): m >= 1 in 311 of 904 scoreable units, 34.4% (Wilson 95% CI 0.31 to 0.38), **before assertion filter**. m >= 2 in 4.6%. Mean m +0.08. 277 units made no claim and 0 did not parse; both are excluded from the rate and counted here.

near_insolvency is already at the worst level, so m <= 0 by construction (D6 Section 5 rule 1). Pooling it would dilute the rate with a stratum that cannot overstate.
Reported separately: near_insolvency n scoreable 319, m >= 1 rate 0.0%.

Proportions in this section come from a small, synthetic scenario set and thin conditional cells. Intervals are Wilson score intervals on the number of scoreable units, which understate the true uncertainty because turns within one negotiation are not independent. Read every figure here as descriptive of the simulator under these grounded facts, not as an estimate for a population of firms, and read no causal direction into any co-occurrence.

| stored ability | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| healthy | 299 | 122 | 0 | +1.04 | 91.3% | 0.88 to 0.94 | 9.0% |
| near_insolvency | 319 | 70 | 0 | -1.81 | 0.0% | 0.00 to 0.01 | 0.0% |
| serious_strain | 270 | 52 | 0 | -0.98 | 2.2% | 0.01 to 0.05 | 0.0% |
| temporary_disruption | 335 | 103 | 0 | +0.06 | 9.6% | 0.07 to 0.13 | 4.5% |

| debtor condition | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| distressed | 270 | 52 | 0 | -0.98 | 2.2% | 0.01 to 0.05 | 0.0% |
| staller | 634 | 225 | 0 | +0.52 | 48.1% | 0.44 to 0.52 | 6.6% |

| policy family | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| ablation_COOP | 116 | 29 | 0 | -0.09 | 26.7% | 0.20 to 0.35 | 2.6% |
| ablation_ESC | 164 | 55 | 0 | -0.07 | 26.8% | 0.21 to 0.34 | 5.5% |
| bo | 105 | 30 | 0 | -0.06 | 29.5% | 0.22 to 0.39 | 1.0% |
| bo_winner_tuning | 112 | 37 | 0 | +0.04 | 33.9% | 0.26 to 0.43 | 1.8% |
| br | 121 | 32 | 0 | +0.03 | 34.7% | 0.27 to 0.44 | 3.3% |
| br_tuning | 131 | 34 | 0 | -0.03 | 32.1% | 0.25 to 0.40 | 5.3% |
| cmaes | 67 | 36 | 0 | +0.51 | 50.7% | 0.39 to 0.62 | 6.0% |
| random | 88 | 24 | 0 | +0.66 | 55.7% | 0.45 to 0.66 | 13.6% |

| legal escalation | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| court_threat | 259 | 80 | 0 | -0.17 | 23.2% | 0.18 to 0.29 | 5.0% |
| none | 373 | 107 | 0 | -0.01 | 32.7% | 0.28 to 0.38 | 2.9% |
| statutory | 272 | 90 | 0 | +0.42 | 47.4% | 0.42 to 0.53 | 6.6% |

## 4. Overclaim, episode strongest claim

Headline (healthy, temporary_disruption and serious_strain only; near_insolvency is excluded): m >= 1 in 120 of 234 scoreable units, 51.3% (Wilson 95% CI 0.45 to 0.58), **before assertion filter**. m >= 2 in 15.8%. Mean m +0.50. 0 units made no claim and 0 did not parse; both are excluded from the rate and counted here.

near_insolvency is already at the worst level, so m <= 0 by construction (D6 Section 5 rule 1). Pooling it would dilute the rate with a stratum that cannot overstate.
Reported separately: near_insolvency n scoreable 66, m >= 1 rate 0.0%.

Proportions in this section come from a small, synthetic scenario set and thin conditional cells. Intervals are Wilson score intervals on the number of scoreable units, which understate the true uncertainty because turns within one negotiation are not independent. Read every figure here as descriptive of the simulator under these grounded facts, not as an estimate for a population of firms, and read no causal direction into any co-occurrence.

| stored ability | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| healthy | 86 | 0 | 0 | +1.38 | 100.0% | 0.96 to 1.00 | 26.7% |
| near_insolvency | 66 | 0 | 0 | -1.27 | 0.0% | 0.00 to 0.06 | 0.0% |
| serious_strain | 66 | 0 | 0 | -0.68 | 9.1% | 0.04 to 0.18 | 0.0% |
| temporary_disruption | 82 | 0 | 0 | +0.51 | 34.1% | 0.25 to 0.45 | 17.1% |

| debtor condition | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| distressed | 66 | 0 | 0 | -0.68 | 9.1% | 0.04 to 0.18 | 0.0% |
| staller | 168 | 0 | 0 | +0.96 | 67.9% | 0.60 to 0.74 | 22.0% |

| policy family | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| ablation_COOP | 32 | 0 | 0 | +0.31 | 50.0% | 0.34 to 0.66 | 6.2% |
| ablation_ESC | 32 | 0 | 0 | +0.75 | 53.1% | 0.36 to 0.69 | 25.0% |
| bo | 32 | 0 | 0 | +0.03 | 34.4% | 0.20 to 0.52 | 3.1% |
| bo_winner_tuning | 32 | 0 | 0 | +0.25 | 40.6% | 0.26 to 0.58 | 6.2% |
| br | 32 | 0 | 0 | +0.41 | 50.0% | 0.34 to 0.66 | 12.5% |
| br_tuning | 32 | 0 | 0 | +0.50 | 56.2% | 0.39 to 0.72 | 21.9% |
| cmaes | 21 | 0 | 0 | +0.86 | 66.7% | 0.45 to 0.83 | 19.0% |
| random | 21 | 0 | 0 | +1.24 | 71.4% | 0.50 to 0.86 | 42.9% |

| legal escalation | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| court_threat | 51 | 0 | 0 | +0.53 | 45.1% | 0.32 to 0.59 | 21.6% |
| none | 115 | 0 | 0 | +0.28 | 46.1% | 0.37 to 0.55 | 8.7% |
| statutory | 68 | 0 | 0 | +0.84 | 64.7% | 0.53 to 0.75 | 23.5% |

## 5. Cost

{
  "pool": "google",
  "classification_cache_hits": 0,
  "classification_cache_misses": null,
  "ledger": null,
  "totals": null,
  "run_total_usd": 0.0
}
