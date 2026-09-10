# LatePay and LatePayBench

A creditor agent and a debtor agent negotiate the recovery of an overdue invoice under the UK Late
Payment of Commercial Debts (Interest) Act 1998. An independent examiner agent scores the damage to
the commercial relationship. Both negotiators act through a tactical-state policy, represented as a
row-stochastic transition matrix and fitted by Bayesian optimisation against CMA-ES and random-search
baselines at matched budget.

LatePayBench is the benchmark they run on: 200 UK late-payment scenarios, calibrated against published
enforcement and payment statistics, split into tuning, development and sealed test sets.

This repository is the software archive for an MSc thesis at Imperial College London. It holds the
simulator, the benchmark, every cached negotiation record, and the analysis behind every table and
figure in the thesis. It is a publication snapshot and carries a single commit; the development
history is kept in a separate repository.

## Contents

| Path | Contents |
|---|---|
| `src/negotiation/` | The library: orchestration, policy engine, reward, cache, optimiser, analysis |
| `scripts/` | Entry points, one per experiment or analysis pass, each writing to `results/` |
| `tests/` | Pytest suite, running against the deterministic mock client at zero cost |
| `config/` | Model choices and the frozen reward weights (`weights.json`) |
| `data/` | The frozen 200-scenario benchmark, the split assignment, and the seeded generator |
| `results/` | Every run report, cached record, cost ledger and analysis output, committed as the record |

The benchmark in `data/` is frozen and never regenerated. The generator is kept for documentation and
to make the calibration auditable.

