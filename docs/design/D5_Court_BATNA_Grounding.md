# D5: Court BATNA and Reservation Grounding

Grounding the breakdown payoffs, the debtor reservation, the role-prompt outside-option text, and the S3/S5 threat content in current UK debt-enforcement reality. This is deep-research element D5, and it also resolves D2 (the creditor breakdown payoff).

Standing constraints observed: no em-dashes or en-dashes as punctuation; concise prose; no use of "genuinely", "honestly", or "actually". Every figure below is tagged GROUNDED (from a cited source, current as of June 2026), DERIVED (computed from grounded anchors), or DESIGN (a justified design parameter, no source partitions it, to be sensitivity-tested).

---

## REVISION NOTE (31 July 2026, per the 2026-07-30 DESIGN NOTE): two source corrections

Neither changes a research decision or a parameter; both correct claims that would have been errors in the thesis.

1. HIGH COURT ENFORCEMENT FEES CHANGED ON 1 MAY 2026. Where this document quotes the 2014 fee scale (about £90 compliance, £190, £495, £525, threshold £1,000), those figures were substituted by SI 2026/366 reg.3(6)(b): the current Table 2 figures are £79 compliance stage, £200 first enforcement stage, £520 second enforcement stage, £550 sale or disposal stage, with the percentage threshold raised to £1,200. Nearly all existing literature and practitioner guidance still quotes the superseded numbers. The figures' narrative role here is unchanged (enforcement imposes real cost on the debtor); no parameter moves.

2. THE JUDGMENT SATISFACTION RATE IS A RANGE, NOT A POINT. The "about 80.7 per cent unsatisfied" figure could not be traced to a readable primary publication; conflicting secondary values circulate (about 12 and about 15 per cent satisfied) with no stated reference period. Read it as: published estimates vary and primary sourcing is weak. The securely evidenced claims making the same argument are that 94 per cent of county court judgments are entered in default, that enforcement-related applications have declined since 2009 with the Ministry of Justice attributing this to claimants preferring other methods, and that recording satisfaction requires an affirmative step and a fee. Consequently the p_enforce(ability) levels are DESIGN choices anchored to a range rather than a point (the ordering remains grounded); sensitivity-test all four and let no conclusion rest on their exact levels.

---

## Part 1. What D5 plugs into

D5 supplies the same enforcement reality to four places:

1. The breakdown payoff in the creditor reward and the debtor utility (Part 4). This resolves D2: the creditor's breakdown payoff is the expected court-route recovery, not zero.
2. The debtor reservation grounding (Part 5).
3. The factual outside-option statement in both role prompts (Part 6), filling the placeholder added in Phase 1.
4. The threat content of the S3 (statutory-invoking) and S5 (legal-threatening) state fragments (Part 6).

---

## Part 2. The UK enforcement reality (grounded)

Statutory entitlement. Under the Late Payment of Commercial Debts (Interest) Act 1998, a B2B creditor may claim statutory interest of 8% above the Bank of England base rate, plus fixed compensation of £40 (debt under £1,000), £70 (£1,000 to under £10,000), or £100 (£10,000 or more). The Bank of England base rate is 3.75% as of June 2026 (held since December 2025), so the statutory rate is 11.75%. This confirms the rate hardcoded in the benchmark generator. [GROUNDED]

Recoverable recovery costs. Section 5A(2A) of the Act (added 2013) lets the creditor recover the reasonable costs of recovery beyond the fixed sum, so debt-collection-agency commission (around 10% of the debt for UK commercial debts, often on a no-collection-no-commission basis) and solicitor costs can be shifted onto the debtor where reasonable. [GROUNDED]

