# thesis-code-repo

Implementation of an MSc thesis: a three-agent LLM negotiation simulator (creditor,
debtor, examiner) for UK B2B late-payment recovery, with a Bayesian-optimised
tactical-state policy and a bilateral exploitability study.

## Layout

| Path | Contents |
|---|---|
| `src/negotiation/` | The library: orchestration, policy engine, reward, cache, optimiser, analysis |
| `scripts/` | Entry points, one per experiment or analysis pass; each writes its outputs to `results/` |
| `tests/` | Pytest suite; everything runs against the deterministic mock client at zero cost |
| `config/` | Frozen weights (`weights.json`, the pre-registration artefact) and model choices |
| `data/` | The frozen 200-scenario benchmark, the train/dev/test split assignment, and the seeded generator (kept for documentation; the benchmark is never regenerated) |
| `docs/design/` | The design documents; `Phase9_Build_Handoff.md` is the master instruction set |
| `results/` | Every run report, cache, cost ledger and analysis output, committed as the record |

## Running it

```
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
```

The whole pipeline, including the optimiser loop, runs end to end in mock mode with no
API key and no cost. Real runs read the key from `.env` (never committed) and are
gated by hard spend caps with per-call cost logging.

## Where the numbers live

The authoritative analysis outputs, all recomputed from cached negotiation records:

- `results/test_side_analysis_report.json`: every confirmatory figure on the sealed
  test split, with interquartile means and stratified bootstrap intervals
- `results/settlement_dominance_report.json`: the reward variance decomposition
- `results/batna_sensitivity_report.json`: robustness of the ablation to the
  court-fallback parameters
- `results/matched_cells_register.json`: the pinned cell register behind every
  paired comparison, with the violation record and the exclusion ruling
- `results/policy_features.json`, `results/outside_option_scenario.json`,
  `results/run_level_generalisation.json`: the mechanism analyses, with their
  figures under `results/figures/`

Each report carries a provenance block naming its cell register, seed sets, weight
setting and estimator. Development-side artefacts (`results/analysis_report.json`)
are retained for history and are not sources for thesis figures.

## Integrity

- Every negotiation is cached by (scenario, seed, policy hash, config hash) and never
  paid for twice; reward scoring is a pure function over cached records, so every
  analysis is reproducible offline from this repository alone.
- The 50-scenario test split stayed sealed behind an explicit unlock flag; every
  access is recorded in `results/test_set_ledger.md`.
- `PREREGISTRATION.md` and `PREREGISTRATION_PHASE_B.md` fix the estimators and
  hypotheses; departures are recorded in `DEVIATIONS.md`; the running design and
  build decision log is `COMMS_LOG.md`.

Greenfield repository. The earlier `a2a-negotiation-repo` was retired; only the
frozen benchmark and its generator were adopted from it.
