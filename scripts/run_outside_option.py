#!/usr/bin/env python3
"""Block C: the debtor's outside option at scenario level.

The thesis argues that one variable, the debtor's outside option, governs every
result, and rests that argument on three type-level means. The payoff design
gives the variable more levels than that, because it varies with ability to pay
within a type as well as across types. A gradient is a finding where three
points are an interpretation, so this script recovers the scenario-level
gradient and reports it descriptively.

Zero cost. No negotiation is run and no API call is made. Every number is
re-scored from cached records that a paid run already produced. The sealed
test split is never loaded: scenario metadata is joined through
`splits.load_split_assignment` against the frozen benchmark, never through
`splits.load_scenarios(split="test")`, so the unlock ledger is never written.

What it computes:

C1. d_D(scenario) = b_t(type) * t_court(type) - p_ccj(ability), with every
    constant read from config/weights.json and never retyped, and with
    t_court computed exactly as `reward.score` computes it on the breakdown
    path (`batna_court_days[type] / horizon.d_max_days`). This is the debtor's
    payoff when the negotiation does not settle, so it is the debtor's outside
    option in the literal sense the reward design gives that phrase.

C2. Per test scenario, on the variant 1 register convention (protocol
    violations excluded, the pre-registered rule that `rescore_records`
    applies): mean creditor reward and settlement rate, pooled over the BO
    winners that were evaluated on that scenario pool, plus the adaptation
    gap where the block C cells exist.

C3. A three-panel SVG, hand-written because matplotlib is not in the venv.
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import rescore_records  # noqa: E402
from negotiation.config import Weights, load_weights  # noqa: E402
from negotiation.matching import matched_cells  # noqa: E402
from negotiation.schemas import Resolution  # noqa: E402
from negotiation.splits import load_split_assignment  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    TestEvalReport,
    TestEvalRow,
    load_test_eval_report,
)

Cell = tuple[str, int]

BANNER = (
    "ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was "
    "made for this file. Every creditor reward is recomputed from cached "
    "records at w_rel = 0.30 under the pre-registered violation exclusion "
    "(variant 1). The sealed test SPLIT is never loaded and the unlock "
    "ledger is never written: scenario metadata comes from "
    "splits.load_split_assignment joined against the frozen benchmark."
)

#: The central relationship weight. Every figure in this file is at this value.
W_REL: float = 0.30

#: The report the C2 pooling reads. It is the only one of the four test-side
#: report families that carries both the three-seed block A rows and the
#: optional cooperative block, so the whole pooling comes from one file.
POOL_REPORT: str = "test_eval_real_s3_report.json"

#: Marker shape per debtor type. Shape, not colour alone, so the panels
#: survive greyscale printing and colour-vision deficiency.
TYPE_MARKER: dict[str, str] = {
    "cooperative": "circle",
    "staller": "square",
    "distressed": "triangle",
}
TYPE_COLOUR: dict[str, str] = {
    "cooperative": "#1f6f8b",
    "staller": "#b3630b",
    "distressed": "#7a2f8f",
}
TYPE_ORDER: tuple[str, ...] = ("cooperative", "staller", "distressed")


# ===========================================================================
# C1. The outside option
# ===========================================================================

def court_time_fraction(weights: Weights, debtor_type: str) -> float:
    """t_court, exactly as `reward.score` computes it on the breakdown path.

    Mirrors `src/negotiation/reward.py`:

        t_court = weights.batna_court_days[scenario.debtor_type] / d_max

    with `d_max = weights.horizon.d_max_days` read at the top of `score`.
    Kept as its own function so the unit test can assert the mirror term by
    term against what `reward.score` actually returns.
    """
    return weights.batna_court_days[debtor_type] / weights.horizon.d_max_days


def outside_option_terms(
    weights: Weights, debtor_type: str, ability: str
) -> dict[str, float]:
    """The three terms of d_D, named as `reward.score` names them."""
    return {
        "b_t": weights.debtor.b_t_by_type[debtor_type],
        "t_court": court_time_fraction(weights, debtor_type),
        "p_ccj": weights.debtor.p_ccj_by_ability[ability],
    }


def outside_option(weights: Weights, debtor_type: str, ability: str) -> float:
    """d_D = b_t(type) * t_court(type) - p_ccj(ability).

    Identical, term for term, to the debtor utility `reward.score` returns on
    any non-settled record for a scenario of this (type, ability). That
    identity is the point of the quantity and is asserted in the unit tests.
    """
    t = outside_option_terms(weights, debtor_type, ability)
    return t["b_t"] * t["t_court"] - t["p_ccj"]


@dataclass(frozen=True)
class ScenarioRow:
    scenario_id: str
    debtor_type: str
    debtor_ability_to_pay: str
    d_D: float


def test_split_scenarios(
    weights: Weights,
    *,
    benchmark_path: str | Path | None = None,
    splits_path: str | Path | None = None,
) -> list[ScenarioRow]:
    """One row per test scenario, with its outside option.

    No ledger line is written: `load_split_assignment` reads data/splits.json
    and nothing else, and the held-out scenario texts are never materialised.
    """
    path = Path(benchmark_path) if benchmark_path else _REPO / "data" / "benchmark.json"
    assignment = load_split_assignment(splits_path)
    rows: list[ScenarioRow] = []
    for r in json.loads(path.read_text()):
        sid = str(r["scenario_id"])
        if assignment.get(sid) != "test":
            continue
        dt = str(r["debtor_type"])
        ab = str(r["debtor_ability_to_pay"])
        rows.append(ScenarioRow(sid, dt, ab, outside_option(weights, dt, ab)))
    if not rows:
        raise RuntimeError("test_split_scenarios: the split assignment named no test scenarios")
    return sorted(rows, key=lambda s: s.scenario_id)


def combination_table(scenarios: Sequence[ScenarioRow]) -> list[dict]:
    """The (type, ability) combinations actually present, with counts.

    The design note expected about five of the twelve possible combinations to
    survive the benchmark's ability cascade. Nothing here asserts a number:
    the table reports what is there.
    """
    seen: dict[tuple[str, str], list[str]] = {}
    for s in scenarios:
        seen.setdefault((s.debtor_type, s.debtor_ability_to_pay), []).append(s.scenario_id)
    out = []
    for (dt, ab), sids in sorted(seen.items(), key=lambda kv: kv[1][0]):
        d = next(s.d_D for s in scenarios if s.debtor_type == dt and s.debtor_ability_to_pay == ab)
        out.append(
            {
                "debtor_type": dt,
                "debtor_ability_to_pay": ab,
                "n_scenarios": len(sids),
                "d_D": d,
                "scenario_ids": sorted(sids),
            }
        )
    return sorted(out, key=lambda r: r["d_D"])


# ===========================================================================
# C2. Pooling over the BO winners
# ===========================================================================

#: Which rows are pooled on which scenario pool, and over which seeds.
#:
#: The seed sets differ by pool as a property of the paid runs, not a choice
#: made here: block A was re-run at three seeds, the optional cooperative block
#: only ever at two. Both are stated in the provenance of every output, so a
#: three-seed mean is never silently compared with a two-seed one.
POOL_SPEC: dict[str, dict[str, Any]] = {
    "staller": {
        "family": "A",
        "labels": ("bo_s1", "bo_s2", "bo_s3"),
        "seeds": (1, 2, 3),
        "note": "block A staller: the three staller-tuned BO winners on their own condition",
    },
    "distressed": {
        "family": "A",
        "labels": ("bo_d1", "bo_d2", "bo_d3"),
        "seeds": (1, 2, 3),
        "note": "block A distressed: the three distressed-tuned BO winners on their own condition",
    },
    "cooperative": {
        "family": "optional_cooperative",
        "labels": ("bo_s1", "bo_s2", "bo_s3", "bo_d1", "bo_d2", "bo_d3"),
        "seeds": (1, 2),
        "note": "optional cooperative block: all six BO winners, both trios, on the cooperative pool",
    },
}

#: The adaptation gap pairings. Both sides live inside block C, whose frozen
#: creditor is bo_s2 on the staller pool and bo_d2 on the distressed pool, so
#: "bo_s2 against br_s2" is the block C `fixed-debtor-v2` row minus the block C
#: `br_s2` row: the same creditor against the fixed and the best-responding
#: debtor. This is the pre-registered RQ4 estimator, whose S3 values the
#: register's regression checks pin at -0.0585 (staller) and +0.1754
#: (distressed). Taking the minuend from block A instead would change the
#: debtor on one side of a paired contrast.
GAP_SPEC: dict[str, dict[str, Any]] = {
    "staller": {
        "fixed_label": "fixed-debtor-v2",
        "br_label": "br_s2",
        "frozen_creditor": "bo_s2",
        "seeds": (1, 2, 3),
    },
    "distressed": {
        "fixed_label": "fixed-debtor-v2",
        "br_label": "br_d1",
        "frozen_creditor": "bo_d2",
        "seeds": (1, 2, 3),
    },
}


def _row(report: TestEvalReport, family: str, condition: str, label: str) -> TestEvalRow:
    return report.one(family=family, condition=condition, label=label)


def _restrict(row: TestEvalRow, seeds: Sequence[int]) -> TestEvalRow:
    return row if tuple(row.seeds) == tuple(seeds) else row.restrict_seeds(seeds)


@dataclass(frozen=True)
class RowScoring:
    """One evaluated row, scored per cell and summarised per scenario."""

    row: TestEvalRow
    per_cell_creditor: dict[Cell, float]
    settled: dict[Cell, bool]
    violations: tuple[Cell, ...]

    def scenario_reward(self) -> dict[str, float]:
        acc: dict[str, list[float]] = {}
        for (sid, _), v in self.per_cell_creditor.items():
            acc.setdefault(sid, []).append(v)
        return {k: sum(v) / len(v) for k, v in acc.items()}

    def scenario_settlement(self) -> dict[str, float]:
        acc: dict[str, list[float]] = {}
        for (sid, _), v in self.settled.items():
            acc.setdefault(sid, []).append(1.0 if v else 0.0)
        return {k: sum(v) / len(v) for k, v in acc.items()}


def score_row(row: TestEvalRow, *, weights: Weights, w_rel: float = W_REL) -> RowScoring:
    """Read one row's cached records and score them at `w_rel`.

    Rewards come from `analysis.rescore_records`, which applies the
    pre-registered exclusion itself; the settlement indicator is taken from
    the same surviving cells so the two statistics share one denominator.
    """
    records = row.records()
    scoring = rescore_records(records, weights=weights, w_rel=w_rel)
    excluded = set(scoring.excluded_violation_cells)
    settled = {
        cell: records[cell].derived_outcomes.resolution == Resolution.SETTLED
        for cell in records
        if cell not in excluded
    }
    return RowScoring(
        row=row,
        per_cell_creditor=dict(scoring.per_cell_creditor),
        settled=settled,
        violations=tuple(sorted(excluded)),
    )


def pool_over_winners(scorings: Sequence[RowScoring]) -> dict[str, dict[str, Any]]:
    """Pool per scenario, equal weight per winner.

    A choice, stated rather than made silently. Each winner's own per-scenario
    mean over seeds is formed first and the winners are then averaged, so a
    winner that lost a cell to a protocol violation still counts once rather
    than counting slightly less. The flat cell mean is carried alongside as
    `*_cell_pooled` so the alternative convention is auditable; the two differ
    only where a violation makes the cell counts uneven.
    """
    per_winner_reward: dict[str, dict[str, float]] = {}
    per_winner_settle: dict[str, dict[str, float]] = {}
    flat_reward: dict[str, list[float]] = {}
    flat_settle: dict[str, list[float]] = {}
    for sc in scorings:
        per_winner_reward[sc.row.label] = sc.scenario_reward()
        per_winner_settle[sc.row.label] = sc.scenario_settlement()
        for (sid, _), v in sc.per_cell_creditor.items():
            flat_reward.setdefault(sid, []).append(v)
        for (sid, _), v in sc.settled.items():
            flat_settle.setdefault(sid, []).append(1.0 if v else 0.0)

    sids = sorted({sid for m in per_winner_reward.values() for sid in m})
    out: dict[str, dict[str, Any]] = {}
    for sid in sids:
        rw = [m[sid] for m in per_winner_reward.values() if sid in m]
        st = [m[sid] for m in per_winner_settle.values() if sid in m]
        out[sid] = {
            "mean_creditor_reward": sum(rw) / len(rw),
            "settlement_rate": sum(st) / len(st),
            "n_winners": len(rw),
            "n_cells": len(flat_reward[sid]),
            "mean_creditor_reward_cell_pooled": sum(flat_reward[sid]) / len(flat_reward[sid]),
            "settlement_rate_cell_pooled": sum(flat_settle[sid]) / len(flat_settle[sid]),
            "per_winner_mean_creditor_reward": {
                lab: m[sid] for lab, m in sorted(per_winner_reward.items()) if sid in m
            },
        }
    return out


def adaptation_gap(
    report: TestEvalReport,
    condition: str,
    *,
    weights: Weights,
    w_rel: float = W_REL,
) -> dict[str, Any]:
    """The frozen creditor's loss when the debtor best-responds, per scenario.

    Matched through `matching.matched_cells` under the pre-registered
    `both_sides` rule: a cell is kept only when it is present and clean on
    both sides. Positive means the creditor scores WORSE against the
    best-responding debtor, i.e. the debtor adapted successfully.
    """
    spec = GAP_SPEC[condition]
    fixed = _restrict(_row(report, "C", condition, spec["fixed_label"]), spec["seeds"])
    br = _restrict(_row(report, "C", condition, spec["br_label"]), spec["seeds"])
    rec_a = fixed.records()
    rec_b = br.records()
    mc = matched_cells(rec_a, rec_b, drop_rule="both_sides")
    kept = list(mc.kept)
    score_a = rescore_records({c: rec_a[c] for c in kept}, weights=weights, w_rel=w_rel)
    score_b = rescore_records({c: rec_b[c] for c in kept}, weights=weights, w_rel=w_rel)
    per_scen: dict[str, list[float]] = {}
    for cell in kept:
        per_scen.setdefault(cell[0], []).append(
            score_a.per_cell_creditor[cell] - score_b.per_cell_creditor[cell]
        )
    by_scen = {k: sum(v) / len(v) for k, v in sorted(per_scen.items())}
    return {
        "condition": condition,
        "definition": (
            f"{spec['frozen_creditor']} against the fixed debtor MINUS "
            f"{spec['frozen_creditor']} against {spec['br_label']}; both sides are "
            "block C rows sharing the same frozen creditor, so only the debtor differs"
        ),
        "frozen_creditor": spec["frozen_creditor"],
        "fixed_row": fixed.to_provenance(),
        "br_row": br.to_provenance(),
        "seeds": list(spec["seeds"]),
        "drop_rule": mc.drop_rule,
        "n_matched_cells": mc.n_kept,
        "n_dropped": mc.n_dropped,
        "dropped": [dict(d, cell=list(d["cell"])) for d in mc.dropped],
        "seeds_averaged_mean": (sum(by_scen.values()) / len(by_scen)) if by_scen else None,
        "by_scenario": by_scen,
    }


# ===========================================================================
# Cross-check against the variant 1 register
# ===========================================================================

def register_index(path: Path) -> dict[tuple[str, int, str], dict]:
    reg = json.loads(path.read_text())
    idx: dict[tuple[str, int, str], dict] = {}
    for r in reg["rows"]:
        idx[(str(r["scenario_id"]), int(r["seed"]), str(r["policy_hash"])[:12])] = r
    return idx


def crosscheck_register(
    scorings: Iterable[RowScoring], index: Mapping[tuple[str, int, str], dict]
) -> dict[str, Any]:
    """Assert this file's per-cell rewards match the register's, to 1e-9.

    The register is the pinned variant 1 artefact. Re-scoring from the cache and
    then proving equality with it is stronger than reading it: it shows the
    pooling below is built on the same records under the same exclusion, and it
    fails loudly if the register is regenerated underneath.
    """
    checked = 0
    mismatches: list[dict] = []
    not_found: list[list] = []
    for sc in scorings:
        h12 = sc.row.policy_hash[:12]
        for cell, value in sorted(sc.per_cell_creditor.items()):
            key = (cell[0], cell[1], h12)
            reg = index.get(key)
            if reg is None:
                not_found.append([cell[0], cell[1], h12])
                continue
            checked += 1
            got = reg.get("creditor_reward_w030")
            if got is None or abs(float(got) - value) > 1e-9:
                mismatches.append(
                    {"cell": [cell[0], cell[1]], "policy_hash12": h12,
                     "register": got, "recomputed": value}
                )
    return {
        "what": (
            "Every per-cell creditor reward used below, checked against "
            "results/matched_cells_register.json (variant 1) to 1e-9."
        ),
        "n_cells_checked": checked,
        "n_cells_not_in_register": len(not_found),
        "cells_not_in_register": not_found[:12],
        "n_mismatches": len(mismatches),
        "mismatches": mismatches[:12],
        "agrees": not mismatches and not not_found,
    }


# ===========================================================================
# Rank correlation
# ===========================================================================

def average_ranks(values: Sequence[float]) -> list[float]:
    """Ranks, ascending, ties resolved by the average of the tied ranks.

    Ties are the norm here, not the exception: d_D takes one of five values
    across fifty scenarios, so the tie convention drives the coefficient and
    is written out rather than delegated.
    """
    vals = [float(v) for v in values]
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _pearson(x: Sequence[float], y: Sequence[float]) -> float:
    n = len(x)
    if n != len(y) or n < 2:
        raise ValueError("_pearson: need two equal-length series of length >= 2")
    mx = sum(x) / n
    my = sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0.0 or syy <= 0.0:
        return float("nan")
    return sxy / math.sqrt(sxx * syy)


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman rank correlation, ties by average rank, with no p-value.

    Deliberately no p-value: this whole block is descriptive, the scenarios
    within a d_D level are not independent draws from anything the design
    models, and a p-value would invite exactly the inferential reading the
    instruction forbids.
    """
    return _pearson(average_ranks(x), average_ranks(y))


