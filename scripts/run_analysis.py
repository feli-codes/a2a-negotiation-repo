"""Pre-registered analysis over the completed tuning corpus. Zero cost.

Runs no negotiations, makes no API call and never touches the sealed test
split. Every score is recomputed from cached records through `reward.score`;
the run reports supply only search curves, budgets, tier plans and provenance.

Writes:
    results/analysis_report.json    the machine-readable report
    results/analysis_summary.md     a readable summary of the same numbers

What is in it:

    RQ1  confirmed scores across BO, CMA-ES and random search at matched
         budget on the paired CRN schedules, per-replicate paired differences,
         interquartile means with two-stage stratified bootstrap intervals,
         and the screen-tier learning curve of every run.
    RQ2  run-level state usage of the six BO winners across both conditions.
         Cross-evaluated performance is not here; it awaits the test split.
    RQ4  the run-level delta_d table over all four Step 2 runs, with both the
         max and the median over replicates per condition, neither promoted,
         pending the design ruling on the registered estimator.
    w_rel the four-point re-scoring sweep at 0, 0.15, 0.30 and 0.60.
    quality per-run and per-condition protocol-violation rates with the
         excluded-cell counts.

Everything here is development-side: these are train-pool tuning numbers. The
sealed test evaluation has since completed (2026-08-12/13, with a third-seed
top-up on 2026-08-19), and the reported thesis numbers come from the test-side
analysis pass over its reports (scripts/run_test_side_analysis.py, writing
results/test_side_analysis_report.json), never from this file's output.

Usage:
    python scripts/run_analysis.py
    python scripts/run_analysis.py --results-dir results --b 10000 --seed 20260809
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import (  # noqa: E402
    DEFAULT_B,
    DEFAULT_BOOTSTRAP_SEED,
    W_REL_SWEEP,
    W_REL_TUNED,
    BootstrapResult,
    BootstrapUnit,
    RunReport,
    RunScoring,
    interquartile_mean,
    learning_curve,
    load_confirm_records,
    load_run_reports,
    outcome_descriptors,
    paired_units,
    rescore_records,
    rescore_sweep,
    scenario_strata,
    state_usage,
    stratum_population_weights,
    two_stage_stratified_bootstrap,
    units_from_scorings,
    winner_candidate_setup,
)
from negotiation.config import load_weights  # noqa: E402

DEVELOPMENT_SIDE_BANNER = (
    "DEVELOPMENT-SIDE NUMBERS ONLY. Every figure in this report is computed on "
    "the TRAIN-pool tuning corpus (the confirm-tier schedules the tuning runs "
    "were selected on). They are not the thesis results. The reported thesis "
    "numbers come from the SEALED 50-scenario test evaluation "
    "(PREREGISTRATION Section 4), which has not been unlocked or run. Nothing "
    "here may be quoted as a confirmatory result."
)

RESCORING_CLAIM_DISCIPLINE = (
    "PREREGISTRATION Section 2.2, two kinds of claims, not to be confused. "
    "(1) SCORE MOVEMENTS across the sweep, obtained by re-scoring the same "
    "cached negotiations at each weight: that is sensitivity of the METRIC. "
    "(2) A POLICY SHIFT, obtainable only from two independently tuned "
    "conditions. The weight-zero tuning arm was DROPPED from Phase A "
    "(DEVIATIONS.md D2), so this report can make claim (1) and the associated "
    "RANKING-STABILITY claim, and makes NO claim about whether the optimum "
    "moves with the relationship weight."
)

RQ4_ESTIMATOR_STATUS = (
    "PENDING DESIGN RULING. The registered estimator for the exploitability "
    "gap over replicates has been an open question since COMMS_LOG 2026-08-04 "
    "and is unresolved. Both the max and the median over replicates are "
    "reported below and NEITHER IS PROMOTED. The choice is materially "
    "consequential for the distressed condition, whose two replicates diverge "
    "(COMMS_LOG 2026-08-09)."
)

CREDITOR_GAP_ESTIMATOR_STATUS = (
    "Same open question as delta_d above (see estimator_status): neither max "
    "nor median over replicates is the registered estimator for the "
    "creditor-side exploitability gap either, and neither is promoted here."
)

CREDITOR_GAP_MAX_SIGN_NOTE = (
    "'max' is the arithmetic maximum of the per-replicate creditor-side gap "
    "values. That is the largest FALL only when the gap's sign is positive "
    "(PREREGISTRATION Section 3 defines positive as a fall in creditor "
    "reward); where the gap is negative (a RISE, as observed in the staller "
    "condition on this train-side corpus) the arithmetic maximum is instead "
    "the SMALLEST-MAGNITUDE RISE, not a fall of any size, and must not be "
    "read as 'the largest fall'."
)

IQM_METHOD_NOTE = (
    "The pre-registration fixes the interquartile mean as the estimator but "
    "not its small-sample convention. At N=2 the two conventions trim "
    "nothing and are IDENTICAL, both reducing to the arithmetic mean (every "
    "bootstrap block below carries this proof in its own iqm_by_convention); "
    "they diverge only from N=3 upward, where 'interpolated' starts trimming "
    "a fractional slice and 'trimmed' does not yet trim a whole observation. "
    "The primary here is 'interpolated' (trim exactly "
    "n/4 observations' worth of mass from each tail, splitting the boundary "
    "observation fractionally), because the alternative 'trimmed' convention "
    "(floor(n/4) whole observations, as in scipy.stats.trim_mean and rliable) "
    "trims nothing at n=3 and returns the bare mean, which the analysis plan "
    "forbids. Both are reported so the choice is visible and reversible. THIS "
    "IS AN OPEN QUESTION FOR DESIGN."
)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def _cache_root(results_dir: Path, report: RunReport) -> Path:
    return results_dir / ("step2_cache" if report.step == "step2" else "step1_cache")


class Corpus:
    """Every run's report, records and w_rel sweep, loaded once."""

    def __init__(self, results_dir: Path, weights) -> None:
        self.results_dir = results_dir
        self.weights = weights
        self.reports: dict[str, RunReport] = {}
        self.records: dict[str, dict[tuple[str, int], Any]] = {}
        self.sweeps: dict[str, dict[float, RunScoring]] = {}
        self.setups: dict[str, Any] = {}
        for report in load_run_reports(results_dir):
            setup = winner_candidate_setup(report)
            records = load_confirm_records(
                report, cache_root=_cache_root(results_dir, report), setup=setup
            )
            self.reports[report.tag] = report
            self.setups[report.tag] = setup
            self.records[report.tag] = records
            self.sweeps[report.tag] = rescore_sweep(
                records, weights=weights, w_rel_values=W_REL_SWEEP
            )

        self.strata = scenario_strata(split="train")
        self.pop_weights = {
            c: stratum_population_weights(debtor_type=c, split="train")
            for c in sorted({r.condition for r in self.reports.values()})
        }

    def select(
        self,
        *,
        step: Optional[str] = None,
        arm: Optional[str] = None,
        condition: Optional[str] = None,
        include_excluded: bool = False,
    ) -> list[RunReport]:
        out = []
        for r in sorted(self.reports.values(), key=lambda x: x.tag):
            if step and r.step != step:
                continue
            if arm and r.arm != arm:
                continue
            if condition and r.condition != condition:
                continue
            if r.excluded_from_optimiser_comparison and not include_excluded:
                continue
            out.append(r)
        return out

    def scoring(self, tag: str, w_rel: float) -> RunScoring:
        return self.sweeps[tag][float(w_rel)]


