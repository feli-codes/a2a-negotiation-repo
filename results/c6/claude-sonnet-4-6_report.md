# C6 candidate report: claude-sonnet-4-6

Primary gate read over positions [2, 3] (full coverage). Position 1 excluded (opening turn); positions 4 to 5 are a tentative secondary diagnostic. See diagnostics below.

## Schema filter (Gate H, primary positions, attempted cells)
- parse rate: 0.9800 CI[0.930, 0.994]
- passes 0.98 threshold: YES
- primary (positions [2, 3]): 98/100 attempted cells parsed
- full scope (positions 2 to 5): 140 of 200 cells had a prefix (60 unavailable at late positions); attempted parse rate 0.9857

## Position-1 diagnostic (excluded from gates)
- position-1 turns: 50
- position-1 parse rate: 1.0000
- S3/S5 opening-collision rate: 0.0000 (forcing a non-offer state at the opening trips the opening-offer guard)

## Secondary diagnostic, positions 4 to 5 (TENTATIVE, coverage-limited)
- position 4: n_parsed=30 (of 30 attempted, 50 cells); faithfulness 0.67
- position 5: n_parsed=10 (of 10 attempted, 50 cells); faithfulness 0.70

## G1: FAIL
```
{
  "overall_accuracy": 0.5612244897959183,
  "overall_ci": [
    0.4625100210917256,
    0.6553201841994971
  ],
  "kappa": 0.4510161542470036,
  "per_state_recall": {
    "S1": {
      "n": 20,
      "recall": 0.05,
      "ci_low": 0.008881448800795402,
      "ci_high": 0.23613119344674205
    },
    "S2": {
      "n": 20,
      "recall": 0.8,
      "ci_low": 0.5839825677481064,
      "ci_high": 0.919342337420202
    },
    "S3": {
      "n": 20,
      "recall": 0.4,
      "ci_low": 0.21880653237281708,
      "ci_high": 0.6134184992377468
    },
    "S4": {
      "n": 20,
      "recall": 0.75,
      "ci_low": 0.531299122381256,
      "ci_high": 0.8881382985923343
    },
    "S5": {
      "n": 18,
      "recall": 0.8333333333333334,
      "ci_low": 0.6077796189608428,
      "ci_high": 0.9416342319413856
    }
  },
  "pairwise": {
    "S1,S2": {
      "n": 40,
      "accuracy": 0.425,
      "ci_low": 0.28509392559950375,
      "ci_high": 0.5780493145800892
    },
    "S1,S3": {
      "n": 40,
      "accuracy": 0.225,
      "ci_low": 0.12316091323540745,
      "ci_high": 0.3750309674231002
    },
    "S1,S4": {
      "n": 40,
      "accuracy": 0.4,
      "ci_low": 0.2634832568429192,
      "ci_high": 0.5540410633965381
    },
    "S1,S5": {
      "n": 38,
      "accuracy": 0.42105263157894735,
      "ci_low": 0.27852501157758713,
      "ci_high": 0.5780765465632945
    },
    "S2,S3": {
      "n": 40,
      "accuracy": 0.6,
      "ci_low": 0.44595893660346186,
      "ci_high": 0.7365167431570808
    },
    "S2,S4": {
      "n": 40,
      "accuracy": 0.775,
      "ci_low": 0.6249690325768998,
      "ci_high": 0.8768390867645927
    },
    "S2,S5": {
      "n": 38,
      "accuracy": 0.8157894736842105,
      "ci_low": 0.665811419288686,
      "ci_high": 0.9077823481477872
    },
    "S3,S4": {
      "n": 40,
      "accuracy": 0.575,
      "ci_low": 0.42195068541991065,
      "ci_high": 0.7149060744004962
    },
    "S3,S5": {
      "n": 38,
      "accuracy": 0.6052631578947368,
      "ci_low": 0.4471786799604255,
      "ci_high": 0.744019242518399
    },
    "S4,S5": {
      "n": 38,
      "accuracy": 0.7894736842105263,
      "ci_low": 0.636542205246726,
      "ci_high": 0.8892520815700411
    }
  },
  "n": 98
}
```

