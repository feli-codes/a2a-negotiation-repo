# Current milestone

Milestone 6: BO loop, mock-validated then real.

qLogNEI loop with tiers, CRN, resumability, matched-budget baseline
harness. Done when a full mock optimisation completes, resumes
correctly from persisted state, and a small real F1-only smoke run
stays within its spend cap. The mock half is complete (2026-07-30 CODE
DONE); the real half is the ONE Step 1 condition cost checkpoint
sequenced after the calibration-base regeneration per the 2026-07-30
DESIGN ANSWER. Source: docs/design/Phase9_Build_Handoff.md section 5,
item 6.

## Completed

- Milestone 1: environment and core infrastructure. See COMMS_LOG.md
  2026-07-22 CODE MILESTONE.
- Milestone 2: vertical slice in mock mode. See COMMS_LOG.md 2026-07-23
  CODE MILESTONE.
- Milestone 3: two-case real-API pilot. See COMMS_LOG.md 2026-07-23
  CODE MILESTONE (round 2). Real spend to date across both pilot
  rounds: 1.14 USD, well inside the 5 USD run cap and the 1,000 USD
  Phase A ceiling.
- Milestone 4: the C6 manipulation-check gate. Negotiator model FROZEN
  as claude-haiku-4-5-20251001 in config/models.json (binding,
  invariant 1). The contingency path was exercised: the scoped F2
  re-run under phase2-v3 (2026-07-30) passed G2.6 (S4 1.00) but failed
  G2.7 on S5 (0.4737 after the anti-waiver clause; S3 passed at
  0.1875), engaging the pre-committed fallback: concession dimension
  reported descriptively, G2.6/G2.7 dropped from the pass criteria,
  RQ3 limited to the escalation ladder. Freeze formalises on
  completion per the 2026-07-30 DESIGN ANSWER ruling 1. Examiner is
  gemini-2.5-flash (examiner-rel-v2), cross-provider per the
  2026-07-29 DESIGN CHANGE.
- Milestone 5: distressed pilot, backfire direction and examiner in
  brief mode. Covered by the differential probe (COOP versus ESC
  separation, examiner scores parsing cleanly) and the examiner model
  selection; see COMMS_LOG 2026-07-29 CODE DONE.

No milestone is complete until its definition of done in docs/design/Phase9_Build_Handoff.md
section 5 is met and committed.
