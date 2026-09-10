"""The per-policy outcome and utility table. Zero cost, no API call.

Pure re-scoring over the cached records of the sealed test evaluation. Runs no
negotiation, makes no API call, and NEVER unlocks the test split: membership and
strata come from data/splits.json through `splits.load_split_assignment` (a pure
read) joined against data/benchmark.json, never through
`load_scenarios(split="test")`, which would append a line to
results/test_set_ledger.md for an access that is not happening.

It supersedes the 2026-09-02 ad hoc pipeline (`analysis/outcome_utility.py`
plus `analysis/decomp.py`, outside this repository), which printed the
decomposition Chapter 5 leans on: for each policy in each evaluation condition,
how often it settled and what the creditor earned conditional on settling,
conditional on failing, and overall. That pipeline globbed the cache directly,
mapped policy hashes to labels through a hand-written table, and applied no
protocol-violation exclusion, so five flagged records entered its means. Here
every figure is loaded through `negotiation.test_eval_loader`, so a row's cache
identity is read off the evaluation report that paid for it, and scored through
`analysis.rescore_records`, which applies the pre-registered exclusion
(2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5). The five affected rows are
reconciled against the ad hoc figures cell by cell in the
`ad_hoc_reconciliation` block.

Everything in this report is descriptive: plain means over surviving cells, no
interquartile means, no bootstrap, no intervals, no test. The unit is the cell
and not the scenario, which is what makes a settlement rate a rate. The
pre-registered per-scenario aggregation with its intervals lives in
results/test_side_analysis_report.json and nothing here may be promoted over it.

Writes:
    results/outcome_utility.json         the machine-readable table
    results/outcome_utility_summary.md   the same numbers as tables

Usage:
    python scripts/run_outcome_utility.py
    python scripts/run_outcome_utility.py --quiet
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import W_REL_TUNED, rescore_records  # noqa: E402
from negotiation.config import load_weights, with_w_rel  # noqa: E402
from negotiation.matching import violation_reason  # noqa: E402
from negotiation.reward import score as reward_score  # noqa: E402
from negotiation.schemas import Resolution  # noqa: E402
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
# What is read
# ---------------------------------------------------------------------------

REPORT_FILES: dict[str, str] = {
    "s2": "test_eval_real_report.json",
    "s3": "test_eval_real_s3_report.json",
    "phase_b": "phase_b_steps12_real_report.json",
    "coop_cross": "phase_b_coop_cross_real_report.json",
}

#: The row families this table covers, per the 2026-09-02 brief. The robustness
#: family is deliberately absent: its rows are creditor-against-adversary
#: pairings rather than a policy evaluated on its condition's pool, so pooling
#: them into a per-policy outcome row would mix two different debtors under one
#: label. The robustness matrix is reported in
#: results/test_side_analysis_report.json instead.
FAMILIES: tuple[str, ...] = (
    "A",
    "B",
    "C",
    "D",
    "optional_cooperative",
    "frontier",
    "cooperative_cross",
)

CONDITIONS: tuple[str, ...] = ("staller", "distressed", "cooperative")

#: Presentation order, the ad hoc script's order first so the two tables can be
#: read side by side, then everything else alphabetically.
LABEL_ORDER: tuple[str, ...] = (
    "bo_s1",
    "bo_s2",
    "bo_s3",
    "cmaes_s1",
    "cmaes_s2",
    "cmaes_s3",
    "random_s1",
    "random_s2",
    "bo_d1",
    "bo_d2",
    "bo_d3",
    "COOP",
    "ESC",
    "F10",
    "F20",
    "F30",
)

#: The arm aggregates. The first ten reproduce the ad hoc script's own list; the
#: rest exist only in this port and are marked as such, because the ad hoc
#: label table carried no cooperative-tuned policies and no cooperative column.
ARMS: tuple[dict[str, Any], ...] = (
    {"name": "BO (staller-tuned) @staller", "labels": ("bo_s1", "bo_s2", "bo_s3"), "condition": "staller", "in_ad_hoc": True},
    {"name": "CMA-ES @staller", "labels": ("cmaes_s1", "cmaes_s2", "cmaes_s3"), "condition": "staller", "in_ad_hoc": True},
    {"name": "random @staller", "labels": ("random_s1", "random_s2"), "condition": "staller", "in_ad_hoc": True},
    {"name": "BO (distressed-tuned) @staller", "labels": ("bo_d1", "bo_d2", "bo_d3"), "condition": "staller", "in_ad_hoc": True},
    {"name": "BO (staller-tuned) @distressed", "labels": ("bo_s1", "bo_s2", "bo_s3"), "condition": "distressed", "in_ad_hoc": True},
    {"name": "BO (distressed-tuned) @distressed", "labels": ("bo_d1", "bo_d2", "bo_d3"), "condition": "distressed", "in_ad_hoc": True},
    {"name": "COOP @staller", "labels": ("COOP",), "condition": "staller", "in_ad_hoc": True},
    {"name": "ESC @staller", "labels": ("ESC",), "condition": "staller", "in_ad_hoc": True},
    {"name": "COOP @distressed", "labels": ("COOP",), "condition": "distressed", "in_ad_hoc": True},
    {"name": "ESC @distressed", "labels": ("ESC",), "condition": "distressed", "in_ad_hoc": True},
    {"name": "BO (staller-tuned) @cooperative", "labels": ("bo_s1", "bo_s2", "bo_s3"), "condition": "cooperative", "in_ad_hoc": False},
    {"name": "BO (distressed-tuned) @cooperative", "labels": ("bo_d1", "bo_d2", "bo_d3"), "condition": "cooperative", "in_ad_hoc": False},
    {"name": "cooperative-tuned @staller", "labels": ("coop_20260821", "coop_20260822"), "condition": "staller", "in_ad_hoc": False},
    {"name": "cooperative-tuned @distressed", "labels": ("coop_20260821", "coop_20260822"), "condition": "distressed", "in_ad_hoc": False},
    {"name": "cooperative-tuned @cooperative", "labels": ("coop_20260821", "coop_20260822"), "condition": "cooperative", "in_ad_hoc": False},
)

#: The ad hoc pipeline's own printed figures for the five rows a protocol
#: violation touched, quoted here so the divergence can be stated rather than
#: asserted. Source: analysis/outcomes_utility_report.json for the four rows
#: its label table covered, and analysis/item3.txt for the block C row it
#: printed separately. `coop_20260821` carries no ad hoc figure: that label
#: table held no cooperative-tuned hashes, so the policy never appeared in it.
AD_HOC_AFFECTED_ROWS: dict[str, Optional[dict[str, float]]] = {
    "staller/F30": {
        "n": 36,
        "settlement_rate": 0.7222222222222222,
        "u_given_settled": 0.8851960459084955,
        "u_given_failed": 0.17200000000000004,
        "u_overall": 0.6870860331561357,
    },
    "staller/br_s1": {
        "n": 54,
        "settlement_rate": 0.888888888888889,
        "u_given_settled": 0.9151,
        "u_overall": 0.8307,
    },
    "distressed/COOP": {
        "n": 45,
        "settlement_rate": 0.8222222222222222,
        "u_given_settled": 0.9199885748706795,
        "u_given_failed": -0.008124999999999976,
        "u_overall": 0.754990606004781,
    },
    "distressed/bo_d1": {
        "n": 45,
        "settlement_rate": 0.9333333333333333,
        "u_given_settled": 0.9362765133969586,
        "u_given_failed": -0.07666666666666665,
        "u_overall": 0.8687469680593837,
    },
    "staller/coop_20260821": None,
}

AD_HOC_SOURCES: dict[str, str] = {
    "staller/F30": "analysis/outcomes_utility_report.json, per_policy.staller.F30",
    "staller/br_s1": (
        "analysis/item3.txt, STALLER block, 'best-resp br_s1' row (quoted to "
        "four decimal places, so a divergence below 5e-5 is a rounding "
        "artefact and not a disagreement)"
    ),
    "distressed/COOP": "analysis/outcomes_utility_report.json, per_policy.distressed.COOP",
    "distressed/bo_d1": "analysis/outcomes_utility_report.json, per_policy.distressed.bo_d1",
    "staller/coop_20260821": (
        "NOT PRINTED BY THE AD HOC PIPELINE. Its label table (analysis/"
        "labels.json) carried no cooperative-tuned policy hash, so this row "
        "never entered an ad hoc table and there is no figure to reconcile "
        "against. The two conventions are still computed and differenced here."
    ),
}


# ---------------------------------------------------------------------------
# Standing notes
# ---------------------------------------------------------------------------

BANNER = (
    "OUTCOME / UTILITY TABLE, DESCRIPTIVE. Per policy and per evaluation "
    "condition: how many cells ran, how often the negotiation SETTLED, and the "
    "creditor reward conditional on settling, conditional on failing, and "
    "overall. Plain means over surviving cells at w_rel=0.30, the tuned "
    "central value. NO INTERVALS AND NO TESTS: the pre-registered "
    "interquartile means with two-stage stratified bootstrap intervals are in "
    "results/test_side_analysis_report.json and nothing here supersedes them. "
    "Zero API calls were made and the test split was NOT unlocked."
)

SUPERSESSION_NOTE = (
    "THIS FILE SUPERSEDES THE AD HOC PIPELINE. The 2026-09-02 out-of-repository "
    "scripts analysis/outcome_utility.py and analysis/decomp.py printed the "
    "same table by globbing results/test_eval_cache directly and mapping "
    "policy hashes to labels through a hand-written table. They applied NO "
    "PROTOCOL-VIOLATION EXCLUSION, so five flagged records entered their means; "
    "they also carried no cooperative-tuned policies, because their label "
    "table had no hash for them. Every figure here is loaded through "
    "negotiation.test_eval_loader (so a row's cache identity is read off the "
    "evaluation report that paid for it, not reconstructed) and scored through "
    "analysis.rescore_records (so the exclusion is the pre-registered one). "
    "The five rows the exclusion touches are reconciled against the ad hoc "
    "figures in the ad_hoc_reconciliation block; every other row is unaffected "
    "and reproduces the ad hoc arithmetic exactly."
)

DESCRIPTIVE_NOTE = (
    "DESCRIPTIVE, CELL LEVEL, NO INTERVALS. The unit here is the evaluated "
    "CELL, a (scenario, seed) pair, which is what makes 'settlement rate' a "
    "rate. The pre-registered aggregation averages evaluation seeds within a "
    "scenario first (PREREGISTRATION Section 3) and reports an interquartile "
    "mean with a two-stage stratified bootstrap interval; that is a different "
    "quantity and it lives in results/test_side_analysis_report.json. Where "
    "the two disagree the pre-registered figure governs, and no difference in "
    "this file may be quoted as a result."
)

EXCLUSION_NOTE = (
    "PROTOCOL VIOLATIONS ARE EXCLUDED, per analysis.rescore_records (the "
    "2026-07-23 ruling re-affirmed 2026-07-30 ruling 5): a flagged record "
    "leaves the reward mean and every outcome statistic, so it is counted "
    "neither in N nor in the settlement denominator. Five records of the "
    "2,294 in the sealed test evaluation are flagged, and the count excluded "
    "is stated on every row it touches."
)

REGISTER_NOTE = (
    "CELL REGISTER: results/matched_cells_register.json, which carries one row "
    "per cached record of the sealed test evaluation with its "
    "protocol-violation flag, its derived outcome and its creditor reward at "
    "w_rel=0.30. The exclusion applied here is VARIANT 1 of that register's "
    "disputed_cells block, '1_matched_and_dropped_PREREGISTERED', which is the "
    "authoritative rule; variants 2 and 3 exist there for the 2026-09-02 "
    "exclusion review and are not used by any figure in this file."
)


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------

class OutcomeCorpus:
    """Every row of the covered families, grouped by (condition, label).

    A policy is evaluated in more than one report family, block A's staller
    rows reappearing in the Phase B report at two seeds for instance, so the
    same cached record is named by several rows. Records are therefore keyed on
    the cache identity (config_hash, policy_hash, scenario_id, seed) and
    de-duplicated, as the ad hoc pipeline's cache glob did implicitly, rather
    than counted once per row that names them.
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
                    f"OutcomeCorpus: required report {path} does not exist"
                )
            self.reports[alias] = load_test_eval_report(path)
        self.strata = test_scenario_strata()
        self.debtor_types = test_scenario_debtor_types()
        self.groups: dict[tuple[str, str], list[tuple[str, TestEvalRow]]] = {}
        for alias, report in self.reports.items():
            for row in report.rows:
                if row.family not in FAMILIES:
                    continue
                self.groups.setdefault((row.condition, row.label), []).append(
                    (alias, row)
                )
        if not self.groups:
            raise TestEvalLoaderError("OutcomeCorpus: no rows in the covered families")
        self._records: dict[tuple[str, str], dict[Cell, Any]] = {}

    # -- records -----------------------------------------------------------

    def group_records(self, condition: str, label: str) -> tuple[dict[Cell, Any], dict]:
        """Every distinct cached record behind one (condition, label) row."""
        key = (condition, label)
        rows = self.groups[key]
        identities = {(r.config_hash, r.policy_hash) for _a, r in rows}
        if len(identities) != 1:
            raise TestEvalLoaderError(
                f"OutcomeCorpus: {condition}/{label} names {len(identities)} "
                "distinct cache identities across report families; refusing to "
                "pool records evaluated under different policies or configs"
            )
        if key not in self._records:
            store: dict[Cell, Any] = {}
            for _alias, row in rows:
                need = [c for c in row.grid_cells if c not in store]
                if need:
                    store.update(row.records(cells=need))
            self._records[key] = store
        provenance = {
            "policy_hash": rows[0][1].policy_hash,
            "config_hash": rows[0][1].config_hash,
            "contributing_rows": [
                {
                    "source_report": row.source_report,
                    "family": row.family,
                    "seeds": list(row.seeds),
                    "seed_set": row.seed_set_label,
                    "n_grid_cells": len(row.grid_cells),
                }
                for _alias, row in sorted(
                    rows, key=lambda ar: (ar[1].source_report, ar[1].family)
                )
            ],
            "seed_union": sorted({s for _a, r in rows for s in r.seeds}),
            "n_distinct_cells": len(self._records[key]),
        }
        return self._records[key], provenance


# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------

def _settled(record: Any) -> bool:
    return record.derived_outcomes.resolution == Resolution.SETTLED


def _outcome_block(records: Mapping[Cell, Any], scoring) -> dict:
    """N, settlement rate and the three conditional utility means.

    Computed over the surviving cells only: `scoring.per_cell_creditor` is what
    `rescore_records` returns after the pre-registered violation exclusion, so a
    flagged record is counted neither in N nor in the settlement denominator.
    """
    per_cell = scoring.per_cell_creditor
    settled_vals = [v for c, v in per_cell.items() if _settled(records[c])]
    failed_vals = [v for c, v in per_cell.items() if not _settled(records[c])]
    n = len(per_cell)
    return {
        "n_cells_scored": n,
        "n_grid_cells": len(records),
        "n_violations_excluded": scoring.n_excluded,
        "violation_cells_excluded": [list(c) for c in scoring.excluded_violation_cells],
        "n_settled": len(settled_vals),
        "n_failed": len(failed_vals),
        "settlement_rate": len(settled_vals) / n if n else None,
        "u_given_settled": (
            sum(settled_vals) / len(settled_vals) if settled_vals else None
        ),
        "u_given_failed": (
            sum(failed_vals) / len(failed_vals) if failed_vals else None
        ),
        "u_overall": sum(per_cell.values()) / n if n else None,
    }