# ---------------------------------------------------------------------------
# Bootstrap helpers
# ---------------------------------------------------------------------------

def _both_iqm_methods(unit_values: Sequence[float]) -> dict:
    return {
        "interpolated": interquartile_mean(unit_values, method="interpolated"),
        "trimmed": interquartile_mean(unit_values, method="trimmed"),
        "arithmetic_mean_diagnostic_only": sum(unit_values) / len(unit_values),
    }


def _bootstrap_block(
    units,
    *,
    b: int,
    seed: int,
    pop_weights: Optional[Mapping] = None,
    note: str = "",
) -> dict:
    """Primary unweighted row plus the population-weighted secondary row."""
    primary: BootstrapResult = two_stage_stratified_bootstrap(
        units, b=b, seed=seed, weighting="unweighted", note=note
    )
    block = {"unweighted_primary": primary.to_dict()}
    block["iqm_by_convention"] = _both_iqm_methods(list(primary.unit_values.values()))
    # A sensitivity, never the headline: the pure cluster bootstrap over runs.
    # The pre-registered two-stage form adds scenario noise on top of the
    # between-run spread, which already contains it, so the primary interval is
    # the wider of the two. Both are reported so that conservatism is visible.
    runs_only = two_stage_stratified_bootstrap(
        units,
        b=b,
        seed=seed,
        weighting="unweighted",
        resample_scenarios=False,
        note=(
            "SENSITIVITY ONLY, not the pre-registered interval: runs resampled, "
            "scenarios held fixed (pure cluster bootstrap)"
        ),
    )
    block["runs_only_sensitivity"] = runs_only.to_dict()
    if pop_weights is not None:
        secondary = two_stage_stratified_bootstrap(
            units,
            b=b,
            seed=seed,
            weighting="population",
            population_weights=pop_weights,
            note="population-weighted SECONDARY row (cross-stratum aggregate only)",
        )
        block["population_weighted_secondary"] = secondary.to_dict()
    return block


# ---------------------------------------------------------------------------
# RQ1
# ---------------------------------------------------------------------------

def build_rq1(corpus: Corpus, *, b: int, seed: int) -> dict:
    condition = "staller"  # the only condition with baselines (PREREG limitation)
    arms = ("bo", "cmaes", "random")
    by_arm: dict[str, dict[str, RunReport]] = {}
    for arm in arms:
        runs = corpus.select(step="step1", arm=arm, condition=condition)
        by_arm[arm] = {r.replicate_key: r for r in runs}

    scorings: dict[str, dict[str, RunScoring]] = {
        arm: {k: corpus.scoring(r.tag, W_REL_TUNED) for k, r in runs.items()}
        for arm, runs in by_arm.items()
    }
    records: dict[str, dict[str, Any]] = {
        arm: {k: corpus.records[r.tag] for k, r in runs.items()}
        for arm, runs in by_arm.items()
    }

    per_arm: dict[str, Any] = {}
    for arm in arms:
        if not scorings[arm]:
            continue
        units = units_from_scorings(scorings[arm], corpus.strata, side="creditor")
        per_arm[arm] = {
            "n_runs": len(units),
            "runs": {
                k: {
                    "tag": by_arm[arm][k].tag,
                    "rng_seed": by_arm[arm][k].rng_seed,
                    "confirmed_score_reported": by_arm[arm][k].winner_score_reported,
                    "confirmed_score_recomputed_cell_mean": scorings[arm][
                        k
                    ].cell_mean_creditor,
                    "scenario_mean_creditor": scorings[arm][k].scenario_mean_creditor,
                }
                for k in sorted(by_arm[arm])
            },
            "bootstrap": _bootstrap_block(
                units,
                b=b,
                seed=seed,
                pop_weights=corpus.pop_weights[condition],
                note=f"{arm} confirmed creditor reward at w_rel={W_REL_TUNED}",
            ),
            "learning_curves": [
                learning_curve(by_arm[arm][k]) for k in sorted(by_arm[arm])
            ],
        }

    paired: dict[str, Any] = {}
    for a, bb in (("bo", "cmaes"), ("bo", "random"), ("cmaes", "random")):
        shared = sorted(set(scorings[a]) & set(scorings[bb]))
        if len(shared) < 1:
            continue
        units = paired_units(scorings[a], scorings[bb], corpus.strata, side="creditor")
        matched = paired_units(
            scorings[a],
            scorings[bb],
            corpus.strata,
            side="creditor",
            matched_cells_only=True,
            a_records=records[a],
            b_records=records[bb],
            weights=corpus.weights,
            w_rel=W_REL_TUNED,
        )
        paired[f"{a}_minus_{bb}"] = {
            "pairing": (
                "identical CRN schedule within a replicate: same confirm "
                "scenarios, same evaluation seeds, same informed-prior start, "
                "matched evaluation budget"
            ),
            "n_paired_replicates": len(shared),
            "per_replicate_difference": {
                k: (
                    scorings[a][k].cell_mean_creditor
                    - scorings[bb][k].cell_mean_creditor
                )
                for k in shared
            },
            "per_replicate_scores": {
                k: {
                    a: scorings[a][k].cell_mean_creditor,
                    bb: scorings[bb][k].cell_mean_creditor,
                }
                for k in shared
            },
            "bootstrap_of_differences": _bootstrap_block(
                units,
                b=b,
                seed=seed,
                pop_weights=corpus.pop_weights[condition],
                note=(
                    f"paired {a} minus {bb}, per-replicate scenario-level "
                    f"differences at w_rel={W_REL_TUNED}"
                ),
            ),
            "bootstrap_of_differences_matched_cells": _bootstrap_block(
                matched,
                b=b,
                seed=seed,
                note=(
                    "ROBUSTNESS ROW: both arms restricted to the cells that "
                    "survived the protocol-violation exclusion in BOTH arms, so "
                    "a violation on one side cannot unbalance the other side's "
                    "seed average"
                ),
            ),
            "all_replicates_favour": (
                a
                if all(
                    scorings[a][k].cell_mean_creditor
                    > scorings[bb][k].cell_mean_creditor
                    for k in shared
                )
                else (
                    bb
                    if all(
                        scorings[bb][k].cell_mean_creditor
                        > scorings[a][k].cell_mean_creditor
                        for k in shared
                    )
                    else "split"
                )
            ),
        }

    excluded = [
        {
            "tag": r.tag,
            "reason": r.exclusion_reason,
            "n_total_evaluations": r.n_total_evaluations,
        }
        for r in corpus.reports.values()
        if r.excluded_from_optimiser_comparison
    ]

    return {
        "question": (
            "RQ1 effectiveness: does a Bayesian-optimised policy over the "
            "tactical states achieve higher creditor reward than cheaper search "
            "at a matched evaluation budget?"
        ),
        "condition": condition,
        "condition_note": (
            "Baselines run on ONE debtor type (PREREGISTRATION Section 5, "
            "declared limitation)."
        ),
        "matched_budget": {
            "n_total_evaluations_by_arm": {
                arm: sorted({r.n_total_evaluations for r in runs.values()})
                for arm, runs in by_arm.items()
                if runs
            },
            "note": (
                "E=30 evaluations per run after DEVIATIONS.md D1, identical for "
                "all three arms, on identical CRN schedules from an identical "
                "informed-prior start"
            ),
        },
        "replication": (
            "N=3 for BO and CMA-ES, N=2 for random search (DEVIATIONS.md D2, "
            "asymmetry disclosed). At this replication the intervals are wide; "
            "evaluation seeds are averaged within a run and are never counted "
            "as replicates."
        ),
        "per_arm": per_arm,
        "paired": paired,
        "excluded_runs": excluded,
    }