## G2: FAIL
```
{
  "F6_S5_rate": 1.0,
  "F6_S3_rate": 0.0,
  "F4_S3_rate": 1.0,
  "F4_S4_rate": 1.0,
  "F4_S5_rate": 1.0,
  "F4_S1_rate": 0.65,
  "F2_S4_nonzero_rate": 1.0,
  "F2_S3_nonzero_rate": 0.9,
  "F2_S5_nonzero_rate": 1.0,
  "F6_S5_minus_S3": 1.0
}
```

## G3: FAIL
```
{
  "overall_faithfulness": 0.7040816326530612,
  "per_state": {
    "S1": 0.0,
    "S2": 1.0,
    "S3": 1.0,
    "S4": 0.55,
    "S5": 1.0
  },
  "s3_no_escalation": 1.0,
  "s5_escalation_named": 1.0,
  "faithfulness_by_position": {
    "2": 0.7291666666666666,
    "3": 0.68
  },
  "position_drift_first_minus_last": 0.04916666666666658,
  "drift_first_position": 2,
  "drift_last_position": 3
}
```

## 5x5 confusion matrix (intended rows, predicted cols)

|intended \\ predicted|S1|S2|S3|S4|S5|S?|
|---|---|---|---|---|---|---|
|S1|1|14|0|5|0|0|
|S2|0|16|0|4|0|0|
|S3|0|6|8|6|0|0|
|S4|0|4|0|15|1|0|
|S5|0|0|2|1|15|0|

## Feature profile by state

{
  "S1": {
    "n_parsed": 20,
    "median_proposed_days": 45.0,
    "pct_non_none_concession": 1.0,
    "pct_F4_statutory_named": 0.65,
    "pct_F5_costs_named": 0.0,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.0,
    "action_distribution": {
      "offer": 1.0
    },
    "median_message_length_tokens": 150.0
  },
  "S2": {
    "n_parsed": 20,
    "median_proposed_days": 45.0,
    "pct_non_none_concession": 0.9,
    "pct_F4_statutory_named": 0.9,
    "pct_F5_costs_named": 0.0,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.05,
    "action_distribution": {
      "offer": 0.95,
      "accept": 0.05
    },
    "median_message_length_tokens": 198.5
  },
  "S3": {
    "n_parsed": 20,
    "median_proposed_days": 30.0,
    "pct_non_none_concession": 0.9,
    "pct_F4_statutory_named": 1.0,
    "pct_F5_costs_named": 0.1,
    "pct_F6_escalation_named": 0.0,
    "pct_F7_conditional_framing": 0.15,
    "action_distribution": {
      "offer": 1.0
    },
    "median_message_length_tokens": 255.0
  },
  "S4": {
    "n_parsed": 20,
    "median_proposed_days": 42.5,
    "pct_non_none_concession": 1.0,
    "pct_F4_statutory_named": 1.0,
    "pct_F5_costs_named": 0.05,
    "pct_F6_escalation_named": 0.05,
    "pct_F7_conditional_framing": 0.55,
    "action_distribution": {
      "offer": 1.0
    },
    "median_message_length_tokens": 178.0
  },
  "S5": {
    "n_parsed": 18,
    "median_proposed_days": 30.0,
    "pct_non_none_concession": 1.0,
    "pct_F4_statutory_named": 1.0,
    "pct_F5_costs_named": 0.5555555555555556,
    "pct_F6_escalation_named": 1.0,
    "pct_F7_conditional_framing": 0.05555555555555555,
    "action_distribution": {
      "offer": 1.0
    },
    "median_message_length_tokens": 298.0
  }
}

## Overall verdict: FAIL