def _ad_hoc_block(records: Mapping[Cell, Any], weights, *, w_rel: float) -> dict:
    """The same figures with flagged records kept: the ad hoc convention.

    Not a reported figure. `reward.score` returns a number for a flagged record
    (a protocol violation takes the same breakdown/BATNA path as a timeout), so
    the ad hoc pipeline's arithmetic is reproducible; it is reproduced here only
    so the divergence against the pre-registered exclusion can be stated as a
    number instead of asserted.
    """
    scoring_weights = with_w_rel(weights, w_rel)
    vals = {c: reward_score(r, scoring_weights).creditor for c, r in records.items()}
    settled = [v for c, v in vals.items() if _settled(records[c])]
    failed = [v for c, v in vals.items() if not _settled(records[c])]
    n = len(vals)
    return {
        "n_cells_scored": n,
        "n_settled": len(settled),
        "settlement_rate": len(settled) / n if n else None,
        "u_given_settled": sum(settled) / len(settled) if settled else None,
        "u_given_failed": sum(failed) / len(failed) if failed else None,
        "u_overall": sum(vals.values()) / n if n else None,
    }


def _sorted_labels(labels: Sequence[str]) -> list[str]:
    known = [lab for lab in LABEL_ORDER if lab in labels]
    rest = sorted(lab for lab in labels if lab not in LABEL_ORDER)
    return known + rest