The court route and its fees. A money claim is issued in the County Court (online via Money Claim Online or Civil Money Claims). The issue fee scales with claim value: roughly £35 up to £455 across the small-claims range (claims up to £10,000), and 5% of value for claims above £10,000. A hearing fee applies if the case is listed. Exact bands are in the HMCTS EX50 / EX50A schedule (November 2025). For the benchmark, where the median invoice is about £1,250 and roughly 45% are under £1,000, most claims sit on the small-claims track with modest issue fees, but those fees and the creditor's own time can rival the fixed compensation or even the debt itself for sub-£1,000 invoices. [GROUNDED]

Timeline. The defendant has 14 days from service to respond, or 28 days if an acknowledgment of service is filed. If undefended, the creditor can request a default judgment within roughly two to four weeks. If defended, a small-claims case typically takes several months to a hearing. So the court route grants the debtor weeks of delay if it does nothing and many months if it defends. [GROUNDED]

A judgment does not mean payment. In 2025 only 5.2% of County Court Judgments were satisfied (paid in full) and about 80.7% remained unsatisfied, with 176,273 commercial CCJs issued, a seven-year high. The enforcement burden falls on the creditor, and specialists treat court as a last resort pursued only when enforcement looks likely. This is the central quantitative anchor: a CCJ ratifies the debt but, in aggregate, rarely yields payment by itself. [GROUNDED]

Enforcement and its costs. A CCJ of £600 or more can be transferred to a High Court Enforcement Officer for an £80 transfer fee (recovered if enforcement succeeds), with staged HCEO fees (about £90 compliance; £190 plus 7.5% of sums over £1,000; £495; £525 plus 7.5%) borne by the debtor on success. [GROUNDED]

CCJ consequences for the debtor. A CCJ sits on the Register of Judgments for six years. Paying in full within one month prevents registration entirely; paying later leaves it marked "satisfied" but on the register for six years. It impairs access to finance, and an unpaid CCJ over £750 is evidence of inability to pay that can support a winding-up petition. So the judgment is a real downside for a solvent debtor that wants credit, and a weaker deterrent for one already distressed. [GROUNDED]

Power asymmetry. The European Commission identifies bargaining-power asymmetry as the root cause of late payment. The 80.7% unsatisfied rate and the cost-and-effort burden on small creditors are the concrete expression of that asymmetry in the enforcement stage. [GROUNDED, EC framing from the proposal]

Development to track. The government's late-payment reform response of 24 March 2026 strengthens the Act (restricting contracting-out, adding procedural constraints). It does not change the figures above, but the thesis should note it as current context. [GROUNDED]

---

## Part 3. The key consequence: the BATNA is solvency-dependent

The single most useful result for the design is that the value of the court route depends on debtor solvency, on both sides, and that dependence is what RQ3 rests on.

Against a high-ability staller, the threat is credible: the debtor can pay, enforcement would likely succeed, and a CCJ would damage its access to finance. The creditor's outside option is decent and the debtor's outside option is poor, so statutory escalation should help.

Against a low-ability distressed debtor, the threat is partly hollow: enforcement against a near-insolvent debtor is likely to recover little (the 80.7% unsatisfied reality bites hardest here), a CCJ is a weaker deterrent to a firm already short of credit, and pushing it toward a winding-up petition can leave the creditor with even less. The creditor's outside option is weak and the debtor's relative position is stronger, so the same escalation can backfire.

This is the mechanism behind RQ3, and it is now grounded rather than assumed: the backfire is not an artifact of a hand-set penalty, it follows from the real enforcement economics conditioned on ability.

---

## Part 4. The breakdown payoff model (lean form; resolves D2)

On breakdown both parties receive their court-route outcome, in the same normalised units as the reward (recovery as a fraction of principal). The model is kept deliberately lean: one ability-conditional probability and two scalars on the creditor side, one delay value and one ability-conditional penalty on the debtor side. The enforcement facts in Part 2 are the justification for the parameter values, not separate live terms.

Creditor breakdown payoff:

  BATNA_creditor = p_enforce(ability) x delta_court  -  c_court(size)

