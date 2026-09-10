# BATNA sensitivity, design section 3.3

BATNA SENSITIVITY, design section 3.3. ZERO COST, NO API CALL, NO UNLOCK. Every figure is a re-scoring of the already-cached records of the sealed 50-scenario test evaluation through reward.score under perturbed court-fallback weights held in memory only. config/weights.json is FROZEN and is never written; results/test_set_ledger.md is never appended to; no negotiation is run and no token is spent.

Generated 2026-08-31T21:57:20+00:00.

## Verdict

**RQ3 SURVIVES the BATNA sensitivity.** 42 of 42 perturbed settings satisfy both clauses of the pre-fixed criterion at w_rel = 0.3, S3.

Across the whole supplementary sweep (336 setting x w_rel x seed-count cells), the criterion holds everywhere.

The promoted estimate and the interquartile mean reach the same verdict in every setting.

## The survival criterion, quoted verbatim

> SURVIVAL CRITERION, FIXED NOW AND BEFORE THE NUMBERS EXIST, so it cannot be read as chosen afterwards: sign preservation of COOP minus ESC in BOTH conditions, and preservation of the ordering that the distressed effect exceeds the staller one. No magnitude threshold, because there is no basis for one.

Provenance: COMMS_LOG.md, design entry of 2026-08-23 headed '2026-08-23 DESIGN: THE TEST-SIDE ANALYSIS PASS IS COMMISSIONED. THE RQ4 ESTIMATOR QUESTION IS RULED. ZERO COST, AND IT IS NOW THE CRITICAL PATH.', paragraph 'AND THE BATNA SENSITIVITY'. The criterion was written by the design layer BEFORE this script existed and before any perturbed number had been computed; nothing in it was chosen after seeing a result.

Evaluated at w_rel = 0.3, S3, on the promoted point estimate.

## The baseline this is anchored to

| seed set | condition | COOP minus ESC | 95 per cent interval | interquartile mean | matched cells | scenarios |
| --- | --- | ---: | :---: | ---: | ---: | ---: |
| S2 | staller | +0.2876 | [+0.2318, +0.3486] | +0.2967 | 36 | 18 |
| S2 | distressed | +0.4758 | [+0.3676, +0.5741] | +0.4596 | 29 | 15 |
| S3 | staller | +0.3007 | [+0.2557, +0.3442] | +0.3062 | 54 | 18 |
| S3 | distressed | +0.4002 | [+0.2967, +0.5085] | +0.4178 | 44 | 15 |

results/test_side_analysis_report.json, key rq3.by_seed_set.<S2|S3>.by_condition.<condition>.coop_minus_esc.scenario_stage_only, which carries the 95 per cent stratified bootstrap interval. No interval is recomputed here.

Cross-check at the unperturbed weights: PASSED, maximum absolute divergence 5.551e-17 against a tolerance of 1e-09, over 16 checks.

## What the perturbation can move

SETTLED RECORDS ARE BATNA-INVARIANT BY CONSTRUCTION. None of the five perturbed groups appears anywhere in the settlement branch of reward.score, so a settled cell scores identically at every setting in this grid. The COOP-minus-ESC contrast can move only through the NON-SETTLED cells, whose counts per condition and per arm are reported below. That asymmetry is itself the mechanism under test: ESC times out far more often than COOP, so ESC carries far more exposure to the court-fallback parameters than COOP does.

| condition | arm | grid cells | settled | timeout | violations | non-settled cells | non-settled scenarios |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| staller | COOP | 54 | 50 | 4 | 0 | 4 | 4 |
| staller | ESC | 54 | 31 | 23 | 0 | 23 | 15 |
| distressed | COOP | 45 | 37 | 7 | 1 | 7 | 6 |
| distressed | ESC | 45 | 23 | 22 | 0 | 22 | 12 |

| condition | matched cells (S3) | non-settled COOP | non-settled ESC | movable cells |
| --- | ---: | ---: | ---: | ---: |
| staller | 54 | 4 | 23 | 26 |
| distressed | 44 | 7 | 22 | 24 |

'BREAKDOWN' HERE MEANS TIMEOUT. reward.score routes both broken_down and timeout outcomes down the same court-fallback branch, and in these block D caches EVERY non-settled record is a TIMEOUT: the debtor never emitted a walk_away. The perturbations therefore bite through timeouts, not through walk-aways. A reader meeting the word 'breakdown' in the reward code should read it as 'the court-fallback path', which is reached here only by running out of rounds.

## The grid at w_rel = 0.3, S3 (the criterion setting)