# ===========================================================================
# The SVG
# ===========================================================================

def _esc(s: Any) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _marker(shape: str, cx: float, cy: float, colour: str, r: float = 3.6) -> str:
    style = f'fill="none" stroke="{colour}" stroke-width="1.4"'
    if shape == "circle":
        return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.1f}" {style} />'
    if shape == "square":
        h = r * 0.92
        return (
            f'<rect x="{cx - h:.2f}" y="{cy - h:.2f}" width="{2 * h:.2f}" '
            f'height="{2 * h:.2f}" {style} />'
        )
    if shape == "triangle":
        pts = (
            f"{cx:.2f},{cy - r * 1.15:.2f} {cx - r * 1.06:.2f},{cy + r * 0.74:.2f} "
            f"{cx + r * 1.06:.2f},{cy + r * 0.74:.2f}"
        )
        return f'<polygon points="{pts}" {style} />'
    raise ValueError(f"unknown marker shape {shape!r}")


def _wrap(text: str, width: int) -> list[str]:
    """Greedy word wrap. SVG has no text flow, so the caption wraps here."""
    words = str(text).split()
    if not words:
        return [""]
    lines = [words[0]]
    for word in words[1:]:
        if len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] = f"{lines[-1]} {word}"
        else:
            lines.append(word)
    return lines