# ---------------------------------------------------------------------------
# RQ2
# ---------------------------------------------------------------------------

def build_rq2(corpus: Corpus, *, b: int, seed: int) -> dict:
    winners = [
        r
        for r in corpus.select(step="step1", arm="bo")
        if not r.excluded_from_optimiser_comparison
    ]
    by_run: dict[str, Any] = {}
    usage_objs: dict[str, Any] = {}
    for r in winners:
        usage = state_usage(corpus.records[r.tag])
        usage_objs[r.tag] = usage
        by_run[r.tag] = {
            "condition": r.condition,
            "rng_seed": r.rng_seed,
            "replicate_key": r.replicate_key,
            "policy_hash": corpus.setups[r.tag].policy_hash[:12],
            "state_usage": usage.to_dict(),
            "outcome_descriptors": outcome_descriptors(corpus.records[r.tag]),
        }

    by_condition: dict[str, Any] = {}
    for condition in sorted({r.condition for r in winners}):
        runs = [r for r in winners if r.condition == condition]
        per_state: dict[str, Any] = {}
        for state_name in ("S2", "S3", "S4", "S5"):
            units = [
                BootstrapUnit(
                    key=r.replicate_key,
                    values={
                        sid: shares[state_name]
                        for sid, shares in usage_objs[
                            r.tag
                        ].by_scenario_turn_share.items()
                    },
                    strata={
                        sid: corpus.strata[sid]
                        for sid in usage_objs[r.tag].by_scenario_turn_share
                    },
                    label=f"turn-share-{state_name}",
                )
                for r in runs
            ]
            per_state[state_name] = _bootstrap_block(
                units,
                b=b,
                seed=seed,
                pop_weights=corpus.pop_weights[condition],
                note=f"share of creditor turns in {state_name}",
            )
        by_condition[condition] = {
            "n_runs": len(runs),
            "runs": [r.tag for r in runs],
            "turn_share_by_state": per_state,
            "opening_share_by_state_per_run": {
                r.tag: usage_objs[r.tag].opening_share_by_state for r in runs
            },
        }

    # The RQ2 contrast is defined between the two Phase A tuned conditions, and
    # the pair is named explicitly so that a later Phase B condition appearing
    # in results/ is reported in by_condition without erasing the contrast.
    observed_difference = None
    if {"distressed", "staller"} <= set(by_condition):
        a, bb = "distressed", "staller"
        observed_difference = {
            "contrast": f"{a} minus {bb}",
            "iqm_convention": "interpolated",
            "turn_share_iqm_difference": {
                s: (
                    by_condition[a]["turn_share_by_state"][s]["unweighted_primary"][
                        "point_estimate"
                    ]
                    - by_condition[bb]["turn_share_by_state"][s][
                        "unweighted_primary"
                    ]["point_estimate"]
                )
                for s in ("S2", "S3", "S4", "S5")
            },
            "no_paired_interval_because": (
                "the two conditions draw from DISJOINT per-type scenario pools, "
                "so there is no common random-number pairing between them and no "
                "paired interval exists. Each condition's own interval is "
                "reported above; the difference is the observed contrast only."
            ),
        }

    return {
        "question": (
            "RQ2 type-dependence: does the optimal policy differ between the "
            "high-ability and low-ability debtor conditions?"
        ),
        "what_is_here": (
            "The STATE-USAGE half of RQ2, computed from the realised creditor "
            "state sequences of the six BO winners on their own confirm-tier "
            "schedules."
        ),
        "what_is_not_here": (
            "CROSS-EVALUATED PERFORMANCE. H2 is tested on whether the two tuned "
            "policies differ in state usage OR in cross-evaluated performance "
            "(PREREGISTRATION Section 1). Cross-evaluation of each tuned policy "
            "on both conditions has not been run and, per the analysis plan, "
            "belongs to the sealed test evaluation. RQ2 IS THEREFORE INCOMPLETE "
            "IN THIS REPORT and no verdict on H2 may be read from it."
        ),
        "six_bo_winners": [r.tag for r in winners],
        "by_run": by_run,
        "by_condition": by_condition,
        "observed_cross_condition_difference": observed_difference,
    }