corner:XXXXX reads L (0.5x) or H (1.5x) for the five groups in the order p_enforce, p_ccj, delta_court, c_court, court_days.

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.3007 | + | +0.4002 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.3699 | + | +0.4224 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.2314 | + | +0.3780 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.3007 | + | +0.4002 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.3007 | + | +0.4002 | + | yes | PASS |
| `single:delta_court@0.5` | +0.3699 | + | +0.4224 | + | yes | PASS |
| `single:delta_court@1.5` | +0.2314 | + | +0.3780 | + | yes | PASS |
| `single:c_court@0.5` | +0.2947 | + | +0.3946 | + | yes | PASS |
| `single:c_court@1.5` | +0.3067 | + | +0.4058 | + | yes | PASS |
| `single:court_days@0.5` | +0.3007 | + | +0.4002 | + | yes | PASS |
| `single:court_days@1.5` | +0.3007 | + | +0.4002 | + | yes | PASS |
| `corner:LLLLL` | +0.3985 | + | +0.4280 | + | yes | PASS |
| `corner:LLLLH` | +0.3985 | + | +0.4280 | + | yes | PASS |
| `corner:LLLHL` | +0.4106 | + | +0.4391 | + | yes | PASS |
| `corner:LLLHH` | +0.4106 | + | +0.4391 | + | yes | PASS |
| `corner:LLHLL` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:LLHLH` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:LLHHL` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:LLHHH` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:LHLLL` | +0.3985 | + | +0.4280 | + | yes | PASS |
| `corner:LHLLH` | +0.3985 | + | +0.4280 | + | yes | PASS |
| `corner:LHLHL` | +0.4106 | + | +0.4391 | + | yes | PASS |
| `corner:LHLHH` | +0.4106 | + | +0.4391 | + | yes | PASS |
| `corner:LHHLL` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:LHHLH` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:LHHHL` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:LHHHH` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:HLLLL` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:HLLLH` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:HLLHL` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:HLLHH` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:HLHLL` | +0.1215 | + | +0.3391 | + | yes | PASS |
| `corner:HLHLH` | +0.1215 | + | +0.3391 | + | yes | PASS |
| `corner:HLHHL` | +0.1335 | + | +0.3502 | + | yes | PASS |
| `corner:HLHHH` | +0.1335 | + | +0.3502 | + | yes | PASS |
| `corner:HHLLL` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:HHLLH` | +0.3293 | + | +0.4058 | + | yes | PASS |
| `corner:HHLHL` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:HHLHH` | +0.3413 | + | +0.4169 | + | yes | PASS |
| `corner:HHHLL` | +0.1215 | + | +0.3391 | + | yes | PASS |
| `corner:HHHLH` | +0.1215 | + | +0.3391 | + | yes | PASS |
| `corner:HHHHL` | +0.1335 | + | +0.3502 | + | yes | PASS |
| `corner:HHHHH` | +0.1335 | + | +0.3502 | + | yes | PASS |

## Worst case

The perturbation that comes closest to breaking each clause at the headline setting. Clause (a) is closest to failing where the smaller of the two contrasts is smallest; clause (b) where the distressed-minus-staller gap is smallest.

- Clause (a), sign: closest is `corner:HLHLL`, where the smaller contrast is still +0.1215 (staller +0.1215, distressed +0.3391).
- Clause (b), ordering: closest is `corner:LLLHL`, where distressed minus staller is +0.0285 (staller +0.4106, distressed +0.4391).

No perturbed setting fails either clause at the criterion setting.

## Supplementary: the other w_rel points and the S = 2 column

SEED COUNTS. S2 is seeds {1,2}, S3 is seeds {1,2,3}; the S=2 column is taken by narrowing the same three-seed rows, never by mixing report families. Seeds are averaged inside the score and are never counted as replicates. THE CRITERION IS EVALUATED ON S=3, because S=3 is the complete evaluation the 2026-08-19 third-seed top-up paid for and S=2 is a strict subset of it; S=2 is shown throughout only for the uniform both-seed-counts presentation convention this project reports under.

| w_rel | seed set | settings passing | staller range | distressed range |
| ---: | --- | ---: | :---: | :---: |
| 0 | S2 | 42/42 | [+0.0184, +0.2979] | [+0.2906, +0.4180] |
| 0 | S3 | 42/42 | [+0.0271, +0.3161] | [+0.2374, +0.3374] |
| 0.15 | S2 | 42/42 | [+0.0664, +0.3458] | [+0.3444, +0.4717] |
| 0.15 | S3 | 42/42 | [+0.0743, +0.3634] | [+0.2883, +0.3883] |
| 0.3 | S2 | 42/42 | [+0.1143, +0.3937] | [+0.3981, +0.5255] |
| 0.3 | S3 | 42/42 | [+0.1215, +0.4106] | [+0.3391, +0.4391] |
| 0.6 | S2 | 42/42 | [+0.2101, +0.4896] | [+0.5056, +0.6330] |
| 0.6 | S3 | 42/42 | [+0.2159, +0.5050] | [+0.4408, +0.5408] |

