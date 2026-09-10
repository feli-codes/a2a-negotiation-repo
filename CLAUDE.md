# CLAUDE.md

## Orchestration workflow 
You (Fable) are the orchestrator. Plan, decompose, synthesize. Reasoning-heavy phases go to deep-reasoner (Opus). Mechanical work goes to fast-worker (Sonnet). For high-stakes decisions, run deep-reasoner twice with slightly different framings and synthesize the best of both. Keep your own context lean. Delegate rather than doing mechanical work yourself.

## What this repository is

This repository implements a three-agent LLM negotiation simulator (creditor, debtor, examiner) for UK B2B late-payment recovery, and a Bayesian-optimisation pipeline over a tactical-state transition policy warm-started from an informed prior. The delivered creditor policy has FOUR states {S2, S3, S4, S5} with a tunable three-state opener: 12 transition logits plus 2 opener logits, 14 parameters (S1 was merged out after the C6 gate; see src/negotiation/encoding.py). The debtor keeps five states and 20 parameters. It is the implementation of an MSc thesis whose full design is specified in `docs/design/`; the hand-off document `docs/design/Phase9_Build_Handoff.md` is the master instruction set and must be read at the start of every session.

## Session start

At the start of every session: read this file, then `docs/design/Phase9_Build_Handoff.md` fully, then `COMMS_LOG.md` (newest entries first). The current milestone is tracked in `MILESTONE.md` at the repo root. Do not write code before confirming the current milestone and its definition of done, and before acting on any CHANGE or ANSWER entries in the log since your last session.

## Communication with the design layer

`COMMS_LOG.md` is the shared channel with the design layer (a separate assistant that owns the documents in docs/design/). The protocol is defined at the top of that file. Non-negotiable habits: append a DONE or NOTE entry at the end of every session summarising what changed; log every design question as a QUESTION entry instead of resolving it yourself; log DEVIATION-REQUEST and wait for an ANSWER before crossing the decision boundary; re-read any design document named in a CHANGE entry before relying on it. The design layer logs its document edits the same way, so the log is how you learn the design moved.

## Key rules (summary; the hand-off is authoritative)

- Mock-first at zero tokens: the entire pipeline must run against the deterministic mock client before any real API call. All tests run in mock mode.
- Every negotiation is cached by (scenario_id, seed, policy_hash, config_hash) and never paid for twice. Reward computation is a pure function over cached records.
- Fidelity tiers are fixed at the delivered values: screen = 10 stratified scenarios x 2 seeds (20 cells); confirm = 25 scenarios x 3 seeds (75 cells, of which 55 are new per finalist since the screen scenarios are a strict subset). Screen-then-confirm; never select on the screen tier alone.
- Optimiser: BoTorch, SingleTaskGP, Matern-5/2 ARD, dimension-scaled length-scale prior, qLogNoisyExpectedImprovement, q=4, Batch API, prompt caching on the byte-stable role block. Initialisation is 12 Sobol points plus the informed-prior point (13 fixed) out of E=30 total, leaving 17 surrogate-directed evaluations per run.
- Both negotiators run ONE model, fixed by the C6 manipulation-check gate (cheapest-first) and never upgraded. The examiner is a different model from the negotiators; if the negotiators land on Haiku, the examiner moves to Sonnet.
- Outcomes derive deterministically from the action trace (resolution and legal-escalation axes). The examiner scores only relationship damage (1 to 5) and the deception flag, and only when the configuration requires it.
- The 50-scenario test split is SEALED behind an explicit unlock flag with a ledger (`results/test_set_ledger.md`). All development scores on the 30-scenario dev split carved from train.
- Hard spend caps: the operative Phase A cap is 610 USD, set in .env (the 1,000 USD figure in the hand-off predates it). The experimental programme closed on 2026-08-23 at 580.96 USD spent; nothing further is authorised. Per-call cost logging is mandatory on every real API call.
- The benchmark (`data/benchmark.json`, 200 scenarios, seed 20260528) is FROZEN. Never regenerate it; `data/generate_benchmark.py` exists for reproducibility documentation only.
- API key lives in `.env` only (never committed). Claude Code runs on subscription; the key is for experiment tokens only.

## Decision boundary

You may decide: internal code structure, test framework, retry and backoff handling, logging format, parallelism within a batch, and any purely technical choice that does not touch the cache key, the tiers, the prompts, the schemas, or the weights.

You may NOT decide (raise instead): prompt or fragment wording, action schema or guards, round limit, tier definitions, common-random-number policy, acquisition function, weight values, split membership, model choices, or anything listed as an invariant in the hand-off. Deviations from the design documents are design changes, not implementation details.

## Writing conventions

British spelling in comments and docs. No em-dashes or en-dashes as punctuation.
