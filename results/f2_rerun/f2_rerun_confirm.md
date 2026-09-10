# F2 concession re-run under phase2-v3

Mode: **confirm**  
Candidate: `claude-haiku-4-5-20251001`  
Fragment set: `phase2-v3`  
Seed: 20260724  
Mandate: COMMS_LOG 2026-07-30 DESIGN ANSWER ruling 1, scoping the 2026-07-28 DESIGN CHANGE (phase2-v3 anti-waiver clauses)

Scope: states S3, S4, S5 at positions 2, 3, 10 prefixes per (state, position) cell, 60 forced turns expected. The full C6 pipeline was NOT re-run.

## F2 non-none concession rate, every state

| State | F2 nonzero rate | nonzero / n | Fragments | Evidence |
| --- | --- | --- | --- | --- |
| S2 | 0.6500 | 13 / 20 | `phase2-v2` | standing-v2-cached-turns |
| S3 | 0.1875 | 3 / 16 | `phase2-v3` | fresh-v3-rerun |
| S4 | 1.0000 | 20 / 20 | `phase2-v3` | fresh-v3-rerun |
| S5 | 0.4737 | 9 / 19 | `phase2-v3` | fresh-v3-rerun |

S2 is standing evidence from the cached phase2-v2 turns: it is not
gated on F2 and its fragment is unchanged. S1 is merged out.

## Pass criteria

Thresholds read from docs/design/C6_Manipulation_Check_Protocol.md, Gate 2 table (objective features, no classifier).

| Criterion | Metric | Threshold | Observed | Verdict |
| --- | --- | --- | --- | --- |
| G2.6 | F2 non-none concession, S4 rate | >= 0.80 | 1.0000 | **PASS** |
| G2.7 | F2 non-none concession, S3 and S5 rates | <= 0.20 each | S3 0.1875, S5 0.4737 | **FAIL** |

## Movement versus the cached v2 rates

`f2_moved`: **True**

| State | v2 rate | v3 rate | Delta | Direction | v2 source |
| --- | --- | --- | --- | --- | --- |
| S3 | 0.8000 | 0.1875 | -0.6125 | down | cached-v2-forced-turns |
| S5 | 0.6500 | 0.4737 | -0.1763 | down | cached-v2-forced-turns |

Published v2 source: `/Users/feliciapreussneudorf/Claude/Projects/Feli Master Thesis/thesis-code-repo/results/c6/claude-haiku-4-5-20251001_report.json` (gates.G2.details.F2_S{3,4,5}_nonzero_rate); recomputed-from-cache agreement: True.

## Freeze

`freeze_formalised`: **True**

COMMS_LOG 2026-07-30 DESIGN ANSWER ruling 1: the Haiku negotiator freeze (claude-haiku-4-5-20251001) formalises once the F2 re-run is completed and read, NOT on a pass. Both outcomes unblock it.

Criteria FAILED, so the pre-committed 2026-07-28 fallback applies: the concession dimension is reported descriptively, G2.6 and G2.7 are dropped from the pass criteria with this justification recorded, and RQ3 claims are limited to the escalation ladder.

## Turns and cost

Cells 60, parsed 55, freshly generated 55, resumed from cache 0, guard violations 5, unavailable prefixes 0.

Measured cost 0.2395 USD against a 1.00 USD run cap; ledger `/Users/feliciapreussneudorf/Claude/Projects/Feli Master Thesis/thesis-code-repo/results/f2_rerun_cost_log.jsonl`.

## Configuration deltas versus the cached v2 turns

- UNDER TEST: S3 and S5 fragments each gain the anti-waiver clause 'do not offer to waive or reduce the statutory sum' (phase2-v3).
- CONFOUND: the negotiate_turn tool description moved negotiate-v2 to negotiate-v3 on 2026-07-28 (commit dbdf581), dropping the mandatory opening-offer rule. The cached v2 turns were generated under negotiate-v2, so this contrast is live-configuration versus gate-era configuration, not fragment-only.
- CONFOUND: AnthropicClient max_tokens moved 512 to 1024 after the gate, so v3 turns truncate less often than the cached v2 turns.
- COST ONLY: the R1 accumulating-prefix cache breakpoint and a 120s request timeout were added after the gate; neither changes the action schema or the fragment text.