### w_rel = 0, S2

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.1918 | + | +0.3683 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.2590 | + | +0.3963 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.1246 | + | +0.3403 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.1918 | + | +0.3683 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.1918 | + | +0.3683 | + | yes | PASS |
| `single:delta_court@0.5` | +0.2590 | + | +0.3963 | + | yes | PASS |
| `single:delta_court@1.5` | +0.1246 | + | +0.3403 | + | yes | PASS |
| `single:c_court@0.5` | +0.1865 | + | +0.3606 | + | yes | PASS |
| `single:c_court@1.5` | +0.1971 | + | +0.3760 | + | yes | PASS |
| `single:court_days@0.5` | +0.1918 | + | +0.3683 | + | yes | PASS |
| `single:court_days@1.5` | +0.1918 | + | +0.3683 | + | yes | PASS |
| `corner:LLLLL` | +0.2873 | + | +0.4026 | + | yes | PASS |
| `corner:LLLLH` | +0.2873 | + | +0.4026 | + | yes | PASS |
| `corner:LLLHL` | +0.2979 | + | +0.4180 | + | yes | PASS |
| `corner:LLLHH` | +0.2979 | + | +0.4180 | + | yes | PASS |
| `corner:LLHLL` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:LLHLH` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:LLHHL` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:LLHHH` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:LHLLL` | +0.2873 | + | +0.4026 | + | yes | PASS |
| `corner:LHLLH` | +0.2873 | + | +0.4026 | + | yes | PASS |
| `corner:LHLHL` | +0.2979 | + | +0.4180 | + | yes | PASS |
| `corner:LHLHH` | +0.2979 | + | +0.4180 | + | yes | PASS |
| `corner:LHHLL` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:LHHLH` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:LHHHL` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:LHHHH` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:HLLLL` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:HLLLH` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:HLLHL` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:HLLHH` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:HLHLL` | +0.0184 | + | +0.2906 | + | yes | PASS |
| `corner:HLHLH` | +0.0184 | + | +0.2906 | + | yes | PASS |
| `corner:HLHHL` | +0.0290 | + | +0.3060 | + | yes | PASS |
| `corner:HLHHH` | +0.0290 | + | +0.3060 | + | yes | PASS |
| `corner:HHLLL` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:HHLLH` | +0.2201 | + | +0.3746 | + | yes | PASS |
| `corner:HHLHL` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:HHLHH` | +0.2307 | + | +0.3900 | + | yes | PASS |
| `corner:HHHLL` | +0.0184 | + | +0.2906 | + | yes | PASS |
| `corner:HHHLH` | +0.0184 | + | +0.2906 | + | yes | PASS |
| `corner:HHHHL` | +0.0290 | + | +0.3060 | + | yes | PASS |
| `corner:HHHHH` | +0.0290 | + | +0.3060 | + | yes | PASS |

### w_rel = 0, S3

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.2062 | + | +0.2985 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.2755 | + | +0.3208 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.1370 | + | +0.2763 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.2062 | + | +0.2985 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.2062 | + | +0.2985 | + | yes | PASS |
| `single:delta_court@0.5` | +0.2755 | + | +0.3208 | + | yes | PASS |
| `single:delta_court@1.5` | +0.1370 | + | +0.2763 | + | yes | PASS |
| `single:c_court@0.5` | +0.2002 | + | +0.2930 | + | yes | PASS |
| `single:c_court@1.5` | +0.2122 | + | +0.3041 | + | yes | PASS |
| `single:court_days@0.5` | +0.2062 | + | +0.2985 | + | yes | PASS |
| `single:court_days@1.5` | +0.2062 | + | +0.2985 | + | yes | PASS |
| `corner:LLLLL` | +0.3041 | + | +0.3263 | + | yes | PASS |
| `corner:LLLLH` | +0.3041 | + | +0.3263 | + | yes | PASS |
| `corner:LLLHL` | +0.3161 | + | +0.3374 | + | yes | PASS |
| `corner:LLLHH` | +0.3161 | + | +0.3374 | + | yes | PASS |
| `corner:LLHLL` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:LLHLH` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:LLHHL` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:LLHHH` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:LHLLL` | +0.3041 | + | +0.3263 | + | yes | PASS |
| `corner:LHLLH` | +0.3041 | + | +0.3263 | + | yes | PASS |
| `corner:LHLHL` | +0.3161 | + | +0.3374 | + | yes | PASS |
| `corner:LHLHH` | +0.3161 | + | +0.3374 | + | yes | PASS |
| `corner:LHHLL` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:LHHLH` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:LHHHL` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:LHHHH` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:HLLLL` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:HLLLH` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:HLLHL` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:HLLHH` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:HLHLL` | +0.0271 | + | +0.2374 | + | yes | PASS |
| `corner:HLHLH` | +0.0271 | + | +0.2374 | + | yes | PASS |
| `corner:HLHHL` | +0.0391 | + | +0.2485 | + | yes | PASS |
| `corner:HLHHH` | +0.0391 | + | +0.2485 | + | yes | PASS |
| `corner:HHLLL` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:HHLLH` | +0.2348 | + | +0.3041 | + | yes | PASS |
| `corner:HHLHL` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:HHLHH` | +0.2469 | + | +0.3152 | + | yes | PASS |
| `corner:HHHLL` | +0.0271 | + | +0.2374 | + | yes | PASS |
| `corner:HHHLH` | +0.0271 | + | +0.2374 | + | yes | PASS |
| `corner:HHHHL` | +0.0391 | + | +0.2485 | + | yes | PASS |
| `corner:HHHHH` | +0.0391 | + | +0.2485 | + | yes | PASS |

