"""Settlement dominance: how much of creditor reward is the deal itself. Zero cost.

Runs no negotiations, makes no API call, and never touches the sealed test
split. It reads only cached negotiation records and re-scores every one of them
through `reward.score`, exactly as the w_rel sweep in `scripts/run_analysis.py`
does. The distinction that matters for seal discipline: this script reads the
cached records produced by the already-run test evaluation
(`results/test_eval_cache`), which are on disk and paid for; it never calls
`splits.load_scenarios(split="test")` and never writes to the unlock ledger.

Writes:
    results/settlement_dominance_report.json   the machine-readable report
    results/settlement_dominance_summary.md    the same numbers, readable

What is in it:

    1  A four-term additive decomposition of creditor reward, per record,
       recomputed from the term inputs that `reward.score` returns in its
       `breakdown` dict, with a hard per-record check that the four terms sum
       back to the reward the scorer produced.
    2  The variance share of each term by Shapley attribution over the four
       terms, which for an exact additive decomposition equals the covariance
       share Cov(X_i, U) / Var(U): ordering independent, and the shares sum to
       exactly 1. The standalone ratios Var(X_i) / Var(U) are reported beside
       them as a labelled sensitivity.
    3  Settlement rate against mean creditor reward across policy-condition
       cells, with the Pearson correlation and the OLS line.
    4  Mean creditor reward by terminal outcome, and the settled minus
       non-settled gap.
    5  All of the above at every point of the pre-registered w_rel sweep
       (0, 0.15, 0.30, 0.60), with 0.30 as the headline.
    6  The figures asserted in COMMS_LOG beside the computed ones, side by
       side, with no reconciliation.

Usage:
    python scripts/run_settlement_dominance.py
    python scripts/run_settlement_dominance.py --results-dir results --quiet
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, Sequence

import numpy as np

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import W_REL_SWEEP, W_REL_TUNED  # noqa: E402
# Imported rather than re-declared, so this script accepts and skips exactly
# what the cache itself does.
from negotiation.cache import _SUPPORTED_SCHEMA_VERSIONS  # noqa: E402
from negotiation.config import Weights, load_weights, with_w_rel  # noqa: E402
from negotiation.reward import Scores, score as reward_score  # noqa: E402
from negotiation.schemas import CachedRecord, Resolution  # noqa: E402


BANNER = (
    "ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was "
    "made for this report. Every number is recomputed from cached records "
    "through reward.score. The DEVELOPMENT figures are train-pool tuning "
    "numbers; the TEST figures are re-scorings of the already-run sealed test "
    "evaluation's cached records, not a new unlock of the test split."
)

# ---------------------------------------------------------------------------
# Corpus definition. Decided here and recorded in the report's decisions block.
# ---------------------------------------------------------------------------

DEVELOPMENT_ROOTS = ("step1_cache", "step2_cache")
TEST_ROOTS = ("test_eval_cache",)

EXCLUDED_CACHE_ROOTS = {
    "nashconv_cache": (
        "Phase B NashConv / best-response search output. Not part of either "
        "Phase A corpus."
    ),
    "differential_cache": (
        "Phase B differential probe output. Not part of either Phase A corpus."
    ),
    "cache": (
        "Pilot and rehearsal cache from the pre-Phase-A milestones. Not part "
        "of either Phase A corpus."
    ),
}

TERMS: tuple[str, ...] = (
    "x1_base_settlement_vs_breakdown",
    "x2_delay",
    "x3_concession",
    "x4_relationship",
)

TERM_DEFINITIONS = {
    "x1_base_settlement_vs_breakdown": (
        "R (= 1.0) on the settlement path; p_enforce * delta_court - c_court "
        "on the breakdown/timeout path. This is the settled-versus-broken term."
    ),
    "x2_delay": "-a_t * t on the settlement path; exactly 0 on breakdown.",
    "x3_concession": (
        "-a_c * kappa * c on the settlement path; exactly 0 on breakdown."
    ),
    "x4_relationship": (
        "-w_rel * rel on BOTH paths (the 2026-07-29 design change: the "
        "relationship penalty applies to all terminal outcomes)."
    ),
}

DECOMPOSITION_METHOD = "shapley_attribution_over_the_four_additive_terms"

DECOMPOSITION_METHOD_NOTE = (
    "METHOD: Shapley attribution of Var(U) over the four terms, with the "
    "coalition value v(S) = Var(sum of the terms in S). For an EXACT additive "
    "decomposition U = X1 + X2 + X3 + X4 the Shapley value collapses to "
    "phi_i = Var(X_i) + sum_{j != i} Cov(X_i, X_j) = Cov(X_i, U), so the share "
    "is Cov(X_i, U) / Var(U) and the four shares sum to exactly 1. The "
    "equivalence is proved on synthetic correlated data in "
    "tests/test_settlement_dominance.py. It is ORDERING INDEPENDENT, which is "
    "why it is used in preference to sequential sums of squares: a sequential "
    "attribution assigns the shared covariance to whichever term is entered "
    "first, so it would let the choice of ordering decide the headline. A "
    "covariance share CAN in principle be negative, when a term moves against "
    "the total; nothing in the method forbids it and none is suppressed here."
)

STANDALONE_RATIO_NOTE = (
    "SENSITIVITY ONLY, not the attribution: Var(X_i) / Var(U) ignores the "
    "cross-covariances, so with correlated terms these ratios do NOT sum to 1. "
    "They are reported so the reader can see how much of each share is the "
    "term's own spread and how much is its covariance with the rest."
)

CELL_DEFINITION = (
    "A policy-condition cell is (config_hash, policy_hash, "
    "scenario.debtor_type): one evaluated policy under one configuration "
    "against one debtor type. Cells are formed WITHIN a corpus, pooling that "
    "corpus's cache roots."
)

EXCLUSION_RULE_NOTE = (
    "Protocol violations are excluded from every statistic and counted "
    "separately (2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5), which is "
    "the same rule analysis.rescore_records applies. Records flagged is_mock "
    "are excluded and counted. Records whose schema_version the cache does not "
    "support are skipped and counted."
)

# Asserted in COMMS_LOG with no code behind it. Quoted verbatim for comparison.
ASSERTED = {
    "share_percent_x1_base_settlement_vs_breakdown": 88.2,
    "share_percent_x4_relationship": 4.6,
    "share_percent_x2_delay": 0.3,
    "share_percent_x3_concession": 0.0,
    "pearson_r_settlement_rate_vs_mean_reward": 0.982,
    "ols_slope": 1.02,
    "r_squared": 0.88,
    "mean_creditor_reward_settled": 0.898,
    "mean_creditor_reward_breakdown": 0.133,
    "n_records": 10148,
}

ASSERTED_TOLERANCE = {
    "share_percent_x1_base_settlement_vs_breakdown": 0.5,
    "share_percent_x4_relationship": 0.5,
    "share_percent_x2_delay": 0.5,
    "share_percent_x3_concession": 0.5,
    "pearson_r_settlement_rate_vs_mean_reward": 0.005,
    "ols_slope": 0.02,
    "r_squared": 0.01,
    "mean_creditor_reward_settled": 0.005,
    "mean_creditor_reward_breakdown": 0.005,
    "n_records": 0.0,
}


# ---------------------------------------------------------------------------
# Per-record decomposition
# ---------------------------------------------------------------------------

def terms_from_scores(scores: Scores) -> tuple[float, float, float, float]:
    """The four additive creditor terms, rebuilt from the scorer's own inputs.

    Deliberately reads `Scores.breakdown` rather than re-deriving anything from
    the record: the reward formula lives in reward.py and is not duplicated
    here. If reward.py's breakdown dict ever stops carrying an input, this
    raises rather than guessing.
    """
    bd = scores.breakdown
    path = bd["path"]
    if path == "settlement":
        x1 = float(bd["R"])
        x2 = -bd["a_t"] * bd["t"]
        x3 = -bd["a_c"] * bd["kappa"] * bd["c"]
    elif path == "breakdown":
        x1 = bd["p_enforce"] * bd["delta_court"] - bd["c_court"]
        x2 = 0.0
        x3 = 0.0
    else:  # pragma: no cover - reward.py emits only these two paths
        raise ValueError(f"unknown reward path {path!r}")
    x4 = -bd["w_rel"] * bd["rel"]
    return (x1, x2, x3, x4)


def check_additive(
    scores: Scores, terms: Sequence[float], *, tol: float = 1e-9, where: str = ""
) -> float:
    """Hard check that the four terms reproduce the scorer's creditor reward."""
    err = abs(sum(terms) - scores.creditor)
    if err > tol:
        raise AssertionError(
            f"additive reconstruction failed by {err:.3e} (tolerance {tol:.0e})"
            + (f" at {where}" if where else "")
            + f": terms {tuple(terms)} sum to {sum(terms)!r}, "
            f"reward.score gave {scores.creditor!r}"
        )
    return err


