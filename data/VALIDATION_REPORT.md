# Benchmark Validation Report

**Dataset:** 200 UK B2B late-payment negotiation scenarios · seed 20260528 · reference window H1-2026

Every check below compares the generated data against a grounded target or an internal-consistency rule from the calibration framework (Rev 2).


## PASS — checks meeting target

| Check | Result | Target | Verdict |
|---|---|---|---|
| Cell balance (9 cells) | 22–23 per cell | ~22 | PASS |
| Regulatory block exactness | 0 mismatches | 0 | PASS |
| Days-overdue mix (type-weighted) | early 76 / mid 18 / severe 6 | ~77/16/7 (Creditsafe) | PASS |
| <£1k share, population-weighted | 45.1% | ~44–45% (Hiscox) | PASS |
| Reason×type consistency | 0 leaks | 0 | PASS |
| Ability×type consistency | 0 violations | 0 | PASS |
| Reservation-days within type bands | 0 violations | 0 | PASS |
| Invoice cap respected | max £72,669 | ≤£75,000 | PASS |
| Population weight mean | 1.008 | ~1.0 | PASS |
| Train/test split | 150 / 50 | 75/25 | PASS |

## FLAGGED — behaving as designed, but worth stating in the methods

1. **Unweighted band/type marginals are ~33% each, not the population shares.** This is the stratified design working as specified: cases are *balanced* across the 9 cells, and the real-world population shares (e.g. ~45% of invoices <£1k) are recovered only through `population_weight`. Report H2/H3 unweighted (per-cell); report any population-representative headline weighted. The weighted `<£1k` check above (45.1%) confirms the weights reconstruct the target.

2. **The reason marginal does not equal Atradius 34/28/27.** Expected: our reasons are *type-conditional* and the sample is type-balanced (not population-weighted to the debtor mix), and the Atradius partition is debtor-side whereas our archetypes are a latent ability×willingness construct. The reason field is internal-consistency-calibrated, not a population claim — as flagged in §11.

3. **`severe` (>90 days) tail is ~6% of the sample**, dominated by distressed cases (15% of them). Consistent with the grounded ~2–7% real-world tail; do not over-read sub-cell results on the severe band (small n).


## UNCERTAINTIES carried from the framework (unchanged by generation)

- **Invoice band split is derived, not measured** (proxy chain: OSBC mean + Hiscox tail + max-entropy log-normal). The build uses the *central* scenario (45/43/12). The low/high scenarios (35/49/16 and 55/36/9) are reproducible by changing `POP_BAND`; H3 should be reported across all three since the ≥£10k share (9–17%) scales the statutory lever.

- **Debtor-archetype population split (45/30/25)** feeds only `population_weight`; sensitivity-test ±10pp. Balanced design means H2/H3 don't depend on it.

- **'Won't-pay vs can't-pay' split is unmeasured** in any source — encoded structurally via the staller/distressed types, not calibrated to a real proportion.

- **Days-overdue is realized-lateness-on-paid (Creditsafe), a right-censored proxy** for 'overdue when collection begins'.

- **Sector late-rates are grounded but payer-side/pooled**, not SME-creditor-specific; sector sampling weights are a design choice (sector is in no hypothesis).