### w_rel = 0.15, S2

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.2397 | + | +0.4220 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.3069 | + | +0.4500 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.1725 | + | +0.3940 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.2397 | + | +0.4220 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.2397 | + | +0.4220 | + | yes | PASS |
| `single:delta_court@0.5` | +0.3069 | + | +0.4500 | + | yes | PASS |
| `single:delta_court@1.5` | +0.1725 | + | +0.3940 | + | yes | PASS |
| `single:c_court@0.5` | +0.2344 | + | +0.4144 | + | yes | PASS |
| `single:c_court@1.5` | +0.2450 | + | +0.4297 | + | yes | PASS |
| `single:court_days@0.5` | +0.2397 | + | +0.4220 | + | yes | PASS |
| `single:court_days@1.5` | +0.2397 | + | +0.4220 | + | yes | PASS |
| `corner:LLLLL` | +0.3353 | + | +0.4564 | + | yes | PASS |
| `corner:LLLLH` | +0.3353 | + | +0.4564 | + | yes | PASS |
| `corner:LLLHL` | +0.3458 | + | +0.4717 | + | yes | PASS |
| `corner:LLLHH` | +0.3458 | + | +0.4717 | + | yes | PASS |
| `corner:LLHLL` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:LLHLH` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:LLHHL` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:LLHHH` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:LHLLL` | +0.3353 | + | +0.4564 | + | yes | PASS |
| `corner:LHLLH` | +0.3353 | + | +0.4564 | + | yes | PASS |
| `corner:LHLHL` | +0.3458 | + | +0.4717 | + | yes | PASS |
| `corner:LHLHH` | +0.3458 | + | +0.4717 | + | yes | PASS |
| `corner:LHHLL` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:LHHLH` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:LHHHL` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:LHHHH` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:HLLLL` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:HLLLH` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:HLLHL` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:HLLHH` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:HLHLL` | +0.0664 | + | +0.3444 | + | yes | PASS |
| `corner:HLHLH` | +0.0664 | + | +0.3444 | + | yes | PASS |
| `corner:HLHHL` | +0.0769 | + | +0.3597 | + | yes | PASS |
| `corner:HLHHH` | +0.0769 | + | +0.3597 | + | yes | PASS |
| `corner:HHLLL` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:HHLLH` | +0.2680 | + | +0.4284 | + | yes | PASS |
| `corner:HHLHL` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:HHLHH` | +0.2786 | + | +0.4437 | + | yes | PASS |
| `corner:HHHLL` | +0.0664 | + | +0.3444 | + | yes | PASS |
| `corner:HHHLH` | +0.0664 | + | +0.3444 | + | yes | PASS |
| `corner:HHHHL` | +0.0769 | + | +0.3597 | + | yes | PASS |
| `corner:HHHHH` | +0.0769 | + | +0.3597 | + | yes | PASS |

