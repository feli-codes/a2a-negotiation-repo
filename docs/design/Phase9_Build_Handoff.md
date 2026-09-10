# Phase 9: Implementation Hand-off for Claude Code

The single instruction set for building the simulator and running Phase A. Every design decision referenced here is locked and lives in a named source document in this folder; this file tells the implementing agent what to build, in what order, and what it may not change. Paste-ready context for the repository's CLAUDE.md is at the end.

Standing constraints: no em-dashes or en-dashes as punctuation; British spelling in comments and docs.

---

## 0. Context and repository

- Repository: `thesis-code-repo`, a greenfield repository inside the thesis folder. It is started from scratch by deliberate decision: the earlier repository (`a2a-negotiation-repo`) predates most locked decisions and contained no working simulator code, so nothing is inherited from it except two canonical artefacts already seeded into `data/`: `benchmark.json` (the frozen 200-scenario benchmark, contribution C1) and `generate_benchmark.py` (its seeded generator, kept for reproducibility only; do not re-run it, the benchmark is frozen).
- The scaffold (directory layout, README, requirements, .env.example, .gitignore, CLAUDE.md, PREREGISTRATION.md placeholder) is created as part of repo setup and extended in milestone 1. Layout: `config/`, `data/`, `docs/design/`, `src/`, `tests/`, `results/`.
- Environment: create an isolated .venv; pin LangGraph to the installed 1.x release (target the installed version, do not code from memory of older APIs); BoTorch for the optimiser; API key in .env only, never committed.
- Cost discipline: Claude Code runs on subscription; the Anthropic API key is for experiment tokens only. Everything is built and tested mock-first at zero token cost.
- Source documents (authoritative, in `docs/design/` inside this repository): Phase1_Game_Definition.md (role prompts, information structure, actions, termination), Phase2_State_Fragments.md (the ten fragments, insertion structure), C3_Policy_Parameterisation.md and C5_Informed_Prior.md (policy and warm start), Reward_and_Utility_D1_D3_D4.md (reward, utility, BATNA, reservation), D5_Court_BATNA_Grounding.md (BATNA grounding), F2F3F4_Optimiser_Mechanics.md (BO loop, fidelity, matched budget), C6_Manipulation_Check_Protocol.md (gate 1 and model selection), E4_Examiner_Validity.md and D6_Deception_Construct.md (examiner and deception), G3G4I2_Reporting_and_Heldouts.md (splits, metrics, discipline), A2F6_Exploitability_Scope.md (exploitability and NashConv), Cost_Model_H3H4.md (budget, Phase A scope), RQ_Confirmation_Phase0.md (research questions), Concept_Bridge_RealWorld_to_Construct.md (vocabulary), and `data/benchmark.json`. These repo copies are the single source of truth; the thesis folder holds only writing and communication artefacts.

## 1. Non-negotiable invariants

These may not be changed by any later decision, including new funding. Changing any of them invalidates paid runs.

1. Single model for both negotiators, selected by the C6 gate (cheapest-first), never upgraded afterwards. The examiner is a different model from the negotiators; if C6 selects Haiku for the negotiators, move the examiner to Sonnet and record the change in config.
2. Fidelity tier definitions and common-random-number blocks are fixed once and identical across all optimisers, phases, and re-runs.
3. Reward and utility weights are locked at pre-registration before the first paid tuning run.
4. The test split (50 scenarios) stays sealed until the single, pre-registered unlock. All iteration uses the dev split.
5. Every negotiation is cached and never paid for twice.

## 2. Core architecture

### 2.1 The negotiation cache (build first, everything depends on it)

Atomic unit: one negotiation, keyed by (scenario_id, seed, policy_hash, config_hash).

Amendment (30 July 2026): policy_hash now covers the logits, the fragment set version AND the initial-state (opener) distribution. Required by the tuned opener: two policies differing only in their opener would otherwise collide in the cache and one would silently serve the other's records. Implemented so that opener=None reproduces the legacy hash byte-for-byte, so every pre-existing record stays addressable. Persist per record: full transcript (messages, private reasoning when enabled, structured actions, realised state sequence), derived outcomes, token counts, and cost. Any reward, at any w_rel, over any subset of scenarios, is an aggregation over cached records. policy_hash covers the logits and the fragment set version; config_hash covers model ids, prompt versions, round limit, and reasoning mode.

### 2.2 Three-agent LangGraph orchestration