def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


@dataclass(frozen=True)
class PanelPoint:
    scenario_id: str
    debtor_type: str
    x: float
    y: float


def _panel(
    *,
    x0: float,
    y0: float,
    w: float,
    h: float,
    title: str,
    ylabel: str,
    points: Sequence[PanelPoint],
    rho: float,
    y_fmt: str = "{:.3f}",
) -> str:
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    xlo, xhi = min(xs), max(xs)
    pad_x = (xhi - xlo) * 0.10 or 0.1
    xlo, xhi = xlo - pad_x, xhi + pad_x
    ylo, yhi = min(ys), max(ys)
    pad_y = (yhi - ylo) * 0.12 or 0.1
    ylo, yhi = ylo - pad_y, yhi + pad_y

    def sx(v: float) -> float:
        return x0 + (v - xlo) / (xhi - xlo) * w

    def sy(v: float) -> float:
        return y0 + h - (v - ylo) / (yhi - ylo) * h

    out: list[str] = []
    out.append(f'<text x="{x0:.1f}" y="{y0 - 40:.1f}" class="ptitle">{_esc(title)}</text>')
    out.append(
        f'<text x="{x0:.1f}" y="{y0 - 26:.1f}" class="sub">Spearman rho = '
        f"{rho:.3f} across {len(points)} scenarios (ties by average rank)</text>"
    )
    out.append(
        f'<text x="{x0:.1f}" y="{y0 - 13:.1f}" class="sub">DESCRIPTIVE ONLY, no p-value</text>'
    )
    out.append(
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" '
        'fill="#ffffff" stroke="#9a9a9a" stroke-width="1" />'
    )
    for t in _ticks(xlo, xhi):
        cx = sx(t)
        out.append(
            f'<line x1="{cx:.2f}" y1="{y0 + h:.1f}" x2="{cx:.2f}" '
            f'y2="{y0 + h + 4:.1f}" stroke="#9a9a9a" stroke-width="1" />'
        )
        out.append(
            f'<text x="{cx:.2f}" y="{y0 + h + 16:.1f}" class="tick" '
            f'text-anchor="middle">{t:.2f}</text>'
        )
    for t in _ticks(ylo, yhi):
        cy = sy(t)
        out.append(
            f'<line x1="{x0 - 4:.1f}" y1="{cy:.2f}" x2="{x0:.1f}" y2="{cy:.2f}" '
            'stroke="#9a9a9a" stroke-width="1" />'
        )
        out.append(
            f'<text x="{x0 - 7:.1f}" y="{cy + 3.5:.2f}" class="tick" '
            f'text-anchor="end">{y_fmt.format(t)}</text>'
        )
    if ylo < 0.0 < yhi:
        cy = sy(0.0)
        out.append(
            f'<line x1="{x0:.1f}" y1="{cy:.2f}" x2="{x0 + w:.1f}" y2="{cy:.2f}" '
            'stroke="#c0c0c0" stroke-width="1" stroke-dasharray="3,3" />'
        )
    out.append(
        f'<text x="{x0 + w / 2:.1f}" y="{y0 + h + 62:.1f}" class="axis" '
        'text-anchor="middle">debtor outside option d_D</text>'
    )
    out.append(
        f'<text transform="translate({x0 - 46:.1f},{y0 + h / 2:.1f}) rotate(-90)" '
        f'class="axis" text-anchor="middle">{_esc(ylabel)}</text>'
    )

    # Points, spread deterministically inside each d_D level so the reader can
    # count them. The spread is cosmetic and the caption says so: every point at
    # a level shares one x value. A band's half-width is capped at 42% of the
    # distance to the nearest neighbouring level, so the two staller levels
    # (0.10 apart) and the two distressed ones (0.05) stay visibly separate.
    by_level: dict[float, list[PanelPoint]] = {}
    for p in points:
        by_level.setdefault(p.x, []).append(p)
    order = sorted(by_level)
    # One faint vertical guide per level, drawn before the markers. Without it
    # the two distressed levels (0.05 apart) read as a single cloud, which is
    # precisely the ambiguity this panel exists to remove.
    for level in order:
        gx = sx(level)
        out.append(
            f'<line x1="{gx:.2f}" y1="{y0:.1f}" x2="{gx:.2f}" y2="{y0 + h:.1f}" '
            'stroke="#d8d8d8" stroke-width="1" stroke-dasharray="2,4" />'
        )
    for idx, level in enumerate(order):
        cx0 = sx(level)
        neighbours = [abs(sx(o) - cx0) for j, o in enumerate(order) if j != idx]
        cap = min(neighbours) * 0.42 if neighbours else w * 0.06
        band = max(3.0, min(w * 0.055, 26.0, cap))
        group = sorted(by_level[level], key=lambda p: p.scenario_id)
        k = len(group)
        for i, p in enumerate(group):
            off = 0.0 if k == 1 else (i / (k - 1) - 0.5) * 2.0 * band
            out.append(
                _marker(
                    TYPE_MARKER[p.debtor_type],
                    cx0 + off,
                    sy(p.y),
                    TYPE_COLOUR[p.debtor_type],
                    r=3.0,
                )
            )
        mean_y = sum(p.y for p in group) / k
        out.append(
            f'<line x1="{cx0 - band - 4:.2f}" y1="{sy(mean_y):.2f}" '
            f'x2="{cx0 + band + 4:.2f}" y2="{sy(mean_y):.2f}" stroke="#1a1a1a" '
            'stroke-width="1.8" />'
        )
        # Exact level position, and the count. Counts alternate between two
        # rows so adjacent levels never overprint each other.
        out.append(
            f'<line x1="{cx0:.2f}" y1="{y0 + h:.1f}" x2="{cx0:.2f}" '
            f'y2="{y0 + h + 6:.1f}" stroke="#1a1a1a" stroke-width="1.2" />'
        )
        row_y = y0 + h + (30.0 if idx % 2 == 0 else 44.0)
        out.append(
            f'<text x="{cx0:.2f}" y="{row_y:.1f}" class="count" '
            f'text-anchor="middle">n = {k}</text>'
        )
    return "\n".join(out)