### w_rel = 0.15, S3

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.2534 | + | +0.3494 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.3227 | + | +0.3716 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.1842 | + | +0.3271 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.2534 | + | +0.3494 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.2534 | + | +0.3494 | + | yes | PASS |
| `single:delta_court@0.5` | +0.3227 | + | +0.3716 | + | yes | PASS |
| `single:delta_court@1.5` | +0.1842 | + | +0.3271 | + | yes | PASS |
| `single:c_court@0.5` | +0.2474 | + | +0.3438 | + | yes | PASS |
| `single:c_court@1.5` | +0.2595 | + | +0.3549 | + | yes | PASS |
| `single:court_days@0.5` | +0.2534 | + | +0.3494 | + | yes | PASS |
| `single:court_days@1.5` | +0.2534 | + | +0.3494 | + | yes | PASS |
| `corner:LLLLL` | +0.3513 | + | +0.3771 | + | yes | PASS |
| `corner:LLLLH` | +0.3513 | + | +0.3771 | + | yes | PASS |
| `corner:LLLHL` | +0.3634 | + | +0.3883 | + | yes | PASS |
| `corner:LLLHH` | +0.3634 | + | +0.3883 | + | yes | PASS |
| `corner:LLHLL` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:LLHLH` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:LLHHL` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:LLHHH` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:LHLLL` | +0.3513 | + | +0.3771 | + | yes | PASS |
| `corner:LHLLH` | +0.3513 | + | +0.3771 | + | yes | PASS |
| `corner:LHLHL` | +0.3634 | + | +0.3883 | + | yes | PASS |
| `corner:LHLHH` | +0.3634 | + | +0.3883 | + | yes | PASS |
| `corner:LHHLL` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:LHHLH` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:LHHHL` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:LHHHH` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:HLLLL` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:HLLLH` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:HLLHL` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:HLLHH` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:HLHLL` | +0.0743 | + | +0.2883 | + | yes | PASS |
| `corner:HLHLH` | +0.0743 | + | +0.2883 | + | yes | PASS |
| `corner:HLHHL` | +0.0863 | + | +0.2994 | + | yes | PASS |
| `corner:HLHHH` | +0.0863 | + | +0.2994 | + | yes | PASS |
| `corner:HHLLL` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:HHLLH` | +0.2821 | + | +0.3549 | + | yes | PASS |
| `corner:HHLHL` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:HHLHH` | +0.2941 | + | +0.3660 | + | yes | PASS |
| `corner:HHHLL` | +0.0743 | + | +0.2883 | + | yes | PASS |
| `corner:HHHLH` | +0.0743 | + | +0.2883 | + | yes | PASS |
| `corner:HHHHL` | +0.0863 | + | +0.2994 | + | yes | PASS |
| `corner:HHHHH` | +0.0863 | + | +0.2994 | + | yes | PASS |

### w_rel = 0.3, S2

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.2876 | + | +0.4758 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.3548 | + | +0.5038 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.2204 | + | +0.4478 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.2876 | + | +0.4758 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.2876 | + | +0.4758 | + | yes | PASS |
| `single:delta_court@0.5` | +0.3548 | + | +0.5038 | + | yes | PASS |
| `single:delta_court@1.5` | +0.2204 | + | +0.4478 | + | yes | PASS |
| `single:c_court@0.5` | +0.2823 | + | +0.4681 | + | yes | PASS |
| `single:c_court@1.5` | +0.2929 | + | +0.4835 | + | yes | PASS |
| `single:court_days@0.5` | +0.2876 | + | +0.4758 | + | yes | PASS |
| `single:court_days@1.5` | +0.2876 | + | +0.4758 | + | yes | PASS |
| `corner:LLLLL` | +0.3832 | + | +0.5101 | + | yes | PASS |
| `corner:LLLLH` | +0.3832 | + | +0.5101 | + | yes | PASS |
| `corner:LLLHL` | +0.3937 | + | +0.5255 | + | yes | PASS |
| `corner:LLLHH` | +0.3937 | + | +0.5255 | + | yes | PASS |
| `corner:LLHLL` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:LLHLH` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:LLHHL` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:LLHHH` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:LHLLL` | +0.3832 | + | +0.5101 | + | yes | PASS |
| `corner:LHLLH` | +0.3832 | + | +0.5101 | + | yes | PASS |
| `corner:LHLHL` | +0.3937 | + | +0.5255 | + | yes | PASS |
| `corner:LHLHH` | +0.3937 | + | +0.5255 | + | yes | PASS |
| `corner:LHHLL` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:LHHLH` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:LHHHL` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:LHHHH` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:HLLLL` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:HLLLH` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:HLLHL` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:HLLHH` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:HLHLL` | +0.1143 | + | +0.3981 | + | yes | PASS |
| `corner:HLHLH` | +0.1143 | + | +0.3981 | + | yes | PASS |
| `corner:HLHHL` | +0.1248 | + | +0.4135 | + | yes | PASS |
| `corner:HLHHH` | +0.1248 | + | +0.4135 | + | yes | PASS |
| `corner:HHLLL` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:HHLLH` | +0.3159 | + | +0.4821 | + | yes | PASS |
| `corner:HHLHL` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:HHLHH` | +0.3265 | + | +0.4975 | + | yes | PASS |
| `corner:HHHLL` | +0.1143 | + | +0.3981 | + | yes | PASS |
| `corner:HHHLH` | +0.1143 | + | +0.3981 | + | yes | PASS |
| `corner:HHHHL` | +0.1248 | + | +0.4135 | + | yes | PASS |
| `corner:HHHHH` | +0.1248 | + | +0.4135 | + | yes | PASS |

