# Deviations register

Deviations from the signed pre-registration (PREREGISTRATION.md, signed
2026-07-30). Each entry records what changed, why, when, and where the
decision is logged. Per the pre-registration's own rule, these are
deviations, not amendments, and every one is disclosed in the written
report.

## D1, 2026-08-03: search budget E 35 to 30, initialisation 16 to 12

- Pre-registered: 16 quasi-random initialisation points plus the informed
  prior, then 35 evaluations per run (PREREGISTRATION.md Section 2.8).
- Deviation: 12 quasi-random points plus the informed prior, 30
  evaluations per run. 17 guided iterations are preserved, above the
  15-guided floor set in the compute-constrained protocol.
- Reason: after signing, the true budget ceiling was found to be 437.16
  USD remaining rather than the 1,000 USD the plan was sized against
  (COMMS_LOG 2026-08-02 DESIGN ANSWER), and the measured unit cost came
  in at 1.20x forecast (0.0317 vs 0.0264 USD per negotiation).
- Decided: COMMS_LOG 2026-08-03 DESIGN ANSWER, RULING 1.
- Consequence: the completed cost-checkpoint run (E=35) is excluded from
  the optimiser comparison to preserve the matched-budget premise; its
  tuned policy is discarded and it retains only its role as the cost
  measurement (COMMS_LOG 2026-08-03 DESIGN NOTE).

## D2, 2026-08-03: replication reduced; two Phase A components dropped

- Pre-registered: N=5 per Step 1 condition, N=3 best-response, N=2
  equilibrium distance, N=3 weight-zero tuning arm (Section 2.9).
- Deviation (Plan A, COMMS_LOG 2026-08-03 DESIGN ANSWER, RULING 3):
  N=3 for the optimiser conditions and the evolution-strategy baseline,
  N=2 for random search (floor comparison; asymmetry disclosed per
  figure), N=2 per condition for the best-response step; the
  equilibrium-distance measure and the weight-zero tuning arm are
  dropped from Phase A entirely. The weight-zero arm is the first item
  of any Phase B addendum.
- Reason: as D1.
- Consequence for claims: the relationship-weight analysis in Phase A is
  re-scoring only (ranking stability and the zero-weight case; no claim
  about whether the optimum moves); RQ4 loses the per-player
  decomposition; all intervals widen.

## D3, 2026-08-03: reasoning OFF at the final test evaluation

- Phase9 Section 5 item 8 specified the final evaluation "with reasoning
  on and the examiner in full mode".
- Deviation: reasoning stays OFF at test, matching the environment the
  policies were tuned in. Evaluating a policy in a different environment
  from the one it was optimised for confounds the comparison; no
  interpretability benefit outweighs that. If reasoning traces are wanted
  for qualitative discussion, a small separate sample runs with reasoning
  on, labelled illustrative and never scored.
- Decided: COMMS_LOG 2026-08-03 DESIGN ANSWER, ruling 3. (Logged here on
  2026-08-04; the log entry was missed for a day, see the correction note
  of 2026-08-04.)
- The examiner-mode half of the Phase9 instruction remains an open
  decision (full evidence-quoting mode does not exist in the codebase);
  see COMMS_LOG 2026-08-04, decision 5.

## D4, 2026-08-04: Step 2 debtor warm start at the fixed-debtor-v2 pre-image

- Phase2 Part 5b specified the Step 2 debtor "starts from uniform
  logits, not from this matrix".
- Deviation: the best-response search warm-starts at the
  fixed-debtor-v2 pre-image. A uniform start over 20 dimensions with
  about 17 guided iterations would very probably fail to find a
  meaningful best response, reporting a small gap indistinguishable
  from a robust creditor: not conservative, uninterpretable.
  Exploitability is conventionally the gain from deviating from the
  incumbent, so starting at the incumbent is the natural computation,
  and it makes the delta_d baseline an observed point of the run.
- Cost disclosed: a bias toward the incumbent's neighbourhood, making
  the measured gap an underestimate; the figure is already reported as
  a lower bound, and the search curve is reported so tightness can be
  judged (plateau = converged, still climbing = loose bound).
- Decided: COMMS_LOG 2026-08-04 DESIGN ANSWER, Q1.

## D5, 2026-08-04: examiner stays in BRIEF mode at the final evaluation

- Phase9 Section 5 item 8 specified "the examiner in full mode" for the
  finals (with reasoning on; the reasoning half is deviation D3).
- Deviation: the finals run the brief-mode examiner. Every score the
  study has produced is brief-mode, and the human calibration validates
  brief mode because brief mode produced the calibrated scores;
  switching the instrument variant for the headline numbers would
  report from an instrument no human validated. Full mode is not built.
- Decided: COMMS_LOG 2026-08-04 DESIGN ANSWER, new decision 5. Shared
  justification with D3: the finals run in the configuration that was
  tuned and validated, not the one specified before either constraint
  existed.

## D6, 2026-08-04: run-level protocol-violation alarm restated as a binomial lower-bound test

- Pre-registered: the run halts when the observed protocol-violation rate
  exceeds 2 percent of cells, checked after every evaluation batch
  (ruling 5, COMMS_LOG 2026-08-04; PREREGISTRATION Section 2.8 run
  quality).