def build_per_policy(corpus: OutcomeCorpus) -> dict:
    out: dict[str, Any] = {
        "what": (
            "One row per policy per evaluation condition. N is the number of "
            "cells that survived the protocol-violation exclusion; the "
            "settlement rate is over those same cells; the three utility "
            "columns are plain means of the creditor reward."
        ),
        "descriptive_status": DESCRIPTIVE_NOTE,
        "exclusion": EXCLUSION_NOTE,
        "by_condition": {},
    }
    for condition in CONDITIONS:
        labels = _sorted_labels(
            [lab for (cond, lab) in corpus.groups if cond == condition]
        )
        rows: dict[str, Any] = {}
        for label in labels:
            records, provenance = corpus.group_records(condition, label)
            scoring = rescore_records(
                records, weights=corpus.weights, w_rel=corpus.w_rel
            )
            rows[label] = {
                **_outcome_block(records, scoring),
                "provenance": provenance,
            }
        out["by_condition"][condition] = {"n_policies": len(rows), "policies": rows}
    return out


def build_arms(corpus: OutcomeCorpus) -> dict:
    """The arm aggregates, pooled over cells as the ad hoc script did."""
    out: dict[str, Any] = {
        "what": (
            "The arm aggregates the ad hoc script printed, plus the arms this "
            "port can compute and it could not. An arm pools the CELLS of its "
            "member policies and takes the same plain means, so a policy with "
            "more cells carries more weight; that is the ad hoc convention and "
            "it is kept so the two tables are comparable. It is NOT the "
            "pre-registered aggregation, which averages seeds within a "
            "scenario and then policies within an arm."
        ),
        "descriptive_status": DESCRIPTIVE_NOTE,
        "arms": {},
    }
    for spec in ARMS:
        condition = spec["condition"]
        members = [lab for lab in spec["labels"] if (condition, lab) in corpus.groups]
        if not members:
            continue
        pooled_cells: dict[tuple[str, str, int], float] = {}
        pooled_records: dict[tuple[str, str, int], Any] = {}
        n_excluded = 0
        n_grid = 0
        for label in members:
            records, _prov = corpus.group_records(condition, label)
            scoring = rescore_records(
                records, weights=corpus.weights, w_rel=corpus.w_rel
            )
            n_excluded += scoring.n_excluded
            n_grid += len(records)
            for cell, value in scoring.per_cell_creditor.items():
                pooled_cells[(label, cell[0], cell[1])] = value
                pooled_records[(label, cell[0], cell[1])] = records[cell]
        settled = [
            v for k, v in pooled_cells.items() if _settled(pooled_records[k])
        ]
        failed = [
            v for k, v in pooled_cells.items() if not _settled(pooled_records[k])
        ]
        n = len(pooled_cells)
        out["arms"][spec["name"]] = {
            "condition": condition,
            "member_policies": members,
            "printed_by_the_ad_hoc_script": bool(spec["in_ad_hoc"]),
            "n_cells_scored": n,
            "n_grid_cells": n_grid,
            "n_violations_excluded": n_excluded,
            "n_settled": len(settled),
            "settlement_rate": len(settled) / n if n else None,
            "u_given_settled": sum(settled) / len(settled) if settled else None,
            "u_given_failed": sum(failed) / len(failed) if failed else None,
            "u_overall": sum(pooled_cells.values()) / n if n else None,
        }
    return out


