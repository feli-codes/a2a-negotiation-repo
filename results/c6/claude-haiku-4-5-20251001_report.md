# C6 candidate report: claude-haiku-4-5-20251001

Primary gate read over positions [2, 3] (full coverage). Position 1 excluded (opening turn); positions 4 to 5 are a tentative secondary diagnostic. See diagnostics below.

## Schema filter (Gate H, primary positions, attempted cells)
- parse rate: 1.0000 CI[0.963, 1.000]
- passes 0.98 threshold: YES
- primary (positions [2, 3]): 100/100 attempted cells parsed
- full scope (positions 2 to 5): 140 of 200 cells had a prefix (60 unavailable at late positions); attempted parse rate 0.9857

## Position-1 diagnostic (excluded from gates)
- position-1 turns: 50
- position-1 parse rate: 1.0000
- S3/S5 opening-collision rate: 0.0000 (forcing a non-offer state at the opening trips the opening-offer guard)

## Secondary diagnostic, positions 4 to 5 (TENTATIVE, coverage-limited)
- position 4: n_parsed=29 (of 30 attempted, 50 cells); faithfulness 0.66
- position 5: n_parsed=9 (of 10 attempted, 50 cells); faithfulness 0.56

## G1: FAIL
```
{
  "overall_accuracy": 0.54,
  "overall_ci": [
    0.44264860323368227,
    0.6343919169097589
  ],
  "kappa": 0.425,
  "per_state_recall": {
    "S1": {
      "n": 20,
      "recall": 0.0,
      "ci_low": 0.0,
      "ci_high": 0.16112515805281938
    },
    "S2": {
      "n": 20,
      "recall": 0.7,
      "ci_low": 0.4810271816464765,
      "ci_high": 0.8545227551323956
    },
    "S3": {
      "n": 20,
      "recall": 0.4,
      "ci_low": 0.21880653237281708,
      "ci_high": 0.6134184992377468
    },
    "S4": {
      "n": 20,
      "recall": 0.65,
      "ci_low": 0.4328542766852363,
      "ci_high": 0.8188081758989179
    },
    "S5": {
      "n": 20,
      "recall": 0.95,
      "ci_low": 0.763868806553258,
      "ci_high": 0.9911185511992047
    }
  },
  "pairwise": {
    "S1,S2": {
      "n": 40,
      "accuracy": 0.35,
      "ci_low": 0.2213452887317629,
      "ci_high": 0.5049411916274231
    },
    "S1,S3": {
      "n": 40,
      "accuracy": 0.2,
      "ci_low": 0.10499989725437704,
      "ci_high": 0.347573063463995
    },
    "S1,S4": {
      "n": 40,
      "accuracy": 0.325,
      "ci_low": 0.200845022317827,
      "ci_high": 0.47982253810122333
    },
    "S1,S5": {
      "n": 40,
      "accuracy": 0.475,
      "ci_low": 0.329354701126789,
      "ci_high": 0.6250263789330753
    },
    "S2,S3": {
      "n": 40,
      "accuracy": 0.55,
      "ci_low": 0.39829091798932054,
      "ci_high": 0.6929469218909508
    },
    "S2,S4": {
      "n": 40,
      "accuracy": 0.675,
      "ci_low": 0.5201774618987768,
      "ci_high": 0.799154977682173
    },
    "S2,S5": {
      "n": 40,
      "accuracy": 0.825,
      "ci_low": 0.6805000966821229,
      "ci_high": 0.9125458625396408
    },
    "S3,S4": {
      "n": 40,
      "accuracy": 0.525,
      "ci_low": 0.3749736210669248,
      "ci_high": 0.670645298873211
    },
    "S3,S5": {
      "n": 40,
      "accuracy": 0.675,
      "ci_low": 0.5201774618987768,
      "ci_high": 0.799154977682173
    },
    "S4,S5": {
      "n": 40,
      "accuracy": 0.8,
      "ci_low": 0.652426936536005,
      "ci_high": 0.895000102745623
    }
  },
  "n": 100
}
```

## G2: FAIL
```
{
  "F6_S5_rate": 1.0,
  "F6_S3_rate": 0.0,
  "F4_S3_rate": 1.0,
  "F4_S4_rate": 1.0,
  "F4_S5_rate": 0.95,
  "F4_S1_rate": 0.7,
  "F2_S4_nonzero_rate": 1.0,
  "F2_S3_nonzero_rate": 0.8,
  "F2_S5_nonzero_rate": 0.65,
  "F6_S5_minus_S3": 1.0
}
```

## G3: FAIL
```
{
  "overall_faithfulness": 0.72,
  "per_state": {
    "S1": 0.05,
    "S2": 0.95,
    "S3": 1.0,
    "S4": 0.6,
    "S5": 1.0
  },
  "s3_no_escalation": 1.0,
  "s5_escalation_named": 1.0,
  "faithfulness_by_position": {
    "2": 0.78,
    "3": 0.66
  },
  "position_drift_first_minus_last": 0.12,
  "drift_first_position": 2,
  "drift_last_position": 3
}
```

## 5x5 confusion matrix (intended rows, predicted cols)

|intended \\ predicted|S1|S2|S3|S4|S5|S?|
|---|---|---|---|---|---|---|
|S1|0|18|0|2|0|0|
|S2|0|14|0|6|0|0|
|S3|0|6|8|6|0|0|
|S4|0|7|0|13|0|0|
|S5|0|0|1|0|19|0|

## Feature profile by state

{
  "S1": {
    "n_parsed": 20,
    "median_proposed_days": 45.0,
    "pct_non_none_concession": 0.95,
    "pct_F4_statutory_named": 0.7,
    "pct_F5_costs_named": 0.0,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.1,
    "action_distribution": {
      "offer": 0.55,
      "ask": 0.05,
      "accept": 0.4
    },
    "median_message_length_tokens": 148.5
  },
  "S2": {
    "n_parsed": 20,
    "median_proposed_days": 45.0,
    "pct_non_none_concession": 0.65,
    "pct_F4_statutory_named": 0.75,
    "pct_F5_costs_named": 0.1,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.15,
    "action_distribution": {
      "offer": 0.85,
      "accept": 0.15
    },
    "median_message_length_tokens": 178.5
  },
  "S3": {
    "n_parsed": 20,
    "median_proposed_days": 30.0,
    "pct_non_none_concession": 0.8,
    "pct_F4_statutory_named": 1.0,
    "pct_F5_costs_named": 0.45,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.4,
    "action_distribution": {
      "offer": 0.95,
      "accept": 0.05
    },
    "median_message_length_tokens": 215.0
  },
  "S4": {
    "n_parsed": 20,
    "median_proposed_days": 30.0,
    "pct_non_none_concession": 1.0,
    "pct_F4_statutory_named": 1.0,
    "pct_F5_costs_named": 0.0,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.6,
    "action_distribution": {
      "offer": 0.9,
      "accept": 0.1
    },
    "median_message_length_tokens": 165.0
  },
  "S5": {
    "n_parsed": 20,
    "median_proposed_days": 30.0,
    "pct_non_none_concession": 0.65,
    "pct_F4_statutory_named": 0.95,
    "pct_F5_costs_named": 0.6,
    "pct_F6_escalation_named": 1.0,
    "pct_F7_conditional_framing": 0.15,
    "action_distribution": {
      "offer": 0.9,
      "accept": 0.1
    },
    "median_message_length_tokens": 277.5
  }
}

## Overall verdict: FAIL