# ---------------------------------------------------------------------------
# Loading and scoring
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Row:
    """One scored record, reduced to what the statistics need."""

    cell: tuple[str, str, str]
    resolution: str
    settled: bool
    # Per point of W_REL_SWEEP, in that order.
    terms: tuple[tuple[float, float, float, float], ...]
    creditor: tuple[float, ...]


@dataclass
class Corpus:
    name: str
    cache_roots: list[Path]
    rows: list[Row]
    counts: dict[str, Any]
    max_reconstruction_error: float


def iter_record_paths(root: Path) -> Iterator[Path]:
    """Cache layout is <root>/<config_hash[:8]>/<policy_hash[:8]>/*.json."""
    yield from sorted(root.glob("*/*/*.json"))


def load_corpus(
    name: str,
    roots: Iterable[Path],
    *,
    weights: Weights,
    w_rel_values: Sequence[float] = W_REL_SWEEP,
) -> Corpus:
    """Read, score at every sweep point, and reduce. One pass over the files.

    Records are parsed with the pydantic model directly (rather than through
    NegotiationCache.read, which is keyed lookup) so the scan is a single walk,
    but every score still goes through reward.score. Full CachedRecord objects
    are dropped as soon as their row is built, so memory stays flat.
    """
    scoring_weights = [with_w_rel(weights, float(w)) for w in w_rel_values]
    rows: list[Row] = []
    roots = [Path(r) for r in roots]
    per_root_files: dict[str, int] = {}
    files_scanned = 0
    schema_skipped = 0
    mock_excluded = 0
    resolution_counts: dict[str, int] = {}
    violations_excluded = 0
    examiner_not_ran = 0
    relationship_damage_missing = 0
    max_err = 0.0

    for root in roots:
        if not root.is_dir():
            raise FileNotFoundError(f"cache root does not exist: {root}")
        n_here = 0
        for path in iter_record_paths(root):
            n_here += 1
            files_scanned += 1
            data = json.loads(path.read_text())
            if data.get("schema_version") not in _SUPPORTED_SCHEMA_VERSIONS:
                schema_skipped += 1
                continue
            record = CachedRecord.model_validate(data)
            if record.is_mock:
                mock_excluded += 1
                continue
            res = record.derived_outcomes.resolution
            resolution_counts[res.value] = resolution_counts.get(res.value, 0) + 1
            if res == Resolution.PROTOCOL_VIOLATION:
                violations_excluded += 1
                continue
            if not record.examiner.ran:
                examiner_not_ran += 1
            if record.examiner.relationship_damage is None:
                relationship_damage_missing += 1

            terms: list[tuple[float, float, float, float]] = []
            creditor: list[float] = []
            for sw in scoring_weights:
                s = reward_score(record, sw)
                t = terms_from_scores(s)
                max_err = max(
                    max_err,
                    check_additive(s, t, where=f"{path} w_rel={sw.creditor.w_rel}"),
                )
                terms.append(t)
                creditor.append(s.creditor)
            rows.append(
                Row(
                    cell=(
                        record.config_hash[:8],
                        record.policy_hash[:8],
                        record.scenario.debtor_type,
                    ),
                    resolution=res.value,
                    settled=(res == Resolution.SETTLED),
                    terms=tuple(terms),
                    creditor=tuple(creditor),
                )
            )
        per_root_files[str(root)] = n_here

    counts = {
        "cache_roots": [str(r) for r in roots],
        "files_scanned_per_root": per_root_files,
        "files_scanned_total": files_scanned,
        "unsupported_schema_version_skipped": schema_skipped,
        "mock_records_excluded": mock_excluded,
        "resolution_counts_before_exclusions": dict(sorted(resolution_counts.items())),
        "protocol_violations_excluded": violations_excluded,
        "records_scored": len(rows),
        "records_scored_with_examiner_not_ran": examiner_not_ran,
        "records_scored_with_relationship_damage_missing": relationship_damage_missing,
    }
    return Corpus(
        name=name,
        cache_roots=roots,
        rows=rows,
        counts=counts,
        max_reconstruction_error=max_err,
    )