### w_rel = 0.6, S2

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.3834 | + | +0.5833 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.4507 | + | +0.6113 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.3162 | + | +0.5553 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.3834 | + | +0.5833 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.3834 | + | +0.5833 | + | yes | PASS |
| `single:delta_court@0.5` | +0.4507 | + | +0.6113 | + | yes | PASS |
| `single:delta_court@1.5` | +0.3162 | + | +0.5553 | + | yes | PASS |
| `single:c_court@0.5` | +0.3782 | + | +0.5756 | + | yes | PASS |
| `single:c_court@1.5` | +0.3887 | + | +0.5910 | + | yes | PASS |
| `single:court_days@0.5` | +0.3834 | + | +0.5833 | + | yes | PASS |
| `single:court_days@1.5` | +0.3834 | + | +0.5833 | + | yes | PASS |
| `corner:LLLLL` | +0.4790 | + | +0.6176 | + | yes | PASS |
| `corner:LLLLH` | +0.4790 | + | +0.6176 | + | yes | PASS |
| `corner:LLLHL` | +0.4896 | + | +0.6330 | + | yes | PASS |
| `corner:LLLHH` | +0.4896 | + | +0.6330 | + | yes | PASS |
| `corner:LLHLL` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:LLHLH` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:LLHHL` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:LLHHH` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:LHLLL` | +0.4790 | + | +0.6176 | + | yes | PASS |
| `corner:LHLLH` | +0.4790 | + | +0.6176 | + | yes | PASS |
| `corner:LHLHL` | +0.4896 | + | +0.6330 | + | yes | PASS |
| `corner:LHLHH` | +0.4896 | + | +0.6330 | + | yes | PASS |
| `corner:LHHLL` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:LHHLH` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:LHHHL` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:LHHHH` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:HLLLL` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:HLLLH` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:HLLHL` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:HLLHH` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:HLHLL` | +0.2101 | + | +0.5056 | + | yes | PASS |
| `corner:HLHLH` | +0.2101 | + | +0.5056 | + | yes | PASS |
| `corner:HLHHL` | +0.2207 | + | +0.5210 | + | yes | PASS |
| `corner:HLHHH` | +0.2207 | + | +0.5210 | + | yes | PASS |
| `corner:HHLLL` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:HHLLH` | +0.4118 | + | +0.5896 | + | yes | PASS |
| `corner:HHLHL` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:HHLHH` | +0.4223 | + | +0.6050 | + | yes | PASS |
| `corner:HHHLL` | +0.2101 | + | +0.5056 | + | yes | PASS |
| `corner:HHHLH` | +0.2101 | + | +0.5056 | + | yes | PASS |
| `corner:HHHHL` | +0.2207 | + | +0.5210 | + | yes | PASS |
| `corner:HHHHH` | +0.2207 | + | +0.5210 | + | yes | PASS |

### w_rel = 0.6, S3

| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | distressed > staller | criterion |
| --- | ---: | :---: | ---: | :---: | :---: | :---: |
| `baseline` | +0.3951 | + | +0.5019 | + | yes | PASS |
| `single:p_enforce@0.5` | +0.4644 | + | +0.5241 | + | yes | PASS |
| `single:p_enforce@1.5` | +0.3259 | + | +0.4796 | + | yes | PASS |
| `single:p_ccj@0.5` | +0.3951 | + | +0.5019 | + | yes | PASS |
| `single:p_ccj@1.5` | +0.3951 | + | +0.5019 | + | yes | PASS |
| `single:delta_court@0.5` | +0.4644 | + | +0.5241 | + | yes | PASS |
| `single:delta_court@1.5` | +0.3259 | + | +0.4796 | + | yes | PASS |
| `single:c_court@0.5` | +0.3891 | + | +0.4963 | + | yes | PASS |
| `single:c_court@1.5` | +0.4011 | + | +0.5074 | + | yes | PASS |
| `single:court_days@0.5` | +0.3951 | + | +0.5019 | + | yes | PASS |
| `single:court_days@1.5` | +0.3951 | + | +0.5019 | + | yes | PASS |
| `corner:LLLLL` | +0.4930 | + | +0.5296 | + | yes | PASS |
| `corner:LLLLH` | +0.4930 | + | +0.5296 | + | yes | PASS |
| `corner:LLLHL` | +0.5050 | + | +0.5408 | + | yes | PASS |
| `corner:LLLHH` | +0.5050 | + | +0.5408 | + | yes | PASS |
| `corner:LLHLL` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:LLHLH` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:LLHHL` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:LLHHH` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:LHLLL` | +0.4930 | + | +0.5296 | + | yes | PASS |
| `corner:LHLLH` | +0.4930 | + | +0.5296 | + | yes | PASS |
| `corner:LHLHL` | +0.5050 | + | +0.5408 | + | yes | PASS |
| `corner:LHLHH` | +0.5050 | + | +0.5408 | + | yes | PASS |
| `corner:LHHLL` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:LHHLH` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:LHHHL` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:LHHHH` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:HLLLL` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:HLLLH` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:HLLHL` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:HLLHH` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:HLHLL` | +0.2159 | + | +0.4408 | + | yes | PASS |
| `corner:HLHLH` | +0.2159 | + | +0.4408 | + | yes | PASS |
| `corner:HLHHL` | +0.2280 | + | +0.4519 | + | yes | PASS |
| `corner:HLHHH` | +0.2280 | + | +0.4519 | + | yes | PASS |
| `corner:HHLLL` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:HHLLH` | +0.4237 | + | +0.5074 | + | yes | PASS |
| `corner:HHLHL` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:HHLHH` | +0.4358 | + | +0.5185 | + | yes | PASS |
| `corner:HHHLL` | +0.2159 | + | +0.4408 | + | yes | PASS |
| `corner:HHHLH` | +0.2159 | + | +0.4408 | + | yes | PASS |
| `corner:HHHHL` | +0.2280 | + | +0.4519 | + | yes | PASS |
| `corner:HHHHH` | +0.2280 | + | +0.4519 | + | yes | PASS |