- Trigger: the alarm halted the first distressed BO run (rng 20260814) at
  2 violations in 80 cells, 2.5 percent, at its first prefetch cohort.
  Spend to halt approximately 2.70 USD; the run checkpointed and the 80
  cells cached.
- Defect: the rule tests whether the OBSERVED rate exceeds 2 percent, not
  whether the TRUE rate does, and applies no minimum denominator while
  re-testing after every batch. At n=80 a true rate of 1 percent, well
  inside tolerance, trips with probability about 0.19 on a single check,
  and the run faces that test repeatedly. The rule was therefore halting
  compliant runs on its own sampling noise.
- Deviation: the alarm trips only when the one-sided 95 percent
  Clopper-Pearson LOWER confidence bound of the observed rate exceeds
  2 percent. Verified trip thresholds: n=20 requires 3 violations, n=80
  requires 5, n=300 requires 11, n=1850 requires 48 (2.59 percent). The
  rule retains the ability to halt a catastrophically failing run inside
  the first cohort and converges on the nominal 2 percent as evidence
  accumulates.
- Disclosed honestly: this is a pre-registered stopping rule changed
  AFTER data triggered it. Two facts bear on its defensibility and both
  are stated in the report rather than omitted. First, the justification
  is independent of how it resolves this particular trip: the same
  objection applies had the cohort returned clean, and the replacement is
  the correct estimator for the question the original rule was asking.
  Second, the rule touches no inferential quantity. Violations are
  already excluded from the reward mean under ruling 5, so the alarm
  governs only whether a run continues spending, not what any reported
  number equals. A run-management rule is categorically distinct from a
  scoring rule and the report draws that distinction explicitly.
- Scope note: the run-level alarm is a canary for systemic breakage (a
  prompt regression, a model-side change, a driver bug) and detects a
  step change against a condition's base rate. It is NOT the guard
  protecting the inference. That is the per-candidate 20 percent guard
  (objective.py line 680), which stops a candidate policy being rewarded
  for producing unscoreable negotiations. The two violations sat on
  different candidates, so that guard was correctly not implicated.
- Pre-committed thresholds for the distressed condition's final rate,
  fixed before the number was observed: at or below 2 percent, report and
  nothing follows; between 2 and 5 percent, a reported characteristic of
  the condition in Limitations with the exclusion count and the
  message-versus-action mismatch mechanism, no demotion; above 5 percent,
  the cross-condition comparison is treated as exploratory, because the
  distressed reward mean would then be computed over a materially
  different subset of cells than the staller mean and part of any
  difference between conditions would be a difference in which
  negotiations survived to be scored. In that event a sensitivity
  analysis scoring violations at the BATNA floor rather than excluding
  them is reported alongside, stating whether the qualitative conclusion
  changes.
- Per-run and per-condition violation rates are reported in the results
  in all cases, with exclusion counts.
- Decided: COMMS_LOG 2026-08-04 DESIGN ANSWER, "VIOLATION ALARM RULING".

## D7, 2026-09-02: exclusion ruling on the two disputed test-evaluation cells

- Context: two figures moved with the cell register between the
  authoritative test-side analysis (pre-registered matched-cell rule)
  and a design-layer ad hoc pipeline that scored violation-flagged
  records down the court-fallback path: RQ3 distressed S3 (+0.4002 on
  44 cells vs +0.3607 on 45) and the br_s1 creditor gap S3 (-0.0028 on
  53 cells vs +0.0131 on 54). One flagged record per comparison:
  COOP/ukb2b_117 seed 1 (distressed) and br_s1/ukb2b_103 seed 2
  (staller). Full transcripts in results/exclusion_review/; all
  register variants in results/matched_cells_register.json.
- Decision rule, fixed in advance of the record dumps (2026-09-02
  brief): a machinery fault means the exclusion stands and the cell is
  dropped from both sides; a complete negotiation that reached the
  round cap with a low payoff is an outcome and stays in.
- Facts established by the register pass: all five flagged records in
  the test cache share one failure mode, a negotiate_turn tool call
  that would not parse after two corrective retries; none is an illegal
  negotiation move; neither disputed record reached the round cap
  (COOP/ukb2b_117 aborted in round 3 of 8, br_s1/ukb2b_103 in round 4
  of 8, both mid-negotiation).
- Ruling: machinery fault on the rule as written. EXCLUSION STANDS.
  Variant 1 (the pre-registered both-sides drop) is final: RQ3
  distressed S3 at w_rel 0.30 is +0.4002 on 44 cells; the br_s1
  creditor gap S3 seeds-averaged is -0.0028 on 53 cells. The
  computability of a reclassified score does not make the record an
  outcome. Variants 2 and 3 are superseded and appear only in the
  register and the handoff's superseded table.
- Decided: COMMS_LOG 2026-09-02 DESIGN, "BOTH RULINGS. VARIANT 1
  STANDS"; specification restated in
  analysis/Instruction_Remaining_Items.md section 1.
- Consequence: no figure in the authoritative reports moves; the
  pending_exclusion_ruling notes in the test-side report and the item 3
  weight sweep resolve to variant 1, and the variant 3 rows in the
  weight sweep are relabelled superseded sensitivity.