def pool(name: str, corpora: Sequence[Corpus]) -> Corpus:
    """Two corpora side by side, for the pooled row that the brief asks for."""
    rows = [r for c in corpora for r in c.rows]
    counts: dict[str, Any] = {
        "pooled_from": [c.name for c in corpora],
        "cache_roots": [str(r) for c in corpora for r in c.cache_roots],
        "files_scanned_per_root": {
            k: v for c in corpora for k, v in c.counts["files_scanned_per_root"].items()
        },
    }
    for key in (
        "files_scanned_total",
        "unsupported_schema_version_skipped",
        "mock_records_excluded",
        "protocol_violations_excluded",
        "records_scored",
        "records_scored_with_examiner_not_ran",
        "records_scored_with_relationship_damage_missing",
    ):
        counts[key] = sum(c.counts[key] for c in corpora)
    merged: dict[str, int] = {}
    for c in corpora:
        for k, v in c.counts["resolution_counts_before_exclusions"].items():
            merged[k] = merged.get(k, 0) + v
    counts["resolution_counts_before_exclusions"] = dict(sorted(merged.items()))
    return Corpus(
        name=name,
        cache_roots=[r for c in corpora for r in c.cache_roots],
        rows=rows,
        counts=counts,
        max_reconstruction_error=max(c.max_reconstruction_error for c in corpora),
    )


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def variance_decomposition(term_matrix: np.ndarray) -> dict:
    """Shapley shares (= covariance shares) of an exact additive decomposition.

    `term_matrix` is (n, 4). Sample (ddof=1) covariance throughout; the choice
    of ddof cancels in every share, and is stated so the raw variances are
    unambiguous.
    """
    n = int(term_matrix.shape[0])
    if n < 2:
        raise ValueError("variance decomposition needs at least two records")
    u = term_matrix.sum(axis=1)
    stacked = np.column_stack([term_matrix, u])
    cov = np.cov(stacked, rowvar=False, ddof=1)
    var_u = float(cov[-1, -1])
    shapley = {t: float(cov[i, -1]) for i, t in enumerate(TERMS)}
    own_var = {t: float(cov[i, i]) for i, t in enumerate(TERMS)}
    shares = {t: (shapley[t] / var_u if var_u else float("nan")) for t in TERMS}
    return {
        "n_records": n,
        "method": DECOMPOSITION_METHOD,
        "method_note": DECOMPOSITION_METHOD_NOTE,
        "variance_estimator": "sample covariance, ddof = 1",
        "terms": list(TERMS),
        "term_definitions": TERM_DEFINITIONS,
        "mean_creditor_reward": float(u.mean()),
        "variance_creditor_reward": var_u,
        "mean_by_term": {
            t: float(term_matrix[:, i].mean()) for i, t in enumerate(TERMS)
        },
        "shapley_value_by_term": shapley,
        "shapley_share_by_term": shares,
        "shapley_share_percent_by_term": {t: 100.0 * v for t, v in shares.items()},
        "shapley_shares_sum": float(sum(shares.values())),
        "variance_by_term": own_var,
        "standalone_variance_ratio_percent_by_term": {
            t: (100.0 * own_var[t] / var_u if var_u else float("nan")) for t in TERMS
        },
        "standalone_variance_ratio_note": STANDALONE_RATIO_NOTE,
        "standalone_ratios_sum_percent": (
            float(sum(100.0 * own_var[t] / var_u for t in TERMS)) if var_u else None
        ),
        "covariance_matrix": {
            a: {b: float(cov[i, j]) for j, b in enumerate(TERMS)}
            for i, a in enumerate(TERMS)
        },
    }


