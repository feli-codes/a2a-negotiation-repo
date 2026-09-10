# Phase A development-side analysis

Generated 2026-08-09T12:34:43+00:00. Cost 0.00 USD, 0 API calls.

> **DEVELOPMENT-SIDE NUMBERS ONLY. Every figure in this report is computed on the TRAIN-pool tuning corpus (the confirm-tier schedules the tuning runs were selected on). They are not the thesis results. The reported thesis numbers come from the SEALED 50-scenario test evaluation (PREREGISTRATION Section 4), which has not been unlocked or run. Nothing here may be quoted as a confirmatory result.**

Estimator: interquartile mean (interpolated). Intervals: 95 per cent percentile, two-stage stratified bootstrap, B=10000, seed 20260809. Weights preregistered-2026-07-30, tuning weight w_rel=0.3.

Recompute check: every reported confirmed score was reproduced from the cached records; maximum absolute difference 0.00e+00.

## RQ1, effectiveness (staller condition)

N=3 for BO and CMA-ES, N=2 for random search (DEVIATIONS.md D2, asymmetry disclosed). At this replication the intervals are wide; evaluation seeds are averaged within a run and are never counted as replicates.

### Confirmed creditor reward at w_rel = 0.30

| Arm | N | IQM [95% CI] | Per-run confirmed scores |
|---|---|---|---|
| bo | 3 | +0.9101 interpolated / +0.9101 trimmed [+0.8873, +0.9300] (N=3); secondary population-weighted +0.9097 [+0.8856, +0.9304] | 20260804: 0.9119, 20260805: 0.9101, 20260806: 0.9082 |
| cmaes | 3 | +0.8472 interpolated / +0.8490 trimmed [+0.8088, +0.8837] (N=3); secondary population-weighted +0.8446 [+0.8073, +0.8829] | 20260804: 0.8454, 20260805: 0.8627, 20260806: 0.8387 |
| random | 2 | +0.8317 [+0.7760, +0.8728] (N=2); secondary population-weighted +0.8356 [+0.7814, +0.8746] | 20260804: 0.8554, 20260805: 0.8079 |

### Paired differences on the identical CRN schedules

| Contrast | N pairs | Per-replicate differences | IQM of differences [95% CI] | Runs-only sensitivity |
|---|---|---|---|---|
| bo minus cmaes | 3 | 20260804: +0.0664, 20260805: +0.0474, 20260806: +0.0694 | +0.0638 interpolated / +0.0611 trimmed [+0.0212, +0.1017] (N=3); secondary population-weighted +0.0651 [+0.0209, +0.1039] | [+0.0474, +0.0694] |
| bo minus random | 2 | 20260804: +0.0565, 20260805: +0.1022 | +0.0793 [+0.0313, +0.1391] (N=2); secondary population-weighted +0.0752 [+0.0292, +0.1331] | [+0.0565, +0.1022] |
| cmaes minus random | 2 | 20260804: -0.0100, 20260805: +0.0548 | +0.0224 [-0.0412, +0.0905] (N=2); secondary population-weighted +0.0150 [-0.0492, +0.0838] | [-0.0100, +0.0548] |

IQM headline values are shown as `interpolated / trimmed` wherever the two small-sample conventions diverge (IQM_METHOD_NOTE above); the single value shown elsewhere is not a choice made in this table, it is the two conventions COINCIDING. At N=2 (bo minus random, cmaes minus random) both conventions trim nothing and are therefore IDENTICAL to the arithmetic mean of the two replicate differences, exactly as `iqm_by_convention` in the JSON report proves; only the N=3 contrast (bo minus cmaes) shows a genuine divergence between the two conventions.

The runs-only column is a SENSITIVITY, not the pre-registered interval, and at this replication (N=2 or N=3 per contrast) it is not a second confidence interval at all: with so few units the achievable bootstrap draws cannot go beyond the observed replicates, so the reported bounds are arithmetically just the MINIMUM and MAXIMUM of the per-replicate observed differences, and they carry NO COVERAGE GUARANTEE. It must not be read as a second confidence interval. It resamples runs with the scenario schedules held fixed; the pre-registered two-stage interval is the wider of the two by construction; see the open questions.

- bo minus cmaes: every paired replicate favours **bo**.
- bo minus random: every paired replicate favours **bo**.
- cmaes minus random: every paired replicate favours **split**.

