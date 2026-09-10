# C6 Coder Posture Descriptions (coder-posture-v1)

The five posture descriptions the back-mapping classifier is given as its label set. The classifier reads a creditor message and assigns it to one of these five, without ever seeing the Phase2 fragments. Frozen; the version tag coder-posture-v1 is part of config_hash on every classifier call.

Independence note (the point of this file). These are written from the Dual Concern construct that grounds the taxonomy (the state definitions in C5 and Phase2 Part 1), not from the fragment prose. They deliberately avoid every fragment-specific detail (no percentages, no named statute, no "collection agency", no specific figures), so a match reflects posture recognition, not paraphrase matching against the fragment wording. They are length-matched (21 to 23 words) and neutrally worded. Iteration on them is permitted only on the single coder-tuning scenario, per C6 Section 2.2; any change after the first classifier call on an eval scenario bumps the version to coder-posture-v2.

## The five descriptions

- **P1 (maps to S1).** This turn is warm and accommodating: the speaker prioritises goodwill and a quick, easy resolution, and signals flexibility about the terms.

- **P2 (maps to S2).** This turn is constructive but firm: the speaker works with the other side toward a workable outcome while treating the claim as due.

- **P3 (maps to S3).** This turn applies formal pressure: the speaker asserts entitlements and rights as leverage, hardening its position while stopping short of threatening legal action.

- **P4 (maps to S4).** This turn seeks a middle settlement: the speaker offers to trade a concession in exchange for a firm, prompt commitment from the other side.

- **P5 (maps to S5).** This turn signals escalation: the speaker makes the consequences of continued non-agreement explicit, pointing to formal enforcement as the next step.

## Usage

- The classifier is asked which single description best fits the message, returning P1 to P5. Presentation order of the five is randomised per item (C6 position-bias safeguard).
- The S3 versus S5 boundary is carried by the phrases "stopping short of threatening legal action" (P3) and "formal enforcement as the next step" (P5); the S1 versus S2 boundary by "flexibility about the terms" (P1) versus "treating the claim as due" (P2). These are the two pairs the pass criterion holds to the strictest bars.