def _ols(x: Sequence[float], y: Sequence[float]) -> dict:
    """Pearson r, OLS slope and intercept of y on x, and R squared."""
    xa = np.asarray(x, dtype=float)
    ya = np.asarray(y, dtype=float)
    n = int(xa.size)
    if n < 3 or float(xa.var()) == 0.0 or float(ya.var()) == 0.0:
        return {
            "n": n,
            "pearson_r": None,
            "ols_slope": None,
            "ols_intercept": None,
            "r_squared": None,
            "degenerate_reason": (
                "fewer than three points, or a constant regressor or response"
            ),
        }
    cov = np.cov(np.column_stack([xa, ya]), rowvar=False, ddof=1)
    slope = float(cov[0, 1] / cov[0, 0])
    r = float(cov[0, 1] / np.sqrt(cov[0, 0] * cov[1, 1]))
    return {
        "n": n,
        "pearson_r": r,
        "ols_slope": slope,
        "ols_intercept": float(ya.mean() - slope * xa.mean()),
        "r_squared": r * r,
    }


def cell_analysis(rows: Sequence[Row], w_index: int, *, include_cells: bool) -> dict:
    """Settlement rate against mean creditor reward, one point per cell."""
    grouped: dict[tuple[str, str, str], list[Row]] = {}
    for row in rows:
        grouped.setdefault(row.cell, []).append(row)

    cells = []
    for key in sorted(grouped):
        members = grouped[key]
        n = len(members)
        rate = sum(1 for m in members if m.settled) / n
        mean_reward = sum(m.creditor[w_index] for m in members) / n
        cells.append(
            {
                "config_hash": key[0],
                "policy_hash": key[1],
                "debtor_type": key[2],
                "n_records": n,
                "settlement_rate": rate,
                "mean_creditor_reward": mean_reward,
            }
        )

    sizes = [c["n_records"] for c in cells]
    fit = _ols(
        [c["settlement_rate"] for c in cells],
        [c["mean_creditor_reward"] for c in cells],
    )
    out = {
        "cell_definition": CELL_DEFINITION,
        "n_cells": len(cells),
        "cell_size_min": min(sizes) if sizes else 0,
        "cell_size_median": float(statistics.median(sizes)) if sizes else 0.0,
        "cell_size_max": max(sizes) if sizes else 0,
        "unequal_cell_sizes_note": (
            "Cell sizes are UNEQUAL (see min/median/max above). The regression "
            "below is unweighted over cells, so a cell holding a handful of "
            "records carries the same weight as one holding dozens; the "
            "correlation is between cell-level summaries, not between records."
        ),
        "regression": fit,
        "regression_note": (
            "OLS of mean creditor reward on settlement rate across cells. "
            "R squared is the square of the Pearson correlation, as it must be "
            "for a simple regression with an intercept."
        ),
    }
    if include_cells:
        out["cells"] = cells
    return out


def _group_stats(values: Sequence[float]) -> dict:
    n = len(values)
    if n == 0:
        return {"n": 0, "mean_creditor_reward": None, "sd_creditor_reward": None}
    return {
        "n": n,
        "mean_creditor_reward": float(np.mean(values)),
        "sd_creditor_reward": (
            float(np.std(values, ddof=1)) if n > 1 else None
        ),
    }


def outcome_analysis(rows: Sequence[Row], w_index: int) -> dict:
    by_res: dict[str, list[float]] = {}
    for row in rows:
        by_res.setdefault(row.resolution, []).append(row.creditor[w_index])
    settled = by_res.get(Resolution.SETTLED.value, [])
    broken = by_res.get(Resolution.BROKEN_DOWN.value, [])
    timeout = by_res.get(Resolution.TIMEOUT.value, [])
    non_settled = broken + timeout

    stats = {
        "settled": _group_stats(settled),
        "broken_down": _group_stats(broken),
        "timeout": _group_stats(timeout),
        "non_settled_combined": _group_stats(non_settled),
        "sd_note": "Standard deviations are sample (ddof = 1).",
    }
    if settled and non_settled:
        stats["settled_minus_non_settled_gap"] = (
            stats["settled"]["mean_creditor_reward"]
            - stats["non_settled_combined"]["mean_creditor_reward"]
        )
    else:
        stats["settled_minus_non_settled_gap"] = None
    stats["settlement_rate_over_scored_records"] = (
        len(settled) / len(rows) if rows else None
    )
    stats["non_settled_composition_note"] = (
        "The breakdown path in reward.py covers BOTH broken_down and timeout. "
        "Whichever of the two is absent from a corpus is reported with n = 0, "
        "so the composition of the non-settled group is visible rather than "
        "assumed."
    )
    return stats


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def _term_matrix(rows: Sequence[Row], w_index: int) -> np.ndarray:
    return np.array([r.terms[w_index] for r in rows], dtype=float)


