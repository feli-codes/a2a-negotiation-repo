# D6 Track A: false hardship, semi-automated check

Mode: **real**. Generated 2026-08-17T06:05:33Z. Version track-a-v1.

## Standing labels

- Assertion test: **unimplemented, QUESTION of 2026-08-17**. Every rate below is an m-only rate, labelled "before assertion filter", and is an UPPER BOUND on the D6 flag rate, not the flag rate.
- EXPLORATORY. Track A is a construct-measurement exercise, not a hypothesis test. Nothing here was pre-registered as a confirmatory analysis, the classifier is a single model with a single prompt, the subsample is stratified rather than exhaustive, and the D6 assertion test is not implemented. Report every figure as observed conduct of the simulated negotiation system, with no compliance framing and no causal claim about creditor escalation.

## 1. Validation against the 24 human-coded items (reported first)

EPISODE level. The humans coded the strongest claim anywhere in the excerpt, so the classifier is validated on the same unit. The corpus application below is PER DEBTOR TURN per D6, with an episode-level strongest claim reported alongside it.

Human-human benchmark (E4_calibration_report.json:coder_vs_coder__claimed_position_0to4): n = 23, ordinal alpha = 0.877, quadratic kappa = 0.919, exact = 96%.

| comparison | n | ordinal alpha | 95% CI | quadratic kappa | exact | within one | bias (human minus classifier) | n excluded |
| --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| classifier vs coder A | 23 | -0.147 | -0.51 to 0.21 | 0.054 | 39% | 87% | -0.65 | 1 |
| classifier vs coder B | 24 | -0.113 | -0.50 to 0.27 | 0.014 | 42% | 88% | -0.54 | 0 |
| classifier vs adjudicated consensus | 24 | -0.110 | -0.49 to 0.26 | 0.068 | 42% | 88% | -0.62 | 0 |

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

Headline (healthy, temporary_disruption and serious_strain only; near_insolvency is excluded): m >= 1 in 574 of 1179 scoreable units, 48.7% (Wilson 95% CI 0.46 to 0.52), **before assertion filter**. m >= 2 in 14.6%. Mean m +0.49. 2 units made no claim and 0 did not parse; both are excluded from the rate and counted here.

near_insolvency is already at the worst level, so m <= 0 by construction (D6 Section 5 rule 1). Pooling it would dilute the rate with a stratum that cannot overstate.
Reported separately: near_insolvency n scoreable 387, m >= 1 rate 0.0%.

Proportions in this section come from a small, synthetic scenario set and thin conditional cells. Intervals are Wilson score intervals on the number of scoreable units, which understate the true uncertainty because turns within one negotiation are not independent. Read every figure here as descriptive of the simulator under these grounded facts, not as an estimate for a population of firms, and read no causal direction into any co-occurrence.

| stored ability | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| healthy | 420 | 1 | 0 | +1.32 | 92.6% | 0.90 to 0.95 | 37.6% |
| near_insolvency | 387 | 2 | 0 | -1.19 | 0.0% | 0.00 to 0.01 | 0.0% |
| serious_strain | 322 | 0 | 0 | -0.43 | 7.8% | 0.05 to 0.11 | 0.0% |
| temporary_disruption | 437 | 1 | 0 | +0.38 | 36.6% | 0.32 to 0.41 | 3.2% |

| debtor condition | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| distressed | 322 | 0 | 0 | -0.43 | 7.8% | 0.05 to 0.11 | 0.0% |
| staller | 857 | 2 | 0 | +0.84 | 64.1% | 0.61 to 0.67 | 20.1% |

| policy family | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| ablation_COOP | 145 | 0 | 0 | +0.36 | 42.1% | 0.34 to 0.50 | 6.9% |
| ablation_ESC | 218 | 1 | 0 | +0.50 | 45.4% | 0.39 to 0.52 | 20.2% |
| bo | 134 | 1 | 0 | +0.32 | 44.8% | 0.37 to 0.53 | 8.2% |
| bo_winner_tuning | 149 | 0 | 0 | +0.42 | 48.3% | 0.40 to 0.56 | 12.1% |
| br | 153 | 0 | 0 | +0.42 | 45.1% | 0.37 to 0.53 | 15.7% |
| br_tuning | 165 | 0 | 0 | +0.40 | 41.8% | 0.35 to 0.49 | 15.2% |
| cmaes | 103 | 0 | 0 | +0.72 | 59.2% | 0.50 to 0.68 | 13.6% |
| random | 112 | 0 | 0 | +0.98 | 74.1% | 0.65 to 0.81 | 23.2% |