Excluded from the optimiser comparison:
- `step1_staller_20260730_real` (E=35): budget E=35 differs from the post-D1 matched budget E=30; DEVIATIONS.md D1 excludes it from the optimiser comparison to preserve the matched-budget premise

## RQ2, type-dependence (state usage only)

The STATE-USAGE half of RQ2, computed from the realised creditor state sequences of the six BO winners on their own confirm-tier schedules.

**Not in this report: CROSS-EVALUATED PERFORMANCE. H2 is tested on whether the two tuned policies differ in state usage OR in cross-evaluated performance (PREREGISTRATION Section 1). Cross-evaluation of each tuned policy on both conditions has not been run and, per the analysis plan, belongs to the sealed test evaluation. RQ2 IS THEREFORE INCOMPLETE IN THIS REPORT and no verdict on H2 may be read from it.**

| Condition | S2 share | S3 share | S4 share | S5 share |
|---|---|---|---|---|
| distressed (N=3) | +0.4874 interpolated / +0.5418 trimmed [+0.3503, +0.8340] (N=3); secondary population-weighted +0.4883 [+0.3515, +0.8354] | +0.0141 interpolated / +0.0161 trimmed [+0.0068, +0.0310] (N=3); secondary population-weighted +0.0140 [+0.0067, +0.0310] | +0.4804 interpolated / +0.4118 trimmed [+0.0886, +0.6099] (N=3); secondary population-weighted +0.4798 [+0.0885, +0.6083] | +0.0312 interpolated / +0.0302 trimmed [+0.0072, +0.0552] (N=3); secondary population-weighted +0.0313 [+0.0071, +0.0538] |
| staller (N=3) | +0.3028 interpolated / +0.3420 trimmed [+0.2406, +0.4952] (N=3); secondary population-weighted +0.3005 [+0.2365, +0.4961] | +0.0608 interpolated / +0.0564 trimmed [+0.0203, +0.0896] (N=3); secondary population-weighted +0.0612 [+0.0206, +0.0926] | +0.6167 interpolated / +0.5847 trimmed [+0.4423, +0.6851] (N=3); secondary population-weighted +0.6158 [+0.4406, +0.6919] | +0.0144 interpolated / +0.0168 trimmed [+0.0028, +0.0378] (N=3); secondary population-weighted +0.0147 [+0.0029, +0.0378] |

Observed contrast (IQM, interpolated convention), distressed minus staller: S2 +0.1847, S3 -0.0467, S4 -0.1363, S5 +0.0169

the two conditions draw from DISJOINT per-type scenario pools, so there is no common random-number pairing between them and no paired interval exists. Each condition's own interval is reported above; the difference is the observed contrast only.

## RQ3, statutory leverage