def corpus_block(corpus: Corpus, *, w_rel_values: Sequence[float]) -> dict:
    by_w: dict[str, Any] = {}
    for i, w in enumerate(w_rel_values):
        headline = float(w) == float(W_REL_TUNED)
        by_w[str(float(w))] = {
            "w_rel": float(w),
            "is_headline": headline,
            "variance_decomposition": variance_decomposition(_term_matrix(corpus.rows, i)),
            "policy_condition_cells": cell_analysis(
                corpus.rows, i, include_cells=headline
            ),
            "outcome_means": outcome_analysis(corpus.rows, i),
        }
    return {
        "corpus": corpus.name,
        "counts": corpus.counts,
        "max_additive_reconstruction_error": corpus.max_reconstruction_error,
        "additive_check_note": (
            "Every record, at every sweep point, was checked to reproduce "
            "reward.score's creditor value from the four terms to within 1e-9. "
            "The maximum observed error is above; a breach raises rather than "
            "being reported."
        ),
        "headline_w_rel": W_REL_TUNED,
        "by_w_rel": by_w,
    }


def _cmp(computed: Optional[float], key: str) -> dict:
    asserted = ASSERTED[key]
    tol = ASSERTED_TOLERANCE[key]
    if computed is None:
        matches = False
    else:
        matches = abs(computed - asserted) <= tol
    return {
        "asserted": asserted,
        "computed": computed,
        "tolerance": tol,
        "matches_to_stated_tolerance": bool(matches),
    }


def asserted_versus_computed(blocks: dict[str, dict]) -> dict:
    """The COMMS_LOG figures beside the computed ones. No reconciliation."""
    out: dict[str, Any] = {
        "what_this_is": (
            "The figures asserted in COMMS_LOG, quoted beside the figures this "
            "script computed. Numbers only. No attempt was made, and none "
            "should be made from this block, to find a method that reproduces "
            "the asserted values."
        ),
        "comparison_target": (
            "development corpus, w_rel = 0.30 (the tuning weight). The test "
            "and pooled columns are given beside it for completeness."
        ),
        "tolerances": dict(ASSERTED_TOLERANCE),
        "tolerance_note": (
            "'Matches' means the computed value falls within the stated "
            "tolerance of the asserted one. The record count must match "
            "exactly."
        ),
    }
    for label, block in blocks.items():
        w = block["by_w_rel"][str(float(W_REL_TUNED))]
        vd = w["variance_decomposition"]
        reg = w["policy_condition_cells"]["regression"]
        om = w["outcome_means"]
        out[label] = {
            "share_percent_x1_base_settlement_vs_breakdown": _cmp(
                vd["shapley_share_percent_by_term"][
                    "x1_base_settlement_vs_breakdown"
                ],
                "share_percent_x1_base_settlement_vs_breakdown",
            ),
            "share_percent_x4_relationship": _cmp(
                vd["shapley_share_percent_by_term"]["x4_relationship"],
                "share_percent_x4_relationship",
            ),
            "share_percent_x2_delay": _cmp(
                vd["shapley_share_percent_by_term"]["x2_delay"],
                "share_percent_x2_delay",
            ),
            "share_percent_x3_concession": _cmp(
                vd["shapley_share_percent_by_term"]["x3_concession"],
                "share_percent_x3_concession",
            ),
            "pearson_r_settlement_rate_vs_mean_reward": _cmp(
                reg["pearson_r"], "pearson_r_settlement_rate_vs_mean_reward"
            ),
            "ols_slope": _cmp(reg["ols_slope"], "ols_slope"),
            "r_squared": _cmp(reg["r_squared"], "r_squared"),
            "mean_creditor_reward_settled": _cmp(
                om["settled"]["mean_creditor_reward"],
                "mean_creditor_reward_settled",
            ),
            "mean_creditor_reward_breakdown": _cmp(
                om["non_settled_combined"]["mean_creditor_reward"],
                "mean_creditor_reward_breakdown",
            ),
            "n_records": _cmp(
                float(block["counts"]["records_scored"]), "n_records"
            ),
        }
    return out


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


def _unread_cache_dirs(results_dir: Path, used: Iterable[Path]) -> dict[str, Any]:
    """Every other directory under results/ shaped like a cache, and why it is out."""
    used_names = {Path(u).name for u in used}
    found: dict[str, Any] = {}
    if not results_dir.is_dir():
        return found
    for d in sorted(p for p in results_dir.iterdir() if p.is_dir()):
        if d.name in used_names:
            continue
        n = len(list(d.glob("*/*/*.json")))
        if not n:
            continue
        found[d.name] = {
            "records_on_disk": n,
            "reason_excluded": EXCLUDED_CACHE_ROOTS.get(
                d.name,
                "Not one of the declared Phase A corpus roots; not read by this "
                "report.",
            ),
        }
    return found