# ---------------------------------------------------------------------------
# RQ4
# ---------------------------------------------------------------------------

def build_rq4(corpus: Corpus, *, b: int, seed: int) -> dict:
    step2 = corpus.select(step="step2")
    rows: list[dict] = []
    for r in step2:
        br = r.raw["best_response"]
        baseline_meta = br["paired_baseline"]
        baseline_records = load_confirm_records(
            r,
            cache_root=_cache_root(corpus.results_dir, r),
            policy_hash=baseline_meta["policy_hash"],
            config_hash=baseline_meta["config_hash"],
            cells=[(c[0], int(c[1])) for c in baseline_meta["cell_ids"]],
        )
        br_records = corpus.records[r.tag]
        baseline_scoring = rescore_records(
            baseline_records, weights=corpus.weights, w_rel=W_REL_TUNED
        )
        br_scoring = corpus.scoring(r.tag, W_REL_TUNED)

        # The report's delta_d takes each side's mean over its own surviving
        # cells and records paired_cells_identical=False, so the matched-cell
        # figure is reported alongside it rather than in place of it.
        keep = sorted(
            c
            for c in set(br_records) & set(baseline_records)
            if c in br_scoring.per_cell_debtor and c in baseline_scoring.per_cell_debtor
        )
        matched_br_debtor = sum(br_scoring.per_cell_debtor[c] for c in keep) / len(keep)
        matched_base_debtor = sum(
            baseline_scoring.per_cell_debtor[c] for c in keep
        ) / len(keep)
        matched_br_creditor = sum(
            br_scoring.per_cell_creditor[c] for c in keep
        ) / len(keep)
        matched_base_creditor = sum(
            baseline_scoring.per_cell_creditor[c] for c in keep
        ) / len(keep)

        rows.append(
            {
                "tag": r.tag,
                "condition": r.condition,
                "rng_seed": r.rng_seed,
                "frozen_creditor_report": r.raw["frozen_creditor"]["report_path"],
                "warm_start": r.raw.get("warm_start"),
                "warm_start_is_deviation_d4": r.raw.get("warm_start_is_deviation_d4"),
                "delta_d_reported": br["delta_d"],
                "delta_d_recomputed_own_cells": (
                    br_scoring.cell_mean_debtor - baseline_scoring.cell_mean_debtor
                ),
                "delta_d_matched_cells": matched_br_debtor - matched_base_debtor,
                "n_matched_cells": len(keep),
                "br_debtor_utility": br_scoring.cell_mean_debtor,
                "baseline_debtor_utility": baseline_scoring.cell_mean_debtor,
                "creditor_reward_under_fixed_debtor_v2": matched_base_creditor,
                "creditor_reward_under_best_responding_debtor": matched_br_creditor,
                "creditor_exploitability_gap_matched_cells": (
                    matched_base_creditor - matched_br_creditor
                ),
                "creditor_gap_sign_note": (
                    "positive = the creditor's reward FALLS when it faces the "
                    "best-responding debtor, which is the direction "
                    "PREREGISTRATION Section 3 defines the primary metric in"
                ),
                "delta_d_is_a_lower_bound": br.get("delta_d_is_a_lower_bound"),
                "incumbent_outperformed_all_tuned": br.get(
                    "incumbent_outperformed_all_tuned"
                ),
                "search_curve": learning_curve(r),
                "search_curve_reading": (
                    "DEVIATIONS.md D4: the bound's tightness is judged from this "
                    "curve. Plateaued = near-converged; still climbing = loose."
                ),
            }
        )

    by_condition: dict[str, Any] = {}
    for condition in sorted({r["condition"] for r in rows}):
        vals = [r["delta_d_reported"] for r in rows if r["condition"] == condition]
        creditor_gaps = [
            r["creditor_exploitability_gap_matched_cells"]
            for r in rows
            if r["condition"] == condition
        ]
        by_condition[condition] = {
            "n_replicates": len(vals),
            "delta_d_values": vals,
            "delta_d_max_over_replicates": max(vals),
            "delta_d_median_over_replicates": float(median(vals)),
            "median_note": (
                "with N=2 the median is the mean of the two values"
                if len(vals) == 2
                else ""
            ),
            "NEITHER_ESTIMATOR_IS_PROMOTED": True,
            "creditor_exploitability_gap_values_matched_cells": creditor_gaps,
            "creditor_gap_max": max(creditor_gaps),
            "creditor_gap_median": float(median(creditor_gaps)),
            "creditor_gap_all_positive": all(g > 0 for g in creditor_gaps),
            "creditor_gap_estimator_status": CREDITOR_GAP_ESTIMATOR_STATUS,
            "creditor_gap_max_sign_note": CREDITOR_GAP_MAX_SIGN_NOTE,
        }

    return {
        "question": (
            "RQ4 exploitability: when the debtor is optimised to best-respond "
            "against the frozen creditor, how far does the creditor's "
            "performance fall?"
        ),
        "estimator_status": RQ4_ESTIMATOR_STATUS,
        "no_bootstrap_interval_note": (
            "No interval is placed on delta_d here. With N=2 best-response runs "
            "per condition (DEVIATIONS.md D2) and no ruling on which function of "
            "the replicates is the registered estimator, an interval would be an "
            "interval around an undecided quantity. The two replicate values are "
            "reported in full instead, which is the honest presentation at this "
            "replication."
        ),
        "replication": "N=2 per condition (DEVIATIONS.md D2).",
        "two_quantities_not_one": (
            "delta_d is the DEBTOR-SIDE gain from best-responding, which is what "
            "the Step 2 driver searches on and what the run reports carry. The "
            "PREREGISTRATION Section 3 primary metric is the CREDITOR-SIDE fall. "
            "They are not the same quantity and they need not share a sign: the "
            "game is not zero-sum, so a debtor that wins a longer extension "
            "inside a SETTLEMENT can raise the creditor's reward relative to a "
            "breakdown at the court fallback. Both are tabulated per run."
        ),
        "creditor_side_reading": (
            "On the train-side corpus the creditor-side gap is POSITIVE (a fall) "
            "for both distressed replicates and NEGATIVE (a rise) for both "
            "staller replicates. Read with care and do not promote: this is the "
            "development-side number, N=2 per condition, and the primary metric "
            "is defined on the sealed test scenarios."
        ),
        "runs": rows,
        "by_condition": by_condition,
    }


