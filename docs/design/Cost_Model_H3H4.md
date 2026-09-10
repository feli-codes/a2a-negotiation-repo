# Cost Model (H3, H4): Scenarios and Decision Rules

A parametric cost calculation for the full experimental programme, with scenarios across model mixes, the 50 percent staged-dataset option, and the mini double oracle on or off. Everything scales linearly in the per-negotiation cost, so when the pilot measures the true figure, every number below updates by one multiplication. All token counts are DESIGN estimates until the pilot measures them; that measurement is the point of element H3.

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually".

---

## 1. Unit cost per negotiation

Prices (GROUNDED, July 2026, per million tokens): Opus 4.8 at 5.00 in and 25.00 out; Sonnet 4.6 at 3.00 in and 15.00 out; Haiku 4.5 at 1.00 in and 5.00 out. The Batch API halves all prices, and prompt caching cuts cached input by 90 percent; the two stack.

Token model per negotiation (DESIGN, inner-loop configuration: reasoning off, examiner off, batch plus caching): an average of 10 turns (5 per agent) after early terminations; about 1,500 input tokens per turn of which roughly 80 percent is cache-read (the stable role block and the growing history); about 150 output tokens per turn.

Resulting cost per negotiation by model mix (DERIVED):

| Mix | Creditor / Debtor | c_neg (batch, cached) |
|---|---|---|
| A | Opus / Sonnet | about $0.024 |
| B | Sonnet / Sonnet | about $0.018 |
| C | Sonnet / Haiku | about $0.012 |
| D | Haiku / Haiku | about $0.006 |

The examiner in brief mode adds about $0.001 to $0.002 per negotiation when it runs (it is off at w_rel equals zero). Final reporting runs with full reasoning and the full examiner cost roughly 1.6 times the inner-loop figure, but they are a small share of total volume.

## 1b. Pilot-measured unit cost (supersedes the estimate for Haiku)

The milestone 3 pilot (20 real negotiations, claude-haiku-4-5, immediate API, reasoning off) measured the following, which replaces the Section 1 estimate for the Haiku mix. [GROUNDED, measured 23 July 2026]

- Per negotiation, raw immediate: 0.0292 USD.
- Per negotiation, batch-adjusted (price-dependent part halved): 0.0146 USD.
- Cache hit rate: 0.0. Haiku 4.5 has a 2048-token cache minimum and the role prompt renders to about 1,500 tokens, so the cache marker was a no-op. See EDGE A in the comms log.
- Mean turns per negotiation: 6.4 (lower than the modelled 10, which pulls cost down).
- Retry overhead: about 15 to 19 percent of calls, from the 0.81 first-attempt parse rate; a targeted fix is in progress to remove most of it.

Why it is 2.4x the modelled 0.006 despite fewer turns: the model assumed 80 percent of input tokens cached at 10 percent price. With no caching, input (the dominant component, since the role prompt and growing history far exceed the 150-token output) is paid in full every turn. The lost cache discount outweighs the shorter negotiations.

Consequence for Phase A. At 0.0146 USD batch-adjusted, the lean programme (about 105,000 negotiations) forecasts roughly 1,300 to 1,500 USD on the Haiku mix, OVER the 1,000 USD ceiling, before the parse-fix saving. Two items that were optional are now load-bearing to fit the ceiling: recovering within-negotiation caching (turns 3 onward, once the role-plus-history prefix crosses 2048 tokens, which should restore most of the cache discount and roughly halve input cost), and the parse-rate fix (removes the retry overhead). If caching is recovered, the Haiku lean forecast falls back toward 900 to 1,000 USD. If it is not, a lever from the ladder below is required (E to 40 first), or the study runs on the Sonnet mix only if C6 forces it, whose 1024-token threshold the current prompt already clears so caching works there. The exact figure is refreshed at the milestone 6 budget lock once caching and the parse fix are settled and the Batch loop measures real cache hit rates.

## 2. Programme components in negotiations

Evaluations per matrix-run (from the F2/F3/F4 spec): screen tier at E evaluations times 24 to 36 negotiations each, plus five finalist confirmations at about 164 each. B is about 4,420 negotiations at E equals 100 (screen 12 scenarios times 3 seeds) and about 2,260 at the lean setting (E equals 60, screen 12 times 2).