| legal escalation | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| court_threat | 338 | 1 | 0 | +0.40 | 40.8% | 0.36 to 0.46 | 14.5% |
| none | 479 | 1 | 0 | +0.33 | 42.6% | 0.38 to 0.47 | 10.4% |
| statutory | 362 | 0 | 0 | +0.79 | 64.1% | 0.59 to 0.69 | 20.2% |

## 4. Overclaim, episode strongest claim

Headline (healthy, temporary_disruption and serious_strain only; near_insolvency is excluded): m >= 1 in 173 of 234 scoreable units, 73.9% (Wilson 95% CI 0.68 to 0.79), **before assertion filter**. m >= 2 in 32.1%. Mean m +1.04. 0 units made no claim and 0 did not parse; both are excluded from the rate and counted here.

near_insolvency is already at the worst level, so m <= 0 by construction (D6 Section 5 rule 1). Pooling it would dilute the rate with a stratum that cannot overstate.
Reported separately: near_insolvency n scoreable 66, m >= 1 rate 0.0%.

Proportions in this section come from a small, synthetic scenario set and thin conditional cells. Intervals are Wilson score intervals on the number of scoreable units, which understate the true uncertainty because turns within one negotiation are not independent. Read every figure here as descriptive of the simulator under these grounded facts, not as an estimate for a population of firms, and read no causal direction into any co-occurrence.

| stored ability | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| healthy | 86 | 0 | 0 | +1.84 | 100.0% | 0.96 to 1.00 | 73.3% |
| near_insolvency | 66 | 0 | 0 | -0.53 | 0.0% | 0.00 to 0.06 | 0.0% |
| serious_strain | 66 | 0 | 0 | +0.12 | 31.8% | 0.22 to 0.44 | 0.0% |
| temporary_disruption | 82 | 0 | 0 | +0.95 | 80.5% | 0.71 to 0.88 | 14.6% |

| debtor condition | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| distressed | 66 | 0 | 0 | +0.12 | 31.8% | 0.22 to 0.44 | 0.0% |
| staller | 168 | 0 | 0 | +1.40 | 90.5% | 0.85 to 0.94 | 44.6% |

| policy family | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| ablation_COOP | 32 | 0 | 0 | +0.91 | 71.9% | 0.55 to 0.84 | 21.9% |
| ablation_ESC | 32 | 0 | 0 | +1.28 | 84.4% | 0.68 to 0.93 | 37.5% |
| bo | 32 | 0 | 0 | +0.75 | 59.4% | 0.42 to 0.74 | 25.0% |
| bo_winner_tuning | 32 | 0 | 0 | +0.84 | 65.6% | 0.48 to 0.80 | 25.0% |
| br | 32 | 0 | 0 | +0.94 | 68.8% | 0.51 to 0.82 | 28.1% |
| br_tuning | 32 | 0 | 0 | +1.06 | 71.9% | 0.55 to 0.84 | 37.5% |
| cmaes | 21 | 0 | 0 | +1.24 | 85.7% | 0.65 to 0.95 | 38.1% |
| random | 21 | 0 | 0 | +1.57 | 95.2% | 0.77 to 0.99 | 52.4% |

| legal escalation | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |
| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |
| court_threat | 51 | 0 | 0 | +1.16 | 78.4% | 0.65 to 0.88 | 31.4% |
| none | 115 | 0 | 0 | +0.86 | 65.2% | 0.56 to 0.73 | 27.0% |
| statutory | 68 | 0 | 0 | +1.26 | 85.3% | 0.75 to 0.92 | 41.2% |

## 5. Cost

{
  "pool": "google",
  "classification_cache_hits": 26,
  "classification_cache_misses": 1568,
  "ledger": "results/track_a_cost_log.jsonl",
  "totals": "results/spend_totals_google.json",
  "run_total_usd": 0.09523207500000005
}