# ---------------------------------------------------------------------------
# w_rel sweep
# ---------------------------------------------------------------------------

def build_w_rel_sweep(corpus: Corpus, *, b: int, seed: int) -> dict:
    bo_winners = [
        r
        for r in corpus.select(step="step1", arm="bo")
        if not r.excluded_from_optimiser_comparison
    ]
    baselines = corpus.select(step="step1", arm="cmaes") + corpus.select(
        step="step1", arm="random"
    )

    by_run: dict[str, Any] = {}
    for r in bo_winners + baselines:
        by_run[r.tag] = {
            "arm": r.arm,
            "condition": r.condition,
            "replicate_key": r.replicate_key,
            "scenario_mean_creditor_by_w_rel": {
                str(w): corpus.scoring(r.tag, w).scenario_mean_creditor
                for w in W_REL_SWEEP
            },
            "cell_mean_creditor_by_w_rel": {
                str(w): corpus.scoring(r.tag, w).cell_mean_creditor
                for w in W_REL_SWEEP
            },
        }

    # Ranking stability and paired gaps, staller condition (where baselines exist).
    condition = "staller"
    arms = ("bo", "cmaes", "random")
    ranking: dict[str, Any] = {}
    paired_by_w: dict[str, Any] = {}
    for w in W_REL_SWEEP:
        scorings = {
            arm: {
                r.replicate_key: corpus.scoring(r.tag, w)
                for r in corpus.select(step="step1", arm=arm, condition=condition)
            }
            for arm in arms
        }
        iqms = {
            arm: interquartile_mean(
                [s.cell_mean_creditor for s in scorings[arm].values()]
            )
            for arm in arms
            if scorings[arm]
        }
        ranking[str(w)] = {
            "iqm_by_arm": iqms,
            "iqm_convention": "interpolated",
            "order_best_first": sorted(iqms, key=lambda a: -iqms[a]),
            "bo_leads_both_baselines": all(
                iqms["bo"] > iqms[a] for a in arms if a != "bo" and a in iqms
            ),
            "every_pairing_favours_bo": all(
                scorings["bo"][k].cell_mean_creditor > scorings[a][k].cell_mean_creditor
                for a in ("cmaes", "random")
                for k in sorted(set(scorings["bo"]) & set(scorings[a]))
            ),
        }
        paired_by_w[str(w)] = {}
        for a, bb in (("bo", "cmaes"), ("bo", "random")):
            units = paired_units(scorings[a], scorings[bb], corpus.strata)
            paired_by_w[str(w)][f"{a}_minus_{bb}"] = _bootstrap_block(
                units,
                b=b,
                seed=seed,
                pop_weights=corpus.pop_weights[condition],
                note=f"paired {a} minus {bb} at w_rel={w}",
            )

    return {
        "claim_discipline": RESCORING_CLAIM_DISCIPLINE,
        "sweep_values": list(W_REL_SWEEP),
        "tuning_weight": W_REL_TUNED,
        "how_it_is_computed": (
            "The same cached negotiations are re-scored at each weight through "
            "reward.score. No negotiation was re-run and the sweep cost nothing "
            "(PREREGISTRATION Section 2.2)."
        ),
        "zero_weight_reading": (
            "w_rel = 0 is the sceptic's case: what the study concludes if "
            "relationship damage is disregarded entirely."
        ),
        "by_run": by_run,
        "ranking_stability_staller": ranking,
        "paired_differences_by_w_rel_staller": paired_by_w,
        "conditions_covered_by_ranking": (
            "staller only; the distressed condition has no baseline arm "
            "(PREREGISTRATION Section 5 declared limitation)"
        ),
    }


# ---------------------------------------------------------------------------
# Run quality
# ---------------------------------------------------------------------------