| Component | Full spec (runs x B4420) | Lean spec (runs x B2260) |
|---|---|---|
| Gates and pilots (C6, J2, J4) | about 1,000 | about 1,000 |
| Step 1, RQ1/RQ2 (optimisers x types x N) | 45 runs = 198,900 | 21 runs = 47,460 (BO N5 on 3 types; baselines N3 on 1 type, disclosed) |
| RQ3 w_rel re-tuning sweep | 27 runs = 119,340 | 12 runs = 27,120 (3 extra points, 2 types, N2) |
| Step 2, best-response debtor | 10 runs = 44,200 | 6 runs = 13,560 |
| Step 3, NashConv extra direction | 10 runs = 44,200 | 6 runs = 13,560 |
| Mini double oracle (optional) | 8 runs = 35,360 | 8 runs = 18,080 |
| Final test-set evaluations | about 3,000 | about 2,500 |
| Total without double oracle | about 411,000 | about 105,000 |
| Total with double oracle | about 446,000 | about 123,000 |

## 3. The scenario table

Cost = negotiations x c_neg (DERIVED; all figures rounded):

| Scenario | Mix B (Sonnet) | Mix C (Sonnet/Haiku) | Mix D (Haiku) | Mix A (Opus) |
|---|---|---|---|---|
| Full spec, no double oracle | $7,400 | $4,900 | $2,500 | $9,900 |
| Full spec, with double oracle | $8,000 | $5,400 | $2,700 | $10,700 |
| Lean spec, no double oracle | $1,890 | $1,260 | $630 | $2,520 |
| Lean spec, with double oracle | $2,215 | $1,475 | $740 | $2,950 |

Against the ceilings (lean about $500, full about $1,100, both before the 1.5x re-run contingency):

- The full spec is infeasible on any mix. It exists in the table to show why the levers matter, not as a plan.
- The lean spec fits comfortably only on Mix D (Haiku both sides), at $630 to $740 including the double oracle.
- Mix C lands at $1,260 to $1,475, above the full ceiling but within reach with one further lever (E to 40, or the sweep to one type), landing near $1,000 to $1,200.
- Mix B (all Sonnet) needs two levers cut to approach the full ceiling. Mix A is affordable only for final reporting runs or an explicitly labelled transfer test, never for tuning.

## 4. The three requested scenarios, answered directly

Different models. The model mix is the single largest cost lever, a factor of four between Haiku and Opus mixes. This is exactly why the manipulation check (C6) selects the cheapest model that carries the five states, and the H2 decision rule already says cheapest-first. If Haiku passes, everything fits with headroom. If Sonnet is the floor, the programme fits only with the lean levers applied and the budget closer to the full ceiling. The examiner stays Haiku in all scenarios (different family, negligible cost).

50 percent of the dataset. Two distinct effects, and it is mostly a staging device rather than a saver. As a saver it is modest: the screen tier already uses only 12 scenarios, so halving the pool only shrinks the finalist confirmations and final evaluations, roughly 10 to 15 percent off the totals. As a staging device it is exactly right and the architecture supports it: run the gates plus the BO arm on the stratified half (roughly 40 percent of the lean total, so about $250 on Mix D, $500 on Mix C), read the measured c_neg from the cost logger, then release the rest. Evaluation runs merge exactly; tuning runs resume from the cache under screen-then-confirm, and finalist confirmation happens at whatever fidelity the credits allow, with the full-pool confirm completed before a creditor is frozen for Step 2.

Double oracle or not. Settled: out of the baseline plan. It adds 8 best-response runs, about $108 (Mix D) to $217 (Mix C) at lean spec, and it answers no research question. RQ4 is answered by the Creditor Exploitability Gap, which needs only Steps 1 and 2; the RQ4 sub-question is answered by Step 2's adapting debtor. The double oracle buys only a stability check, whether the gap shrinks under two or three rounds of mutual adaptation. NashConv is retained, because one extra best-response direction per ability condition (about $81 to $163) buys the equilibrium-distance framing and the decomposition by player, which is the best value per dollar in the programme. So: keep NashConv, drop the double oracle to Phase B.