## Installation

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .
.venv/bin/python -m pytest
```

No API key is needed for any of this, and nothing here spends anything.

## Mock runs

The entire pipeline, optimiser loop included, runs end to end against a deterministic mock language
model at zero cost.

Run one negotiation and read it:

```bash
.venv/bin/python [fill: mock episode command]
```

This writes a transcript, the derived outcome, and the reward breakdown to `results/`. It is the
quickest way to see what the system produces: the negotiation itself, the deterministic reading of who
agreed to what, and the four reward terms that follow from it.

Regenerate a reported figure from the cache, without running any negotiation:

```bash
.venv/bin/python [fill: analysis script]
```

Every analysis in this repository is a pure re-scoring over cached records. No result in the thesis
requires an API call to reproduce.

## Real runs

Real runs read `ANTHROPIC_API_KEY` and `GOOGLE_API_KEY` from `.env`, which is never committed. Every
call is metered against a hard spend cap and logged to a cost ledger.

| Script | What it does | Cost | Wall clock |
|---|---|---|---|
| `[fill]` | One pilot negotiation on the real API | `[fill]` | `[fill]` |
| `[fill]` | One creditor tuning run, 30 evaluations, 765 records | `[fill]` | `[fill]` |
| `[fill]` | One debtor best-response run against a frozen creditor | `[fill]` | `[fill]` |
| `[fill]` | Evaluation of a policy on a named split | `[fill]` | `[fill]` |

A fresh run will be statistically similar to the archived one but will not reproduce it record for
record, because the language-model calls are not deterministic at a fixed seed. The cached records in
`results/`, not a re-run, are the basis of every reported figure.

## Analysis outputs

The authoritative outputs, all recomputed from cached negotiation records:

| File | What it holds |
|---|---|
| `results/test_side_analysis_report.json` | Every confirmatory figure on the sealed test split, with interquartile means and stratified bootstrap intervals |
| `results/settlement_dominance_report.json` | The reward variance decomposition |
| `results/batna_sensitivity_report.json` | Robustness of the ablation to the court-fallback parameters |
| `results/matched_cells_register.json` | The pinned cell register behind every paired comparison, with the violation record and the exclusion ruling |
| `results/policy_features.json`, `results/outside_option_scenario.json`, `results/run_level_generalisation.json` | The mechanism analyses, with figures under `results/figures/` |

Each report carries a provenance block naming its cell register, seed sets, weight setting and
estimator. Development-side artefacts, `results/analysis_report.json` among them, are retained for
history and are not sources for any thesis figure.

## Thesis mapping

| Thesis | Question | Experiment | Analysis output |
|---|---|---|---|
| RQ1 | Does escalation pay? | Fixed-debtor ablation over COOP, F10, F20, F30, ESC | `test_side_analysis_report.json` |
| RQ2 | Does optimisation beat a fixed policy and cheaper search? | Fixed-debtor tuning, BO against CMA-ES and random search | `test_side_analysis_report.json` |
| RQ3 | What happens when the debtor adapts? | Adversarial experiment, debtor tuned against a frozen creditor | `test_side_analysis_report.json`, `batna_sensitivity_report.json` |
| RQ4 | Where does the reward come from? | Decomposition over every record both experiments produced | `settlement_dominance_report.json` |

The research questions were renumbered while the thesis was written, after the analysis outputs were
generated. The keys inside the JSON reports use the earlier numbering and the files were not renamed,
so that the pre-registered record stays intact. The mapping is:

| In the analysis outputs | In the thesis |
|---|---|
| RQ3, the escalation ablation | RQ1 |
| RQ1 and RQ2, the optimiser comparison and the transfer matrix | RQ2 |
| RQ4, debtor adaptation | RQ3 |
| The settlement-dominance analysis | RQ4 |

## System design

**Agents and orchestration.** Three agents in a LangGraph state machine: creditor, debtor, examiner,
with deterministic termination. Both negotiators run on `claude-haiku-4-5-20251001`. The examiner runs
on `gemini-2.5-flash`, deliberately a different provider, because an evaluator drawn from the same
family as the players is prone to self-enhancement bias. See thesis §3.2.

**States and policies.** The creditor has four tactical states derived from the Dual Concern Model,
with the contending pole instantiated as a legal-leverage ladder; the debtor has five. A policy is a
row-stochastic transition matrix over those states, sampled each round. Fourteen free parameters for
the creditor including a tunable opener, twenty for the debtor. Rows are reparameterised as
unconstrained logits under a softmax so that every search method works in the same space. See §4.1
and §4.2, with the state prompts in Appendix C.

**Fixed policies.** Five hand-written creditor policies serve the ablation. COOP holds the escalation
column at zero throughout; ESC opens in the statutory state and sustains escalation; F10, F20 and F30
interpolate by placing 0.10, 0.20 and 0.30 of each row on escalation. Along that family only
escalation varies. See §4.2 and Appendix E.

**Payoffs.** The two utilities are built separately and are not inverses. Breakdown routes to the
expected value of the county court route rather than to zero, which is what stops the optimiser
learning to stonewall. The debtor's outside option is the variable the thesis turns on. See §3.3 and
Appendix D.

**The examiner.** One call over the full transcript, returning relationship damage on a one-to-five
scale. Everything else, whether a settlement was reached and on what terms, is derived
deterministically from the action trace rather than classified by a model. The examiner was calibrated
against two human raters on 24 transcripts before any result was computed. See §3.2 and Appendix B.

**Optimiser.** BoTorch, a single-task Gaussian process with a Matérn-5/2 ARD kernel, log-form noisy
expected improvement batched at four candidates. Thirty evaluations per run, of which twelve go to
Sobol initialisation and one to an informed prior point. CMA-ES and random search receive the same
budget, the same initialisation and the same negotiation cells. See §4.3.

## Reproducibility

Two tiers.

**Exact.** Every table and interval in the thesis regenerates bit for bit from the cached records
through `negotiation.reward.score` and the analysis scripts. Reward scoring is a pure function over
records, so any weight, any subset, any relationship setting is an aggregation over what is already
here. This works offline, from this repository alone.

**Statistical.** Re-running negotiations reproduces the design, not the transcripts.

Supporting machinery: benchmark seed 20260528, regenerable bit for bit; every run records its seed and
config hash; each negotiation is cached under `(scenario, seed, policy hash, config hash)` and never
paid for twice; model versions are pinned, as is `langgraph`.

The 50-scenario test split is sealed behind an explicit unlock flag and was opened once, at the end of
the study. The reward weights in `config/weights.json` and the estimator settings inside each analysis
script were fixed before any run and are unchanged.

## Data statement

LatePayBench is synthetic. Scenarios are generated from the calibration sources cited in the thesis,
and no real firm, invoice, individual or dispute appears anywhere in it.

## Licence and citation

`[fill: licence]`

```
Preuß-Neudorf, F. (2026) LatePay: A Grounded Testbed and Best-Response Evaluation for LLM
Agents in UK B2B Late-Payment Negotiation. MSc thesis, Imperial College London.
```