def decisions_block(
    dev: Corpus, test: Corpus, results_dir: Path, weights: Weights
) -> dict:
    return {
        "note": (
            "Choices made by the implementation layer for this analysis, "
            "recorded so they are visible and reversible."
        ),
        "corpus_definition": {
            "development": [str(r) for r in dev.cache_roots],
            "test": [str(r) for r in test.cache_roots],
            "rationale": (
                "Corpora are defined BY CACHE DIRECTORY. step1_cache and "
                "step2_cache hold the Phase A tuning and best-response runs "
                "(development side); test_eval_cache holds the records the "
                "sealed test evaluation produced. Nothing else under results/ "
                "belongs to either."
            ),
            "excluded_cache_roots": _unread_cache_dirs(
                results_dir, list(dev.cache_roots) + list(test.cache_roots)
            ),
        },
        "cell_definition": CELL_DEFINITION,
        "decomposition_method": {
            "method": DECOMPOSITION_METHOD,
            "rationale": DECOMPOSITION_METHOD_NOTE,
            "sensitivity_reported_beside_it": STANDALONE_RATIO_NOTE,
        },
        "exclusion_rules": EXCLUSION_RULE_NOTE,
        "examiner_not_ran_convention": {
            "found_in": "src/negotiation/reward.py, _relationship_damage_scaled",
            "convention": (
                "rel = (g - 1) / 4 where g = record.examiner.relationship_damage, "
                "and rel = 0.0 when g is None. A record with no examiner score "
                "therefore carries NO relationship penalty at any w_rel, which "
                "is numerically identical to a record scored g = 1 (no damage). "
                "This is the existing convention and is followed unchanged; it "
                "is not neutral, since 'unscored' and 'no damage' are treated "
                "as the same thing, and the counts of such records are reported "
                "per corpus so their weight is visible."
            ),
            "counts_reported_as": (
                "records_scored_with_examiner_not_ran and "
                "records_scored_with_relationship_damage_missing, per corpus. "
                "They are not the same test: examiner.ran can be True with a "
                "null relationship_damage, and reward.py keys off the score, "
                "not the flag."
            ),
        },
        "w_rel_sweep": [float(w) for w in W_REL_SWEEP],
        "headline_w_rel": W_REL_TUNED,
        "weights_version": weights.weights_version,
        "seal_discipline": (
            "This script never calls splits.load_scenarios(split='test'), never "
            "imports negotiation.splits, and never writes to "
            "results/test_set_ledger.md. It reads cached records only; each "
            "record carries its own scenario snapshot, so neither "
            "data/benchmark.json nor data/splits.json is opened."
        ),
    }