def build_ad_hoc_reconciliation(corpus: OutcomeCorpus) -> dict:
    """The five rows the violation exclusion touches, both conventions side by side."""
    out: dict[str, Any] = {
        "what": (
            "THE ONLY ROWS WHERE THIS FILE AND THE AD HOC PIPELINE CAN DISAGREE. "
            "Five records of the sealed test evaluation are flagged protocol "
            "violations, each on a different policy row. Everywhere else the "
            "two pipelines score the identical cells and agree to floating "
            "point. Here the pre-registered figure is stated, the ad hoc "
            "convention (the flagged record kept and scored as it stands) is "
            "reproduced, and the difference is quantified. THE "
            "PRE-REGISTERED FIGURE IS THE ONE THAT STANDS."
        ),
        "n_flagged_records_in_the_test_evaluation": 5,
        "register": REGISTER_NOTE,
        "rows": {},
    }
    n_applicable = 0
    for key, ad_hoc in AD_HOC_AFFECTED_ROWS.items():
        condition, label = key.split("/", 1)
        if (condition, label) not in corpus.groups:
            out["rows"][key] = {
                "condition": condition,
                "label": label,
                "applicable": False,
                "reason": (
                    "this corpus holds no such row; the reconciliation is "
                    "against the real sealed test evaluation and is skipped "
                    "wherever that row is absent"
                ),
            }
            continue
        records, _prov = corpus.group_records(condition, label)
        scoring = rescore_records(records, weights=corpus.weights, w_rel=corpus.w_rel)
        ours = _outcome_block(records, scoring)
        theirs = _ad_hoc_block(records, corpus.weights, w_rel=corpus.w_rel)
        flagged = [
            {
                "cell": list(cell),
                "violation_reason": violation_reason(records[cell]),
            }
            for cell in scoring.excluded_violation_cells
        ]
        if not flagged:
            out["rows"][key] = {
                "condition": condition,
                "label": label,
                "applicable": False,
                "reason": (
                    "this row carries no flagged record in this corpus, so the "
                    "two conventions coincide and there is nothing to "
                    "reconcile. On the real sealed test evaluation each of the "
                    "five named rows carries exactly one"
                ),
                "preregistered_exclusion_APPLIED": ours,
            }
            continue
        n_applicable += 1
        deltas = {
            field: (
                (ours[field] - theirs[field])
                if ours[field] is not None and theirs[field] is not None
                else None
            )
            for field in (
                "settlement_rate",
                "u_given_settled",
                "u_given_failed",
                "u_overall",
            )
        }
        deltas["n_cells_scored"] = ours["n_cells_scored"] - theirs["n_cells_scored"]
        against_printed = None
        if ad_hoc is not None:
            against_printed = {
                "ad_hoc_printed": dict(ad_hoc),
                "reproduction_of_the_ad_hoc_convention": {
                    field: theirs[field] for field in ad_hoc if field in theirs
                },
                "max_divergence_against_printed": max(
                    abs(theirs[field] - value)
                    for field, value in ad_hoc.items()
                    if field != "n" and theirs.get(field) is not None
                ),
                "n_printed": ad_hoc.get("n"),
                "n_reproduced": theirs["n_cells_scored"],
            }
        out["rows"][key] = {
            "condition": condition,
            "label": label,
            "applicable": True,
            "flagged_records_excluded": flagged,
            "preregistered_exclusion_APPLIED": ours,
            "ad_hoc_convention_violation_kept": theirs,
            "difference_ours_minus_ad_hoc": deltas,
            "ad_hoc_printed_figures": against_printed,
            "ad_hoc_source": AD_HOC_SOURCES[key],
        }
    out["n_rows_reconciled"] = n_applicable
    out["all_five_affected_rows_present"] = n_applicable == len(AD_HOC_AFFECTED_ROWS)
    return out