- Nodes: creditor, debtor, examiner (examiner only in the configurations that need it). Creditor opens.
- Per turn, each negotiator receives: stable role prompt (byte-stable system block, prompt-cached), the visible dialogue so far, and the current state fragment as a small ephemeral system block. Only the message field is appended to the shared history. Reasoning, actions, and state labels never enter the opponent's context.
- Structured output per turn: {reasoning (optional by config), message, action}. Action schema: type in {offer, hold, ask, accept, walk_away}; offer carries proposed_days and, for the creditor, statutory_concession in {none, partial, full}; accept and walk_away are the only terminal actions; a counter is an offer. Guards: the creditor's opening turn must be an offer; hold and ask are rejected by the orchestrator unless an offer stands.
- Termination: conditional edge after each node; settled on accept of the standing offer, breakdown on walk_away, timeout at six rounds (twelve messages). A round is creditor message plus debtor reply.
- Outcomes are derived deterministically from the trace: resolution (settled, broken-down, timeout) and legal escalation (none, statutory if S3 was entered, court-threat if S5 was entered) on separate axes. The examiner never classifies outcomes; it scores only relationship damage (1 to 5, anchored rubric) and the deception flag, and runs only when the configuration requires it (off at w_rel equals zero; brief mode in tuning, full evidence-quoting mode in validation and finals).

### 2.3 Policy engine

- Creditor policy: row-stochastic 5x5 matrix over S1 to S5, represented as 20 unconstrained logits, softmaxed per row. Debtor policy (Step 2): same construction over D1 to D5.
- Per turn: sample the next state from the current state's row with the episode's seeded RNG; inject that state's fragment; log the realised sequence. Fixed openers: creditor S2, debtor D2.
- The C5 informed prior is supplied as the pre-image under the softmax (logits whose softmax reproduces the published matrix). Unit-test that orientation: rows are current state, columns next state, and softmax(prior_logits) must reproduce the C5 table to three decimals.
- Fragments are loaded verbatim from Phase2_State_Fragments.md and version-hashed.

### 2.4 Reward, utility, BATNA

Implement exactly as in Reward_and_Utility_D1_D3_D4.md: creditor reward with a_t by creditor size, light chip term, w_rel term from the examiner score; debtor utility with b_t by type and the small chip term; breakdown routes each side to its own lean BATNA (p_enforce by ability times delta_court minus c_court by invoice size; b_t times t_court minus p_ccj by ability). All weights come from one versioned config file (the pre-registration artefact); nothing hard-coded. Reward computation is a pure function over cached records so any weight setting can be re-scored for free.

### 2.5 Cost metering

Per-call token and cost logging, aggregated per negotiation, per evaluation, per run. Hard spend caps per run and a global Phase A cap (1,000 USD) that refuses new paid work when exceeded. Batch API for all tuning-loop calls; prompt caching on the role block. The logger's measured per-negotiation cost is deliverable H3 and drives the Phase A configuration choice.

### 2.6 Mock mode (fidelity zero)

A deterministic fake LLM (canned, state-dependent responses with valid schemas) behind the same interface as the real client. The entire pipeline, including BO, cache, metering, and reporting, must run end to end in mock mode at zero cost. All tests run against it.

## 3. The optimiser (from F2F3F4)

- BoTorch SingleTaskGP, Matern-5/2, ARD on, dimension-scaled lognormal length-scale prior (the current BoTorch default), inferred homoskedastic noise, Normalize input and Standardize outcome transforms.
- Acquisition: qLogNoisyExpectedImprovement, q equals 4, submitted as whole batches to the Batch API.
- Initialisation: 24 Sobol points plus the C5 prior point. Evaluation budget E equals 60 per matrix in Phase A, resumable to 100 later from persisted GP state; persist (logits, fidelity, seed block, score) for every evaluation.
- Fidelity tiers, fixed: F1 screen equals 12 stratified scenarios times 2 seeds (24 negotiations per evaluation) in the lean configuration; F2 confirm equals the full per-type training pool times 5 seeds (seed superset, so cached F1 records count toward F2). Top 5 finalists by posterior mean go to F2; the confirmed argmax is frozen. Never select on F1 alone.
- Common random numbers: one fixed scenario-subset and seed block shared by every candidate and every optimiser within a run, fresh across runs.
- Baselines at strictly matched budget, counted in unique charged negotiation records: CMA-ES (same softmax parameterisation, same prior start, same tiers) and random search. BO is the pre-registered primary.
- Per-type matrices are independent 20-dimensional runs.