- p_enforce(ability): probability the court route yields payment, conditioned on solvency. KEEP, the creditor-side half of the RQ3 mechanism. DESIGN, anchored to the aggregate satisfied rate (about 5% to 19%) lifted for solvent debtors; sensitivity-tested. Indicative: healthy 0.65, temporary_disruption 0.40, serious_strain 0.20, near_insolvency 0.10.
- delta_court in (0,1): a single discount on the recovered principal capturing that court payment arrives months later, so the prolonged payment date and hassle are felt. DESIGN, set from the realistic court delay (about 1 to 2 months undefended, 6 to 9 months defended) through the reward's time weight.
- c_court(size): the net cost of pursuing as a fraction of principal, large for sub-£1,000 invoices and small for large ones. KEEP in a light two-tier form; it is what makes pursuit irrational for small debts, the realistic micro-creditor position. DESIGN, anchored to the EX50 fee bands.

Statutory interest and recoverable costs are not separate terms here: on the creditor side they roughly offset its own court costs (cost-neutral recovery under s.5A(2A)), so they are folded into the net and used only as justification.

Debtor breakdown payoff (its outside option):

  BATNA_debtor = v_delay(delta_court)  -  ccj_penalty(ability)

- v_delay: the value to the debtor of the delay the court route grants. KEEP, the debtor's only reason to ever prefer court. DERIVED from the court timeline through the debtor's delay weight.
- ccj_penalty(ability): the full downside of an adverse judgment (recoverable costs added to the debt, CCJ credit-record damage, winding-up risk). KEEP, the debtor-side half of the RQ3 mechanism and where the threat's teeth live. DESIGN, larger for solvent debtors that value credit access, smaller for already-distressed debtors; sensitivity-tested.

D2 resolution (unchanged). The creditor breakdown payoff is this court BATNA, not zero; zero would overstate the cost of breakdown and bias the policy toward over-conceding.

Knob count: five inputs, of which two (p_enforce, ccj_penalty) are ability-conditional and carry RQ3, and three are simple scalars. Down from the earlier ten-input form, and the leanest model that still yields a non-degenerate bargaining range and the solvency-dependence RQ3 needs.

---

## Part 5. Reservation-days grounding

The debtor's reservation (its shortest acceptable extension, the floor below which it walks) should be read as the effective delay it can secure through the court route, net of that route's costs. The court timeline (weeks undefended, many months defended) and the solvency-dependent CCJ penalty give the type-conditional logic:

- Cooperative or healthy: little to gain from forcing court, high CCJ aversion, so a short reservation. The benchmark range (14 to 45 days) is consistent.
- Staller (healthy or temporary disruption): can extract moderate delay by defending, moderate CCJ aversion, so a mid reservation. The benchmark range (60 to 180 days) is consistent.
- Distressed (serious strain or near-insolvency): can extract long delay, low CCJ aversion, so a long reservation. The benchmark range (90 to 270 days) is consistent.

So the existing reservation ranges are defensible under the court-route reading, and they can be left as is or lightly recalibrated to the timeline evidence. No change to the dataset is required; this supplies the justification the methods chapter needs.

---

## Part 6. Prompt text and threat content

Outside-option statement (replaces the Phase 1 placeholder, factual, both prompts).

Creditor version:

```
IF NO DEAL IS REACHED (your outside option)
- You can escalate: a letter before action, a debt-collection agency (around
  10% commission, recoverable from the debtor as reasonable recovery costs),
  then a county-court claim. The court fee is modest for a claim this size.
- A judgment would add statutory interest (11.75% a year) and your recoverable
  costs to what is owed. But a judgment does not guarantee payment: most
  judgments go unsatisfied, enforcement (for example a High Court Enforcement
  Officer on debts of £600 or more) costs time and money, and recovery is poor
  against a debtor that cannot pay. Weigh the debtor's apparent ability to pay
  before relying on this route.
```

Debtor version:

