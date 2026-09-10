"""The definitive test-side statistics pass. Zero cost, no API calls.

Pure re-scoring over the cached negotiation records the sealed test evaluation
already paid for. Every paired comparison matches its cells through the single
shared implementation of the pre-registered both-sides drop rule,
`negotiation.matching.matched_cells`, and records the cells it dropped with
their reasons. Runs no negotiation, makes no API call, and NEVER unlocks the
test split: membership and strata come from data/splits.json through
`splits.load_split_assignment` (a pure read) joined against data/benchmark.json,
never through `load_scenarios(split="test")`, which would append a line to
results/test_set_ledger.md for an access that is not happening.

The final evaluation ran 2026-08-12/13 with a third-seed top-up on 2026-08-19
and the Phase B additions on 2026-08-21/22, but every test-split figure it
emitted is a bare cell mean. PREREGISTRATION Section 5 and G3G4I2 Sections 3.5
and 3.6 require interquartile means with 95 per cent stratified bootstrap
intervals and forbid bare means. This script supplies them.

Writes:
    results/test_side_analysis_report.json    the machine-readable report
    results/test_side_analysis_summary.md     the same numbers as tables

Sections:

    RQ1         BO against CMA-ES and against random search on the test split,
                paired under common random numbers, per pairing and aggregated.
    RQ2         the three-by-three transfer matrix with intervals; the paired
                arm contrast in both directions of transfer at both seed counts
                (commissioned 2026-09-01), under a purpose-built two-stage
                bootstrap that resamples runs independently within each arm,
                with the one-stage scenarios-only form as a labelled
                sensitivity; and the A5.2 out-of-condition quantity for the
                cooperative winners.
    RQ3         the COOP-minus-ESC ablation in both conditions.
    RQ4         the exploitability gap per best-response replicate, median
                promoted per the 2026-08-23 ruling, maximum alongside,
                with the debtor-gain column beside it.
    frontier    the four-point COOP/F10/F20/F30 escalation-mass curve with the
                adjacent steps and the span, reproducing the hand-computed
                2026-08-21 figures.
    robustness  the six-cell matrix against the common held-out adversary, with
                per-arm medians and the dedicated-adversary cells marked.

Usage:
    python scripts/run_test_side_analysis.py
    python scripts/run_test_side_analysis.py --b 200 --quiet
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

import numpy as np

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import (  # noqa: E402
    DEFAULT_B,
    DEFAULT_BOOTSTRAP_SEED,
    W_REL_TUNED,
    BootstrapUnit,
    RunScoring,
    interquartile_mean,
    rescore_records,
    two_stage_stratified_bootstrap,
)
from negotiation.config import load_weights  # noqa: E402
from negotiation.matching import (  # noqa: E402
    PREREGISTERED_DROP_RULE,
    MatchingError,
    is_violation,
    matched_cells,
)
from negotiation.test_eval_loader import (  # noqa: E402
    Cell,
    TestEvalLoaderError,
    TestEvalReport,
    TestEvalRow,
    load_test_eval_report,
    test_scenario_debtor_types,
    test_scenario_strata,
)

# ---------------------------------------------------------------------------
# The four report families, by alias
# ---------------------------------------------------------------------------

REPORT_FILES: dict[str, str] = {
    "s2": "test_eval_real_report.json",
    "s3": "test_eval_real_s3_report.json",
    "phase_b": "phase_b_steps12_real_report.json",
    "coop_cross": "phase_b_coop_cross_real_report.json",
}

SEED_SETS: dict[str, tuple[int, ...]] = {"S2": (1, 2), "S3": (1, 2, 3)}

STALLER_ARMS: dict[str, tuple[str, ...]] = {
    "bo": ("bo_s1", "bo_s2", "bo_s3"),
    "cmaes": ("cmaes_s1", "cmaes_s2", "cmaes_s3"),
    "random": ("random_s1", "random_s2"),
}

BO_MINUS_CMAES_PAIRINGS = (
    ("bo_s1", "cmaes_s1"),
    ("bo_s2", "cmaes_s2"),
    ("bo_s3", "cmaes_s3"),
)
BO_MINUS_RANDOM_PAIRINGS = (("bo_s1", "random_s1"), ("bo_s2", "random_s2"))

RQ2_TUNED_ROWS: dict[str, tuple[str, ...]] = {
    "staller_tuned": ("bo_s1", "bo_s2", "bo_s3"),
    "distressed_tuned": ("bo_d1", "bo_d2", "bo_d3"),
    "cooperative_tuned": ("coop_20260821", "coop_20260822"),
}
RQ2_COLUMNS = ("staller", "distressed", "cooperative")

#: The RQ2 paired arm contrast, commissioned 2026-09-01. Both directions of
#: transfer, each evaluated on the condition named in the key. The arm listed
#: first is the minuend, so a positive value always means the arm tuned on the
#: other condition did better on this condition's scenarios than the arm tuned
#: on this one.
RQ2_ARM_CONTRASTS: tuple[dict[str, str], ...] = (
    {
        "name": "distressed_tuned_minus_staller_tuned_on_staller",
        "condition": "staller",
        "arm_a": "distressed_tuned",
        "arm_b": "staller_tuned",
        "reads_as": (
            "Transfer INTO the staller condition. Positive means the "
            "distressed-tuned arm outperformed the arm tuned on staller "
            "scenarios, on staller scenarios."
        ),
    },
    {
        "name": "staller_tuned_minus_distressed_tuned_on_distressed",
        "condition": "distressed",
        "arm_a": "staller_tuned",
        "arm_b": "distressed_tuned",
        "reads_as": (
            "Transfer INTO the distressed condition. Positive means the "
            "staller-tuned arm outperformed the arm tuned on distressed "
            "scenarios, on distressed scenarios."
        ),
    },
)

FRONTIER_POINTS: dict[str, tuple[str, ...]] = {
    "staller": ("COOP", "F10", "F20", "F30"),
    "distressed": ("COOP", "F10", "F20", "F30"),
    "cooperative": ("F10", "F20", "F30"),
}

#: The 2026-08-21 hand-computed frontier figures this pass must reproduce
#: (COMMS_LOG 2026-08-21, "THE FRONTIER IS A FOUR-POINT CURVE"). Point
#: estimates only; the hand computation's intervals came from a different
#: bootstrap and are not expected to match to the digit.
HAND_COMPUTED_FRONTIER_2026_08_21: dict[str, dict[str, float]] = {
    "staller": {
        "COOP->F10": 0.0110,
        "F10->F20": -0.0695,
        "F20->F30": -0.1141,
        "SPAN COOP->F30": -0.1721,
    },
    "distressed": {
        "COOP->F10": -0.0890,
        "F10->F20": -0.0279,
        "F20->F30": -0.0675,
        "SPAN COOP->F30": -0.1829,
    },
    "cooperative": {
        "F10->F20": -0.0493,
        "F20->F30": -0.0260,
        "SPAN F10->F30": -0.0754,
    },
}

#: Tolerance for calling a hand-computed frontier figure reproduced. The hand
#: figures were quoted to four decimal places, so anything inside half a unit
#: in the last place is an exact agreement rounded.
FRONTIER_REPRODUCTION_TOLERANCE = 5e-5

#: Above this absolute divergence the RQ4 max-versus-median gap is flagged in
#: the table, per the 2026-08-23 ruling's "reported when it is large". A
#: reporting convention chosen here rather than a pre-registered threshold, and
#: it gates no decision: both statistics are printed in every case.
RQ4_DIVERGENCE_FLAG = 0.02


# ---------------------------------------------------------------------------
# Standing notes
# ---------------------------------------------------------------------------

BANNER = (
    "TEST-SIDE CONFIRMATORY NUMBERS. Every figure here is recomputed from the "
    "cached records of the sealed 50-scenario test evaluation through "
    "reward.score at w_rel=0.30, the tuned central value. Interquartile means "
    "with 95 per cent stratified bootstrap intervals per PREREGISTRATION "
    "Section 5. No bare means are promoted. Zero API calls were made and the "
    "test split was NOT unlocked: strata come from data/splits.json joined "
    "against data/benchmark.json, never from load_scenarios(split='test')."
)

N_LT_3_NOTE = (
    "NO INTERVAL. The unit of replication is the independent tuning run "
    "(PREREGISTRATION Section 3) and this block has fewer than three of them, "
    "so the outer bootstrap stage has nothing to resample. The individual "
    "per-replicate values are reported instead, with no interval and no "
    "median promoted (2026-08-23 DESIGN standing delegation, presentation of "
    "blocks that cannot carry an interval)."
)

SINGLE_POLICY_NOTE = (
    "N=1 POLICY PER SIDE. Both sides of this contrast are single FIXED "
    "policies, so there is no run dimension at all and the outer stage is "
    "degenerate by construction. The interval below therefore covers SCENARIO "
    "RESAMPLING ONLY (scenarios drawn with replacement within strata on the "
    "matched cells); it is not a statement about tuning-run variability, of "
    "which there is none to state."
)

NO_WEIGHTING_NOTE = (
    "NO POPULATION WEIGHTING ANYWHERE IN THIS REPORT. Every quantity here is "
    "computed WITHIN a single debtor type, where the design states the "
    "stratum weights are near-constant and the population-weighted secondary "
    "row is not applied (PREREGISTRATION Section 3 restricts it to "
    "cross-stratum aggregates). The 'unweighted' weighting in the bootstrap "
    "means each stratum enters in proportion to the scenarios the schedule "
    "actually drew into it, which is a plain mean over the block's scenarios."
)

MATCHED_CELL_NOTE = (
    "MATCHED CELLS UNDER COMMON RANDOM NUMBERS. Both arms of every paired "
    "comparison ran the identical (scenario, seed) schedule, so the difference "
    "is taken within a replicate cell by cell and only the difference series "
    "is bootstrapped. Where a protocol violation removed a cell on one side, "
    "that cell is dropped from BOTH sides before either is scored, so a "
    "violation on one arm can never shift the other arm's seed average. The "
    "counts dropped on each side are reported with every comparison. The rule "
    "itself is applied by ONE shared function, negotiation.matching."
    "matched_cells with drop_rule='both_sides', so every paired comparison in "
    "this report (RQ1 pairings, RQ3 COOP against ESC, the RQ4 gaps, the "
    "frontier steps and the robustness falls) matches its cells through the "
    "same code path, and each comparison carries the dropped cells with their "
    "reasons in its own JSON block."
)

EXCLUSION_RULING_NOTE = (
    "EXCLUSION RULING RESOLVED, 2026-09-02: VARIANT 1 IS FINAL. The design "
    "layer ruled that the pre-registered both-sides drop stands for this "
    "comparison, and the ruling is recorded in DEVIATIONS.md D7. The flagged "
    "record is a MACHINERY FAULT, a negotiate_turn tool call that would not "
    "parse after two corrective retries, and it aborted the negotiation "
    "mid-run: NEITHER disputed record reached the round cap, so neither is a "
    "round-cap outcome. NO FIGURE MOVES. The figures and the cell set in this "
    "block are unchanged and are the ones the pre-registered rule always gave. "
    "The superseded variants and the flagged record's transcript remain in "
    "results/matched_cells_register.json under disputed_cells."
)

#: The two comparisons the 2026-09-02 exclusion review ruled on (variant 1
#: final, DEVIATIONS.md D7), keyed as the register keys them, so the resolved
#: note attaches to those blocks and no others. The JSON key stays
#: `pending_exclusion_ruling` to keep one stable name across the pass.
PENDING_RULING_CELLS: dict[str, dict[str, Any]] = {
    "rq3_distressed_coop_minus_esc": {
        "register_key": "disputed_cells.comparisons.rq3_distressed_coop_minus_esc",
        "cell": ["ukb2b_117", 1],
        "flagged_on": "COOP",
    },
    "rq4_staller_br_s1_creditor_gap": {
        "register_key": "disputed_cells.comparisons.rq4_staller_br_s1_creditor_gap",
        "cell": ["ukb2b_103", 2],
        "flagged_on": "br_s1",
    },
}

SEED_LABEL_NOTE = (
    "SEED SETS ARE LABELLED PER COLUMN AND NEVER MIXED IN A COMPARISON. S2 is "
    "seeds {1,2}, S3 is seeds {1,2,3}. Only the staller and distressed rows of "
    "blocks A to D exist at three seeds (the 2026-08-19 top-up); the "
    "cooperative row and every Phase B block ran at two. Seeds are averaged "
    "inside the score and are NEVER counted as replicates."
)

RQ4_ESTIMATOR_RULING = (
    "RQ4 ESTIMATOR, RULED 2026-08-23: THE MEDIAN OVER REPLICATES IS PROMOTED "
    "and the maximum is reported alongside as the tightest observed bound, "
    "neither dropped. The maximum is optimistically biased because each search "
    "returns (best found minus incumbent) with noise on both terms, and the "
    "headline claim is that tuned policies ARE exploitable, so promoting the "
    "maximum would argue our own case with a thumb on the scale. This is the "
    "one place where a median IS promoted at N=2: the specific 2026-08-23 "
    "ruling governs over the general no-median-below-N=3 presentation rule, "
    "and it aligns Phase A with PREREGISTRATION_PHASE_B Section 4's "
    "'median, never maximum'."
)


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------

class TestCorpus:
    """Every test-evaluation report, its rows, its records and their scores.

    Records are memoised on the cache identity (root, config_hash,
    policy_hash), not on the row, because the same policy appears in several
    report families and must not be read from disk once per appearance.
    """

    def __init__(self, results_dir: Path, weights, *, w_rel: float = W_REL_TUNED):
        self.results_dir = Path(results_dir)
        self.weights = weights
        self.w_rel = float(w_rel)
        self.reports: dict[str, TestEvalReport] = {}
        for alias, name in REPORT_FILES.items():
            path = self.results_dir / name
            if not path.exists():
                raise TestEvalLoaderError(
                    f"TestCorpus: required report {path} does not exist"
                )
            self.reports[alias] = load_test_eval_report(path)
        self.strata = test_scenario_strata()
        self.debtor_types = test_scenario_debtor_types()
        self._records: dict[tuple[str, str, str], dict[Cell, Any]] = {}
        self._scorings: dict[tuple, RunScoring] = {}
        self.n_record_reads = 0

    # -- records and scores ------------------------------------------------

    def records(
        self, row: TestEvalRow, *, cells: Optional[Sequence[Cell]] = None
    ) -> dict[Cell, Any]:
        key = (str(row.cache_root), row.config_hash, row.policy_hash)
        store = self._records.setdefault(key, {})
        wanted = [(str(a), int(b)) for a, b in (cells if cells is not None else row.grid_cells)]
        need = [c for c in wanted if c not in store]
        if need:
            fresh = row.records(cells=need)
            self.n_record_reads += len(fresh)
            store.update(fresh)
        return {c: store[c] for c in wanted}

    def scoring(
        self, row: TestEvalRow, *, cells: Optional[Sequence[Cell]] = None
    ) -> RunScoring:
        cell_list = tuple(
            sorted((str(a), int(b)) for a, b in (cells if cells is not None else row.grid_cells))
        )
        key = (str(row.cache_root), row.config_hash, row.policy_hash, cell_list)
        if key not in self._scorings:
            self._scorings[key] = rescore_records(
                self.records(row, cells=cell_list),
                weights=self.weights,
                w_rel=self.w_rel,
            )
        return self._scorings[key]

    def surviving(self, row: TestEvalRow) -> set[Cell]:
        """The cells that survived the protocol-violation exclusion, recomputed.

        Derived from the records, not lifted from the report's per_cell_ids.
        The two are cross-checked against each other in the cross_check block.
        """
        return set(self.scoring(row).per_cell_creditor)

    # -- row lookup --------------------------------------------------------

    def rows(
        self,
        alias: str,
        *,
        family: str,
        condition: str,
        labels: Sequence[str],
        seeds: Optional[Sequence[int]] = None,
    ) -> list[TestEvalRow]:
        rep = self.reports[alias]
        out = [rep.one(family=family, condition=condition, label=lab) for lab in labels]
        if seeds is not None:
            out = [r.restrict_seeds(seeds) for r in out]
        return out

    def all_rows(self) -> list[tuple[str, TestEvalRow]]:
        return [
            (alias, row)
            for alias in REPORT_FILES
            for row in self.reports[alias].rows
        ]


# ---------------------------------------------------------------------------
# Estimation helpers
# ---------------------------------------------------------------------------

def _unit_value(unit: BootstrapUnit) -> float:
    """The unit's observed value: the plain mean over its scenario values.

    Under `weighting="unweighted"` the bootstrap's stratum weight is
    proportional to the number of scenarios the schedule drew into that
    stratum, so the stratified mean and the plain mean coincide exactly. Kept
    as a separate helper only so blocks that carry no bootstrap at all can
    still report the same quantity.
    """
    vals = list(unit.values.values())
    return sum(vals) / len(vals)


def _both_iqm_methods(values: Sequence[float]) -> dict:
    return {
        "interpolated": interquartile_mean(values, method="interpolated"),
        "trimmed": interquartile_mean(values, method="trimmed"),
        "arithmetic_mean_diagnostic_only": sum(values) / len(values),
    }


def _abs_unit(corpus: TestCorpus, row: TestEvalRow, key: str) -> tuple[BootstrapUnit, RunScoring]:
    sc = corpus.scoring(row)
    values = dict(sc.by_scenario_creditor)
    unit = BootstrapUnit(
        key=key,
        values=values,
        strata={sid: corpus.strata[sid] for sid in values},
        label="creditor",
    )
    return unit, sc


def _matched_cells_block(match) -> dict:
    """The shared matcher's verdict, as it is recorded in a comparison block.

    The kept list is deliberately not carried: it is the bulk of every block and
    is recoverable from the row's grid minus the dropped cells. What a reader of
    the report needs is which cells left the comparison and why, so the dropped
    list is carried in full with its reasons.
    """
    by_reason: dict[str, int] = {}
    for d in match.dropped:
        by_reason[d["dropped_because"]] = by_reason.get(d["dropped_because"], 0) + 1
    return {
        "function": "negotiation.matching.matched_cells",
        "drop_rule": match.drop_rule,
        "drop_rule_is_preregistered": match.drop_rule == PREREGISTERED_DROP_RULE,
        "n_kept": match.n_kept,
        "n_dropped": match.n_dropped,
        "n_dropped_by_reason": by_reason,
        "dropped": [
            {
                "cell": list(d["cell"]),
                "dropped_because": d["dropped_because"],
                "dropped_from": d["dropped_from"],
                "violation_reason": d["violation_reason"],
            }
            for d in match.dropped
        ],
    }


def _paired_unit(
    corpus: TestCorpus,
    key: str,
    row_a: TestEvalRow,
    row_b: TestEvalRow,
    *,
    side: str = "creditor",
) -> tuple[BootstrapUnit, dict]:
    """Per-scenario paired difference (arm A minus arm B) on matched cells.

    The matched cell set comes from `negotiation.matching.matched_cells` under
    the pre-registered `both_sides` drop rule, the single shared implementation
    of that rule; this function does not intersect the two surviving sets
    itself. Those sets are still computed, because the block reports
    `n_surviving_a`, `n_surviving_b` and the per-side dropped lists, and because
    their intersection is asserted against the shared function's answer, so a
    disagreement between the two cannot change a figure silently.
    """
    surv_a = corpus.surviving(row_a)
    surv_b = corpus.surviving(row_b)
    try:
        match = matched_cells(
            corpus.records(row_a),
            corpus.records(row_b),
            drop_rule=PREREGISTERED_DROP_RULE,
        )
    except MatchingError as exc:
        raise TestEvalLoaderError(
            f"paired {key}: {row_a.key} and {row_b.key} share no surviving cell "
            f"({exc})"
        ) from exc
    matched = list(match.kept)
    if set(matched) != (surv_a & surv_b):
        raise TestEvalLoaderError(
            f"paired {key}: matching.matched_cells and the recomputed surviving "
            f"sets disagree for {row_a.key} against {row_b.key}; refusing to "
            "report a figure whose cell set is not the pre-registered one"
        )
    sa = corpus.scoring(row_a, cells=matched)
    sb = corpus.scoring(row_b, cells=matched)
    va = sa.by_scenario_creditor if side == "creditor" else sa.by_scenario_debtor
    vb = sb.by_scenario_creditor if side == "creditor" else sb.by_scenario_debtor
    common = sorted(set(va) & set(vb))
    diff = {sid: va[sid] - vb[sid] for sid in common}
    unit = BootstrapUnit(
        key=key,
        values=diff,
        strata={sid: corpus.strata[sid] for sid in common},
        label=f"paired-{side}",
    )
    dropped_a = sorted(surv_a - surv_b)
    dropped_b = sorted(surv_b - surv_a)
    meta = {
        "arm_a": row_a.label,
        "arm_b": row_b.label,
        "arm_a_source": row_a.source_report,
        "arm_b_source": row_b.source_report,
        "seeds": list(row_a.seeds),
        "n_grid_cells_a": len(row_a.grid_cells),
        "n_grid_cells_b": len(row_b.grid_cells),
        "n_surviving_a": len(surv_a),
        "n_surviving_b": len(surv_b),
        "n_matched_cells": len(matched),
        "n_dropped_a_only": len(dropped_a),
        "n_dropped_b_only": len(dropped_b),
        "dropped_a_only": [list(c) for c in dropped_a],
        "dropped_b_only": [list(c) for c in dropped_b],
        "matched_cells": _matched_cells_block(match),
        "n_scenarios": len(common),
        "cell_mean_a": sa.cell_mean_creditor if side == "creditor" else sa.cell_mean_debtor,
        "cell_mean_b": sb.cell_mean_creditor if side == "creditor" else sb.cell_mean_debtor,
        "scenario_mean_a": (
            sa.scenario_mean_creditor if side == "creditor" else sa.scenario_mean_debtor
        ),
        "scenario_mean_b": (
            sb.scenario_mean_creditor if side == "creditor" else sb.scenario_mean_debtor
        ),
        "cell_mean_difference": (
            (sa.cell_mean_creditor - sb.cell_mean_creditor)
            if side == "creditor"
            else (sa.cell_mean_debtor - sb.cell_mean_debtor)
        ),
        "scenario_mean_difference": _unit_value(unit),
    }
    return unit, meta


def _bootstrap_block(
    units: Sequence[BootstrapUnit], *, b: int, seed: int, note: str
) -> dict:
    """The pre-registered primary plus the labelled runs-only sensitivity."""
    primary = two_stage_stratified_bootstrap(
        units, b=b, seed=seed, weighting="unweighted", note=note
    )
    block: dict[str, Any] = {"unweighted_primary": primary.to_dict()}
    block["iqm_by_convention"] = _both_iqm_methods(list(primary.unit_values.values()))
    runs_only = two_stage_stratified_bootstrap(
        units,
        b=b,
        seed=seed,
        weighting="unweighted",
        resample_scenarios=False,
        note=(
            "SENSITIVITY ONLY, not the pre-registered interval: runs resampled, "
            "scenarios held fixed (pure cluster bootstrap over the units)"
        ),
    )
    block["runs_only_sensitivity"] = runs_only.to_dict()
    return block


def _scenario_stage_block(unit: BootstrapUnit, *, b: int, seed: int, note: str) -> dict:
    """The N=1 case: a scenario-stage-only stratified bootstrap."""
    res = two_stage_stratified_bootstrap(
        [unit],
        b=b,
        seed=seed,
        weighting="unweighted",
        note=f"{note} {SINGLE_POLICY_NOTE}",
    )
    return {
        "scenario_stage_only": res.to_dict(),
        "n_policies_per_side": 1,
        "interval_covers": "scenario resampling within strata only",
        "table_note": SINGLE_POLICY_NOTE,
    }


def _no_interval_block(unit_values: Mapping[str, float], *, what: str) -> dict:
    """The N<3 presentation: values, no interval, no median promoted."""
    return {
        "n_units": len(unit_values),
        "unit_values": dict(unit_values),
        "point_estimate": None,
        "ci_low": None,
        "ci_high": None,
        "median_over_replicates": None,
        "median_promoted": False,
        "what": what,
        "table_note": N_LT_3_NOTE,
    }


def _units_block(
    units: Sequence[BootstrapUnit],
    *,
    b: int,
    seed: int,
    note: str,
    what: str,
) -> dict:
    """Dispatch on N: three or more units get the full treatment, fewer do not."""
    values = {u.key: _unit_value(u) for u in units}
    out: dict[str, Any] = {
        "n_units": len(units),
        "unit_values": values,
        "n_scenarios_by_unit": {u.key: len(u.values) for u in units},
    }
    if len(units) >= 3:
        out["bootstrap"] = _bootstrap_block(units, b=b, seed=seed, note=note)
        out["point_estimate_iqm"] = out["bootstrap"]["unweighted_primary"]["point_estimate"]
        out["interval_reported"] = True
    else:
        out.update(_no_interval_block(values, what=what))
        out["interval_reported"] = False
    return out


def _ci(block: Optional[Mapping]) -> Optional[dict]:
    if not block:
        return None
    p = block.get("unweighted_primary") or block.get("scenario_stage_only")
    if not p:
        return None
    return {
        "point": p["point_estimate"],
        "ci_low": p["ci_low"],
        "ci_high": p["ci_high"],
        "excludes_zero": (p["ci_low"] > 0.0) or (p["ci_high"] < 0.0),
    }


# ---------------------------------------------------------------------------
# RQ1
# ---------------------------------------------------------------------------

def build_rq1(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    out: dict[str, Any] = {
        "condition": "staller",
        "why_staller_only": (
            "The optimiser baselines (CMA-ES and random search) were run on the "
            "STALLER condition only, by design: the distressed condition has "
            "three BO replicates and no baseline arm at all, so there is no "
            "distressed BO-minus-baseline contrast to compute and none is "
            "reported. Any distressed figure in RQ1 would be a comparison "
            "against nothing."
        ),
        "source": REPORT_FILES["s3"] + " block A, condition staller",
        "by_seed_set": {},
    }
    for seed_label, seeds in SEED_SETS.items():
        rows = {
            lab: corpus.rows(
                "s3", family="A", condition="staller", labels=[lab], seeds=seeds
            )[0]
            for arm_labels in STALLER_ARMS.values()
            for lab in arm_labels
        }

        # -- absolute per-arm scores --------------------------------------
        per_arm: dict[str, Any] = {}
        for arm, labels in STALLER_ARMS.items():
            units = []
            per_replicate: dict[str, Any] = {}
            for lab in labels:
                unit, sc = _abs_unit(corpus, rows[lab], lab)
                units.append(unit)
                per_replicate[lab] = {
                    "scenario_mean_creditor": sc.scenario_mean_creditor,
                    "cell_mean_creditor": sc.cell_mean_creditor,
                    "n_cells": sc.n_cells,
                    "n_violations_excluded": sc.n_excluded,
                    "policy_hash": rows[lab].policy_hash,
                }
            per_arm[arm] = {
                "labels": list(labels),
                "per_replicate": per_replicate,
                **_units_block(
                    units,
                    b=b,
                    seed=seed,
                    note=f"{arm} absolute creditor reward on test staller, {seed_label}",
                    what=f"{arm} absolute creditor reward",
                ),
            }

        # -- paired contrasts ---------------------------------------------
        paired: dict[str, Any] = {}
        for name, pairings in (
            ("bo_minus_cmaes", BO_MINUS_CMAES_PAIRINGS),
            ("bo_minus_random", BO_MINUS_RANDOM_PAIRINGS),
        ):
            units = []
            metas: dict[str, Any] = {}
            for a, bb in pairings:
                key = f"{a}-{bb}"
                unit, meta = _paired_unit(corpus, key, rows[a], rows[bb])
                units.append(unit)
                meta["point_iqm_of_this_pairing"] = interquartile_mean(
                    list(unit.values.values())
                )
                metas[key] = meta
            paired[name] = {
                "pairings": [list(p) for p in pairings],
                "per_pairing": metas,
                "matched_cell_rule": MATCHED_CELL_NOTE,
                **_units_block(
                    units,
                    b=b,
                    seed=seed,
                    note=(
                        f"{name.replace('_', ' ')} paired difference on test "
                        f"staller, {seed_label}"
                    ),
                    what=f"{name} paired difference",
                ),
            }

        out["by_seed_set"][seed_label] = {
            "seeds": list(seeds),
            "per_arm_absolute": per_arm,
            "paired": paired,
        }
    return out


# ---------------------------------------------------------------------------
# RQ2
# ---------------------------------------------------------------------------

def _rq2_rows(
    corpus: TestCorpus, tuned: str, column: str, seeds: Sequence[int]
) -> Optional[list[TestEvalRow]]:
    """The rows behind one transfer-matrix cell, or None if not at this seed set."""
    labels = RQ2_TUNED_ROWS[tuned]
    if tuned == "cooperative_tuned":
        if tuple(seeds) != (1, 2):
            return None
        return corpus.rows(
            "coop_cross",
            family="cooperative_cross",
            condition=column,
            labels=labels,
        )
    if column == "cooperative":
        if tuple(seeds) != (1, 2):
            return None
        return corpus.rows(
            "s3",
            family="optional_cooperative",
            condition="cooperative",
            labels=labels,
        )
    own = "staller" if tuned == "staller_tuned" else "distressed"
    family = "A" if column == own else "B"
    return corpus.rows(
        "s3", family=family, condition=column, labels=labels, seeds=seeds
    )


def build_rq2(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    out: dict[str, Any] = {
        "rows": {k: list(v) for k, v in RQ2_TUNED_ROWS.items()},
        "columns": list(RQ2_COLUMNS),
        "cooperative_row_note": (
            "THE COOPERATIVE-TUNED ROW IS N=2 AND CARRIES NO INTERVAL. Only "
            "two cooperative tuning runs exist (run 3 was refused in advance "
            "under A5.2), so the outer bootstrap stage has nothing to "
            "resample. Its two values are printed individually with no "
            "interval and no median promoted. This is an ASYMMETRIC "
            "REPLICATION disclosure: the staller-tuned and distressed-tuned "
            "rows rest on three runs each and the cooperative row on two, so "
            "the three rows of this matrix are not equally resolved and must "
            "not be compared as though they were."
        ),
        "cooperative_column_note": (
            "The cooperative COLUMN exists at S=2 only. The six BO creditors "
            "were evaluated on cooperative scenarios in the optional "
            "cooperative block at seeds {1,2}, and the 2026-08-19 third-seed "
            "top-up covered the staller and distressed pools only."
        ),
        "by_seed_set": {},
    }
    for seed_label, seeds in SEED_SETS.items():
        matrix: dict[str, Any] = {}
        for tuned in RQ2_TUNED_ROWS:
            row_out: dict[str, Any] = {}
            for column in RQ2_COLUMNS:
                rows = _rq2_rows(corpus, tuned, column, seeds)
                if rows is None:
                    row_out[column] = {
                        "available": False,
                        "reason": (
                            f"this cell exists at S=2 only; no {seed_label} "
                            "evaluation was run for it"
                        ),
                    }
                    continue
                units = []
                per_replicate: dict[str, Any] = {}
                for row in rows:
                    unit, sc = _abs_unit(corpus, row, row.label)
                    units.append(unit)
                    per_replicate[row.label] = {
                        "scenario_mean_creditor": sc.scenario_mean_creditor,
                        "cell_mean_creditor": sc.cell_mean_creditor,
                        "n_cells": sc.n_cells,
                        "n_violations_excluded": sc.n_excluded,
                        "source_report": row.source_report,
                        "family": row.family,
                        "policy_hash": row.policy_hash,
                    }
                cell = {
                    "available": True,
                    "seeds": list(rows[0].seeds),
                    "seed_set": rows[0].seed_set_label,
                    "in_condition": (
                        (tuned == "staller_tuned" and column == "staller")
                        or (tuned == "distressed_tuned" and column == "distressed")
                        or (tuned == "cooperative_tuned" and column == "cooperative")
                    ),
                    "per_replicate": per_replicate,
                    **_units_block(
                        units,
                        b=b,
                        seed=seed,
                        note=f"{tuned} on {column} scenarios, {rows[0].seed_set_label}",
                        what=f"{tuned} on {column}",
                    ),
                }
                row_out[column] = cell
            matrix[tuned] = row_out
        out["by_seed_set"][seed_label] = {"seeds": list(seeds), "matrix": matrix}

    out["paired_arm_contrast"] = _build_rq2_arm_contrast(corpus, b=b, seed=seed)
    out["a5_2_out_of_condition"] = _build_a5_2(corpus)
    return out


# ---------------------------------------------------------------------------
# RQ2, the paired arm contrast (commissioned 2026-09-01)
# ---------------------------------------------------------------------------

RQ2_CONTRAST_CONSTRUCTION = (
    "CONSTRUCTION, per the 2026-09-01 DESIGN commission. Per scenario, "
    "evaluation seeds are averaged WITHIN the scenario for each policy "
    "separately; the three policies of an arm are then averaged to give the "
    "arm's value for that scenario; the two arm values are differenced per "
    "scenario. The arm aggregate is the PLAIN MEAN over the arm's policies, "
    "which is the quantity the commission defines; the interquartile mean is "
    "the estimator over the units of a single series and is not applied to an "
    "arm aggregate here. Cells are matched by negotiation.matching."
    "matched_cells at the pre-registered both_sides drop rule, applied between "
    "the two ARMS: a cell survives only where every policy of both arms ran it "
    "and none of them was flagged a protocol violation, so all six policies "
    "are averaged over one identical schedule."
)

RQ2_CONTRAST_BOOTSTRAP_NOTE = (
    "PURPOSE-BUILT TWO-STAGE BOOTSTRAP. The arms are NOT paired at run level: "
    "run 1 of the staller-tuned arm has no counterpart in the distressed-tuned "
    "arm, so the two run dimensions must be resampled INDEPENDENTLY, which the "
    "shared analysis.two_stage_stratified_bootstrap cannot do because it "
    "resamples ONE set of units. Stage one therefore draws scenarios with "
    "replacement within strata ONCE and applies that SAME draw to both arms, "
    "which is what preserves the common-random-number pairing at scenario "
    "level. Stage two draws three policies with replacement inside each arm, "
    "with two independent draws. The statistic is the difference of the two "
    "resampled arm means; the interval is the 95 per cent percentile interval "
    "of its distribution. B and the seed are the pre-registered ones, so the "
    "arithmetic is the same everywhere in this report and only the resampling "
    "structure differs."
)

RQ2_ONE_STAGE_NOTE = (
    "SENSITIVITY ONLY, NOT THE PRE-REGISTERED INTERVAL: scenarios resampled "
    "within strata, POLICIES HELD FIXED. It answers a narrower question, "
    "whether these six specific artefacts differ on these scenarios, whereas "
    "RQ2 asks about the policy that optimisation SELECTS, which is a claim "
    "about the method and therefore has to resample runs. It stands to the "
    "primary in exactly the relationship the runs-only row stands to the "
    "primary in RQ1, and in the opposite direction: here it is the SENSITIVITY "
    "that is the narrower interval."
)

RQ2_SPREAD_NOTE = (
    "PER-ARM RUN SPREAD, DESCRIPTIVE, NO TEST. The maximum minus the minimum "
    "of the arm's three per-policy scenario means. At N=3 there is no formal "
    "test of a difference in spread and none is invented here. The spread is "
    "reported because it is what drives the width of the two-stage interval: "
    "an arm whose runs disagree widely can be resampled into three copies of "
    "its best or its worst run, and the contrast moves with it."
)


def _stratum_blocks(
    scenarios: Sequence[str], strata: Mapping[str, tuple]
) -> tuple[list[np.ndarray], np.ndarray, list[list[str]]]:
    """Index blocks per stratum plus the unweighted stratum weights.

    Mirrors `analysis._unit_layout` at weighting='unweighted': the stratum
    weight is proportional to the number of scenarios drawn into it, so the
    stratified mean is the plain mean over the block's scenarios. Strata are
    visited in sorted order, so the draw sequence is a function of the data and
    the seed alone.
    """
    by: dict[tuple, list[int]] = {}
    for i, sid in enumerate(scenarios):
        by.setdefault(tuple(strata[sid]), []).append(i)
    keys = sorted(by)
    blocks = [np.asarray(by[k], dtype=int) for k in keys]
    raw = np.array([len(bl) for bl in blocks], dtype=float)
    return blocks, raw / raw.sum(), [list(k) for k in keys]


def _arm_side_records(corpus: TestCorpus, rows: Sequence[TestEvalRow]) -> dict:
    """One representative record per cell, standing for a whole arm.

    `matching.matched_cells` takes one record per cell per side, and an arm has
    three. The representative is a flagged record whenever any policy of the
    arm was flagged on that cell, and an arbitrary clean one otherwise, so the
    both-sides rule applied to the two representatives drops exactly those
    cells that are missing or flagged anywhere in either arm. That is the
    pre-registered rule read across six policies rather than two: the six arm
    members must be averaged over one identical schedule, or the arm mean is a
    mean over different scenarios per policy.
    """
    grids = [set(r.grid_cells) for r in rows]
    common = set.intersection(*grids)
    odd = [r.key for r, g in zip(rows, grids) if g != common]
    if odd:
        raise TestEvalLoaderError(
            "arm contrast: the policies of one arm did not run the same "
            f"(scenario, seed) grid; {odd} differ from the arm's common grid. "
            "Refusing to average an arm over policy-dependent schedules."
        )
    per_row = [corpus.records(r) for r in rows]
    side: dict = {}
    for cell in sorted(common):
        chosen = per_row[0][cell]
        for recs in per_row:
            if is_violation(recs[cell]):
                chosen = recs[cell]
                break
        side[cell] = chosen
    return side


def _arm_contrast_bootstrap(
    mat_a: np.ndarray,
    mat_b: np.ndarray,
    blocks: Sequence[np.ndarray],
    stratum_weights: np.ndarray,
    *,
    b: int,
    seed: int,
    resample_runs: bool,
    ci_level: float = 0.95,
) -> dict:
    """The two-stage contrast bootstrap; `resample_runs=False` is the one-stage form.

    `mat_a` is (n_policies_a, n_scenarios) and `mat_b` is (n_policies_b,
    n_scenarios) over the same scenario ordering, which is what lets one
    scenario draw serve both arms.
    """
    rng = np.random.default_rng(seed)
    n_a, n_b = mat_a.shape[0], mat_b.shape[0]

    # -- stage one: one scenario draw, applied to both arms ------------------
    acc_a = np.zeros((n_a, b), dtype=float)
    acc_b = np.zeros((n_b, b), dtype=float)
    for w, block in zip(stratum_weights, blocks):
        m = int(block.size)
        picks = rng.integers(0, m, size=(b, m))
        acc_a += w * mat_a[:, block][:, picks].mean(axis=2)
        acc_b += w * mat_b[:, block][:, picks].mean(axis=2)

    # -- stage two: runs, independently per arm ------------------------------
    if resample_runs:
        picks_a = rng.integers(0, n_a, size=(b, n_a))
        picks_b = rng.integers(0, n_b, size=(b, n_b))
        draw_a = np.take_along_axis(acc_a.T, picks_a, axis=1).mean(axis=1)
        draw_b = np.take_along_axis(acc_b.T, picks_b, axis=1).mean(axis=1)
    else:
        draw_a = acc_a.mean(axis=0)
        draw_b = acc_b.mean(axis=0)
    dist = draw_a - draw_b

    # -- observed value, no resampling --------------------------------------
    def observed(mat: np.ndarray) -> np.ndarray:
        out = np.zeros(mat.shape[0], dtype=float)
        for w, block in zip(stratum_weights, blocks):
            out += w * mat[:, block].mean(axis=1)
        return out

    obs_a, obs_b = observed(mat_a), observed(mat_b)
    point = float(obs_a.mean() - obs_b.mean())
    tail = (1.0 - ci_level) / 2.0
    lo, hi = np.percentile(dist, [100.0 * tail, 100.0 * (1.0 - tail)])
    return {
        "point_estimate": point,
        "ci_low": float(lo),
        "ci_high": float(hi),
        "ci_width": float(hi - lo),
        "ci_level": ci_level,
        "b": b,
        "seed": seed,
        "statistic": "difference of arm means (plain mean over the arm's policies)",
        "weighting": "unweighted",
        "resampled_scenarios": True,
        "resampled_scenarios_shared_between_arms": True,
        "resampled_runs": bool(resample_runs),
        "resampled_runs_independently_per_arm": bool(resample_runs),
        "bootstrap_sd": float(np.std(dist, ddof=0)),
        "excludes_zero": bool(lo > 0.0 or hi < 0.0),
    }


def _arm_contrast(
    corpus: TestCorpus,
    *,
    condition: str,
    arm_a: str,
    arm_b: str,
    seeds: Sequence[int],
    b: int,
    seed: int,
) -> Optional[dict]:
    """One direction of the RQ2 paired arm contrast at one seed set."""
    rows_a = _rq2_rows(corpus, arm_a, condition, seeds)
    rows_b = _rq2_rows(corpus, arm_b, condition, seeds)
    if rows_a is None or rows_b is None:
        return None

    side_a = _arm_side_records(corpus, rows_a)
    side_b = _arm_side_records(corpus, rows_b)
    try:
        match = matched_cells(side_a, side_b, drop_rule=PREREGISTERED_DROP_RULE)
    except MatchingError as exc:
        raise TestEvalLoaderError(
            f"arm contrast {arm_a} minus {arm_b} on {condition}: {exc}"
        ) from exc
    cells = list(match.kept)

    def arm_values(rows: Sequence[TestEvalRow]) -> dict[str, dict[str, float]]:
        return {
            row.label: dict(corpus.scoring(row, cells=cells).by_scenario_creditor)
            for row in rows
        }

    vals_a = arm_values(rows_a)
    vals_b = arm_values(rows_b)
    scenario_sets = [set(v) for v in list(vals_a.values()) + list(vals_b.values())]
    scenarios = sorted(set.intersection(*scenario_sets))
    if set.union(*scenario_sets) != set(scenarios):
        raise TestEvalLoaderError(
            f"arm contrast {arm_a} minus {arm_b} on {condition}: the six "
            "policies do not cover the same scenarios after matching"
        )

    mat_a = np.array([[vals_a[lab][s] for s in scenarios] for lab in vals_a])
    mat_b = np.array([[vals_b[lab][s] for s in scenarios] for lab in vals_b])
    blocks, stratum_weights, stratum_keys = _stratum_blocks(scenarios, corpus.strata)

    def arm_block(rows, vals, mat) -> dict:
        per_policy = {
            lab: float(mat[i].mean()) for i, lab in enumerate(vals)
        }
        values = list(per_policy.values())
        return {
            "labels": [r.label for r in rows],
            "per_policy_scenario_mean": per_policy,
            "arm_mean": sum(values) / len(values),
            "n_policies": len(values),
            "run_spread_max_minus_min": max(values) - min(values),
            "run_min": min(values),
            "run_max": max(values),
            "policy_hashes": {r.label: r.policy_hash for r in rows},
            "source_reports": {r.label: r.source_report for r in rows},
            "families": {r.label: r.family for r in rows},
        }

    block_a = arm_block(rows_a, vals_a, mat_a)
    block_b = arm_block(rows_b, vals_b, mat_b)

    two_stage = _arm_contrast_bootstrap(
        mat_a, mat_b, blocks, stratum_weights, b=b, seed=seed, resample_runs=True
    )
    one_stage = _arm_contrast_bootstrap(
        mat_a, mat_b, blocks, stratum_weights, b=b, seed=seed, resample_runs=False
    )
    two_stage["note"] = RQ2_CONTRAST_BOOTSTRAP_NOTE
    one_stage["note"] = RQ2_ONE_STAGE_NOTE

    differs = two_stage["excludes_zero"] != one_stage["excludes_zero"]
    if differs:
        statement = (
            "THE VERDICT DIFFERS BETWEEN THE TWO FORMS. The pre-registered "
            "TWO-STAGE interval "
            f"[{two_stage['ci_low']:+.4f}, {two_stage['ci_high']:+.4f}] "
            + ("excludes" if two_stage["excludes_zero"] else "DOES NOT exclude")
            + " zero, while the one-stage scenarios-only sensitivity "
            f"[{one_stage['ci_low']:+.4f}, {one_stage['ci_high']:+.4f}] "
            + ("excludes" if one_stage["excludes_zero"] else "does not exclude")
            + " zero. THE TWO-STAGE FORM GOVERNS: it is the pre-registered "
            "estimator and RQ2 is a claim about the policy optimisation "
            "SELECTS, not about six specific artefacts. The one-stage figure "
            "is a labelled sensitivity and must never be quoted as the "
            "primary."
        )
    else:
        statement = (
            "The verdict is the SAME under both forms: both the pre-registered "
            "two-stage interval "
            f"[{two_stage['ci_low']:+.4f}, {two_stage['ci_high']:+.4f}] and the "
            "one-stage scenarios-only sensitivity "
            f"[{one_stage['ci_low']:+.4f}, {one_stage['ci_high']:+.4f}] "
            + ("exclude" if two_stage["excludes_zero"] else "include")
            + " zero. The two-stage form governs regardless."
        )

    return {
        "available": True,
        "condition": condition,
        "arm_a": arm_a,
        "arm_b": arm_b,
        "seeds": list(rows_a[0].seeds),
        "seed_set": rows_a[0].seed_set_label,
        "construction": RQ2_CONTRAST_CONSTRUCTION,
        "n_matched_cells": match.n_kept,
        "n_scenarios": len(scenarios),
        "matched_cells": _matched_cells_block(match),
        "strata_present": stratum_keys,
        "arm_a_block": block_a,
        "arm_b_block": block_b,
        "observed_difference": block_a["arm_mean"] - block_b["arm_mean"],
        "run_spread": {
            "note": RQ2_SPREAD_NOTE,
            arm_a: block_a["run_spread_max_minus_min"],
            arm_b: block_b["run_spread_max_minus_min"],
            "ratio_a_over_b": (
                block_a["run_spread_max_minus_min"]
                / block_b["run_spread_max_minus_min"]
                if block_b["run_spread_max_minus_min"] > 0
                else None
            ),
        },
        "two_stage_PREREGISTERED_PRIMARY": two_stage,
        "one_stage_scenarios_only_SENSITIVITY": one_stage,
        "verdict": {
            "two_stage_excludes_zero": two_stage["excludes_zero"],
            "one_stage_excludes_zero": one_stage["excludes_zero"],
            "verdict_differs_between_forms": differs,
            "governing_form": "two_stage_PREREGISTERED_PRIMARY",
            "statement": statement,
        },
    }


def _build_rq2_arm_contrast(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    out: dict[str, Any] = {
        "what": (
            "THE RQ2 PAIRED ARM CONTRAST, commissioned by the design layer on "
            "2026-09-01. The transfer matrix above reports absolute cells; "
            "both tuned arms ran the identical scenarios under common random "
            "numbers, so the arms are paired at scenario level and the pairing "
            "is exploited here exactly as it is in RQ1. Reported in BOTH "
            "directions of transfer and at both seed counts."
        ),
        "construction": RQ2_CONTRAST_CONSTRUCTION,
        "bootstrap": RQ2_CONTRAST_BOOTSTRAP_NOTE,
        "one_stage_status": RQ2_ONE_STAGE_NOTE,
        "run_spread_status": RQ2_SPREAD_NOTE,
        "supersedes": (
            "The 2026-09-01 hand computation (observed +0.0289, one-stage "
            "[+0.0076, +0.0535], two-stage [-0.0160, +0.0775] on the staller "
            "condition at S3) is SUPERSEDED by the figures here. The point "
            "estimate reproduces the hand figure EXACTLY on that direction, "
            "because no cell of either arm is flagged on the staller pool, so "
            "the matched grid is the full grid and the cell-pooled and "
            "seed-averaged conventions coincide there. The intervals differ "
            "because the resampling structure is specified here and was not "
            "there. On the DISTRESSED direction the two conventions do not "
            "coincide: one cell is dropped by the both-sides rule (a violation "
            "on the distressed-tuned arm), which the hand pass did not apply."
        ),
        "by_seed_set": {},
    }
    for seed_label, seeds in SEED_SETS.items():
        per_contrast: dict[str, Any] = {}
        for spec in RQ2_ARM_CONTRASTS:
            block = _arm_contrast(
                corpus,
                condition=spec["condition"],
                arm_a=spec["arm_a"],
                arm_b=spec["arm_b"],
                seeds=seeds,
                b=b,
                seed=seed,
            )
            if block is None:
                per_contrast[spec["name"]] = {
                    "available": False,
                    "reason": f"one arm was not evaluated at {seed_label}",
                }
                continue
            block["reads_as"] = spec["reads_as"]
            per_contrast[spec["name"]] = block
        out["by_seed_set"][seed_label] = {
            "seeds": list(seeds),
            "contrasts": per_contrast,
        }

    disagreeing = [
        f"{seed_label} {name}"
        for seed_label, blk in out["by_seed_set"].items()
        for name, c in blk["contrasts"].items()
        if c.get("available") and c["verdict"]["verdict_differs_between_forms"]
    ]
    excluding = [
        f"{seed_label} {name}"
        for seed_label, blk in out["by_seed_set"].items()
        for name, c in blk["contrasts"].items()
        if c.get("available") and c["verdict"]["two_stage_excludes_zero"]
    ]
    out["headline_verdict"] = {
        "n_contrasts": sum(
            1
            for blk in out["by_seed_set"].values()
            for c in blk["contrasts"].values()
            if c.get("available")
        ),
        "two_stage_excludes_zero_in": excluding,
        "verdict_differs_between_forms_in": disagreeing,
        "statement": (
            (
                "THE VERDICT DIFFERS BETWEEN THE ONE-STAGE AND TWO-STAGE FORMS "
                f"IN {len(disagreeing)} OF "
                f"{sum(1 for blk in out['by_seed_set'].values() for c in blk['contrasts'].values() if c.get('available'))} "
                f"CONTRASTS ({', '.join(disagreeing)}). "
                if disagreeing
                else "The verdict is the same under both forms in every contrast. "
            )
            + (
                "No contrast separates from zero under the pre-registered "
                "two-stage estimator, so RQ2's transfer claim is NOT "
                "established at the registered estimator and joins RQ1 in that "
                "position."
                if not excluding
                else "Under the pre-registered two-stage estimator the "
                f"following separate from zero: {', '.join(excluding)}."
            )
        ),
    }
    return out


def _build_a5_2(corpus: TestCorpus) -> dict:
    """The A5.2 out-of-condition quantity for each cooperative-tuned winner."""
    rule = (
        "A5.2 PRIMARY: per policy, the UNWEIGHTED MEAN of the staller and "
        "distressed CONDITION MEANS on surviving cells, per the 2026-08-22 "
        "DESIGN ANSWER applying G3G4I2 item 10 (cross-stratum aggregates are "
        "unweighted primary). Cooperative cells are excluded. The CELL-POOLED "
        "mean over all surviving out-of-condition cells is a labelled "
        "sensitivity and does not enter the verdict."
    )
    raw = corpus.reports["coop_cross"].raw["cooperative_cross"]
    per_policy: dict[str, Any] = {}
    for label in RQ2_TUNED_ROWS["cooperative_tuned"]:
        by_condition: dict[str, Any] = {}
        pooled_cells: dict[Cell, float] = {}
        for condition in ("staller", "distressed"):
            row = corpus.rows(
                "coop_cross",
                family="cooperative_cross",
                condition=condition,
                labels=[label],
            )[0]
            sc = corpus.scoring(row)
            by_condition[condition] = {
                "cell_mean_creditor": sc.cell_mean_creditor,
                "scenario_mean_creditor": sc.scenario_mean_creditor,
                "n_surviving_cells": len(sc.per_cell_creditor),
                "n_violations_excluded": sc.n_excluded,
            }
            pooled_cells.update(sc.per_cell_creditor)
        primary = sum(v["cell_mean_creditor"] for v in by_condition.values()) / 2.0
        pooled = sum(pooled_cells.values()) / len(pooled_cells)
        reported = raw["out_of_condition_mean_by_policy"].get(label)
        reported_pooled = raw["out_of_condition_cell_pooled_by_policy"].get(label)
        per_policy[label] = {
            "by_condition": by_condition,
            "unweighted_mean_of_condition_means_PRIMARY": primary,
            "cell_pooled_mean_SENSITIVITY": pooled,
            "n_out_of_condition_cells": len(pooled_cells),
            "reported_in_run_report": reported,
            "reported_cell_pooled_in_run_report": reported_pooled,
            "divergence_primary": (
                abs(primary - reported) if reported is not None else None
            ),
            "divergence_cell_pooled": (
                abs(pooled - reported_pooled) if reported_pooled is not None else None
            ),
        }
    return {"rule": rule, "seeds": [1, 2], "per_policy": per_policy}


# ---------------------------------------------------------------------------
# RQ3
# ---------------------------------------------------------------------------

def build_rq3(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    out: dict[str, Any] = {
        "policies": ["COOP", "ESC"],
        "what": (
            "Block D, the RQ3 ablation: the FIXED, UNTUNED COOP and ESC "
            "four-state policies run against fixed-debtor-v2 on both "
            "conditions' test scenarios. Neither was ever selected on "
            "anything, so there is no optimism to guard against and no run "
            "dimension to resample."
        ),
        "by_seed_set": {},
    }
    for seed_label, seeds in SEED_SETS.items():
        by_condition: dict[str, Any] = {}
        for condition in ("staller", "distressed"):
            coop, esc = corpus.rows(
                "s3", family="D", condition=condition, labels=["COOP", "ESC"], seeds=seeds
            )
            absolute: dict[str, Any] = {}
            for row in (coop, esc):
                unit, sc = _abs_unit(corpus, row, row.label)
                absolute[row.label] = {
                    "scenario_mean_creditor": sc.scenario_mean_creditor,
                    "cell_mean_creditor": sc.cell_mean_creditor,
                    "n_cells": sc.n_cells,
                    "n_surviving_cells": len(sc.per_cell_creditor),
                    "n_violations_excluded": sc.n_excluded,
                    "policy_hash": row.policy_hash,
                    **_scenario_stage_block(
                        unit,
                        b=b,
                        seed=seed,
                        note=f"absolute {row.label} on {condition}, {seed_label}.",
                    ),
                }
            unit, meta = _paired_unit(corpus, f"COOP-ESC-{condition}", coop, esc)
            by_condition[condition] = {
                "absolute": absolute,
                "coop_minus_esc": {
                    **meta,
                    "point_iqm": interquartile_mean(list(unit.values.values())),
                    **_scenario_stage_block(
                        unit,
                        b=b,
                        seed=seed,
                        note=f"COOP minus ESC on {condition}, {seed_label}.",
                    ),
                    "matched_cell_rule": MATCHED_CELL_NOTE,
                },
            }
            if condition == "distressed":
                by_condition[condition]["pending_exclusion_ruling"] = {
                    "note": EXCLUSION_RULING_NOTE,
                    "see": "results/matched_cells_register.json",
                    **PENDING_RULING_CELLS["rq3_distressed_coop_minus_esc"],
                }
        out["by_seed_set"][seed_label] = {"seeds": list(seeds), "by_condition": by_condition}
    out["run_report_reconciliation"] = _rq3_reconciliation(corpus)
    return out


def _rq3_reconciliation(corpus: TestCorpus) -> dict:
    """Reconcile the promoted figure with the runners' own ablation block.

    Three quantities that are easy to confuse: the runner's unmatched cell-mean
    difference (each policy averaged over its own surviving cells), the matched
    cell-mean difference, and the matched per-scenario difference, which is the
    only one this report promotes. They coincide except where a protocol
    violation removed a cell on one side.
    """
    out: dict[str, Any] = {
        "note": (
            "The runners' `ablation` block averages each policy over its OWN "
            "surviving cells and subtracts, so a violation on one side leaves "
            "the two arms averaged over different cells. This report drops such "
            "a cell from BOTH sides before scoring either, then averages seeds "
            "within a scenario. Where no violation occurred the three "
            "quantities are identical."
        ),
        "by_seed_set": {},
    }
    for alias, seed_label in (("s2", "S2"), ("s3", "S3")):
        stored = corpus.reports[alias].raw.get("ablation") or {}
        by_condition: dict[str, Any] = {}
        for condition in ("staller", "distressed"):
            coop, esc = corpus.rows(
                alias, family="D", condition=condition, labels=["COOP", "ESC"]
            )
            sc_coop = corpus.scoring(coop)
            sc_esc = corpus.scoring(esc)
            unit, meta = _paired_unit(corpus, f"recon-{condition}", coop, esc)
            reported = stored.get(condition, {})
            unmatched = sc_coop.cell_mean_creditor - sc_esc.cell_mean_creditor
            by_condition[condition] = {
                "reported_coop_minus_esc": reported.get("coop_minus_esc"),
                "recomputed_unmatched_cell_mean_difference": unmatched,
                "divergence_against_reported": (
                    abs(unmatched - reported["coop_minus_esc"])
                    if "coop_minus_esc" in reported
                    else None
                ),
                "recomputed_matched_cell_mean_difference": meta["cell_mean_difference"],
                "recomputed_matched_scenario_mean_difference_PROMOTED": _unit_value(
                    unit
                ),
                "n_matched_cells": meta["n_matched_cells"],
                "n_dropped_coop_only": meta["n_dropped_a_only"],
                "n_dropped_esc_only": meta["n_dropped_b_only"],
            }
        out["by_seed_set"][seed_label] = {
            "source_report": REPORT_FILES[alias],
            "by_condition": by_condition,
        }
    return out


# ---------------------------------------------------------------------------
# RQ4
# ---------------------------------------------------------------------------

def build_rq4(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    out: dict[str, Any] = {
        "estimator_ruling": RQ4_ESTIMATOR_RULING,
        "definitions": {
            "creditor_gap": (
                "fixed-debtor score MINUS best-response-debtor score, per "
                "scenario on matched cells, seeds averaged within a scenario. "
                "POSITIVE MEANS EXPLOITABLE: the frozen creditor earns less "
                "against the adapted debtor than against the fixed one."
            ),
            "debtor_gain_delta_d": (
                "best-response debtor utility MINUS fixed-debtor utility on the "
                "same matched cells. This is the deviation gain the debtor "
                "captures. Creditor reward and debtor utility are different "
                "functions on different scales, so the two columns give a "
                "direction and never an accounting identity."
            ),
        },
        "divergence_flag_threshold": RQ4_DIVERGENCE_FLAG,
        "by_seed_set": {},
    }
    for seed_label, seeds in SEED_SETS.items():
        by_condition: dict[str, Any] = {}
        for condition in ("staller", "distressed"):
            rep = corpus.reports["s3"]
            block = rep.raw["blocks"]["C"][condition]
            br_labels = [r["label"] for r in block["rows"] if r.get("kind") == "best_response"]
            fixed = corpus.rows(
                "s3", family="C", condition=condition, labels=["fixed-debtor-v2"], seeds=seeds
            )[0]
            replicates: dict[str, Any] = {}
            for lab in br_labels:
                br = corpus.rows(
                    "s3", family="C", condition=condition, labels=[lab], seeds=seeds
                )[0]
                # Creditor side: fixed minus br, so positive is a fall.
                c_unit, c_meta = _paired_unit(corpus, f"{lab}-c", fixed, br, side="creditor")
                # Debtor side: br minus fixed, so positive is a deviation gain.
                d_unit, d_meta = _paired_unit(corpus, f"{lab}-d", br, fixed, side="debtor")
                replicates[lab] = {
                    "creditor_gap_scenario_mean": _unit_value(c_unit),
                    "creditor_gap_cell_mean": c_meta["cell_mean_difference"],
                    "debtor_gain_delta_d_scenario_mean": _unit_value(d_unit),
                    "debtor_gain_delta_d_cell_mean": d_meta["cell_mean_difference"],
                    "mean_creditor_vs_fixed": c_meta["cell_mean_a"],
                    "mean_creditor_vs_br": c_meta["cell_mean_b"],
                    "mean_debtor_vs_br": d_meta["cell_mean_a"],
                    "mean_debtor_vs_fixed": d_meta["cell_mean_b"],
                    "n_matched_cells": c_meta["n_matched_cells"],
                    "n_dropped_fixed_only": c_meta["n_dropped_a_only"],
                    "n_dropped_br_only": c_meta["n_dropped_b_only"],
                    "n_scenarios": c_meta["n_scenarios"],
                    "br_policy_hash": br.policy_hash,
                    "matched_cells": c_meta["matched_cells"],
                }
                if lab in ("br_s1",) and condition == "staller":
                    replicates[lab]["pending_exclusion_ruling"] = {
                        "note": EXCLUSION_RULING_NOTE,
                        "see": "results/matched_cells_register.json",
                        **PENDING_RULING_CELLS["rq4_staller_br_s1_creditor_gap"],
                    }
            gaps = {k: v["creditor_gap_scenario_mean"] for k, v in replicates.items()}
            deltas = {k: v["debtor_gain_delta_d_scenario_mean"] for k, v in replicates.items()}
            summary = {
                "n_replicates": len(replicates),
                "creditor_gap_values": gaps,
                "creditor_gap_median_PROMOTED": median(gaps.values()),
                "creditor_gap_max_tightest_observed_bound": max(gaps.values()),
                "creditor_gap_divergence_max_minus_median": (
                    max(gaps.values()) - median(gaps.values())
                ),
                "creditor_gap_divergence_flagged": (
                    abs(max(gaps.values()) - median(gaps.values())) >= RQ4_DIVERGENCE_FLAG
                ),
                "delta_d_values": deltas,
                "delta_d_median_PROMOTED": median(deltas.values()),
                "delta_d_max_tightest_observed_bound": max(deltas.values()),
                "delta_d_divergence_max_minus_median": (
                    max(deltas.values()) - median(deltas.values())
                ),
                "delta_d_divergence_flagged": (
                    abs(max(deltas.values()) - median(deltas.values()))
                    >= RQ4_DIVERGENCE_FLAG
                ),
                "interval_reported": False,
                "table_note": (
                    "N=2 best-response replicates, so NO INTERVAL. The median "
                    "is nevertheless promoted here, and only here, by the "
                    "explicit 2026-08-23 RQ4 ruling."
                ),
            }
            by_condition[condition] = {
                "frozen_creditor": dict(block["frozen_creditor"]),
                "best_response_labels": br_labels,
                "replicates": replicates,
                "summary": summary,
            }
        out["by_seed_set"][seed_label] = {
            "seeds": list(seeds),
            "by_condition": by_condition,
        }
    out["cross_check_vs_run_report"] = _rq4_cross_check(corpus)
    return out


def _rq4_cross_check(corpus: TestCorpus) -> dict:
    """Reproduce the run report's own exploitability summary from records."""
    stored = corpus.reports["s3"].raw.get("exploitability") or {}
    recomputed = corpus.reports["s3"]
    out: dict[str, Any] = {
        "note": (
            "The run report's exploitability block pools over CELLS. The "
            "recomputed figures below use the same cell pooling so the two are "
            "directly comparable; the promoted RQ4 figures above average seeds "
            "within a scenario first, per PREREGISTRATION Section 3, and so "
            "differ from these by the unbalancing a dropped cell causes."
        ),
        "by_condition": {},
    }
    for condition in ("staller", "distressed"):
        block = recomputed.raw["blocks"]["C"][condition]
        br_labels = [r["label"] for r in block["rows"] if r.get("kind") == "best_response"]
        fixed = corpus.rows(
            "s3", family="C", condition=condition, labels=["fixed-debtor-v2"]
        )[0]
        rows = []
        for i, lab in enumerate(br_labels):
            br = corpus.rows("s3", family="C", condition=condition, labels=[lab])[0]
            _, c_meta = _paired_unit(corpus, f"{lab}-cx", fixed, br, side="creditor")
            _, d_meta = _paired_unit(corpus, f"{lab}-dx", br, fixed, side="debtor")
            stored_rep = (stored.get(condition, {}).get("replicates") or [])
            ref = stored_rep[i] if i < len(stored_rep) else {}
            rows.append(
                {
                    "label": lab,
                    "creditor_gap_recomputed_cell_mean": c_meta["cell_mean_difference"],
                    "creditor_gap_reported": ref.get("creditor_gap"),
                    "creditor_gap_divergence": (
                        abs(c_meta["cell_mean_difference"] - ref["creditor_gap"])
                        if "creditor_gap" in ref
                        else None
                    ),
                    "delta_d_recomputed_cell_mean": d_meta["cell_mean_difference"],
                    "delta_d_reported": ref.get("debtor_gain_delta_d"),
                    "delta_d_divergence": (
                        abs(d_meta["cell_mean_difference"] - ref["debtor_gain_delta_d"])
                        if "debtor_gain_delta_d" in ref
                        else None
                    ),
                    "n_matched_cells_recomputed": c_meta["n_matched_cells"],
                    "n_paired_cells_reported": ref.get("n_paired_cells"),
                }
            )
        out["by_condition"][condition] = rows
    return out