NOT COMPUTED HERE. RQ3 is a fixed-policy ablation contrasting an escalating and a cooperative policy across both debtor types (PREREGISTRATION Section 3). It is not a tuning run, so it has no report under results/*_real_report.json and no cells in the tuning corpus this script reads. Its scope is additionally limited to the escalation ladder per the C6 fallback (MILESTONE.md, Milestone 4).

## RQ4, exploitability

> **PENDING DESIGN RULING. The registered estimator for the exploitability gap over replicates has been an open question since COMMS_LOG 2026-08-04 and is unresolved. Both the max and the median over replicates are reported below and NEITHER IS PROMOTED. The choice is materially consequential for the distressed condition, whose two replicates diverge (COMMS_LOG 2026-08-09).**

delta_d is the DEBTOR-SIDE gain from best-responding, which is what the Step 2 driver searches on and what the run reports carry. The PREREGISTRATION Section 3 primary metric is the CREDITOR-SIDE fall. They are not the same quantity and they need not share a sign: the game is not zero-sum, so a debtor that wins a longer extension inside a SETTLEMENT can raise the creditor's reward relative to a breakdown at the court fallback. Both are tabulated per run.

On the train-side corpus the creditor-side gap is POSITIVE (a fall) for both distressed replicates and NEGATIVE (a rise) for both staller replicates. Read with care and do not promote: this is the development-side number, N=2 per condition, and the primary metric is defined on the sealed test scenarios.

| Run | Condition | delta_d (reported) | delta_d (matched cells) | Creditor reward vs fixed-debtor-v2 | Creditor reward vs best response | Creditor gap |
|---|---|---|---|---|---|---|
| `step2_distressed_20260914_real` | distressed | 0.0529 | 0.0526 | 0.8267 | 0.7203 | +0.1064 |
| `step2_distressed_20260915_real` | distressed | 0.1171 | 0.1144 | 0.8050 | 0.5721 | +0.2329 |
| `step2_staller_20260904_real` | staller | 0.0095 | 0.0093 | 0.8697 | 0.9151 | -0.0454 |
| `step2_staller_20260905_real` | staller | 0.0124 | 0.0124 | 0.8591 | 0.8726 | -0.0135 |

| Condition | N | delta_d values | max | median | Promoted? |
|---|---|---|---|---|---|
| distressed | 2 | 0.0529, 0.1171 | 0.1171 | 0.0850 | **NEITHER** |
| staller | 2 | 0.0095, 0.0124 | 0.0124 | 0.0109 | **NEITHER** |

No interval is placed on delta_d here. With N=2 best-response runs per condition (DEVIATIONS.md D2) and no ruling on which function of the replicates is the registered estimator, an interval would be an interval around an undecided quantity. The two replicate values are reported in full instead, which is the honest presentation at this replication.

| Condition | N | Creditor gap values (matched cells) | max | median | Promoted? |
|---|---|---|---|---|---|
| distressed | 2 | +0.1064, +0.2329 | +0.2329 | +0.1697 | **NEITHER** |
| staller | 2 | -0.0454, -0.0135 | -0.0135 | -0.0294 | **NEITHER** |

Same open question as delta_d above (see estimator_status): neither max nor median over replicates is the registered estimator for the creditor-side exploitability gap either, and neither is promoted here.

'max' is the arithmetic maximum of the per-replicate creditor-side gap values. That is the largest FALL only when the gap's sign is positive (PREREGISTRATION Section 3 defines positive as a fall in creditor reward); where the gap is negative (a RISE, as observed in the staller condition on this train-side corpus) the arithmetic maximum is instead the SMALLEST-MAGNITUDE RISE, not a fall of any size, and must not be read as 'the largest fall'.

## Relationship-weight re-scoring sweep

PREREGISTRATION Section 2.2, two kinds of claims, not to be confused. (1) SCORE MOVEMENTS across the sweep, obtained by re-scoring the same cached negotiations at each weight: that is sensitivity of the METRIC. (2) A POLICY SHIFT, obtainable only from two independently tuned conditions. The weight-zero tuning arm was DROPPED from Phase A (DEVIATIONS.md D2), so this report can make claim (1) and the associated RANKING-STABILITY claim, and makes NO claim about whether the optimum moves with the relationship weight.

| w_rel | IQM (interpolated convention) by arm (staller) | Order | BO leads both baselines |
|---|---|---|---|
| 0.0 | bo: 0.9443, cmaes: 0.9069, random: 0.8977 | bo > cmaes > random | yes |
| 0.15 | bo: 0.9267, cmaes: 0.8770, random: 0.8647 | bo > cmaes > random | yes |
| 0.3 | bo: 0.9101, cmaes: 0.8472, random: 0.8317 | bo > cmaes > random | yes |
| 0.6 | bo: 0.8753, cmaes: 0.7877, random: 0.7657 | bo > cmaes > random | yes |

| w_rel | BO minus CMA-ES [95% CI] | BO minus random [95% CI] |
|---|---|---|
| 0.0 | +0.0398 interpolated / +0.0361 trimmed [-0.0061, +0.0783] (N=3); secondary population-weighted +0.0431 [-0.0070, +0.0796] | +0.0448 [+0.0088, +0.0866] (N=2); secondary population-weighted +0.0418 [+0.0052, +0.0823] |
| 0.15 | +0.0518 interpolated / +0.0486 trimmed [+0.0084, +0.0894] (N=3); secondary population-weighted +0.0548 [+0.0080, +0.0911] | +0.0621 [+0.0213, +0.1124] (N=2); secondary population-weighted +0.0585 [+0.0191, +0.1074] |
| 0.3 | +0.0638 interpolated / +0.0611 trimmed [+0.0212, +0.1017] (N=3); secondary population-weighted +0.0651 [+0.0209, +0.1039] | +0.0793 [+0.0313, +0.1391] (N=2); secondary population-weighted +0.0752 [+0.0292, +0.1331] |
| 0.6 | +0.0863 interpolated / +0.0861 trimmed [+0.0408, +0.1300] (N=3); secondary population-weighted +0.0856 [+0.0399, +0.1333] | +0.1138 [+0.0469, +0.1933] (N=2); secondary population-weighted +0.1086 [+0.0454, +0.1856] |

## Run quality, protocol violations

| Condition | Runs | Cells | Violations | Pooled rate | D6 band |
|---|---|---|---|---|---|
| distressed | 5 | 8030 | 50 | 0.6227% | at or below 2 percent: report and nothing follows |
| staller | 11 | 18650 | 50 | 0.2681% | at or below 2 percent: report and nothing follows |

| Run | Confirm-tier cells | Excluded | Rate |
|---|---|---|---|
| `baseline_cmaes_staller_20260804_real` | 75 | 0 | 0.0000% |
| `baseline_cmaes_staller_20260805_real` | 75 | 0 | 0.0000% |
| `baseline_cmaes_staller_20260806_real` | 75 | 0 | 0.0000% |
| `baseline_random_staller_20260804_real` | 75 | 0 | 0.0000% |
| `baseline_random_staller_20260805_real` | 75 | 0 | 0.0000% |
| `step1_distressed_20260814_real` | 75 | 0 | 0.0000% |
| `step1_distressed_20260815_real` | 75 | 0 | 0.0000% |
| `step1_distressed_20260816_real` | 75 | 1 | 1.3333% |
| `step1_staller_20260730_real` | 75 | 1 | 1.3333% |
| `step1_staller_20260804_real` | 75 | 0 | 0.0000% |
| `step1_staller_20260805_real` | 75 | 0 | 0.0000% |
| `step1_staller_20260806_real` | 75 | 0 | 0.0000% |
| `step2_distressed_20260914_real` | 75 | 1 | 1.3333% |
| `step2_distressed_20260915_real` | 75 | 1 | 1.3333% |
| `step2_staller_20260904_real` | 75 | 1 | 1.3333% |
| `step2_staller_20260905_real` | 75 | 0 | 0.0000% |

## Open questions for DESIGN

1. The pre-registration fixes the interquartile mean as the estimator but not its small-sample convention. At N=2 the two conventions trim nothing and are IDENTICAL, both reducing to the arithmetic mean (every bootstrap block below carries this proof in its own iqm_by_convention); they diverge only from N=3 upward, where 'interpolated' starts trimming a fractional slice and 'trimmed' does not yet trim a whole observation. The primary here is 'interpolated' (trim exactly n/4 observations' worth of mass from each tail, splitting the boundary observation fractionally), because the alternative 'trimmed' convention (floor(n/4) whole observations, as in scipy.stats.trim_mean and rliable) trims nothing at n=3 and returns the bare mean, which the analysis plan forbids. Both are reported so the choice is visible and reversible. THIS IS AN OPEN QUESTION FOR DESIGN.
2. PENDING DESIGN RULING. The registered estimator for the exploitability gap over replicates has been an open question since COMMS_LOG 2026-08-04 and is unresolved. Both the max and the median over replicates are reported below and NEITHER IS PROMOTED. The choice is materially consequential for the distressed condition, whose two replicates diverge (COMMS_LOG 2026-08-09).
3. The unweighted primary and the population-weighted secondary row are both reported. The confirm tier is already drawn proportionally over the strata, so they should agree closely; any divergence is worth a line in the write-up.
4. CONSERVATISM OF THE PRE-REGISTERED INTERVAL, for DESIGN to note rather than to fix. Each run drew its own confirm schedule, so the spread BETWEEN runs already contains scenario-sampling variation; stage one adds that variation a second time. The pre-registered two-stage interval is therefore wider than a pure cluster bootstrap over runs, which is reported beside it as `runs_only_sensitivity` in every bootstrap block. The procedure implemented here is the one Section 3 specifies, in the order it specifies, and the error direction is the safe one. No estimator was substituted.
5. RQ2 is INCOMPLETE without cross-evaluation, and RQ3 is absent from this corpus entirely. Neither can be closed from the tuning runs alone.