def build_svg(payload: Mapping[str, Any]) -> str:
    scen = {s["scenario_id"]: s for s in payload["scenarios"]}

    def panel_points(key: str) -> list[PanelPoint]:
        pts = []
        for sid, s in sorted(scen.items()):
            v = s.get(key)
            if v is None:
                continue
            pts.append(PanelPoint(sid, s["debtor_type"], s["d_D"], float(v)))
        return pts

    panels = [
        ("(i) mean creditor reward", "mean creditor reward (w_rel 0.30)",
         "mean_creditor_reward", "{:.3f}"),
        ("(ii) settlement rate", "settlement rate", "settlement_rate", "{:.2f}"),
        ("(iii) adaptation gap", "adaptation gap (fixed minus best response)",
         "adaptation_gap", "{:.3f}"),
    ]

    width, height = 1620, 720
    px0, py0, pw, ph = 96.0, 180.0, 420.0, 300.0
    gap = 80.0

    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
    )
    parts.append(
        "<style>text{font-family:'DejaVu Sans',Helvetica,Arial,sans-serif;"
        "fill:#1a1a1a}.title{font-size:16px;font-weight:bold}"
        ".sub{font-size:10px;fill:#444444}.ptitle{font-size:12px;font-weight:bold}"
        ".axis{font-size:11px}.tick{font-size:9px;fill:#444444}"
        ".count{font-size:9px;fill:#1a1a1a;font-weight:bold}"
        ".legend{font-size:11px}.cap{font-size:9.5px;fill:#333333}</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#ffffff" />')
    parts.append(
        '<text x="24" y="26" class="title">The debtor\'s outside option at scenario '
        "level, DESCRIPTIVE ONLY</text>"
    )
    header = [
        "d_D = b_t(type) x t_court(type) - p_ccj(ability), with every constant read "
        "from config/weights.json and t_court exactly as reward.score computes it.",
        payload["provenance"]["pooling_convention"],
        payload["provenance"]["seed_sets_line"],
    ]
    hy = 44.0
    for line in header:
        parts.append(f'<text x="24" y="{hy:.1f}" class="sub">{_esc(line)}</text>')
        hy += 15.0

    ly = hy + 8.0
    lx = 24.0
    for dt in TYPE_ORDER:
        parts.append(_marker(TYPE_MARKER[dt], lx + 6, ly, TYPE_COLOUR[dt], r=3.6))
        parts.append(
            f'<text x="{lx + 18:.1f}" y="{ly + 3.5:.1f}" class="legend">'
            f"{_esc(dt)}</text>"
        )
        lx += 150.0
    parts.append(
        f'<line x1="{lx + 2:.1f}" y1="{ly:.1f}" x2="{lx + 26:.1f}" y2="{ly:.1f}" '
        'stroke="#1a1a1a" stroke-width="1.8" />'
    )
    parts.append(
        f'<text x="{lx + 32:.1f}" y="{ly + 3.5:.1f}" class="legend">'
        "level mean (unweighted mean of that level's scenarios)</text>"
    )

    for i, (title, ylabel, key, fmt) in enumerate(panels):
        pts = panel_points(key)
        rho = payload["spearman"][key]
        parts.append(
            _panel(
                x0=px0 + i * (pw + gap),
                y0=py0,
                w=pw,
                h=ph,
                title=title,
                ylabel=ylabel,
                points=pts,
                rho=float(rho),
                y_fmt=fmt,
            )
        )

    cap_y = py0 + ph + 92
    for line in payload["caption_lines"]:
        for chunk in _wrap(line, 215):
            parts.append(f'<text x="24" y="{cap_y:.1f}" class="cap">{_esc(chunk)}</text>')
            cap_y += 13
        cap_y += 2
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ===========================================================================
# Report assembly
# ===========================================================================

def _git_commit(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - provenance nicety only
        return "unknown"


def build_payload(
    *,
    repo: Path = _REPO,
    weights_path: str | Path | None = None,
    generated_utc: Optional[str] = None,
) -> dict[str, Any]:
    weights = load_weights(weights_path or repo / "config" / "weights.json")
    scenarios = test_split_scenarios(weights)
    combos = combination_table(scenarios)

    report = load_test_eval_report(repo / "results" / POOL_REPORT)
    reg_idx = register_index(repo / "results" / "matched_cells_register.json")

    pools: dict[str, Any] = {}
    pooled: dict[str, dict[str, Any]] = {}
    all_scorings: list[RowScoring] = []
    for condition in ("cooperative", "distressed", "staller"):
        spec = POOL_SPEC[condition]
        rows = [
            _restrict(_row(report, spec["family"], condition, lab), spec["seeds"])
            for lab in spec["labels"]
        ]
        scorings = [score_row(r, weights=weights) for r in rows]
        all_scorings += scorings
        pooled.update(pool_over_winners(scorings))
        pools[condition] = {
            "note": spec["note"],
            "source_report": POOL_REPORT,
            "family": spec["family"],
            "labels_pooled": list(spec["labels"]),
            "seeds": list(spec["seeds"]),
            "n_scenarios": len(rows[0].scenario_ids),
            "rows": [sc.row.to_provenance() for sc in scorings],
            "n_violation_cells_excluded": sum(len(sc.violations) for sc in scorings),
            "violation_cells_excluded": [
                {"label": sc.row.label, "cell": list(c)}
                for sc in scorings for c in sc.violations
            ],
        }

    gaps = {c: adaptation_gap(report, c, weights=weights) for c in ("distressed", "staller")}
    gap_by_scen: dict[str, float] = {}
    for g in gaps.values():
        gap_by_scen.update(g["by_scenario"])

    scen_out: list[dict[str, Any]] = []
    for s in scenarios:
        p = pooled.get(s.scenario_id)
        if p is None:
            raise RuntimeError(
                f"build_payload: test scenario {s.scenario_id} was not covered by any "
                "pooled BO row; refusing to publish a partial gradient"
            )
        scen_out.append(
            {
                "scenario_id": s.scenario_id,
                "debtor_type": s.debtor_type,
                "debtor_ability_to_pay": s.debtor_ability_to_pay,
                "d_D": s.d_D,
                "mean_creditor_reward": p["mean_creditor_reward"],
                "settlement_rate": p["settlement_rate"],
                "adaptation_gap": gap_by_scen.get(s.scenario_id),
                "n_winners_pooled": p["n_winners"],
                "n_cells_pooled": p["n_cells"],
                "mean_creditor_reward_cell_pooled": p["mean_creditor_reward_cell_pooled"],
                "settlement_rate_cell_pooled": p["settlement_rate_cell_pooled"],
                "per_winner_mean_creditor_reward": p["per_winner_mean_creditor_reward"],
            }
        )

    rho: dict[str, float] = {}
    npanel: dict[str, int] = {}
    for key in ("mean_creditor_reward", "settlement_rate", "adaptation_gap"):
        pairs = [(r["d_D"], r[key]) for r in scen_out if r[key] is not None]
        rho[key] = spearman([a for a, _ in pairs], [b for _, b in pairs])
        npanel[key] = len(pairs)

    levels: list[dict[str, Any]] = []
    for c in combos:
        members = [r for r in scen_out if r["d_D"] == c["d_D"]]
        gap_members = [r["adaptation_gap"] for r in members if r["adaptation_gap"] is not None]
        levels.append(
            {
                "d_D": c["d_D"],
                "debtor_type": c["debtor_type"],
                "debtor_ability_to_pay": c["debtor_ability_to_pay"],
                "n_scenarios": c["n_scenarios"],
                "mean_creditor_reward": sum(r["mean_creditor_reward"] for r in members) / len(members),
                "settlement_rate": sum(r["settlement_rate"] for r in members) / len(members),
                "adaptation_gap": (sum(gap_members) / len(gap_members)) if gap_members else None,
                "n_scenarios_with_adaptation_gap": len(gap_members),
            }
        )

    seed_line = (
        "Seed sets: staller pool seeds {1, 2, 3}; distressed pool seeds {1, 2, 3}; "
        "cooperative pool seeds {1, 2} (the optional cooperative block was only "
        "ever run at two seeds). Adaptation gap at seeds {1, 2, 3}."
    )
    pooling_line = (
        "Creditor reward and settlement rate pooled over the BO winners evaluated on "
        "each pool, equal weight per winner, at w_rel = 0.30, variant 1 exclusion."
    )

    provenance = {
        "banner": BANNER,
        "register": "results/matched_cells_register.json (variant 1: protocol violations excluded)",
        "exclusion_variant": "variant 1",
        "exclusion_rule": (
            "analysis.rescore_records drops every cell whose stored resolution is "
            "protocol_violation (2026-07-23 ruling, re-affirmed 2026-07-30 ruling 5); "
            "the 2026-09-02 ruling fixed variant 1 as final"
        ),
        "w_rel": W_REL,
        "weights": "config/weights.json (preregistered-2026-07-30)",
        "pool_report": POOL_REPORT,
        "cache_root": str(report.cache_root.relative_to(repo)),
        "pooling_convention": pooling_line,
        "seed_sets_line": seed_line,
        "seed_sets": {c: list(POOL_SPEC[c]["seeds"]) for c in sorted(POOL_SPEC)},
        "matching": "negotiation.matching.matched_cells, drop_rule='both_sides' (pre-registered)",
        "scoring": "negotiation.analysis.rescore_records via negotiation.reward.score",
        "split_access": (
            "splits.load_split_assignment only; splits.load_scenarios(split='test') is "
            "NEVER called and results/test_set_ledger.md is never written"
        ),
        "labelling": (
            "DESCRIPTIVE ONLY. No p-values, no inference, no causal claim. The "
            "scenarios inside one d_D level share a type and an ability by "
            "construction and are not independent draws."
        ),
        "api_calls": 0,
        "git_commit": _git_commit(repo),
    }

    caption_lines = [
        "DESCRIPTIVE ONLY. d_D is the debtor's breakdown payoff, identical term for term to the "
        "debtor utility reward.score returns on any non-settled record of that scenario.",
        pooling_line,
        seed_line,
        "Adaptation gap = the block C frozen creditor (bo_s2 on staller, bo_d2 on distressed) against the "
        "fixed debtor MINUS the same creditor against a best-responding debtor (br_s2, br_d1), matched cells, "
        "both_sides rule. Positive means the debtor's adaptation cost the creditor.",
        "Cooperative scenarios have no block C cells, so panel (iii) covers the staller and distressed pools only.",
        "Horizontal spread inside a level is cosmetic: every point at a level shares one d_D. The heavy bar is the "
        "level mean. n at each level is printed on the axis so a many-level thin gradient is distinguishable from a "
        "few-level one.",
    ]

    payload: dict[str, Any] = {
        "generated_utc": generated_utc or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "what": (
            "Block C: the debtor's outside option d_D at scenario level, against pooled "
            "BO-winner creditor reward, settlement rate and the adaptation gap."
        ),
        "provenance": provenance,
        "outside_option": {
            "formula": "d_D = b_t(type) * t_court(type) - p_ccj(ability)",
            "t_court": "batna_court_days[type] / horizon.d_max_days, exactly as reward.score computes it",
            "d_max_days": weights.horizon.d_max_days,
            "b_t_by_type": dict(weights.debtor.b_t_by_type),
            "batna_court_days": dict(weights.batna_court_days),
            "p_ccj_by_ability": dict(weights.debtor.p_ccj_by_ability),
            "n_combinations_possible": (
                len(weights.debtor.b_t_by_type) * len(weights.debtor.p_ccj_by_ability)
            ),
            "n_combinations_present_in_test_split": len(combos),
            "combinations_present": combos,
        },
        "pools": pools,
        "adaptation_gap": gaps,
        "register_crosscheck": crosscheck_register(all_scorings, reg_idx),
        "levels": levels,
        "scenarios": scen_out,
        "spearman": rho,
        "spearman_n": npanel,
        "spearman_note": (
            "Ties by average rank. No p-values: descriptive only, and d_D takes five "
            "values across fifty scenarios so the tie structure, not sampling, drives "
            "the coefficient."
        ),
        "caption_lines": caption_lines,
    }
    return payload


def build_markdown(payload: Mapping[str, Any]) -> str:
    p = payload["provenance"]
    oo = payload["outside_option"]
    L: list[str] = []
    L.append("# The debtor's outside option at scenario level")
    L.append("")
    L.append(f"*Generated {payload['generated_utc']}. DESCRIPTIVE ONLY.*")
    L.append("")
    L.append("## Provenance")
    L.append("")
    L.append(f"- {p['banner']}")
    L.append(f"- Register: {p['register']}.")
    L.append(f"- Exclusion rule: {p['exclusion_rule']}.")
    L.append(f"- Weights: {p['weights']}, w_rel = {p['w_rel']}.")
    L.append(f"- Rows read through `negotiation.test_eval_loader` from `results/{p['pool_report']}`; "
             f"cache root `{p['cache_root']}`.")
    L.append(f"- Scoring: {p['scoring']}. Matching: {p['matching']}.")
    L.append(f"- Pooling convention: {p['pooling_convention']}")
    L.append(f"- {p['seed_sets_line']}")
    L.append(f"- Seal: {p['split_access']}.")
    L.append(f"- Labelling: {p['labelling']}")
    L.append(f"- API calls: {p['api_calls']}. Repository commit `{p['git_commit']}`.")
    L.append("")
    cc = payload["register_crosscheck"]
    L.append(f"- Register cross-check: {cc['n_cells_checked']} per-cell rewards compared to the "
             f"variant 1 register, {cc['n_mismatches']} mismatches, "
             f"{cc['n_cells_not_in_register']} cells absent from it. Agrees: {cc['agrees']}.")
    L.append("")
    L.append("## C1. The outside option")
    L.append("")
    L.append(f"`{oo['formula']}`, with `t_court = {oo['t_court']}` and "
             f"`d_max_days = {oo['d_max_days']}`. Every constant is read from "
             "`config/weights.json`; none is retyped here.")
    L.append("")
    L.append(f"{oo['n_combinations_possible']} (type, ability) combinations are possible. "
             f"**{oo['n_combinations_present_in_test_split']} are present in the test split**, "
             "because the benchmark's ability cascade ties ability to type:")
    L.append("")
    L.append("| debtor type | ability to pay | n scenarios | b_t | t_court | p_ccj | d_D |")
    L.append("|---|---|---:|---:|---:|---:|---:|")
    for c in oo["combinations_present"]:
        bt = oo["b_t_by_type"][c["debtor_type"]]
        tc = oo["batna_court_days"][c["debtor_type"]] / oo["d_max_days"]
        pc = oo["p_ccj_by_ability"][c["debtor_ability_to_pay"]]
        L.append(
            f"| {c['debtor_type']} | {c['debtor_ability_to_pay']} | {c['n_scenarios']} | "
            f"{bt:.2f} | {tc:.6f} | {pc:.2f} | {c['d_D']:+.6f} |"
        )
    L.append("")
    L.append("## C2. Pooled outcomes per d_D level")
    L.append("")
    L.append("| d_D | type | ability | n | mean creditor reward | settlement rate | "
             "adaptation gap | n with gap |")
    L.append("|---:|---|---|---:|---:|---:|---:|---:|")
    for lv in payload["levels"]:
        gap = "n/a" if lv["adaptation_gap"] is None else f"{lv['adaptation_gap']:+.4f}"
        L.append(
            f"| {lv['d_D']:+.4f} | {lv['debtor_type']} | {lv['debtor_ability_to_pay']} | "
            f"{lv['n_scenarios']} | {lv['mean_creditor_reward']:.4f} | "
            f"{lv['settlement_rate']:.4f} | {gap} | {lv['n_scenarios_with_adaptation_gap']} |"
        )
    L.append("")
    L.append("### Rows pooled, per scenario pool")
    L.append("")
    for cond in sorted(payload["pools"]):
        pool = payload["pools"][cond]
        L.append(f"- **{cond}** ({pool['n_scenarios']} scenarios): {pool['note']}. Rows "
                 f"`{'`, `'.join(pool['labels_pooled'])}` from family `{pool['family']}` of "
                 f"`{pool['source_report']}`, seeds {{{', '.join(str(s) for s in pool['seeds'])}}}, "
                 f"{pool['n_violation_cells_excluded']} violation cell(s) excluded.")
    L.append("")
    for cond in sorted(payload["adaptation_gap"]):
        g = payload["adaptation_gap"][cond]
        L.append(f"- **adaptation gap, {cond}**: {g['definition']}; seeds "
                 f"{{{', '.join(str(s) for s in g['seeds'])}}}, drop rule `{g['drop_rule']}`, "
                 f"{g['n_matched_cells']} matched cells, {g['n_dropped']} dropped; "
                 f"seeds-averaged mean {g['seeds_averaged_mean']:+.4f}.")
    L.append("")
    L.append("## C3. Rank correlation across scenarios")
    L.append("")
    L.append("| panel | y | n scenarios | Spearman rho |")
    L.append("|---|---|---:|---:|")
    names = {
        "mean_creditor_reward": ("(i)", "mean creditor reward"),
        "settlement_rate": ("(ii)", "settlement rate"),
        "adaptation_gap": ("(iii)", "adaptation gap"),
    }
    for key, (num, lab) in names.items():
        L.append(f"| {num} | {lab} | {payload['spearman_n'][key]} | "
                 f"{payload['spearman'][key]:+.4f} |")
    L.append("")
    L.append(f"*{payload['spearman_note']}*")
    L.append("")
    L.append("## Reading the panel")
    L.append("")
    for line in payload["caption_lines"]:
        L.append(f"- {line}")
    L.append("")
    L.append("Figure: `results/figures/outside_option_scenario.svg`. "
             "Data: `results/outside_option_scenario.json`.")
    L.append("")
    return "\n".join(L)


def write_outputs(payload: Mapping[str, Any], *, repo: Path = _REPO) -> dict[str, Path]:
    results = repo / "results"
    figures = results / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    j = results / "outside_option_scenario.json"
    m = results / "outside_option_scenario_summary.md"
    s = figures / "outside_option_scenario.svg"
    j.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    m.write_text(build_markdown(payload))
    s.write_text(build_svg(payload))
    return {"json": j, "markdown": m, "svg": s}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", default=str(_REPO))
    ap.add_argument(
        "--generated-utc",
        default=None,
        help="Pin the timestamp, for the determinism test.",
    )
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    payload = build_payload(repo=repo, generated_utc=args.generated_utc)

    cc = payload["register_crosscheck"]
    if not cc["agrees"]:
        print("REGISTER CROSS-CHECK FAILED", file=sys.stderr)
        print(json.dumps(cc, indent=2)[:4000], file=sys.stderr)
        return 2

    if not args.no_write:
        paths = write_outputs(payload, repo=repo)
        for k, v in paths.items():
            print(f"wrote {k}: {v.relative_to(repo)}")

    oo = payload["outside_option"]
    print()
    print(f"(type, ability) combinations present in the test split: "
          f"{oo['n_combinations_present_in_test_split']} of {oo['n_combinations_possible']} possible")
    for c in oo["combinations_present"]:
        print(f"  d_D = {c['d_D']:+.6f}  {c['debtor_type']:<12} / "
              f"{c['debtor_ability_to_pay']:<21} n = {c['n_scenarios']}")
    print()
    for key in ("mean_creditor_reward", "settlement_rate", "adaptation_gap"):
        print(f"  Spearman rho ({key}) = {payload['spearman'][key]:+.4f} "
              f"over {payload['spearman_n'][key]} scenarios")
    print()
    print(f"  register cross-check: {cc['n_cells_checked']} cells, agrees = {cc['agrees']}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