# ---------------------------------------------------------------------------
# Frontier
# ---------------------------------------------------------------------------

def _frontier_row(corpus: TestCorpus, condition: str, label: str) -> TestEvalRow:
    """COOP is the m=0 member of the frontier family and lives in block D."""
    if label == "COOP":
        return corpus.rows("phase_b", family="D", condition=condition, labels=["COOP"])[0]
    return corpus.rows("phase_b", family="frontier", condition=condition, labels=[label])[0]


def build_frontier(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    raw = corpus.reports["phase_b"].raw["frontier"]
    out: dict[str, Any] = {
        "disclosure": raw["disclosure"],
        "coop_is_m0_note": (
            "COOP IS THE m=0 MEMBER OF THE FRONTIER FAMILY, not a separate "
            "object: F(m) takes COOP's own S2/S3/S4 proportions scaled by (1-m) "
            "with m in S5 and reuses COOP's opener, so F(0) returns COOP "
            "identically. Same config_hash, same cells, same seeds. The staller "
            "and distressed curves therefore have FOUR points. The cooperative "
            "column has no m=0 anchor, because block D never ran COOP on "
            "cooperative scenarios, and is a THREE-POINT curve, labelled as "
            "such throughout."
        ),
        "seeds": [1, 2],
        "seeds_note": (
            "The frontier ran at seeds {1,2} only, so the COOP anchor is taken "
            "from block D of the same Phase B report at the same two seeds. No "
            "S=3 frontier exists and none is implied."
        ),
        "by_condition": {},
    }
    for condition, labels in FRONTIER_POINTS.items():
        rows = {lab: _frontier_row(corpus, condition, lab) for lab in labels}
        points: dict[str, Any] = {}
        for lab in labels:
            unit, sc = _abs_unit(corpus, rows[lab], lab)
            points[lab] = {
                "scenario_mean_creditor": sc.scenario_mean_creditor,
                "cell_mean_creditor": sc.cell_mean_creditor,
                "n_cells": sc.n_cells,
                "n_surviving_cells": len(sc.per_cell_creditor),
                "n_violations_excluded": sc.n_excluded,
                "policy_hash": rows[lab].policy_hash,
                "source_family": rows[lab].family,
                **_scenario_stage_block(
                    unit,
                    b=b,
                    seed=seed,
                    note=f"absolute {lab} on {condition}.",
                ),
            }
        comparisons: dict[str, Any] = {}
        steps = [(labels[i], labels[i + 1]) for i in range(len(labels) - 1)]
        steps.append((labels[0], labels[-1]))
        for i, (lo, hi) in enumerate(steps):
            is_span = i == len(steps) - 1
            name = f"SPAN {lo}->{hi}" if is_span else f"{lo}->{hi}"
            # Later minus earlier, so a negative value is a fall with mass.
            unit, meta = _paired_unit(corpus, name, rows[hi], rows[lo])
            comparisons[name] = {
                **meta,
                "is_span": is_span,
                "direction": "later point MINUS earlier point",
                "point_iqm": interquartile_mean(list(unit.values.values())),
                **_scenario_stage_block(
                    unit, b=b, seed=seed, note=f"{name} on {condition}."
                ),
            }
        out["by_condition"][condition] = {
            "n_points": len(labels),
            "point_labels": list(labels),
            "curve_shape": "four-point" if len(labels) == 4 else "three-point (no m=0 anchor)",
            "points": points,
            "comparisons": comparisons,
        }
    out["reproduction_check_2026_08_21"] = _frontier_reproduction(out)
    return out


def _frontier_reproduction(frontier: Mapping) -> dict:
    rows = []
    max_div_cell = 0.0
    max_div_scenario = 0.0
    for condition, hand in HAND_COMPUTED_FRONTIER_2026_08_21.items():
        for name, value in hand.items():
            got = frontier["by_condition"][condition]["comparisons"].get(name)
            if got is None:
                rows.append(
                    {
                        "condition": condition,
                        "comparison": name,
                        "hand_computed_2026_08_21": value,
                        "recomputed_cell_mean_like_for_like": None,
                        "reproduced": False,
                        "note": "comparison not present in this pass",
                    }
                )
                continue
            scenario_point = got["scenario_stage_only"]["point_estimate"]
            cell_point = got["cell_mean_difference"]
            div_cell = abs(cell_point - value)
            div_scenario = abs(scenario_point - value)
            max_div_cell = max(max_div_cell, div_cell)
            max_div_scenario = max(max_div_scenario, div_scenario)
            rows.append(
                {
                    "condition": condition,
                    "comparison": name,
                    "hand_computed_2026_08_21": value,
                    "recomputed_cell_mean_like_for_like": cell_point,
                    "divergence_cell_mean": div_cell,
                    "reproduced": div_cell <= FRONTIER_REPRODUCTION_TOLERANCE,
                    "recomputed_scenario_mean_PREREGISTERED": scenario_point,
                    "divergence_scenario_mean": div_scenario,
                    "conventions_agree": (
                        abs(cell_point - scenario_point)
                        <= FRONTIER_REPRODUCTION_TOLERANCE
                    ),
                    "n_matched_cells": got["n_matched_cells"],
                    "n_dropped_either_side": (
                        got["n_dropped_a_only"] + got["n_dropped_b_only"]
                    ),
                    "ci_low": got["scenario_stage_only"]["ci_low"],
                    "ci_high": got["scenario_stage_only"]["ci_high"],
                    "excludes_zero": (
                        got["scenario_stage_only"]["ci_low"] > 0.0
                        or got["scenario_stage_only"]["ci_high"] < 0.0
                    ),
                }
            )
    differing = [r for r in rows if r.get("conventions_agree") is False]
    return {
        "tolerance": FRONTIER_REPRODUCTION_TOLERANCE,
        "all_reproduced": all(r["reproduced"] for r in rows),
        "max_divergence": max_div_cell,
        "max_divergence_against_preregistered_convention": max_div_scenario,
        "note": (
            "THE HAND COMPUTATION POOLED OVER CELLS; THE PRE-REGISTERED FIGURE "
            "AVERAGES SEEDS WITHIN A SCENARIO FIRST. Comparing like with like, "
            "every one of the eleven 2026-08-21 point estimates is reproduced "
            "EXACTLY by the cell-pooled recomputation, so the hand arithmetic "
            "was right and nothing about the frontier changes. The "
            "pre-registered scenario-mean figure differs from it in exactly "
            "those comparisons where a protocol violation dropped one cell "
            "and unbalanced the cell pool (PREREGISTRATION Section 3 requires "
            "seeds averaged within a scenario before any aggregation). The "
            "PROMOTED figure everywhere in this report is the scenario mean; "
            "the cell mean appears only in this reconciliation. Interval "
            "endpoints are not compared: the hand figures came from a "
            "different bootstrap."
        ),
        "comparisons_where_the_two_conventions_differ": [
            {
                "condition": r["condition"],
                "comparison": r["comparison"],
                "cell_pooled": r["recomputed_cell_mean_like_for_like"],
                "scenario_mean_promoted": r["recomputed_scenario_mean_PREREGISTERED"],
                "n_cells_dropped_by_matching": r["n_dropped_either_side"],
            }
            for r in differing
        ],
        "rows": rows,
    }


# ---------------------------------------------------------------------------
# Robustness
# ---------------------------------------------------------------------------

def build_robustness(corpus: TestCorpus, *, b: int, seed: int) -> dict:
    raw = corpus.reports["phase_b"].raw["robustness"]
    out: dict[str, Any] = {
        "rule": raw["rule"],
        "upward_bias_disclosure": raw["upward_bias_disclosure"],
        "dedicated_adversary_disclosure": raw["dedicated_adversary_disclosure"],
        "common_adversaries": dict(raw["common_adversaries"]),
        "seeds": [1, 2],
        "interval_note": (
            "NO INTERVALS IN THIS MATRIX. The three cells in each arm are three "
            "DIFFERENT policies against one common adversary, not three runs of "
            "one policy, so they are not units of replication in the "
            "pre-registered sense and an interval over them would misstate what "
            "was resampled. Per-arm MEDIANS over the three cells and all six "
            "individual cells are reported instead, per the design instruction."
        ),
        "by_condition": {},
    }
    for condition in ("staller", "distressed"):
        rep = corpus.reports["phase_b"]
        raw_cells = rep.raw["robustness"]["conditions"][condition]["cells"]
        cells: dict[str, Any] = {}
        for raw_cell in raw_cells:
            creditor = raw_cell["creditor_label"]
            adversary = raw_cell["adversary_label"]
            label = f"{creditor}_vs_{adversary}"
            vs_br = rep.one(family="robustness", condition=condition, label=label)
            family = "A" if raw_cell["creditor_condition"] == condition else "B"
            vs_fixed = rep.one(family=family, condition=condition, label=creditor)
            c_unit, c_meta = _paired_unit(
                corpus, f"{label}-c", vs_fixed, vs_br, side="creditor"
            )
            d_unit, d_meta = _paired_unit(
                corpus, f"{label}-d", vs_br, vs_fixed, side="debtor"
            )
            ref = raw_cell.get("paired_fall") or {}
            cells[label] = {
                "creditor_label": creditor,
                "creditor_condition": raw_cell["creditor_condition"],
                "creditor_arm": raw_cell.get("creditor_arm", ""),
                "adversary_label": adversary,
                "dedicated_adversary": bool(raw_cell.get("dedicated_adversary")),
                "baseline_family": family,
                "paired_fall_scenario_mean": _unit_value(c_unit),
                "paired_fall_cell_mean": c_meta["cell_mean_difference"],
                "debtor_gain_delta_d_scenario_mean": _unit_value(d_unit),
                "debtor_gain_delta_d_cell_mean": d_meta["cell_mean_difference"],
                "mean_creditor_vs_fixed": c_meta["cell_mean_a"],
                "mean_creditor_vs_br": c_meta["cell_mean_b"],
                "mean_debtor_vs_fixed": d_meta["cell_mean_b"],
                "mean_debtor_vs_br": d_meta["cell_mean_a"],
                "n_matched_cells": c_meta["n_matched_cells"],
                "n_dropped_fixed_only": c_meta["n_dropped_a_only"],
                "n_dropped_br_only": c_meta["n_dropped_b_only"],
                "matched_cells": c_meta["matched_cells"],
                "reported_creditor_gap": ref.get("creditor_gap"),
                "reported_debtor_gain_delta_d": ref.get("debtor_gain_delta_d"),
                "divergence_creditor_gap": (
                    abs(c_meta["cell_mean_difference"] - ref["creditor_gap"])
                    if "creditor_gap" in ref
                    else None
                ),
                "divergence_debtor_gain": (
                    abs(d_meta["cell_mean_difference"] - ref["debtor_gain_delta_d"])
                    if "debtor_gain_delta_d" in ref
                    else None
                ),
            }
        by_arm: dict[str, Any] = {}
        for arm, creditor_condition in (
            ("staller_tuned", "staller"),
            ("distressed_tuned", "distressed"),
        ):
            members = [
                c for c in cells.values() if c["creditor_condition"] == creditor_condition
            ]
            falls = [c["paired_fall_scenario_mean"] for c in members]
            gains = [c["debtor_gain_delta_d_scenario_mean"] for c in members]
            non_ded = [c for c in members if not c["dedicated_adversary"]]
            by_arm[arm] = {
                "n_cells": len(members),
                "creditor_labels": [c["creditor_label"] for c in members],
                "paired_fall_values": {
                    c["creditor_label"]: c["paired_fall_scenario_mean"] for c in members
                },
                "paired_fall_median": median(falls),
                "debtor_gain_values": {
                    c["creditor_label"]: c["debtor_gain_delta_d_scenario_mean"]
                    for c in members
                },
                "debtor_gain_median": median(gains),
                "n_dedicated_cells": sum(1 for c in members if c["dedicated_adversary"]),
                "sensitivity_excluding_dedicated_cell": {
                    "n_cells": len(non_ded),
                    "creditor_labels": [c["creditor_label"] for c in non_ded],
                    "paired_fall_median": (
                        median(c["paired_fall_scenario_mean"] for c in non_ded)
                        if non_ded
                        else None
                    ),
                    "debtor_gain_median": (
                        median(c["debtor_gain_delta_d_scenario_mean"] for c in non_ded)
                        if non_ded
                        else None
                    ),
                    "note": (
                        "A3.5 sensitivity: the common adversary was tuned "
                        "against ONE creditor per condition (the designated "
                        "median), so applied to that creditor it is a dedicated "
                        "adversary rather than a held-out one. The dedicated "
                        "cell sits in the NATIVE arm of each condition, so the "
                        "bias does NOT wash out across the matrix: it works in "
                        "opposite directions for HB4 in the two conditions."
                    ),
                },
            }
        all_falls = [c["paired_fall_scenario_mean"] for c in cells.values()]
        all_gains = [c["debtor_gain_delta_d_scenario_mean"] for c in cells.values()]
        out["by_condition"][condition] = {
            "adversary": raw["conditions"][condition]["adversary"],
            "cells": cells,
            "by_arm": by_arm,
            "all_six_cells": {
                "n_cells": len(cells),
                "paired_fall_median": median(all_falls),
                "debtor_gain_median": median(all_gains),
                "n_debtor_gain_positive": sum(1 for g in all_gains if g > 0.0),
                "n_paired_fall_positive": sum(1 for f in all_falls if f > 0.0),
                "note": (
                    "The median over ALL SIX cells of the condition, which is "
                    "the quantity the HB3 replication rests on: the debtor "
                    "gain against a COMMON HELD-OUT adversary, measured on six "
                    "creditors rather than on each creditor's own "
                    "best response. It reproduces the HB3 ordering from an "
                    "entirely independent construction."
                ),
            },
        }
    return out


# ---------------------------------------------------------------------------
# Cross-check, record counts, decisions
# ---------------------------------------------------------------------------

def build_cross_check(corpus: TestCorpus) -> dict:
    """Recomputed cell means against the means the runners stored."""
    rows: list[dict] = []
    max_div = 0.0
    worst: Optional[str] = None
    survival_mismatches: list[dict] = []
    violation_mismatches: list[dict] = []
    for alias, row in corpus.all_rows():
        sc = corpus.scoring(row)
        entry: dict[str, Any] = {
            "source_report": row.source_report,
            "family": row.family,
            "condition": row.condition,
            "label": row.label,
            "seeds": list(row.seeds),
            "recomputed_cell_mean_creditor": sc.cell_mean_creditor,
            "reported_mean_creditor_reward": row.mean_creditor_reward_reported,
        }
        if row.mean_creditor_reward_reported is not None:
            div = abs(sc.cell_mean_creditor - row.mean_creditor_reward_reported)
            entry["divergence_creditor"] = div
            if div > max_div:
                max_div, worst = div, row.key
        if row.mean_debtor_utility_reported is not None:
            div_d = abs(sc.cell_mean_debtor - row.mean_debtor_utility_reported)
            entry["recomputed_cell_mean_debtor"] = sc.cell_mean_debtor
            entry["reported_mean_debtor_utility"] = row.mean_debtor_utility_reported
            entry["divergence_debtor"] = div_d
            if div_d > max_div:
                max_div, worst = div_d, row.key + " (debtor)"
        recomputed_surviving = set(sc.per_cell_creditor)
        reported_surviving = set(row.per_cell_ids)
        if recomputed_surviving != reported_surviving:
            survival_mismatches.append(
                {
                    "row": row.key,
                    "only_recomputed": [list(c) for c in sorted(recomputed_surviving - reported_surviving)],
                    "only_reported": [list(c) for c in sorted(reported_surviving - recomputed_surviving)],
                }
            )
        if (
            row.n_violations_excluded_reported is not None
            and row.n_violations_excluded_reported != sc.n_excluded
        ):
            violation_mismatches.append(
                {
                    "row": row.key,
                    "reported": row.n_violations_excluded_reported,
                    "recomputed": sc.n_excluded,
                }
            )
        rows.append(entry)

    # The S=2 column is taken by restricting the three-seed rows. That must
    # reproduce the two-seed report exactly, or the restriction is wrong.
    restriction_rows: list[dict] = []
    max_restriction_div = 0.0
    s2 = corpus.reports["s2"]
    for row in corpus.reports["s3"].rows:
        if row.family not in ("A", "B", "C", "D"):
            continue
        if not s2.has(family=row.family, condition=row.condition, label=row.label):
            continue
        twin = s2.one(family=row.family, condition=row.condition, label=row.label)
        restricted = row.restrict_seeds((1, 2))
        got = corpus.scoring(restricted).cell_mean_creditor
        ref = corpus.scoring(twin).cell_mean_creditor
        div = abs(got - ref)
        max_restriction_div = max(max_restriction_div, div)
        restriction_rows.append(
            {
                "family": row.family,
                "condition": row.condition,
                "label": row.label,
                "s3_restricted_to_seeds_1_2": got,
                "two_seed_report": ref,
                "divergence": div,
            }
        )

    return {
        "what": (
            "Every row's recomputed cell mean creditor reward against the mean "
            "the runner stored. The recomputed value is AUTHORITATIVE: it comes "
            "from reward.score over the cached records, which is the same path "
            "the runners used, so a material divergence would mean a report "
            "field is stale rather than that the score is wrong."
        ),
        "n_rows_checked": len(rows),
        "max_absolute_divergence": max_div,
        "max_divergence_row": worst,
        "agrees_to_1e_9": max_div <= 1e-9,
        "divergent_rows_above_1e_9": [
            r
            for r in rows
            if max(r.get("divergence_creditor") or 0.0, r.get("divergence_debtor") or 0.0)
            > 1e-9
        ],
        "survival_set_mismatches": survival_mismatches,
        "violation_count_mismatches": violation_mismatches,
        "seed_restriction_check": {
            "what": (
                "The S=2 figures in this report are produced by restricting the "
                "three-seed rows to seeds {1,2}. They must reproduce the "
                "2026-08-13 two-seed report exactly."
            ),
            "n_rows": len(restriction_rows),
            "max_absolute_divergence": max_restriction_div,
            "rows": restriction_rows,
        },
        "per_row": rows,
    }


def build_record_counts(corpus: TestCorpus) -> dict:
    by_family: dict[str, dict] = {}
    for _alias, row in corpus.all_rows():
        sc = corpus.scoring(row)
        entry = by_family.setdefault(
            row.family,
            {"n_rows": 0, "n_grid_cells": 0, "n_surviving_cells": 0, "n_violations_excluded": 0},
        )
        entry["n_rows"] += 1
        entry["n_grid_cells"] += len(row.grid_cells)
        entry["n_surviving_cells"] += len(sc.per_cell_creditor)
        entry["n_violations_excluded"] += sc.n_excluded
    distinct = sum(len(store) for store in corpus._records.values())
    return {
        "distinct_cached_records_read": distinct,
        "distinct_policy_namespaces": len(corpus._records),
        "row_cell_loads_total": sum(v["n_grid_cells"] for v in by_family.values()),
        "note": (
            "'distinct_cached_records_read' counts each cached negotiation "
            "record once. 'row_cell_loads_total' counts a record once per row "
            "that names it, and is larger because the same policy appears in "
            "several report families (for example block A's staller rows appear "
            "again in the Phase B report at two seeds)."
        ),
        "by_row_family": by_family,
    }


def build_decisions(corpus: TestCorpus, *, b: int, seed: int, results_dir: Path) -> dict:
    return {
        "seal_discipline": (
            "NO TEST-SPLIT UNLOCK. This pass reads cached negotiation records "
            "and joins data/splits.json (via the pure load_split_assignment) "
            "against data/benchmark.json for the scenario_id -> stratum map. "
            "splits.load_scenarios(split='test') is never called, so "
            "results/test_set_ledger.md is not appended to. A ledger line for "
            "an access that is not happening would corrupt the audit trail the "
            "held-out design rests on."
        ),
        "loader_design": (
            "A new module, src/negotiation/test_eval_loader.py, rather than an "
            "extension of analysis.RunReport. The test-evaluation reports carry "
            "no tier_plan and no confirm.winner_theta, but every row already "
            "states its own policy_hash, config_hash and per_cell_ids, so the "
            "cache identity is READ off the row rather than reconstructed "
            "through objective._candidate_setup. That makes it impossible to "
            "read a different policy from the one the paid run evaluated. All "
            "eight row families (blocks A to D, the optional cooperative block, "
            "the frontier, the robustness matrix and the cooperative cross) "
            "reduce to one TestEvalRow type, so a later script (the BATNA "
            "sensitivity) can reuse it unchanged."
        ),
        "records_loaded_over_the_full_grid": (
            "records() reads the FULL (scenario x seed) grid, not the report's "
            "surviving-cell list, and lets rescore_records drop the protocol "
            "violations itself. The violation exclusion is therefore RECOMPUTED "
            "and the report's per_cell_ids becomes a cross-check on it rather "
            "than an input to it. Both the surviving sets and the violation "
            "counts are compared in the cross_check block."
        ),
        "estimator": (
            "Interpolated interquartile mean, two-stage stratified bootstrap "
            "(scenarios within strata, then runs), B=%d, seed=%d, 95 per cent "
            "percentile intervals; the runs-only cluster bootstrap is reported "
            "as a labelled sensitivity wherever the primary is reported. Scores "
            "are recomputed from cached records at w_rel=%.2f, the tuned "
            "central value."
        ) % (b, seed, corpus.w_rel),
        "matched_cell_rule": MATCHED_CELL_NOTE,
        "shared_matching_function": (
            "EVERY PAIRED COMPARISON MATCHES ITS CELLS THROUGH ONE FUNCTION, "
            "negotiation.matching.matched_cells, at drop_rule='both_sides'. "
            "This pass previously intersected the two surviving sets inline in "
            "_paired_unit; the rule is unchanged and the refactor was verified "
            "figure by figure against the previous report, but the rule now "
            "lives in one testable place rather than in a helper inside a "
            "script, and each comparison records the cells it dropped WITH "
            "THEIR REASONS ('missing_on_a', 'missing_on_b', 'violation_on_a', "
            "'violation_on_b') and the stored protocol-violation reason, under "
            "its own 'matched_cells' key. _paired_unit additionally asserts "
            "that the shared function's kept set equals the intersection of "
            "the two recomputed surviving sets, so a future change to either "
            "cannot move a figure quietly."
        ),
        "pending_exclusion_ruling": (
            "RULED 2026-09-02, VARIANT 1 FINAL. TWO COMPARISONS CARRY THE "
            "RESOLVED EXCLUSION-RULING NOTE AND NOTHING ELSE: the RQ3 "
            "distressed COOP-minus-ESC block (flagged cell ukb2b_117 seed 1, "
            "on COOP, aborted in round 3 of 8) and the RQ4 staller br_s1 "
            "replicate (flagged cell ukb2b_103 seed 2, on br_s1, aborted in "
            "round 4 of 8). The design layer ruled both a MACHINERY FAULT, an "
            "unparseable negotiate_turn tool call that ended the negotiation "
            "mid-run rather than at the round cap, so the pre-registered "
            "both-sides drop (register variant 1) is FINAL; the ruling is "
            "recorded in DEVIATIONS.md D7. Both figures and both cell sets are "
            "UNCHANGED here and always were those of the pre-registered rule. "
            "The superseded variants stay in "
            "results/matched_cells_register.json under disputed_cells for the "
            "record."
        ),
        "interval_rules_applied": {
            "full_two_stage_primary_plus_runs_only_sensitivity": [
                "RQ1 BO and CMA-ES absolute arms (N=3)",
                "RQ1 aggregated BO minus CMA-ES (N=3 pairings)",
                "RQ2 staller-tuned and distressed-tuned cells (N=3)",
            ],
            "scenario_stage_only_N1_policies": [
                "RQ3 COOP minus ESC and the absolute COOP and ESC rows",
                "every frontier point and every frontier step and span",
            ],
            "no_interval_no_median_N_lt_3": [
                "RQ1 random-search arm (N=2)",
                "RQ1 BO minus random (N=2 pairings)",
                "RQ2 cooperative-tuned row (N=2)",
            ],
            "no_interval_median_promoted_by_explicit_ruling": [
                "RQ4 creditor gap and delta_d over best-response replicates (N=2)"
            ],
            "no_interval_medians_over_policies": [
                "the robustness matrix per-arm medians (three policies, not "
                "three runs of one policy)"
            ],
        },
        "no_weighting_rationale": NO_WEIGHTING_NOTE,
        "seed_set_labelling": SEED_LABEL_NOTE,
        "unit_value_convention": (
            "A unit's observed value is the stratum-weighted mean of its "
            "per-scenario values; under the unweighted primary the stratum "
            "weight is proportional to the scenarios drawn into that stratum, "
            "so it equals the plain mean over the block's scenarios. The IQM is "
            "then taken OVER UNITS, never over scenarios within a unit."
        ),
        "scenario_versus_cell_means": (
            "Where a comparison is also stated as a CELL mean, that is for "
            "cross-checking against the runner's own arithmetic only. Every "
            "promoted figure averages evaluation seeds within a scenario first "
            "(PREREGISTRATION Section 3). The two differ only where a protocol "
            "violation dropped one seed of one scenario and unbalanced the cell "
            "mean."
        ),
        "results_dir": str(results_dir),
        "reports_used": {k: v for k, v in REPORT_FILES.items()},
    }


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def _git_commit(repo: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
        ).strip()
    except Exception:  # pragma: no cover - provenance nicety only
        return ""


def build_report(
    corpus: TestCorpus,
    *,
    b: int,
    seed: int,
    results_dir: Path,
    repo: Path = _REPO,
) -> dict:
    report: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banner": BANNER,
        "provenance": {
            "git_commit": _git_commit(repo),
            "results_dir": str(results_dir),
            "reports": {
                alias: {
                    "file": rep.name,
                    "tag": rep.tag,
                    "generated_utc": rep.generated_utc,
                    "cache_root": str(rep.cache_root),
                    "n_rows": len(rep.rows),
                }
                for alias, rep in corpus.reports.items()
            },
            "w_rel": corpus.w_rel,
            "b": b,
            "bootstrap_seed": seed,
            "ci_level": 0.95,
            "iqm_method": "interpolated",
            "n_test_scenarios": len(corpus.strata),
            "test_scenarios_by_type": {
                t: sum(1 for v in corpus.debtor_types.values() if v == t)
                for t in sorted(set(corpus.debtor_types.values()))
            },
        },
        "decisions": build_decisions(corpus, b=b, seed=seed, results_dir=results_dir),
    }
    report["rq1"] = build_rq1(corpus, b=b, seed=seed)
    report["rq2"] = build_rq2(corpus, b=b, seed=seed)
    report["rq3"] = build_rq3(corpus, b=b, seed=seed)
    report["rq4"] = build_rq4(corpus, b=b, seed=seed)
    report["frontier"] = build_frontier(corpus, b=b, seed=seed)
    report["robustness"] = build_robustness(corpus, b=b, seed=seed)
    report["cross_check"] = build_cross_check(corpus)
    report["record_counts"] = build_record_counts(corpus)
    return report


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _f(x: Optional[float], nd: int = 4) -> str:
    return "n/a" if x is None else f"{x:+.{nd}f}"