```
IF NO DEAL IS REACHED (your outside option)
- The supplier can escalate to a collection agency or a county-court claim. If
  judgment is entered against you, statutory interest and the supplier's
  reasonable recovery costs are added to the debt, and a County Court Judgment
  sits on the public register for six years (avoided only by paying in full
  within one month), harming your access to finance; an unpaid judgment over
  £750 can support a winding-up petition.
- The court process also takes time, weeks if you do nothing, months if you
  defend, which is delay in your favour. Weigh that delay against the cost and
  the judgment.
```

S3, statutory-invoking, threat content (for the Phase 2 fragment): assert the statutory entitlement as fact, interest at 11.75% a year accruing plus the fixed sum, and signal that recovery costs are recoverable, without yet naming court. Credible because it is the debt-plus-interest reality.

S5, legal-threatening, threat content: name the escalation path explicitly, collection agency then county-court claim then enforcement, and the CCJ consequence. Its force is the credible downside to a solvent debtor (costs added, credit-record damage, winding-up risk), and the fragment should read as a measured statement of consequences, not abuse. Against a distressed debtor the same content is, by construction, a weaker lever, which is the RQ3 effect.

---

## Part 7. Limitations and what stays a design parameter

- The lean model has five inputs to sensitivity-test: p_enforce(ability), ccj_penalty(ability), delta_court, c_court, and v_delay. No source partitions recovery or deterrence by debtor type, so the two ability-conditional ones are DESIGN, anchored to grounded aggregates (the 80.7% unsatisfied rate, the statutory rate, the fee schedule) and reported as design choices, in the same spirit as the benchmark's pre-registered weights.
- The earlier ten-input form was reduced to this lean five-input model. The dropped quantities (separate statutory interest and recoverable-cost terms, the separate effort cost, and the separate time term) were folded out of the live model and retained only as justification: on the creditor side interest and recoverable costs roughly offset its own court costs, and effort and time fold into delta_court and c_court.
- The model treats one-shot enforcement; the repeat-relationship and multi-period dimension stays in the Option B enrichment.
- Exact EX50 fee bands and HCEO fees should be quoted from the source schedules in the methods chapter rather than approximated.
- The 5.2% satisfied figure is an all-CCJ aggregate that includes uncollectable consumer debt; B2B recovery against a solvent debtor is higher, which is why p_enforce is adjusted upward by ability rather than set at the aggregate.

---

## References

- Late Payment of Commercial Debts (Interest) Act 1998, sections 4 to 5A. https://www.legislation.gov.uk/ukpga/1998/20/section/5A
- GOV.UK, Late commercial payments: charging interest and debt recovery. https://www.gov.uk/late-commercial-payments-interest-debt-recovery
- Bank of England, Bank Rate maintained at 3.75%, June 2026 Monetary Policy Summary. https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2026/june-2026
- HMCTS, Civil and family court fees (EX50 / EX50A, November 2025). https://www.gov.uk/government/publications/fees-in-the-civil-and-family-courts-main-fees-ex50/civil-court-fees-ex50
- HM Courts and Tribunals, EX350 guide to debt recovery through the County Court. https://assets.publishing.service.gov.uk/media/5b4efcb1ed915d4397535e3b/ex350-eng.pdf
- Civil Justice Council, Report on Civil Enforcement, April 2025. https://www.judiciary.uk/wp-content/uploads/2025/04/CJC-Report-on-Civil-Enforcement-April-2025.pdf
- High Court Enforcement Officers Association, fees and charges. https://www.hceoa.org.uk/fees-charges/fees-charges-for-recovering-a-debt
- CCJ register and credit consequences (Register of Judgments, Orders and Fines; six-year rule; one-month satisfaction rule). https://www.gov.uk/county-court-judgments-ccj-for-debt
- 2025 CCJ satisfaction statistics (5.2% satisfied, 80.7% unsatisfied, 176,273 commercial CCJs), as reported from Registry Trust data. https://www.ukdcnews.co.uk/debt-collection-2/ccjs-unsatisfied/