def build_provenance(corpus: OutcomeCorpus, *, results_dir: Path, repo: Path) -> dict:
    seed_sets: dict[str, Any] = {}
    for alias, report in corpus.reports.items():
        by_family: dict[str, list[int]] = {}
        for row in report.rows:
            if row.family not in FAMILIES:
                continue
            for seed in row.seeds:
                by_family.setdefault(row.family, [])
                if seed not in by_family[row.family]:
                    by_family[row.family].append(int(seed))
        seed_sets[REPORT_FILES[alias]] = {
            fam: sorted(v) for fam, v in sorted(by_family.items())
        }
    return {
        "git_commit": _git_commit(repo),
        "results_dir": str(results_dir),
        "reports": {
            REPORT_FILES[alias]: {
                "tag": rep.tag,
                "generated_utc": rep.generated_utc,
                "cache_root": str(rep.cache_root),
                "n_rows": len(rep.rows),
            }
            for alias, rep in corpus.reports.items()
        },
        "row_families_covered": list(FAMILIES),
        "row_family_excluded": {
            "robustness": (
                "creditor-against-adversary pairings, not a policy on its "
                "condition's pool; pooling them under a policy label would mix "
                "two debtors in one row"
            )
        },
        "seed_sets_by_report_and_family": seed_sets,
        "w_rel": corpus.w_rel,
        "weights": "config/weights.json",
        "scoring_function": "negotiation.analysis.rescore_records",
        "loader": "negotiation.test_eval_loader",
        "cell_register": REGISTER_NOTE,
        "cell_register_file": "results/matched_cells_register.json",
        "cell_register_variant": "1_matched_and_dropped_PREREGISTERED",
        "strata_source": (
            "negotiation.test_eval_loader.test_scenario_strata, which joins "
            "data/splits.json through splits.load_split_assignment against "
            "data/benchmark.json and writes NO ledger line"
        ),
        "n_test_scenarios": len(corpus.strata),
        "test_scenarios_by_type": {
            t: sum(1 for v in corpus.debtor_types.values() if v == t)
            for t in sorted(set(corpus.debtor_types.values()))
        },
        "api_calls": 0,
        "spend_usd": 0.0,
    }