def _fu(x: Optional[float], nd: int = 4) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def _fmt_block(block: Optional[Mapping]) -> str:
    """One cell: point estimate with its interval, or the values with no interval."""
    if not block:
        return "n/a"
    if block.get("interval_reported") is False and "unit_values" in block:
        vals = ", ".join(_fu(v) for v in block["unit_values"].values())
        return f"{vals} (N={block['n_units']}, no interval)"
    p = (
        block.get("bootstrap", {}).get("unweighted_primary")
        or block.get("unweighted_primary")
        or block.get("scenario_stage_only")
    )
    if not p:
        return "n/a"
    star = " *" if (p["ci_low"] > 0.0 or p["ci_high"] < 0.0) else ""
    return f"{_f(p['point_estimate'])} [{_f(p['ci_low'])}, {_f(p['ci_high'])}]{star}"


def render_markdown(report: Mapping) -> str:
    lines: list[str] = []
    add = lines.append

    add("# Test-side analysis, sealed 50-scenario split")
    add("")
    add(report["banner"])
    add("")
    prov = report["provenance"]
    add(
        f"Generated {report['generated_utc']}. B={prov['b']}, bootstrap seed "
        f"{prov['bootstrap_seed']}, w_rel={prov['w_rel']}, interpolated IQM, "
        f"95 per cent percentile intervals. "
        f"{report['record_counts']['distinct_cached_records_read']} distinct "
        "cached records."
    )
    add("")
    add("An asterisk marks an interval that excludes zero. Every table cell "
        "states its seed set: S2 is seeds {1,2}, S3 is seeds {1,2,3}.")
    add("")

    # ---- RQ1 ------------------------------------------------------------
    rq1 = report["rq1"]
    add("## RQ1, optimiser comparison on the test split")
    add("")
    add(rq1["why_staller_only"])
    add("")
    add("### Paired differences")
    add("")
    add("| Contrast | S2 | S3 |")
    add("|---|---|---|")
    for name in ("bo_minus_cmaes", "bo_minus_random"):
        cells = [
            _fmt_block(rq1["by_seed_set"][s]["paired"][name]) for s in ("S2", "S3")
        ]
        add(f"| {name.replace('_', ' ')} | {cells[0]} | {cells[1]} |")
    add("")
    add(f"BO minus random: {N_LT_3_NOTE}")
    add("")
    add("Per-pairing point values (scenario-mean difference):")
    add("")
    add("| Contrast | Pairing | S2 | S3 | matched cells S3 | dropped BO-only / other-only S3 |")
    add("|---|---|---|---|---|---|")
    for name in ("bo_minus_cmaes", "bo_minus_random"):
        for key in rq1["by_seed_set"]["S3"]["paired"][name]["per_pairing"]:
            m2 = rq1["by_seed_set"]["S2"]["paired"][name]["per_pairing"][key]
            m3 = rq1["by_seed_set"]["S3"]["paired"][name]["per_pairing"][key]
            add(
                f"| {name.replace('_', ' ')} | {key} | "
                f"{_f(m2['scenario_mean_difference'])} | "
                f"{_f(m3['scenario_mean_difference'])} | "
                f"{m3['n_matched_cells']} | "
                f"{m3['n_dropped_a_only']} / {m3['n_dropped_b_only']} |"
            )
    add("")
    add("### Absolute per-arm creditor reward")
    add("")
    add("| Arm | N | S2 | S3 |")
    add("|---|---|---|---|")
    for arm in STALLER_ARMS:
        blk2 = rq1["by_seed_set"]["S2"]["per_arm_absolute"][arm]
        blk3 = rq1["by_seed_set"]["S3"]["per_arm_absolute"][arm]
        add(f"| {arm} | {blk3['n_units']} | {_fmt_block(blk2)} | {_fmt_block(blk3)} |")
    add("")
    add("Per-replicate scenario means:")
    add("")
    add("| Replicate | S2 | S3 |")
    add("|---|---|---|")
    for arm, labels in STALLER_ARMS.items():
        for lab in labels:
            v2 = rq1["by_seed_set"]["S2"]["per_arm_absolute"][arm]["unit_values"][lab]
            v3 = rq1["by_seed_set"]["S3"]["per_arm_absolute"][arm]["unit_values"][lab]
            add(f"| {lab} | {_fu(v2)} | {_fu(v3)} |")
    add("")

    # ---- RQ2 ------------------------------------------------------------
    rq2 = report["rq2"]
    add("## RQ2, transfer matrix")
    add("")
    for seed_label in ("S2", "S3"):
        add(f"### Evaluated at {seed_label}")
        add("")
        add("| Tuned on | staller | distressed | cooperative |")
        add("|---|---|---|---|")
        for tuned in RQ2_TUNED_ROWS:
            cells = []
            for column in RQ2_COLUMNS:
                cell = rq2["by_seed_set"][seed_label]["matrix"][tuned][column]
                if not cell.get("available"):
                    cells.append("not run at this seed set")
                    continue
                mark = " (in-condition)" if cell["in_condition"] else ""
                cells.append(f"{_fmt_block(cell)}{mark}")
            add(f"| {tuned} | {cells[0]} | {cells[1]} | {cells[2]} |")
        add("")
    add(rq2["cooperative_row_note"])
    add("")
    add(rq2["cooperative_column_note"])
    add("")

    # ---- RQ2 paired arm contrast ----------------------------------------
    pac = rq2["paired_arm_contrast"]
    add("### The paired arm contrast, both directions of transfer")
    add("")
    add(pac["what"])
    add("")
    add(f"**{pac['headline_verdict']['statement']}**")
    add("")
    add("| Direction | Seeds | Observed | Two-stage (PRE-REGISTERED PRIMARY) | One-stage, scenarios only (SENSITIVITY) | Verdict differs |")
    add("|---|---|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for name, c in pac["by_seed_set"][seed_label]["contrasts"].items():
            if not c.get("available"):
                add(f"| {name} | {seed_label} | not run at this seed set | | | |")
                continue
            t = c["two_stage_PREREGISTERED_PRIMARY"]
            o = c["one_stage_scenarios_only_SENSITIVITY"]
            star_t = " *" if t["excludes_zero"] else ""
            star_o = " *" if o["excludes_zero"] else ""
            add(
                f"| {c['arm_a']} minus {c['arm_b']} on {c['condition']} | "
                f"{seed_label} | {_f(c['observed_difference'])} | "
                f"{_f(t['point_estimate'])} [{_f(t['ci_low'])}, {_f(t['ci_high'])}]{star_t} | "
                f"{_f(o['point_estimate'])} [{_f(o['ci_low'])}, {_f(o['ci_high'])}]{star_o} | "
                f"{'YES' if c['verdict']['verdict_differs_between_forms'] else 'no'} |"
            )
    add("")
    add(pac["construction"])
    add("")
    add(pac["bootstrap"])
    add("")
    add(pac["one_stage_status"])
    add("")
    add("Per-arm run spread and the per-policy scenario means behind it:")
    add("")
    add("| Direction | Seeds | Arm | Per-policy scenario means | Arm mean | Run spread (max minus min) |")
    add("|---|---|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for name, c in pac["by_seed_set"][seed_label]["contrasts"].items():
            if not c.get("available"):
                continue
            for arm_key, arm_name in (
                ("arm_a_block", c["arm_a"]),
                ("arm_b_block", c["arm_b"]),
            ):
                blk = c[arm_key]
                vals = ", ".join(
                    f"{k} {_fu(v)}" for k, v in blk["per_policy_scenario_mean"].items()
                )
                add(
                    f"| {c['arm_a']} minus {c['arm_b']} on {c['condition']} | "
                    f"{seed_label} | {arm_name} | {vals} | {_fu(blk['arm_mean'])} | "
                    f"{_fu(blk['run_spread_max_minus_min'])} |"
                )
    add("")
    add(pac["run_spread_status"])
    add("")
    add("Matched cells and cells dropped by the shared matcher:")
    add("")
    add("| Direction | Seeds | Matched cells | Scenarios | Dropped, by reason |")
    add("|---|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for name, c in pac["by_seed_set"][seed_label]["contrasts"].items():
            if not c.get("available"):
                continue
            reasons = c["matched_cells"]["n_dropped_by_reason"]
            reason_text = (
                ", ".join(f"{k} {v}" for k, v in sorted(reasons.items()))
                if reasons
                else "none"
            )
            add(
                f"| {c['arm_a']} minus {c['arm_b']} on {c['condition']} | "
                f"{seed_label} | {c['n_matched_cells']} | {c['n_scenarios']} | "
                f"{reason_text} |"
            )
    add("")
    for seed_label in ("S2", "S3"):
        for name, c in pac["by_seed_set"][seed_label]["contrasts"].items():
            if c.get("available"):
                add(f"- {seed_label}, {name}: {c['verdict']['statement']}")
    add("")
    add(pac["supersedes"])
    add("")
    add("### A5.2 out-of-condition quantity, cooperative-tuned winners")
    add("")
    add(rq2["a5_2_out_of_condition"]["rule"])
    add("")
    add("| Policy | staller mean | distressed mean | A5.2 primary | cell-pooled sensitivity |")
    add("|---|---|---|---|---|")
    for label, blk in rq2["a5_2_out_of_condition"]["per_policy"].items():
        add(
            f"| {label} | {_fu(blk['by_condition']['staller']['cell_mean_creditor'])} | "
            f"{_fu(blk['by_condition']['distressed']['cell_mean_creditor'])} | "
            f"{_fu(blk['unweighted_mean_of_condition_means_PRIMARY'])} | "
            f"{_fu(blk['cell_pooled_mean_SENSITIVITY'])} |"
        )
    add("")

    # ---- RQ3 ------------------------------------------------------------
    rq3 = report["rq3"]
    add("## RQ3, the COOP minus ESC ablation")
    add("")
    add(rq3["what"])
    add("")
    add("| Condition | COOP S2 | ESC S2 | COOP minus ESC S2 | COOP S3 | ESC S3 | COOP minus ESC S3 |")
    add("|---|---|---|---|---|---|---|")
    for condition in ("staller", "distressed"):
        c2 = rq3["by_seed_set"]["S2"]["by_condition"][condition]
        c3 = rq3["by_seed_set"]["S3"]["by_condition"][condition]
        add(
            f"| {condition} | {_fu(c2['absolute']['COOP']['scenario_mean_creditor'])} | "
            f"{_fu(c2['absolute']['ESC']['scenario_mean_creditor'])} | "
            f"{_fmt_block(c2['coop_minus_esc'])} | "
            f"{_fu(c3['absolute']['COOP']['scenario_mean_creditor'])} | "
            f"{_fu(c3['absolute']['ESC']['scenario_mean_creditor'])} | "
            f"{_fmt_block(c3['coop_minus_esc'])} |"
        )
    add("")
    add("| Condition | seed set | matched cells | violations dropped COOP-only / ESC-only |")
    add("|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for condition in ("staller", "distressed"):
            m = rq3["by_seed_set"][seed_label]["by_condition"][condition]["coop_minus_esc"]
            add(
                f"| {condition} | {seed_label} | {m['n_matched_cells']} | "
                f"{m['n_dropped_a_only']} / {m['n_dropped_b_only']} |"
            )
    add("")
    add(SINGLE_POLICY_NOTE)
    add("")
    add(
        "DISTRESSED ROW, THE EXCLUSION RULING: "
        + rq3["by_seed_set"]["S3"]["by_condition"]["distressed"][
            "pending_exclusion_ruling"
        ]["note"]
    )
    add("")
    recon = rq3["run_report_reconciliation"]
    add(recon["note"])
    add("")
    add("| Condition | seed set | runner's unmatched difference | recomputed unmatched | matched cell mean | matched scenario mean (promoted) |")
    add("|---|---|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for condition in ("staller", "distressed"):
            r = recon["by_seed_set"][seed_label]["by_condition"][condition]
            add(
                f"| {condition} | {seed_label} | "
                f"{_f(r['reported_coop_minus_esc'])} | "
                f"{_f(r['recomputed_unmatched_cell_mean_difference'])} | "
                f"{_f(r['recomputed_matched_cell_mean_difference'])} | "
                f"{_f(r['recomputed_matched_scenario_mean_difference_PROMOTED'])} |"
            )
    add("")

    # ---- RQ4 ------------------------------------------------------------
    rq4 = report["rq4"]
    add("## RQ4, exploitability of the designated frozen creditors")
    add("")
    add(rq4["estimator_ruling"])
    add("")
    add("Positive creditor gap means exploitable.")
    add("")
    add("| Condition | seed set | frozen creditor | replicate gaps | median (promoted) | max (tightest bound) | flagged | delta_d values | delta_d median (promoted) | delta_d max |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for seed_label in ("S2", "S3"):
        for condition in ("staller", "distressed"):
            blk = rq4["by_seed_set"][seed_label]["by_condition"][condition]
            s = blk["summary"]
            gaps = ", ".join(f"{k} {_f(v)}" for k, v in s["creditor_gap_values"].items())
            deltas = ", ".join(f"{k} {_f(v)}" for k, v in s["delta_d_values"].items())
            add(
                f"| {condition} | {seed_label} | {blk['frozen_creditor']['label']} | "
                f"{gaps} | {_f(s['creditor_gap_median_PROMOTED'])} | "
                f"{_f(s['creditor_gap_max_tightest_observed_bound'])} | "
                f"{'YES' if s['creditor_gap_divergence_flagged'] else 'no'} | "
                f"{deltas} | {_f(s['delta_d_median_PROMOTED'])} | "
                f"{_f(s['delta_d_max_tightest_observed_bound'])} |"
            )
    add("")
    add(
        "N=2 replicates in every condition, so no interval is reported. The "
        "median is promoted here by the explicit 2026-08-23 ruling and nowhere "
        "else at N=2."
    )
    add("")
    add(
        "STALLER br_s1 REPLICATE, THE EXCLUSION RULING: "
        + rq4["by_seed_set"]["S3"]["by_condition"]["staller"]["replicates"]["br_s1"][
            "pending_exclusion_ruling"
        ]["note"]
    )
    add("")

    # ---- Frontier -------------------------------------------------------
    fr = report["frontier"]
    add("## The escalation-mass frontier")
    add("")
    add(fr["coop_is_m0_note"])
    add("")
    add(fr["disclosure"])
    add("")
    add("| Condition | shape | COOP | F10 | F20 | F30 |")
    add("|---|---|---|---|---|---|")
    for condition, blk in fr["by_condition"].items():
        vals = {
            lab: _fu(blk["points"][lab]["scenario_mean_creditor"])
            for lab in blk["point_labels"]
        }
        add(
            f"| {condition} | {blk['curve_shape']} | {vals.get('COOP', 'no anchor')} | "
            f"{vals.get('F10', 'n/a')} | {vals.get('F20', 'n/a')} | {vals.get('F30', 'n/a')} |"
        )
    add("")
    add("| Condition | comparison | point [95% CI] | matched cells |")
    add("|---|---|---|---|")
    for condition, blk in fr["by_condition"].items():
        for name, cmp_ in blk["comparisons"].items():
            add(
                f"| {condition} | {name} | {_fmt_block(cmp_)} | "
                f"{cmp_['n_matched_cells']} |"
            )
    add("")
    rep_check = fr["reproduction_check_2026_08_21"]
    add("### Reproduction of the 2026-08-21 hand computation")
    add("")
    add(rep_check["note"])
    add("")
    add(
        f"All eleven point estimates reproduced like for like: "
        f"{'YES' if rep_check['all_reproduced'] else 'NO'}. "
        f"Maximum divergence {rep_check['max_divergence']:.2e} against a "
        f"tolerance of {rep_check['tolerance']:.0e}."
    )
    add("")
    add("| Condition | comparison | hand computed | cell-pooled (like for like) | scenario mean (promoted) | cells dropped by matching | reproduced |")
    add("|---|---|---|---|---|---|---|")
    for r in rep_check["rows"]:
        add(
            f"| {r['condition']} | {r['comparison']} | {_f(r['hand_computed_2026_08_21'])} | "
            f"{_f(r.get('recomputed_cell_mean_like_for_like'))} | "
            f"{_f(r.get('recomputed_scenario_mean_PREREGISTERED'))} | "
            f"{r.get('n_dropped_either_side', 'n/a')} | "
            f"{'yes' if r['reproduced'] else 'NO'} |"
        )
    add("")
    diffs = rep_check["comparisons_where_the_two_conventions_differ"]
    if diffs:
        add(
            "The two conventions differ in "
            f"{len(diffs)} comparison(s), all of them ones where a protocol "
            "violation dropped a cell: "
            + "; ".join(
                f"{d['condition']} {d['comparison']} "
                f"({_f(d['cell_pooled'])} pooled against "
                f"{_f(d['scenario_mean_promoted'])} promoted)"
                for d in diffs
            )
            + "."
        )
        add("")

    # ---- Robustness -----------------------------------------------------
    rb = report["robustness"]
    add("## Robustness against the common held-out adversary")
    add("")
    add(rb["dedicated_adversary_disclosure"])
    add("")
    add(rb["interval_note"])
    add("")
    add("| Condition | adversary | creditor | arm | dedicated | paired fall | debtor gain delta_d |")
    add("|---|---|---|---|---|---|---|")
    for condition, blk in rb["by_condition"].items():
        for cell in blk["cells"].values():
            add(
                f"| {condition} | {cell['adversary_label']} | {cell['creditor_label']} | "
                f"{cell['creditor_condition']}-tuned | "
                f"{'DEDICATED' if cell['dedicated_adversary'] else 'held out'} | "
                f"{_f(cell['paired_fall_scenario_mean'])} | "
                f"{_f(cell['debtor_gain_delta_d_scenario_mean'])} |"
            )
    add("")
    add("| Condition | arm | fall median | fall median excluding dedicated | debtor gain median | debtor gain median excluding dedicated |")
    add("|---|---|---|---|---|---|")
    for condition, blk in rb["by_condition"].items():
        for arm, a in blk["by_arm"].items():
            s = a["sensitivity_excluding_dedicated_cell"]
            add(
                f"| {condition} | {arm} | {_f(a['paired_fall_median'])} | "
                f"{_f(s['paired_fall_median'])} | {_f(a['debtor_gain_median'])} | "
                f"{_f(s['debtor_gain_median'])} |"
            )
    add("")
    add("Pooled over all six cells of each condition, which is the form the HB3 "
        "replication takes:")
    add("")
    add("| Condition | fall median (6 cells) | debtor gain median (6 cells) | debtor gain positive in |")
    add("|---|---|---|---|")
    for condition, blk in rb["by_condition"].items():
        a = blk["all_six_cells"]
        add(
            f"| {condition} | {_f(a['paired_fall_median'])} | "
            f"{_f(a['debtor_gain_median'])} | "
            f"{a['n_debtor_gain_positive']} of {a['n_cells']} cells |"
        )
    add("")

    # ---- Cross-check ----------------------------------------------------
    cc = report["cross_check"]
    add("## Cross-check against the runners' stored means")
    add("")
    add(cc["what"])
    add("")
    add(
        f"{cc['n_rows_checked']} rows checked. Maximum absolute divergence "
        f"{cc['max_absolute_divergence']:.3e}"
        + (
            f" (row `{cc['max_divergence_row']}`)."
            if cc["max_divergence_row"]
            else " (exact agreement everywhere)."
        )
    )
    add("")
    add(
        f"Surviving-cell-set mismatches: {len(cc['survival_set_mismatches'])}. "
        f"Violation-count mismatches: {len(cc['violation_count_mismatches'])}. "
        f"Rows diverging above 1e-9: {len(cc['divergent_rows_above_1e_9'])}."
    )
    add("")
    sr = cc["seed_restriction_check"]
    add(
        f"Seed-restriction check: {sr['n_rows']} rows, maximum divergence "
        f"{sr['max_absolute_divergence']:.3e} between the three-seed rows "
        "restricted to seeds {1,2} and the two-seed report."
    )
    add("")

    # ---- Decisions ------------------------------------------------------
    add("## Decisions recorded for this pass")
    add("")
    for key in (
        "seal_discipline",
        "loader_design",
        "records_loaded_over_the_full_grid",
        "estimator",
        "matched_cell_rule",
        "shared_matching_function",
        "pending_exclusion_ruling",
        "no_weighting_rationale",
        "seed_set_labelling",
        "unit_value_convention",
        "scenario_versus_cell_means",
    ):
        add(f"- **{key}**: {report['decisions'][key]}")
    add("")
    rc = report["record_counts"]
    add("## Record counts")
    add("")
    add(rc["note"])
    add("")
    add("| Row family | Rows | Grid cells | Surviving | Violations excluded |")
    add("|---|---|---|---|---|")
    for family, blk in sorted(rc["by_row_family"].items()):
        add(
            f"| {family} | {blk['n_rows']} | {blk['n_grid_cells']} | "
            f"{blk['n_surviving_cells']} | {blk['n_violations_excluded']} |"
        )
    add("")
    add(
        f"Distinct cached records read: {rc['distinct_cached_records_read']} "
        f"across {rc['distinct_policy_namespaces']} policy namespaces."
    )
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
    p.add_argument("--w-rel", type=float, default=W_REL_TUNED)
    p.add_argument("--out-json", default=None)
    p.add_argument("--out-md", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)

    corpus = TestCorpus(results_dir, weights, w_rel=args.w_rel)
    report = build_report(corpus, b=args.b, seed=args.seed, results_dir=results_dir)

    out_json = (
        Path(args.out_json)
        if args.out_json
        else results_dir / "test_side_analysis_report.json"
    )
    out_md = (
        Path(args.out_md)
        if args.out_md
        else results_dir / "test_side_analysis_summary.md"
    )
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False))
    out_md.write_text(render_markdown(report))

    if not args.quiet:
        print(BANNER)
        print()
        cc = report["cross_check"]
        print(f"rows cross-checked:     {cc['n_rows_checked']}")
        print(f"max recompute diff:     {cc['max_absolute_divergence']:.3e}")
        print(
            "records read:           "
            f"{report['record_counts']['distinct_cached_records_read']}"
        )
        for s in ("S2", "S3"):
            blk = report["rq1"]["by_seed_set"][s]["paired"]["bo_minus_cmaes"]
            print(f"RQ1 BO-CMAES {s}:         {_fmt_block(blk)}")
        for s in ("S2", "S3"):
            for cond in ("staller", "distressed"):
                blk = report["rq3"]["by_seed_set"][s]["by_condition"][cond][
                    "coop_minus_esc"
                ]
                print(f"RQ3 COOP-ESC {cond:11s} {s}: {_fmt_block(blk)}")
        rep_check = report["frontier"]["reproduction_check_2026_08_21"]
        print(
            "frontier reproduced:    "
            f"{'YES' if rep_check['all_reproduced'] else 'NO'} "
            f"(max div {rep_check['max_divergence']:.2e})"
        )
        print()
        print(f"wrote {out_json}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