## Disclosures

1. delta_court AT 1.5x IS 1.20, WHICH EXCEEDS FULL RECOVERY OF PRINCIPAL. The reward normalises a fully recovered invoice to R = 1.0, so a discounted court recovery of 1.20 is economically impossible: it would mean winning at court is worth more than being paid in full. The commissioned grid says plus and minus 50 per cent on every group with no carve-out, so it is APPLIED AS SPECIFIED and disclosed rather than silently clipped to 1.0. The consequence is that the +50 per cent delta_court rows are a HARDER test than the design needs: they hand the court fallback a payoff no real creditor could obtain, which shrinks the settlement advantage that drives the COOP-minus-ESC contrast. If the criterion survives there it survives a fortiori at any admissible value.

   Values used: baseline 0.8, 0.5x = 0.4, 1.5x = 1.2. (The JSON report carries the exact binary floats these display values round.)

2. batna_court_days IS TYPED dict[str, int], SO SCALED VALUES ARE ROUNDED. Rounding is HALF AWAY FROM ZERO, implemented as int(x + 0.5) on the non-negative day counts, NOT Python's banker's round(), which would send 22.5 to 22 and 67.5 to 68 inconsistently. The exact integers used are listed in the disclosures block of the JSON report. This affects the debtor's utility only and cannot move the creditor contrast.

   Baseline: {'cooperative': 45, 'staller': 150, 'distressed': 270}.
   At 0.5x: {'cooperative': 23, 'staller': 75, 'distressed': 135}. At 1.5x: {'cooperative': 68, 'staller': 225, 'distressed': 405}.

3. EVERY PERTURBED PROBABILITY STAYS INSIDE [0, 1] AT BOTH FACTORS, and the script ASSERTS it rather than assuming it. The binding case is p_enforce for a healthy debtor: 0.65 x 1.5 = 0.975, which is admissible though implausibly high. No clipping is applied anywhere and none is needed.

   Largest perturbed probability reached: 0.975 (p_enforce@1.5:healthy).

4. THE CRITERION IS DEFINED ON POINT ESTIMATES AND THIS REPORT CARRIES NO BOOTSTRAP INTERVALS. That is deliberate, not an omission. The criterion is sign preservation and ordering preservation of the point estimate, so an interval enters no clause of it; and the baseline's stratified bootstrap intervals already exist, computed once at the unperturbed weights, in results/test_side_analysis_report.json under rq3. Recomputing 43 x 4 x 2 intervals here would add no information to the decision the criterion governs and would invite reading a sensitivity grid as 43 independent inference problems, which it is not.

5. SEED COUNTS. S2 is seeds {1,2}, S3 is seeds {1,2,3}; the S=2 column is taken by narrowing the same three-seed rows, never by mixing report families. Seeds are averaged inside the score and are never counted as replicates. THE CRITERION IS EVALUATED ON S=3, because S=3 is the complete evaluation the 2026-08-19 third-seed top-up paid for and S=2 is a strict subset of it; S=2 is shown throughout only for the uniform both-seed-counts presentation convention this project reports under.

6. TWO OF THE FIVE GROUPS CANNOT MOVE THIS QUANTITY, AND ARE PERTURBED ANYWAY. p_ccj and batna_court_days enter the DEBTOR's utility only; the creditor's reward, which is the whole of the COOP-minus-ESC contrast, does not read either of them. Their rows are therefore expected to reproduce the baseline exactly, and the thirty-two joint corners collapse to eight distinct creditor-side settings. Both are run and reported in full rather than silently dropped, because 'this parameter provably cannot affect the result' is a stronger statement when the number is shown, and because a non-zero divergence in one of those rows would be a bug in this script.