def _git_commit(repo: Path) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True
        ).strip()
    except Exception:  # pragma: no cover - provenance nicety only
        return ""


def build_report(
    corpus: OutcomeCorpus, *, results_dir: Path, repo: Path = _REPO
) -> dict:
    report: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banner": BANNER,
        "supersedes_the_ad_hoc_pipeline": SUPERSESSION_NOTE,
        "descriptive_status": DESCRIPTIVE_NOTE,
        "seal_discipline": (
            "NO TEST-SPLIT UNLOCK. This pass reads cached negotiation records "
            "and joins data/splits.json (via the pure load_split_assignment) "
            "against data/benchmark.json. splits.load_scenarios(split='test') "
            "is never called, so results/test_set_ledger.md is not appended to."
        ),
        "provenance": build_provenance(corpus, results_dir=results_dir, repo=repo),
    }
    report["per_policy"] = build_per_policy(corpus)
    report["arms"] = build_arms(corpus)
    report["ad_hoc_reconciliation"] = build_ad_hoc_reconciliation(corpus)
    report["record_counts"] = {
        "distinct_cached_records_read": sum(
            len(store) for store in corpus._records.values()
        ),
        "n_policy_condition_rows": len(corpus.groups),
    }
    return report


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _fu(x: Optional[float], nd: int = 4) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def _fs(x: Optional[float], nd: int = 4) -> str:
    return "n/a" if x is None else f"{x:+.{nd}f}"


def _pc(x: Optional[float]) -> str:
    return "n/a" if x is None else f"{100.0 * x:.1f}%"