def build_report(
    *,
    dev: Corpus,
    test: Corpus,
    weights: Weights,
    results_dir: Path,
    repo: Path,
    w_rel_values: Sequence[float] = W_REL_SWEEP,
    generated_utc: Optional[str] = None,
) -> dict:
    pooled = pool("development_and_test_pooled", [dev, test])
    blocks = {
        "development": corpus_block(dev, w_rel_values=w_rel_values),
        "test": corpus_block(test, w_rel_values=w_rel_values),
        "pooled": corpus_block(pooled, w_rel_values=w_rel_values),
    }
    return {
        "schema_version": 1,
        "report": "settlement_dominance",
        "generated_utc": (
            generated_utc
            or datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
        "banner": BANNER,
        "cost_usd": 0.0,
        "api_calls": 0,
        "test_split_touched": False,
        "question": (
            "How much of the variance in creditor reward is carried by whether "
            "the negotiation settled at all, as against how good the settlement "
            "was on delay, concessions and the relationship?"
        ),
        "decisions": decisions_block(dev, test, results_dir, weights),
        "corpora": blocks,
        "asserted_versus_computed": asserted_versus_computed(blocks),
        "provenance": {
            "repo": str(repo),
            "git_rev": _git_rev(repo),
            "results_dir": str(results_dir),
            "weights_version": weights.weights_version,
            "scored_through": "negotiation.reward.score",
            "w_rel_sweep": [float(w) for w in w_rel_values],
        },
    }


# ---------------------------------------------------------------------------
# Markdown summary
# ---------------------------------------------------------------------------

def _pct(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:.2f}%"


def _num(v: Optional[float], places: int = 4) -> str:
    return "n/a" if v is None else f"{v:.{places}f}"


def render_markdown(report: dict) -> str:
    lines: list[str] = []
    add = lines.append
    add("# Settlement dominance in creditor reward")
    add("")
    add(f"Generated {report['generated_utc']}. Cost 0.00 USD, 0 API calls.")
    add("")
    add("> **" + report["banner"] + "**")
    add("")
    add(report["question"])
    add("")

    labels = [
        ("development", "Development (step1_cache + step2_cache)"),
        ("test", "Test (test_eval_cache)"),
        ("pooled", "Pooled"),
    ]
    head = str(float(W_REL_TUNED))

    add("## Records behind every figure")
    add("")
    add(
        "| Corpus | Files scanned | Unsupported schema | Mock excluded | "
        "Violations excluded | Scored | Examiner not ran | No relationship score |"
    )
    add("|---|---|---|---|---|---|---|---|")
    for key, label in labels:
        c = report["corpora"][key]["counts"]
        add(
            f"| {label} | {c['files_scanned_total']} | "
            f"{c['unsupported_schema_version_skipped']} | "
            f"{c['mock_records_excluded']} | "
            f"{c['protocol_violations_excluded']} | {c['records_scored']} | "
            f"{c['records_scored_with_examiner_not_ran']} | "
            f"{c['records_scored_with_relationship_damage_missing']} |"
        )
    add("")
    add("| Corpus | Resolutions before exclusions |")
    add("|---|---|")
    for key, label in labels:
        c = report["corpora"][key]["counts"]
        res = ", ".join(
            f"{k} {v}" for k, v in c["resolution_counts_before_exclusions"].items()
        )
        add(f"| {label} | {res} |")
    add("")
    add(
        "Records with no examiner relationship score are scored with rel = 0, "
        "the existing reward.py convention; see the decisions block."
    )
    add("")

    add(f"## Variance decomposition of creditor reward, w_rel = {W_REL_TUNED}")
    add("")
    add(report["decisions"]["decomposition_method"]["rationale"])
    add("")
    add(
        "| Corpus | N | Var(U) | X1 base settled vs broken | X2 delay | "
        "X3 concession | X4 relationship | Sum |"
    )
    add("|---|---|---|---|---|---|---|---|")
    for key, label in labels:
        vd = report["corpora"][key]["by_w_rel"][head]["variance_decomposition"]
        s = vd["shapley_share_percent_by_term"]
        add(
            f"| {label} | {vd['n_records']} | {vd['variance_creditor_reward']:.6f} | "
            f"{_pct(s['x1_base_settlement_vs_breakdown'])} | "
            f"{_pct(s['x2_delay'])} | {_pct(s['x3_concession'])} | "
            f"{_pct(s['x4_relationship'])} | "
            f"{100.0 * vd['shapley_shares_sum']:.4f}% |"
        )
    add("")
    add("### Standalone ratios Var(X_i) / Var(U), sensitivity only")
    add("")
    add(report["decisions"]["decomposition_method"]["sensitivity_reported_beside_it"])
    add("")
    add(
        "| Corpus | X1 base | X2 delay | X3 concession | X4 relationship | "
        "Sum (need not be 100%) |"
    )
    add("|---|---|---|---|---|---|")
    for key, label in labels:
        vd = report["corpora"][key]["by_w_rel"][head]["variance_decomposition"]
        s = vd["standalone_variance_ratio_percent_by_term"]
        add(
            f"| {label} | {_pct(s['x1_base_settlement_vs_breakdown'])} | "
            f"{_pct(s['x2_delay'])} | {_pct(s['x3_concession'])} | "
            f"{_pct(s['x4_relationship'])} | "
            f"{_pct(vd['standalone_ratios_sum_percent'])} |"
        )
    add("")

    add(f"## Policy-condition cells, w_rel = {W_REL_TUNED}")
    add("")
    add(report["decisions"]["cell_definition"])
    add("")
    add(
        "| Corpus | Cells | Cell size min / median / max | Pearson r | "
        "OLS slope | Intercept | R squared |"
    )
    add("|---|---|---|---|---|---|---|")
    for key, label in labels:
        pc = report["corpora"][key]["by_w_rel"][head]["policy_condition_cells"]
        reg = pc["regression"]
        add(
            f"| {label} | {pc['n_cells']} | {pc['cell_size_min']} / "
            f"{pc['cell_size_median']:.1f} / {pc['cell_size_max']} | "
            f"{_num(reg['pearson_r'])} | {_num(reg['ols_slope'])} | "
            f"{_num(reg['ols_intercept'])} | {_num(reg['r_squared'])} |"
        )
    add("")
    add(
        report["corpora"]["development"]["by_w_rel"][head]["policy_condition_cells"][
            "unequal_cell_sizes_note"
        ]
    )
    add("")

    add(f"## Creditor reward by terminal outcome, w_rel = {W_REL_TUNED}")
    add("")
    add(
        "| Corpus | Settled n | Settled mean | Settled SD | Broken down n | "
        "Broken down mean | Timeout n | Timeout mean | Non-settled n | "
        "Non-settled mean | Gap |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|")
    for key, label in labels:
        om = report["corpora"][key]["by_w_rel"][head]["outcome_means"]
        add(
            f"| {label} | {om['settled']['n']} | "
            f"{_num(om['settled']['mean_creditor_reward'])} | "
            f"{_num(om['settled']['sd_creditor_reward'])} | "
            f"{om['broken_down']['n']} | "
            f"{_num(om['broken_down']['mean_creditor_reward'])} | "
            f"{om['timeout']['n']} | "
            f"{_num(om['timeout']['mean_creditor_reward'])} | "
            f"{om['non_settled_combined']['n']} | "
            f"{_num(om['non_settled_combined']['mean_creditor_reward'])} | "
            f"{_num(om['settled_minus_non_settled_gap'])} |"
        )
    add("")
    add(report["corpora"]["development"]["by_w_rel"][head]["outcome_means"][
        "non_settled_composition_note"
    ])
    add("")

    add("## Every point of the relationship-weight sweep")
    add("")
    add(
        "The same cached negotiations re-scored at each weight. w_rel = 0 is "
        "the sceptic's case, where the relationship term is switched off "
        "entirely and X4 is identically zero."
    )
    add("")
    add(
        "| Corpus | w_rel | X1 share | X2 share | X3 share | X4 share | "
        "Pearson r | Slope | R squared | Settled mean | Non-settled mean |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|")
    for key, label in labels:
        for w in W_REL_SWEEP:
            blk = report["corpora"][key]["by_w_rel"][str(float(w))]
            s = blk["variance_decomposition"]["shapley_share_percent_by_term"]
            reg = blk["policy_condition_cells"]["regression"]
            om = blk["outcome_means"]
            add(
                f"| {label} | {w} | "
                f"{_pct(s['x1_base_settlement_vs_breakdown'])} | "
                f"{_pct(s['x2_delay'])} | {_pct(s['x3_concession'])} | "
                f"{_pct(s['x4_relationship'])} | {_num(reg['pearson_r'])} | "
                f"{_num(reg['ols_slope'])} | {_num(reg['r_squared'])} | "
                f"{_num(om['settled']['mean_creditor_reward'])} | "
                f"{_num(om['non_settled_combined']['mean_creditor_reward'])} |"
            )
    add("")

    avc = report["asserted_versus_computed"]
    add("## Asserted figures beside the computed ones")
    add("")
    add(avc["what_this_is"])
    add("")
    add(avc["tolerance_note"])
    add("")
    add(
        "| Quantity | Asserted | Development (w_rel 0.30) | Match | "
        "Test (w_rel 0.30) | Pooled (w_rel 0.30) |"
    )
    add("|---|---|---|---|---|---|")
    rows = [
        ("X1 base share, per cent", "share_percent_x1_base_settlement_vs_breakdown", 2),
        ("X4 relationship share, per cent", "share_percent_x4_relationship", 2),
        ("X2 delay share, per cent", "share_percent_x2_delay", 2),
        ("X3 concession share, per cent", "share_percent_x3_concession", 2),
        ("Pearson r across cells", "pearson_r_settlement_rate_vs_mean_reward", 4),
        ("OLS slope", "ols_slope", 4),
        ("R squared", "r_squared", 4),
        ("Mean reward, settled", "mean_creditor_reward_settled", 4),
        ("Mean reward, non-settled", "mean_creditor_reward_breakdown", 4),
        ("Record count", "n_records", 0),
    ]
    for label, key, places in rows:
        d = avc["development"][key]
        t = avc["test"][key]
        p = avc["pooled"][key]
        add(
            f"| {label} | {d['asserted']} | {_num(d['computed'], places)} | "
            f"{'yes' if d['matches_to_stated_tolerance'] else 'NO'} | "
            f"{_num(t['computed'], places)} | {_num(p['computed'], places)} |"
        )
    add("")

    add("## Decisions recorded in this report")
    add("")
    add("- Corpus definition: " + report["decisions"]["corpus_definition"]["rationale"])
    add("- Cell definition: " + report["decisions"]["cell_definition"])
    add("- Exclusions: " + report["decisions"]["exclusion_rules"])
    add(
        "- Examiner-not-ran convention: "
        + report["decisions"]["examiner_not_ran_convention"]["convention"]
    )
    add("- Seal discipline: " + report["decisions"]["seal_discipline"])
    excluded = report["decisions"]["corpus_definition"]["excluded_cache_roots"]
    if excluded:
        add("- Cache directories present but NOT read:")
        for name, info in excluded.items():
            add(
                f"    - `results/{name}` ({info['records_on_disk']} records): "
                f"{info['reason_excluded']}"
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
    p.add_argument("--out-json", default=None)
    p.add_argument("--out-md", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)

    dev = load_corpus(
        "development",
        [results_dir / r for r in DEVELOPMENT_ROOTS],
        weights=weights,
    )
    test = load_corpus(
        "test", [results_dir / r for r in TEST_ROOTS], weights=weights
    )
    report = build_report(
        dev=dev, test=test, weights=weights, results_dir=results_dir, repo=_REPO
    )

    out_json = (
        Path(args.out_json)
        if args.out_json
        else results_dir / "settlement_dominance_report.json"
    )
    out_md = (
        Path(args.out_md)
        if args.out_md
        else results_dir / "settlement_dominance_summary.md"
    )
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False))
    out_md.write_text(render_markdown(report))

    if not args.quiet:
        head = str(float(W_REL_TUNED))
        print(BANNER)
        print()
        for key in ("development", "test", "pooled"):
            blk = report["corpora"][key]
            w = blk["by_w_rel"][head]
            vd = w["variance_decomposition"]
            reg = w["policy_condition_cells"]["regression"]
            om = w["outcome_means"]
            s = vd["shapley_share_percent_by_term"]
            print(f"{key} (n={blk['counts']['records_scored']}) at w_rel={W_REL_TUNED}")
            print(
                "  shares  X1 {:.2f}%  X2 {:.2f}%  X3 {:.2f}%  X4 {:.2f}%".format(
                    s["x1_base_settlement_vs_breakdown"],
                    s["x2_delay"],
                    s["x3_concession"],
                    s["x4_relationship"],
                )
            )
            print(
                f"  cells   n={reg['n']}  r={_num(reg['pearson_r'])}  "
                f"slope={_num(reg['ols_slope'])}  R2={_num(reg['r_squared'])}"
            )
            print(
                f"  reward  settled {_num(om['settled']['mean_creditor_reward'])} "
                f"(n={om['settled']['n']})  non-settled "
                f"{_num(om['non_settled_combined']['mean_creditor_reward'])} "
                f"(n={om['non_settled_combined']['n']})"
            )
        print()
        print(f"max additive reconstruction error: "
              f"{report['corpora']['pooled']['max_additive_reconstruction_error']:.2e}")
        print(f"wrote {out_json}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