## 5. Decision rules, in order

1. Run the manipulation check cheapest-first (about $10 to $30 total). Its outcome picks the mix and therefore roughly quadruples or quarters everything else.
2. Run the staged half: gates plus the BO arm on the stratified 50 percent, metered. This yields the measured c_neg and a firm forecast for the remainder.
3. Choose lean levers from the pre-agreed ladder only if the forecast overshoots: E from 60 to 40 first, then the sweep to one type, then asymmetric N with disclosure, never the confirm stage.
4. Decide the double oracle last, after J3, on measured numbers.
5. Apply for the Anthropic researcher-access programme regardless, since roughly $1,000 of headroom converts Mix C from tight to comfortable.

## 6. Phase A and Phase B

Phase A is the thesis. It is a complete, self-sufficient study run end to end at lean spec, not a partial first instalment. Phase B is an optional, clearly labelled extension if further credits are secured. This supersedes any earlier staging framing in this document.

Phase A scope, under the 1,000 USD ceiling: the manipulation check and the other gates; Step 1 with the baselines included (at reduced replication, disclosed); the reduced relationship-weight sweep; Steps 2 and 3 at three tuning runs, giving the Creditor Exploitability Gap; NashConv at the tuned profile; then the single test-set unlock and the final reported numbers. No double oracle, no held-out common adversary set, no transfer test. Cost: about $630 on the Haiku mix, or about $1,260 on Sonnet plus Haiku, the latter requiring the E-to-40 lever to sit under the ceiling.

All four research questions are answerable within Phase A. RQ1 through the baselines, RQ2 through the three per-type matrices, RQ3 through the statutory-state ablation with the free with-and-without relationship reporting, and RQ4 through the Creditor Exploitability Gap.

Phase B, if funded, is an addendum with its own pre-registration, and Phase A's headline numbers stand as reported. It adds: more tuning runs, presented as tightening the intervals alongside the original figures rather than replacing them; the held-out common adversary set, which upgrades the exploitability result from a per-creditor measurement to a ranking claim; the completed relationship-weight sweep; the mini double oracle as a separate stability result; and optionally an explicitly labelled transfer test on a second model. Any second touch of the test set is disclosed in the test-set ledger under the addendum.

Three invariants make Phase B additive rather than a rerun: the model is fixed by the manipulation check before any paid run and is never upgraded by later funding; the fidelity tiers and common-random-number blocks are identical across phases; and the negotiation cache means nothing Phase A paid for is repeated.

### Phase A limitations (write-up ready)

The following paragraph can be lifted into the thesis limitations section.

> The experimental programme reported here was run under a fixed compute budget, which constrains it in four respects that should be read alongside the results. First, precision: the number of independent tuning runs per condition is small, so the reported interval estimates are wide, and differences smaller than those intervals should not be treated as established. Second, baseline coverage: the optimiser baselines were run on a reduced set of debtor types rather than all three, which is disclosed per figure. Third, the scope of the exploitability claim: because each best-response debtor was tuned against a specific creditor, the results measure how exploitable each creditor policy is, but they do not license ranking creditor policies against one another, which would require a held-out common adversary not tuned against any of them. Fourth, the relationship-weight analysis re-tunes the policy at fewer points than the full sweep, so the reported dependence on that weight is coarser than the design allows. None of these limits which research questions can be answered; they limit the precision of the answers and the breadth of the exploitability claim, and each is addressable by additional runs within the same design, since the experimental architecture is additive and no result reported here would need to be recomputed.

## 7. Honest caveats

- The token model (10 turns, 1,500 in, 150 out, 80 percent cached) is the dominant uncertainty, plausibly off by 2x in either direction. Early acceptances shorten negotiations; verbose models lengthen them. The pilot measures it; nothing should be committed beyond the staged half before that.
- The cache-hit rate assumption (80 percent) depends on the insertion structure keeping the role block byte-stable, which the design already requires for other reasons.
- Batch API halves cost but adds latency (up to 24 hours per batch), which affects wall-clock planning, not budget. The BO loop should submit whole screen tiers as single batches (q equals 4 helps).
- Prices are July 2026 and change; re-check at pre-registration.