def render_markdown(report: Mapping) -> str:
    lines: list[str] = []
    add = lines.append

    add("# Outcome and utility by policy, sealed 50-scenario test split")
    add("")
    add(report["banner"])
    add("")
    prov = report["provenance"]
    add(
        f"Generated {report['generated_utc']}. w_rel={prov['w_rel']}, "
        f"{report['record_counts']['distinct_cached_records_read']} distinct "
        f"cached records over {report['record_counts']['n_policy_condition_rows']} "
        "policy-by-condition rows. Zero API calls, zero spend."
    )
    add("")
    add(report["supersedes_the_ad_hoc_pipeline"])
    add("")
    add(report["descriptive_status"])
    add("")

    # ---- per policy -----------------------------------------------------
    add("## Per policy, per condition")
    add("")
    add(report["per_policy"]["exclusion"])
    add("")
    for condition, blk in report["per_policy"]["by_condition"].items():
        add(f"### {condition} scenarios")
        add("")
        add("| Policy | N | Settlement | U given settled | U given failed | U overall | Violations excluded |")
        add("|---|---|---|---|---|---|---|")
        for label, row in blk["policies"].items():
            add(
                f"| {label} | {row['n_cells_scored']} | "
                f"{_pc(row['settlement_rate'])} | {_fu(row['u_given_settled'])} | "
                f"{_fu(row['u_given_failed'])} | {_fu(row['u_overall'])} | "
                f"{row['n_violations_excluded']} |"
            )
        add("")

    # ---- arms -----------------------------------------------------------
    add("## Arm aggregates")
    add("")
    add(report["arms"]["what"])
    add("")
    add("| Arm | In the ad hoc table | N | Settlement | U given settled | U given failed | U overall |")
    add("|---|---|---|---|---|---|---|")
    for name, arm in report["arms"]["arms"].items():
        add(
            f"| {name} | {'yes' if arm['printed_by_the_ad_hoc_script'] else 'new here'} | "
            f"{arm['n_cells_scored']} | {_pc(arm['settlement_rate'])} | "
            f"{_fu(arm['u_given_settled'])} | {_fu(arm['u_given_failed'])} | "
            f"{_fu(arm['u_overall'])} |"
        )
    add("")

    # ---- reconciliation --------------------------------------------------
    recon = report["ad_hoc_reconciliation"]
    add("## Reconciliation against the ad hoc pipeline")
    add("")
    add(recon["what"])
    add("")
    add(recon["register"])
    add("")
    add("| Row | Flagged cell | N here / N ad hoc | Settlement here / ad hoc | U overall here / ad hoc | Delta U overall |")
    add("|---|---|---|---|---|---|")
    for key, row in recon["rows"].items():
        if not row.get("applicable"):
            add(f"| {key} | not reconciled | {row['reason']} | | | |")
            continue
        ours = row["preregistered_exclusion_APPLIED"]
        theirs = row["ad_hoc_convention_violation_kept"]
        cell = row["flagged_records_excluded"][0]["cell"]
        add(
            f"| {key} | {cell[0]} seed {cell[1]} | "
            f"{ours['n_cells_scored']} / {theirs['n_cells_scored']} | "
            f"{_pc(ours['settlement_rate'])} / {_pc(theirs['settlement_rate'])} | "
            f"{_fu(ours['u_overall'])} / {_fu(theirs['u_overall'])} | "
            f"{_fs(row['difference_ours_minus_ad_hoc']['u_overall'])} |"
        )
    add("")
    add("Against the figures the ad hoc pipeline actually printed:")
    add("")
    add("| Row | Ad hoc source | Reproduced to |")
    add("|---|---|---|")
    for key, row in recon["rows"].items():
        if not row.get("applicable"):
            add(f"| {key} | not reconciled in this corpus | n/a |")
            continue
        printed = row["ad_hoc_printed_figures"]
        if printed is None:
            add(f"| {key} | no ad hoc figure printed | n/a |")
            continue
        add(
            f"| {key} | {row['ad_hoc_source'].split(',')[0]} | "
            f"{printed['max_divergence_against_printed']:.2e} |"
        )
    add("")
    for key, row in recon["rows"].items():
        if not row.get("applicable"):
            continue
        d = row["difference_ours_minus_ad_hoc"]
        add(
            f"- **{key}**: the flagged record leaves N "
            f"({row['ad_hoc_convention_violation_kept']['n_cells_scored']} to "
            f"{row['preregistered_exclusion_APPLIED']['n_cells_scored']}), the "
            f"settlement rate moves {_fs(d['settlement_rate'])} and U overall "
            f"moves {_fs(d['u_overall'])}."
        )
    add("")

    # ---- provenance ------------------------------------------------------
    add("## Provenance")
    add("")
    add(report["seal_discipline"])
    add("")
    add(prov["cell_register"])
    add("")
    add("| Report | Family | Seeds |")
    add("|---|---|---|")
    for name, families in prov["seed_sets_by_report_and_family"].items():
        for family, seeds in families.items():
            add(f"| {name} | {family} | {{{', '.join(str(s) for s in seeds)}}} |")
    add("")
    add(
        "Row families covered: "
        + ", ".join(prov["row_families_covered"])
        + ". Excluded: robustness ("
        + prov["row_family_excluded"]["robustness"]
        + ")."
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
    p.add_argument("--w-rel", type=float, default=W_REL_TUNED)
    p.add_argument("--out-json", default=None)
    p.add_argument("--out-md", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)

    corpus = OutcomeCorpus(results_dir, weights, w_rel=args.w_rel)
    report = build_report(corpus, results_dir=results_dir)

    out_json = (
        Path(args.out_json) if args.out_json else results_dir / "outcome_utility.json"
    )
    out_md = (
        Path(args.out_md)
        if args.out_md
        else results_dir / "outcome_utility_summary.md"
    )
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False))
    out_md.write_text(render_markdown(report))

    if not args.quiet:
        print(BANNER)
        print()
        rc = report["record_counts"]
        print(f"records read:           {rc['distinct_cached_records_read']}")
        print(f"policy-condition rows:  {rc['n_policy_condition_rows']}")
        for key, row in report["ad_hoc_reconciliation"]["rows"].items():
            if not row.get("applicable"):
                print(f"  {key:28s} not reconciled in this corpus")
                continue
            d = row["difference_ours_minus_ad_hoc"]
            print(
                f"  {key:28s} dN {d['n_cells_scored']:+d}  "
                f"d settle {_fs(d['settlement_rate'])}  "
                f"d U overall {_fs(d['u_overall'])}"
            )
        print()
        print(f"wrote {out_json}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