7. p_enforce AND delta_court ENTER THE CREDITOR REWARD ONLY AS THEIR PRODUCT (u_c = p_enforce x delta_court - c_court - w_rel x rel on the court-fallback path), so scaling either group by the same factor is arithmetically the same perturbation and their one-at-a-time rows are exact duplicates. Combined with the two creditor-inert groups this makes the effective creditor-side design a 3 x 3 one over (the product factor, the cost factor), not a 32-point corner set. The full grid is reported as commissioned; the duplication is stated here so a reader does not mistake two identical rows for a coincidence or a copy-paste error.

8. ESTIMATOR, MATCHING THE RQ3 CONVENTION EXACTLY. Per condition: both arms are restricted to the MATCHED surviving cells (a protocol violation on one arm removes the cell from both before either is scored), evaluation seeds are averaged within a scenario, and the arms are differenced per scenario. Two summaries of that per-scenario difference series are carried side by side, both cross-checked against results/test_side_analysis_report.json: the PROMOTED estimate, which is the plain mean over scenarios (this is what the test-side report promotes for RQ3, where the single fixed policy per side makes the outer bootstrap stage degenerate, so its stated point estimate is the unit's own value), and the INTERPOLATED INTERQUARTILE MEAN over the per-scenario differences. The criterion is evaluated on the promoted estimate and re-evaluated on the interquartile mean; both verdicts are reported, and a divergence between them would itself be a finding.

## Decisions

1. **The criterion is evaluated at w_rel = 0.30 and S = 3.** w_rel = 0.30 is the tuned central value every headline figure in this project is reported at, and S = 3 is the complete evaluation the third-seed top-up paid for. The remaining three w_rel points and the S = 2 column are computed and printed as supplementary, because a sensitivity that holds at every weight is a stronger statement than one checked at a single point, and they cost nothing.

2. **The criterion is applied to the PROMOTED point estimate, with the interquartile mean carried alongside and its verdict reported.** The promoted estimate is what the test-side report states as the RQ3 point estimate, so it is the quantity the finding under test is made of. The interquartile mean of the same per-scenario difference series is the project's general point estimator, so it is reported too; if the two ever disagreed about survival that disagreement would be the finding, and it is checked explicitly.

3. **delta_court at 1.5x (= 1.20) is applied unclipped, and disclosed.** The commissioned grid is plus and minus 50 per cent on every group with no carve-out. Clipping to 1.0 would be a design change made silently inside an implementation; applying it and saying so keeps the decision boundary intact and makes the test strictly harder rather than easier.

4. **The two debtor-side groups are perturbed and reported even though they cannot move the creditor contrast.** Their rows are a running self-check on the script: a non-zero divergence in a p_ccj or court_days row would prove the perturbation machinery was writing into the wrong field. The grid is also then the one the design layer commissioned, rather than a pruned version of it chosen by the implementer.

5. **No bootstrap intervals are computed in this report.** THE CRITERION IS DEFINED ON POINT ESTIMATES AND THIS REPORT CARRIES NO BOOTSTRAP INTERVALS. That is deliberate, not an omission. The criterion is sign preservation and ordering preservation of the point estimate, so an interval enters no clause of it; and the baseline's stratified bootstrap intervals already exist, computed once at the unperturbed weights, in results/test_side_analysis_report.json under rq3. Recomputing 43 x 4 x 2 intervals here would add no information to the decision the criterion governs and would invite reading a sensitivity grid as 43 independent inference problems, which it is not.

6. **Matched cells are computed once and reused across the whole grid.** rescore_records excludes a cell on resolution == PROTOCOL_VIOLATION alone, which no weight setting can change, so the matched-cell set is invariant across the grid by construction. Recomputing it per setting would be identical work; asserting the invariance in the tests is the safeguard.

7. **config/weights.json is read and never written; the sealed-test ledger is never touched.** All perturbation is an in-memory with_overrides deep copy, and the block D rows are read through test_eval_loader, which joins data/splits.json against data/benchmark.json rather than calling load_scenarios(split='test'). Both properties are asserted in tests/test_batna_sensitivity.py.

## Provenance and counts

- Source report: `test_eval_real_s3_report.json` (tag `test_eval_real_s3`).
- Cache root: `/Users/feliciapreussneudorf/Claude/Projects/Feli Master Thesis/thesis-code-repo/results/test_eval_cache`.
- Cached records read: 198.
- Weights: `/Users/feliciapreussneudorf/Claude/Projects/Feli Master Thesis/thesis-code-repo/config/weights.json`, version preregistered-2026-07-30.
- Settings evaluated: 43.
- API calls: 0. USD spent: 0.00.
- Test split unlocked: False. Weights file written: False.