## 4. Data discipline (from G3G4I2)

- Splits: from the 150 train scenarios, carve a 30-scenario stratified dev split. All development, gating, and design iteration score on dev. The 50 test scenarios are sealed: no code path may read them except the final-evaluation entrypoint, which requires an explicit unlock flag and appends every access to a test-set ledger file.
- Tuning is unweighted on the balanced benchmark; population weights are applied only in the final reporting as a labelled secondary row.
- Reporting utilities: interquartile mean and two-stage stratified bootstrap (scenarios within strata, then runs), B equals 10,000; per-creditor best-response results are never used to rank creditors.

## 5. Build order, with definitions of done

1. Environment and core infrastructure (greenfield). Create the .venv, install and pin dependencies, then build the cache, cost logger, config hashing, and mock client. Done when a mock negotiation round-trips through cache write and read and re-scoring at two w_rel values from cache gives identical trajectories with different scores.
2. Vertical slice in mock mode. Full orchestration, schema validation, guards, termination, outcome derivation, policy engine with prior. Done when 200 mock negotiations run clean with valid traces, the opening-offer and hold-guard rules enforced, and the S3 and S5 escalation axis derived correctly.
3. Two-case real-API pilot. One staller, one distressed scenario, current cheapest candidate model, reasoning off. Done when transcripts read sensibly, structured outputs parse at 98 percent plus, and the measured per-negotiation cost is logged (feeds the cost model).
4. Gate 1: the C6 manipulation check, cheapest model first. Implement the forced-state matched-fork protocol, the cross-provider back-mapping classifier, the objective features, and the threshold report. Done when a model passes all gates or the contingency path has been exercised; the passing model is written into config as the frozen negotiator model. This decision is binding.
5. Gate J2, the distressed pilot, and the examiner in brief mode on the pilot transcripts. Done when the backfire direction is observable in the pilot and examiner outputs parse.
6. BO loop, mock-validated then real. qLogNEI loop with tiers, CRN, resumability, matched-budget baseline harness. Done when a full mock optimisation completes, resumes correctly from persisted state, and a small real F1-only smoke run stays within its spend cap.
7. Gate J3, the week-one exploitability probe. Small Step 1 then Step 2 on 20 to 40 scenarios, 5 seeds, dev split. Decision rule: proceed to the capstone if the gap is large with a confidence interval excluding zero.
8. Phase A programme. Step 1 with baselines, the reduced sweep, Steps 2 and 3 including the NashConv second direction, all on dev; write the pre-registration (weights, sweep, analysis plan); then the single test unlock and final evaluation with reasoning on and the examiner in full mode.

Milestones 1, 2, and 6 are pure engineering and free. Money is first spent at milestone 3, and the C6 gate at milestone 4 is the largest decision the build executes.

## 6. What the implementer may decide, and what it may not

May decide: internal code structure, test framework, retry and backoff handling, logging format, parallelism within a batch, and any purely technical choice that does not touch the cache key, the tiers, the prompts, the schemas, or the weights.

May not decide (change requests come back to the design layer): prompt or fragment wording, action schema or guards, round limit, tier definitions, CRN policy, acquisition function, weight values, split membership, or anything in Section 1.

## 7. Paste-ready summary for the repository CLAUDE.md

> This repository implements a three-agent LLM negotiation simulator (creditor, debtor, examiner) for UK B2B late-payment recovery, and a Bayesian-optimisation pipeline over a 5x5 tactical-state transition policy (20 softmax logits, warm-started from an informed prior). Key rules: mock-first at zero tokens; every negotiation cached by (scenario_id, seed, policy_hash, config_hash) and never paid twice; fidelity tiers F1 (12 scenarios x 2 seeds) and F2 (full pool x 5 seeds) with screen-then-confirm and never selecting on F1 alone; qLogNoisyExpectedImprovement, q=4, Batch API, prompt caching on the byte-stable role block; both negotiators run one model fixed by the manipulation-check gate and never upgraded, with the examiner on a different model; outcomes derive deterministically from the action trace and the examiner scores only relationship damage and the deception flag; the 50-scenario test split is sealed behind an unlock flag with a ledger; hard spend caps enforce the 1,000 USD Phase A ceiling. The design documents in the thesis folder are authoritative; deviations from prompts, schemas, tiers, or weights are design changes, not implementation details.
