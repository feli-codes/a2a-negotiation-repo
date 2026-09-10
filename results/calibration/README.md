# E4 examiner calibration set

Drawn 3 August 2026, seed 20260803, from the phase2-v3 four-state differential base
(COOP policy c640a4a1, ESC policy c526cd9c; 60 negotiations, 30 per policy).

24 items, balanced 12/12 on policy and 12/12 on debtor condition, order randomised.
Items 1-12 are double-coded by both coders; 13-24 are single-coded by the lead coder.

- `E4_calibration_transcripts.md`  the coder-facing material. Blind: no policy label,
  no examiner score, no debtor-type label, no scenario id.
- `E4_coding_sheet.csv`            blank sheet, one row per item.
- `E4_key_DO_NOT_SHOW_CODERS.json` the mapping back to records, plus each item's
  examiner score on the FULL transcript. Not to be opened before both coders submit.

Instructions: `docs/design/E4_Coder_Instruction_Sheet.md`.

RESOLVED: coders now see FULL transcripts, both roles, messages only, identical to render_transcript_for_examiner. The earlier condensed presentation created an information asymmetry with the examiner and has been withdrawn; no condensation-transfer check is needed.
the supplier's turns plus the customer's closing reply, whereas the examiner scored the
FULL transcript. Disagreement could therefore arise from unequal information rather than
unequal judgement. Before analysing, re-score these 24 excerpts with examiner-rel-v2 on
the CONDENSED text and compare against its full-transcript scores. High agreement means
condensation is information-preserving and the calibration is valid; low agreement means
it is not, and the humans must see full transcripts with the sample cut to fit.
PRESENTATION: FULL transcripts, both roles, messages only, byte-identical in content to
what render_transcript_for_examiner passes to the examiner. Coders and instrument therefore
judge the same material, so any disagreement is judgement rather than unequal information.
The earlier condensed form is withdrawn; no condensation-transfer check is required.

SAMPLE: 24 items, balanced 12/12 on policy and 12/12 on debtor condition.

DOUBLE-CODING, as executed: both coders scored ALL 24 items. The planning documents
gave 1-8 (key) and 1-12 (instruction sheet); both were reading-time estimates rather
than constraints, and the coders went further. Recorded 2026-08-07.

This is stronger than the specification, not a departure from it: reliability is
estimated on all 24 items rather than a subsample, every item carries two independent
codes, and the reliability sample and the validation sample are the same set, so there
is no question of the double-coded subset being unrepresentative of the whole.