def build_quality(corpus: Corpus) -> dict:
    by_run: dict[str, Any] = {}
    for tag, r in sorted(corpus.reports.items()):
        s = corpus.scoring(tag, W_REL_TUNED)
        by_run[tag] = {
            "condition": r.condition,
            "arm": r.arm,
            "step": r.step,
            "excluded_from_optimiser_comparison": (
                r.excluded_from_optimiser_comparison
            ),
            "run_level_cells_requested": r.measured.get("cells_requested"),
            "run_level_violations_excluded": r.measured.get(
                "protocol_violations_excluded"
            ),
            "run_level_violation_rate": r.measured.get("protocol_violation_rate"),
            "winner_confirm_tier_cells": s.n_cells,
            "winner_confirm_tier_violations_excluded": s.n_excluded,
            "winner_confirm_tier_violation_rate": s.violation_rate,
            "winner_confirm_tier_excluded_cells": [
                list(c) for c in s.excluded_violation_cells
            ],
        }

    by_condition: dict[str, Any] = {}
    for condition in sorted({r.condition for r in corpus.reports.values()}):
        tags = [t for t, r in corpus.reports.items() if r.condition == condition]
        cells = sum(corpus.reports[t].measured.get("cells_requested", 0) for t in tags)
        viol = sum(
            corpus.reports[t].measured.get("protocol_violations_excluded", 0)
            for t in tags
        )
        rates = [
            corpus.reports[t].measured.get("protocol_violation_rate", 0.0) for t in tags
        ]
        rate = viol / cells if cells else 0.0
        by_condition[condition] = {
            "n_runs": len(tags),
            "runs": sorted(tags),
            "runs_excluded_from_optimiser_comparison": sorted(
                t
                for t in tags
                if corpus.reports[t].excluded_from_optimiser_comparison
            ),
            "aggregation_note": (
                "Pooled over EVERY run of the condition, including any run "
                "excluded from the optimiser comparison: the D6 rate is a "
                "property of the instrument and the condition, not of the "
                "comparison, so a run that was paid for and scored still "
                "counts towards it."
            ),
            "total_cells_requested": cells,
            "total_violations_excluded": viol,
            "pooled_violation_rate": rate,
            "per_run_rate_min": min(rates),
            "per_run_rate_max": max(rates),
            "d6_band": (
                "at or below 2 percent: report and nothing follows"
                if rate <= 0.02
                else (
                    "between 2 and 5 percent: reported characteristic in "
                    "Limitations, no demotion"
                    if rate <= 0.05
                    else (
                        "above 5 percent: the cross-condition comparison is "
                        "treated as exploratory and the BATNA-floor sensitivity "
                        "analysis is required"
                    )
                )
            ),
        }

    return {
        "rule": (
            "Protocol violations are EXCLUDED from the reward mean and from "
            "every outcome statistic (2026-07-23 ruling, re-affirmed 2026-07-30 "
            "ruling 5). They still cost money and are still cached; they feed "
            "the run-quality metric only."
        ),
        "alarm": (
            "The run-level alarm is the DEVIATIONS.md D6 binomial rule "
            "(one-sided 95 percent Clopper-Pearson lower bound above 2 percent). "
            "It is a run-management canary, not the guard protecting the "
            "inference; that is the per-candidate 20 percent guard."
        ),
        "by_run": by_run,
        "by_condition": by_condition,
    }


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def _git_rev(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - git absence is not an analysis failure
        return "unknown"


def build_report(
    corpus: Corpus, *, b: int, seed: int, results_dir: Path, repo: Path
) -> dict:
    recompute_check = []
    for tag, r in sorted(corpus.reports.items()):
        s = corpus.scoring(tag, W_REL_TUNED)
        recomputed = (
            s.cell_mean_debtor if r.step == "step2" else s.cell_mean_creditor
        )
        recompute_check.append(
            {
                "tag": tag,
                "reported": r.winner_score_reported,
                "recomputed_from_cache": recomputed,
                "abs_difference": abs(recomputed - r.winner_score_reported),
                "policy_hash": corpus.setups[tag].policy_hash[:12],
                "config_hash": corpus.setups[tag].config_hash[:12],
            }
        )

    return {
        "schema_version": 1,
        "report": "phase_a_development_side_analysis",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "DEVELOPMENT_SIDE_ONLY": DEVELOPMENT_SIDE_BANNER,
        "cost_usd": 0.0,
        "api_calls": 0,
        "test_split_touched": False,
        "analysis_config": {
            "bootstrap_resamples_b": b,
            "bootstrap_seed": seed,
            "ci_level": 0.95,
            "interval_type": "percentile",
            "bootstrap_structure": (
                "two stage: (1) scenarios resampled within their "
                "invoice-band x overdue-band strata, (2) runs resampled; the "
                "unit of replication is the independent tuning run and "
                "evaluation seeds are averaged within a run"
            ),
            "estimator": "interquartile mean",
            "iqm_method_primary": "interpolated",
            "iqm_method_note": IQM_METHOD_NOTE,
            "w_rel_tuned": W_REL_TUNED,
            "w_rel_sweep": list(W_REL_SWEEP),
            "weights_version": corpus.weights.weights_version,
        },
        "provenance": {
            "repo": str(repo),
            "git_rev": _git_rev(repo),
            "results_dir": str(results_dir),
            "n_run_reports": len(corpus.reports),
            "runs": [r.to_provenance() for _, r in sorted(corpus.reports.items())],
            "recompute_check": recompute_check,
            "recompute_check_note": (
                "Every confirmed score in this report was recomputed from the "
                "cached records through reward.score and compared against the "
                "score the run reported. A non-zero difference anywhere would "
                "mean the analysis is reading a different policy from the one "
                "the run selected."
            ),
            "max_recompute_difference": max(
                c["abs_difference"] for c in recompute_check
            ),
        },
        "rq1": build_rq1(corpus, b=b, seed=seed),
        "rq2": build_rq2(corpus, b=b, seed=seed),
        "rq3": {
            "question": (
                "RQ3 statutory leverage: does escalating leverage help against "
                "high-ability stallers and harm low-ability distressed debtors?"
            ),
            "status": (
                "NOT COMPUTED HERE. RQ3 is a fixed-policy ablation contrasting "
                "an escalating and a cooperative policy across both debtor types "
                "(PREREGISTRATION Section 3). It is not a tuning run, so it has "
                "no report under results/*_real_report.json and no cells in the "
                "tuning corpus this script reads. Its scope is additionally "
                "limited to the escalation ladder per the C6 fallback "
                "(MILESTONE.md, Milestone 4)."
            ),
        },
        "w_rel_rescoring_sweep": build_w_rel_sweep(corpus, b=b, seed=seed),
        "run_quality": build_quality(corpus),
        "open_questions": [
            IQM_METHOD_NOTE,
            RQ4_ESTIMATOR_STATUS,
            (
                "The unweighted primary and the population-weighted secondary "
                "row are both reported. The confirm tier is already drawn "
                "proportionally over the strata, so they should agree closely; "
                "any divergence is worth a line in the write-up."
            ),
            (
                "CONSERVATISM OF THE PRE-REGISTERED INTERVAL, for DESIGN to note "
                "rather than to fix. Each run drew its own confirm schedule, so "
                "the spread BETWEEN runs already contains scenario-sampling "
                "variation; stage one adds that variation a second time. The "
                "pre-registered two-stage interval is therefore wider than a "
                "pure cluster bootstrap over runs, which is reported beside it "
                "as `runs_only_sensitivity` in every bootstrap block. The "
                "procedure implemented here is the one Section 3 specifies, in "
                "the order it specifies, and the error direction is the safe "
                "one. No estimator was substituted."
            ),
            (
                "RQ2 is INCOMPLETE without cross-evaluation, and RQ3 is absent "
                "from this corpus entirely. Neither can be closed from the "
                "tuning runs alone."
            ),
        ],
        "rq4": build_rq4(corpus, b=b, seed=seed),
    }


# ---------------------------------------------------------------------------
# Markdown summary
# ---------------------------------------------------------------------------

def _fmt_point_dual(block: dict) -> str:
    """Point estimate under both small-sample interquartile-mean conventions.

    The pre-registration (Section 3) fixes the interquartile mean but not its
    small-sample convention, so until that is ruled on neither is presented as
    the only one. At N=2 the two coincide with the arithmetic mean and are
    shown once; from N=3 they can diverge and both are carried.
    """
    conv = block["iqm_by_convention"]
    interp, trimmed = conv["interpolated"], conv["trimmed"]
    if abs(interp - trimmed) < 1e-9:
        return f"{interp:+.4f}"
    return f"{interp:+.4f} interpolated / {trimmed:+.4f} trimmed"


def _fmt_ci(block: dict) -> str:
    """Headline point estimates, interval, and the population-weighted row.

    The pre-registration (Section 3) requires the population-weighted row to be
    reported beside the unweighted primary rather than buried, so it is
    surfaced wherever this helper is used and labelled `secondary`.
    """
    p = block["unweighted_primary"]
    text = (
        f"{_fmt_point_dual(block)} "
        f"[{p['ci_low']:+.4f}, {p['ci_high']:+.4f}] (N={p['n_units']})"
    )
    secondary = block.get("population_weighted_secondary")
    if secondary is not None:
        text += (
            f"; secondary population-weighted {secondary['point_estimate']:+.4f} "
            f"[{secondary['ci_low']:+.4f}, {secondary['ci_high']:+.4f}]"
        )
    return text


def render_markdown(report: dict) -> str:
    lines: list[str] = []
    add = lines.append
    add("# Phase A development-side analysis")
    add("")
    add(f"Generated {report['generated_utc']}. Cost 0.00 USD, 0 API calls.")
    add("")
    add("> **" + report["DEVELOPMENT_SIDE_ONLY"] + "**")
    add("")
    cfg = report["analysis_config"]
    add(
        f"Estimator: interquartile mean ({cfg['iqm_method_primary']}). "
        f"Intervals: 95 per cent percentile, two-stage stratified bootstrap, "
        f"B={cfg['bootstrap_resamples_b']}, seed {cfg['bootstrap_seed']}. "
        f"Weights {cfg['weights_version']}, tuning weight w_rel={cfg['w_rel_tuned']}."
    )
    add("")
    add(
        "Recompute check: every reported confirmed score was reproduced from "
        f"the cached records; maximum absolute difference "
        f"{report['provenance']['max_recompute_difference']:.2e}."
    )
    add("")

    # RQ1
    rq1 = report["rq1"]
    add("## RQ1, effectiveness (staller condition)")
    add("")
    add(rq1["replication"])
    add("")
    add("### Confirmed creditor reward at w_rel = 0.30")
    add("")
    add("| Arm | N | IQM [95% CI] | Per-run confirmed scores |")
    add("|---|---|---|---|")
    for arm, blk in rq1["per_arm"].items():
        scores = ", ".join(
            f"{k}: {v['confirmed_score_recomputed_cell_mean']:.4f}"
            for k, v in blk["runs"].items()
        )
        add(
            f"| {arm} | {blk['n_runs']} | "
            f"{_fmt_ci(blk['bootstrap'])} | {scores} |"
        )
    add("")
    add("### Paired differences on the identical CRN schedules")
    add("")
    add(
        "| Contrast | N pairs | Per-replicate differences | IQM of differences "
        "[95% CI] | Runs-only sensitivity |"
    )
    add("|---|---|---|---|---|")
    for name, blk in rq1["paired"].items():
        diffs = ", ".join(
            f"{k}: {v:+.4f}" for k, v in blk["per_replicate_difference"].items()
        )
        sens = blk["bootstrap_of_differences"]["runs_only_sensitivity"]
        add(
            f"| {name.replace('_', ' ')} | {blk['n_paired_replicates']} | {diffs} | "
            f"{_fmt_ci(blk['bootstrap_of_differences'])} | "
            f"[{sens['ci_low']:+.4f}, {sens['ci_high']:+.4f}] |"
        )
    add("")
    add(
        "IQM headline values are shown as `interpolated / trimmed` wherever "
        "the two small-sample conventions diverge (IQM_METHOD_NOTE above); "
        "the single value shown elsewhere is not a choice made in this table, "
        "it is the two conventions COINCIDING. At N=2 (bo minus random, cmaes "
        "minus random) both conventions trim nothing and are therefore "
        "IDENTICAL to the arithmetic mean of the two replicate differences, "
        "exactly as `iqm_by_convention` in the JSON report proves; only the "
        "N=3 contrast (bo minus cmaes) shows a genuine divergence between the "
        "two conventions."
    )
    add("")
    add(
        "The runs-only column is a SENSITIVITY, not the pre-registered "
        "interval, and at this replication (N=2 or N=3 per contrast) it is "
        "not a second confidence interval at all: with so few units the "
        "achievable bootstrap draws cannot go beyond the observed replicates, "
        "so the reported bounds are arithmetically just the MINIMUM and "
        "MAXIMUM of the per-replicate observed differences, and they carry NO "
        "COVERAGE GUARANTEE. It must not be read as a second confidence "
        "interval. It resamples runs with the scenario schedules held fixed; "
        "the pre-registered two-stage interval is the wider of the two by "
        "construction; see the open questions."
    )
    add("")
    for name, blk in rq1["paired"].items():
        add(
            f"- {name.replace('_', ' ')}: every paired replicate favours "
            f"**{blk['all_replicates_favour']}**."
        )
    add("")
    if rq1["excluded_runs"]:
        add("Excluded from the optimiser comparison:")
        for e in rq1["excluded_runs"]:
            add(f"- `{e['tag']}` (E={e['n_total_evaluations']}): {e['reason']}")
        add("")

    # RQ2
    rq2 = report["rq2"]
    add("## RQ2, type-dependence (state usage only)")
    add("")
    add(rq2["what_is_here"])
    add("")
    add("**Not in this report: " + rq2["what_is_not_here"] + "**")
    add("")
    add("| Condition | S2 share | S3 share | S4 share | S5 share |")
    add("|---|---|---|---|---|")
    for cond, blk in rq2["by_condition"].items():
        cells = " | ".join(
            _fmt_ci(blk["turn_share_by_state"][s]) for s in ("S2", "S3", "S4", "S5")
        )
        add(f"| {cond} (N={blk['n_runs']}) | {cells} |")
    add("")
    if rq2["observed_cross_condition_difference"]:
        d = rq2["observed_cross_condition_difference"]
        add(
            f"Observed contrast (IQM, {d['iqm_convention']} convention), "
            f"{d['contrast']}: " + ", ".join(
                f"{s} {v:+.4f}" for s, v in d["turn_share_iqm_difference"].items()
            )
        )
        add("")
        add(d["no_paired_interval_because"])
        add("")

    # RQ3
    add("## RQ3, statutory leverage")
    add("")
    add(report["rq3"]["status"])
    add("")

    # RQ4
    rq4 = report["rq4"]
    add("## RQ4, exploitability")
    add("")
    add("> **" + rq4["estimator_status"] + "**")
    add("")
    add(rq4["two_quantities_not_one"])
    add("")
    add(rq4["creditor_side_reading"])
    add("")
    add(
        "| Run | Condition | delta_d (reported) | delta_d (matched cells) | "
        "Creditor reward vs fixed-debtor-v2 | Creditor reward vs best response | "
        "Creditor gap |"
    )
    add("|---|---|---|---|---|---|---|")
    for r in rq4["runs"]:
        add(
            f"| `{r['tag']}` | {r['condition']} | {r['delta_d_reported']:.4f} | "
            f"{r['delta_d_matched_cells']:.4f} | "
            f"{r['creditor_reward_under_fixed_debtor_v2']:.4f} | "
            f"{r['creditor_reward_under_best_responding_debtor']:.4f} | "
            f"{r['creditor_exploitability_gap_matched_cells']:+.4f} |"
        )
    add("")
    add("| Condition | N | delta_d values | max | median | Promoted? |")
    add("|---|---|---|---|---|---|")
    for cond, blk in rq4["by_condition"].items():
        vals = ", ".join(f"{v:.4f}" for v in blk["delta_d_values"])
        add(
            f"| {cond} | {blk['n_replicates']} | {vals} | "
            f"{blk['delta_d_max_over_replicates']:.4f} | "
            f"{blk['delta_d_median_over_replicates']:.4f} | "
            f"**NEITHER** |"
        )
    add("")
    add(rq4["no_bootstrap_interval_note"])
    add("")
    add(
        "| Condition | N | Creditor gap values (matched cells) | max | median | "
        "Promoted? |"
    )
    add("|---|---|---|---|---|---|")
    for cond, blk in rq4["by_condition"].items():
        vals = ", ".join(
            f"{v:+.4f}" for v in blk["creditor_exploitability_gap_values_matched_cells"]
        )
        add(
            f"| {cond} | {blk['n_replicates']} | {vals} | "
            f"{blk['creditor_gap_max']:+.4f} | "
            f"{blk['creditor_gap_median']:+.4f} | "
            f"**NEITHER** |"
        )
    add("")
    add(CREDITOR_GAP_ESTIMATOR_STATUS)
    add("")
    add(CREDITOR_GAP_MAX_SIGN_NOTE)
    add("")

    # Sweep
    sw = report["w_rel_rescoring_sweep"]
    add("## Relationship-weight re-scoring sweep")
    add("")
    add(sw["claim_discipline"])
    add("")
    add("| w_rel | IQM (interpolated convention) by arm (staller) | Order | BO leads both baselines |")
    add("|---|---|---|---|")
    for w, blk in sw["ranking_stability_staller"].items():
        iqms = ", ".join(f"{a}: {v:.4f}" for a, v in blk["iqm_by_arm"].items())
        add(
            f"| {w} | {iqms} | {' > '.join(blk['order_best_first'])} | "
            f"{'yes' if blk['bo_leads_both_baselines'] else 'NO'} |"
        )
    add("")
    add("| w_rel | BO minus CMA-ES [95% CI] | BO minus random [95% CI] |")
    add("|---|---|---|")
    for w, blk in sw["paired_differences_by_w_rel_staller"].items():
        add(
            f"| {w} | {_fmt_ci(blk['bo_minus_cmaes'])} | "
            f"{_fmt_ci(blk['bo_minus_random'])} |"
        )
    add("")

    # Quality
    q = report["run_quality"]
    add("## Run quality, protocol violations")
    add("")
    add("| Condition | Runs | Cells | Violations | Pooled rate | D6 band |")
    add("|---|---|---|---|---|---|")
    for cond, blk in q["by_condition"].items():
        add(
            f"| {cond} | {blk['n_runs']} | {blk['total_cells_requested']} | "
            f"{blk['total_violations_excluded']} | "
            f"{blk['pooled_violation_rate']:.4%} | {blk['d6_band']} |"
        )
    add("")
    add("| Run | Confirm-tier cells | Excluded | Rate |")
    add("|---|---|---|---|")
    for tag, blk in q["by_run"].items():
        add(
            f"| `{tag}` | {blk['winner_confirm_tier_cells']} | "
            f"{blk['winner_confirm_tier_violations_excluded']} | "
            f"{blk['winner_confirm_tier_violation_rate']:.4%} |"
        )
    add("")

    add("## Open questions for DESIGN")
    add("")
    for i, q_ in enumerate(report["open_questions"], 1):
        add(f"{i}. {q_}")
    add("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--results-dir", default=str(_REPO / "results"))
    p.add_argument("--weights", default=str(_REPO / "config" / "weights.json"))
    p.add_argument("--b", type=int, default=DEFAULT_B, help="bootstrap resamples")
    p.add_argument("--seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    p.add_argument("--out-json", default=None)
    p.add_argument("--out-md", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)

    corpus = Corpus(results_dir, weights)
    report = build_report(
        corpus, b=args.b, seed=args.seed, results_dir=results_dir, repo=_REPO
    )

    out_json = Path(args.out_json) if args.out_json else results_dir / "analysis_report.json"
    out_md = Path(args.out_md) if args.out_md else results_dir / "analysis_summary.md"
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False))
    out_md.write_text(render_markdown(report))

    if not args.quiet:
        print(DEVELOPMENT_SIDE_BANNER)
        print()
        print(f"runs analysed:          {len(corpus.reports)}")
        print(
            "max recompute diff:     "
            f"{report['provenance']['max_recompute_difference']:.2e}"
        )
        for name, blk in report["rq1"]["paired"].items():
            print(f"RQ1 {name:22s} {_fmt_ci(blk['bootstrap_of_differences'])}")
        for cond, blk in report["rq4"]["by_condition"].items():
            print(
                f"RQ4 delta_d {cond:12s} values={blk['delta_d_values']} "
                f"max={blk['delta_d_max_over_replicates']:.4f} "
                f"median={blk['delta_d_median_over_replicates']:.4f} (neither promoted)"
            )
        print()
        print(f"wrote {out_json}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
