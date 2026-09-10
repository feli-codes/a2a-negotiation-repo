"""Run-level training signal against generalisation. Zero cost.

Runs no negotiation, makes no API call, and never touches the sealed test
split. Reads two things already on disk: the search curves of the eight
Bayesian-optimisation tuning runs (screen-tier candidate scores, read from
each run report exactly as `analysis.learning_curve` reads them), and the
cached negotiation records the paid test evaluation produced. Split
membership is checked via the pure `splits.load_split_assignment`, never
`splits.load_scenarios`, so no line is appended to results/test_set_ledger.md.

Why this plot exists: the curriculum mechanism claim is that a harder
training environment carries more objective variance, forcing the search to
solve settlement properly rather than polish an already-easy environment.
Arm-level evidence cannot separate that claim from a two-cluster artefact,
since grouping by training condition confounds any between-group difference
with the group label itself. The run level separates them: within a training
condition, runs differ in the training signal they happened to see while the
condition is held fixed. Eight points, one per BO run. Excluded by
construction: the 30 July staller pilot at E=35, not one of the eight
matched-budget runs.

What is computed:

    x_range   max minus min of the run's 30 screen-tier candidate scores;
              the statistic.
    x_sd      sample standard deviation of the same 30 scores; a
              sensitivity on the choice of spread statistic.
    y_ooc     the run's winner on the two evaluation conditions it was not
              tuned on, each condition first centred on the mean of the eight
              winners in that condition, then averaged over the two.
    y_all     the uncentred mean over all three evaluation conditions.
    own       the run's own-condition confirmation score, read from the run
              report, which panel (ii) uses to ask whether spread merely
              tracks winner quality.

Every test-side score is recomputed from the cached records at w_rel = 0.30
through `analysis.rescore_records`, which drops protocol violations. Seeds
are averaged within a scenario, then a plain mean is taken over scenarios,
descriptive. No intervals: eight points are a picture, not an estimate.

Writes:
    results/run_level_generalisation.json          machine-readable
    results/figures/run_level_generalisation.svg   the three-panel figure
    results/run_level_generalisation_summary.md    the same numbers, readable

Usage:
    python scripts/run_run_level_generalisation.py
    python scripts/run_run_level_generalisation.py --results-dir results --quiet
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import RunReport, load_run_report, rescore_records  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.splits import load_split_assignment  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    TestEvalReport,
    load_test_eval_report,
)


BANNER = (
    "ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was "
    "made for this report. The search curves are read from the tuning-run "
    "reports; every test-side score is recomputed from cached records. The "
    "sealed test SPLIT is never loaded and the unlock ledger is never written."
)

#: The screen-tier candidate budget every one of the eight runs was given.
EXPECTED_N_SCREEN: int = 30

#: The tuning weight. Every test-side score in this report is at this w_rel.
W_REL: float = 0.30

#: The seed block. The cooperative column exists at two seeds only, so the
#: whole plot is held at two seeds rather than mixing seed blocks.
SEEDS: tuple[int, ...] = (1, 2)

#: Evaluation conditions, in the order the figure and the tables use.
CONDITIONS: tuple[str, ...] = ("staller", "distressed", "cooperative")

#: Marker shape per training condition. Shape plus per-point label, never
#: colour alone, so the figure survives greyscale printing.
MARKERS: dict[str, str] = {
    "staller": "circle",
    "distressed": "square",
    "cooperative": "triangle",
}

#: Cooperative spreads asserted in advance of this plot. Checked, never
#: adjusted to.
KNOWN_COOPERATIVE_SPREADS: dict[str, float] = {
    "coop_20260821": 0.3190,
    "coop_20260822": 0.1645,
}

#: The cooperative pair's out-of-condition means as previously asserted, on
#: the cell mean; this report's estimator is the scenario mean, so a small
#: difference on a row with a protocol violation is expected and recorded
#: rather than reconciled away.
KNOWN_COOPERATIVE_OOC_CELL_MEAN: dict[str, float] = {
    "coop_20260821": 0.8706,
    "coop_20260822": 0.7174,
}

CLASSIFICATION_RULE = (
    "MECHANISM if the Spearman coefficient is positive with every "
    "leave-one-out coefficient positive AND the within-arm ordering matches in "
    "at least one three-run arm with the other not reversed; CANDIDATE if the "
    "Spearman coefficient is positive overall but the within-arm orderings are "
    "flat or mixed; CONTRADICTED if the Spearman coefficient is at or below "
    "zero or the within-arm orderings are reversed in both arms."
)

#: The five non-BO tuning runs the secondary panel would need.
BASELINE_LABELS: tuple[str, ...] = (
    "cmaes_s1",
    "cmaes_s2",
    "cmaes_s3",
    "random_s1",
    "random_s2",
)


# ---------------------------------------------------------------------------
# The eight runs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RunSpec:
    """One BO tuning run and where its two halves are read from."""

    label: str
    training_condition: str
    tuning_report: str
    arm: str  # "staller_arm" | "distressed_arm" | "cooperative_pair"

    @property
    def marker(self) -> str:
        return MARKERS[self.training_condition]


#: The six Phase A runs are the `arm == "bo"` rows of
#: results/test_eval_manifest.json; the two cooperative runs are the Phase B
#: cooperative tuning runs, which the manifest predates.
RUN_SPECS: tuple[RunSpec, ...] = (
    RunSpec("bo_s1", "staller", "step1_staller_20260804_real_report.json", "staller_arm"),
    RunSpec("bo_s2", "staller", "step1_staller_20260805_real_report.json", "staller_arm"),
    RunSpec("bo_s3", "staller", "step1_staller_20260806_real_report.json", "staller_arm"),
    RunSpec("bo_d1", "distressed", "step1_distressed_20260814_real_report.json", "distressed_arm"),
    RunSpec("bo_d2", "distressed", "step1_distressed_20260815_real_report.json", "distressed_arm"),
    RunSpec("bo_d3", "distressed", "step1_distressed_20260816_real_report.json", "distressed_arm"),
    RunSpec(
        "coop_20260821",
        "cooperative",
        "step1_cooperative_20260821_real_report.json",
        "cooperative_pair",
    ),
    RunSpec(
        "coop_20260822",
        "cooperative",
        "step1_cooperative_20260822_real_report.json",
        "cooperative_pair",
    ),
)

#: The three-run arms, in the order the within-arm triples are reported.
THREE_RUN_ARMS: tuple[str, ...] = ("staller_arm", "distressed_arm")

#: Test-evaluation reports read here. Blocks A and B are read from the
#: two-seed report: both it and the S=3 report carry A and B for these
#: winners under byte-identical policy_hash/config_hash pairs, differing only
#: in seed count, so no row here is narrowed after the fact.
#: `blocks.optional_cooperative` exists only in the S=3 report and is
#: natively two-seed there, so it needs no narrowing either. Hash equality is
#: verified at run time.
TEST_REPORTS: dict[str, str] = {
    "two_seed": "test_eval_real_report.json",
    "s3": "test_eval_real_s3_report.json",
    "coop_cross": "phase_b_coop_cross_real_report.json",
}


def cell_source(spec: RunSpec, condition: str) -> tuple[str, str]:
    """(report key, family) holding `spec`'s winner on `condition`."""
    if condition not in CONDITIONS:
        raise ValueError(f"unknown evaluation condition {condition!r}")
    if spec.arm == "cooperative_pair":
        return "coop_cross", "cooperative_cross"
    if condition == "cooperative":
        return "s3", "optional_cooperative"
    return "two_seed", ("A" if condition == spec.training_condition else "B")


# ---------------------------------------------------------------------------
# Pure statistics
# ---------------------------------------------------------------------------

def screen_scores(
    report: RunReport, *, expected: int = EXPECTED_N_SCREEN
) -> tuple[float, ...]:
    """The run's screen-tier candidate scores, in evaluation order.

    `search.scores` is recorded at the screen tier and is what
    `analysis.learning_curve` plots; it is not a confirmed-score trajectory,
    since selection is always made on the confirm tier. A run whose curve is
    not exactly `expected` long is refused rather than silently contributing
    a spread over a different budget, which is how the E=35 pilot would
    otherwise leak into a matched-budget comparison.
    """
    scores = tuple(float(s) for s in report.search_scores)
    if len(scores) != expected:
        raise ValueError(
            f"{report.tag}: expected {expected} screen-tier candidate scores, "
            f"found {len(scores)}; refusing to compute a spread over a "
            "different budget"
        )
    return scores


def spread(scores: Sequence[float]) -> float:
    """max minus min: the training-signal statistic."""
    return float(max(scores) - min(scores))


def sample_sd(scores: Sequence[float]) -> float:
    """Sample standard deviation (ddof=1): the sensitivity statistic."""
    return float(statistics.stdev([float(s) for s in scores]))


def condition_centres(
    raw: Mapping[str, Mapping[str, float]],
    *,
    conditions: Sequence[str] = CONDITIONS,
) -> dict[str, float]:
    """Per evaluation condition, the mean over the runs present in `raw`."""
    out: dict[str, float] = {}
    for c in conditions:
        vals = [float(raw[label][c]) for label in sorted(raw)]
        if not vals:
            raise ValueError(f"condition_centres: no runs for condition {c!r}")
        out[c] = sum(vals) / len(vals)
    return out


def centre_by_condition(
    raw: Mapping[str, Mapping[str, float]],
    centres: Mapping[str, float],
    *,
    conditions: Sequence[str] = CONDITIONS,
) -> dict[str, dict[str, float]]:
    """Subtract each condition's centre from every run's score in it.

    Centring makes the two out-of-condition columns commensurable: the
    conditions differ in absolute difficulty, so an uncentred average would
    rank runs partly by which pair of conditions they happen to be out of.
    """
    return {
        label: {c: float(raw[label][c]) - float(centres[c]) for c in conditions}
        for label in raw
    }


def out_of_condition_mean(
    centred_row: Mapping[str, float],
    training_condition: str,
    *,
    conditions: Sequence[str] = CONDITIONS,
) -> float:
    """Mean of the centred scores over the conditions not tuned on."""
    others = [c for c in conditions if c != training_condition]
    if not others:
        raise ValueError("out_of_condition_mean: no out-of-condition columns")
    return sum(float(centred_row[c]) for c in others) / len(others)


def all_condition_mean(
    raw_row: Mapping[str, float], *, conditions: Sequence[str] = CONDITIONS
) -> float:
    """Uncentred mean over all evaluation conditions. Secondary."""
    return sum(float(raw_row[c]) for c in conditions) / len(conditions)


def average_ranks(values: Sequence[float]) -> list[float]:
    """Ranks, ascending, ties resolved by the average of the tied ranks."""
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
    """Spearman rank correlation, ties by average rank.

    Implemented here rather than taken from scipy so the coefficient, the
    tie convention and the leave-one-out recomputation are one piece of code
    with one test, and so the report does not vary with the scipy in the
    environment. No p-value: with eight points, one would invite a
    significance reading the design does not intend.
    """
    return _pearson(average_ranks(x), average_ranks(y))


def leave_one_out_spearman(
    x: Sequence[float], y: Sequence[float]
) -> list[float]:
    """The coefficient recomputed with each point dropped in turn.

    Ranks are recomputed inside each fold, not sliced from the full-sample
    ranks: dropping a point changes the ranks of the points above it.
    """
    n = len(x)
    out: list[float] = []
    for k in range(n):
        xs = [x[i] for i in range(n) if i != k]
        ys = [y[i] for i in range(n) if i != k]
        out.append(spearman(xs, ys))
    return out


def descending_order(labels: Sequence[str], values: Sequence[float]) -> list[str]:
    """Labels sorted by value, largest first; equal values by label."""
    return [
        lab
        for _, lab in sorted(
            zip([float(v) for v in values], labels), key=lambda t: (-t[0], t[1])
        )
    ]


def _has_ties(values: Sequence[float]) -> bool:
    return len(set(float(v) for v in values)) < len(values)


def arm_ordering(
    labels: Sequence[str], spreads: Sequence[float], ys: Sequence[float]
) -> dict:
    """One arm's spread ordering against its generalisation ordering.

    Two verdicts are recorded because "matches" and "reversed" admit two
    mechanical readings on a three-run arm, and the choice changes which
    branch of the classification rule fires:

      strict   the ordering is the whole permutation. "matches" means the
               generalisation ordering is the spread ordering; "reversed"
               means it is exactly the spread ordering read backwards;
               anything else is "mixed".
      loose    the sign of the within-arm rank correlation. Positive is
               "matches", negative is "reversed", zero is "flat".

    Both are reported, unreconciled. Which one the rule intends is the design
    layer's to say.
    """
    rho = spearman(spreads, ys)
    spread_order = descending_order(labels, spreads)
    y_order = descending_order(labels, ys)
    ties = _has_ties(spreads) or _has_ties(ys)
    if ties:
        strict = "flat"
    elif y_order == spread_order:
        strict = "matches"
    elif y_order == list(reversed(spread_order)):
        strict = "reversed"
    else:
        strict = "mixed"
    if ties or rho == 0.0:
        loose = "flat"
    else:
        loose = "matches" if rho > 0.0 else "reversed"
    return {
        "labels": list(labels),
        "spread_order": spread_order,
        "generalisation_order": y_order,
        "within_arm_spearman": rho,
        "verdict_strict_permutation": strict,
        "verdict_sign_of_within_arm_rank_correlation": loose,
        "triple": (
            " > ".join(spread_order)
            + " on spread; "
            + " > ".join(y_order)
            + " on generalisation"
        ),
    }


def classify(
    rho: float, loo: Sequence[float], verdicts: Sequence[str]
) -> dict:
    """The design layer's pre-fixed rule, applied mechanically.

    `verdicts` holds one verdict per three-run arm, in arm order. The
    two-run cooperative pair is not a three-run arm and is not an input to
    the rule; it is recorded separately because it was known in advance.
    """
    positive_rho = rho > 0.0
    all_loo_positive = all(v > 0.0 for v in loo)
    matched = [i for i, v in enumerate(verdicts) if v == "matches"]
    others_not_reversed = any(
        all(verdicts[j] != "reversed" for j in range(len(verdicts)) if j != i)
        for i in matched
    )
    all_reversed = len(verdicts) > 0 and all(v == "reversed" for v in verdicts)

    if positive_rho and all_loo_positive and matched and others_not_reversed:
        category = "MECHANISM"
    elif (not positive_rho) or all_reversed:
        category = "CONTRADICTED"
    else:
        category = "CANDIDATE"

    return {
        "category": category,
        "rule": CLASSIFICATION_RULE,
        "clauses": {
            "spearman_positive": positive_rho,
            "every_leave_one_out_positive": all_loo_positive,
            "at_least_one_three_run_arm_matches": bool(matched),
            "the_other_three_run_arm_not_reversed": others_not_reversed,
            "both_three_run_arms_reversed": all_reversed,
        },
        "arm_verdicts": list(verdicts),
    }


# ---------------------------------------------------------------------------
# The figure
# ---------------------------------------------------------------------------

def _esc(s: str) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def _marker_svg(shape: str, cx: float, cy: float) -> str:
    style = 'fill="none" stroke="#1a1a1a" stroke-width="1.6"'
    if shape == "circle":
        body = f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="5.0" {style} />'
    elif shape == "square":
        body = (
            f'<rect x="{cx - 4.5:.2f}" y="{cy - 4.5:.2f}" width="9" height="9" '
            f"{style} />"
        )
    elif shape == "triangle":
        pts = (
            f"{cx:.2f},{cy - 5.6:.2f} {cx - 5.2:.2f},{cy + 3.6:.2f} "
            f"{cx + 5.2:.2f},{cy + 3.6:.2f}"
        )
        body = f'<polygon points="{pts}" {style} />'
    else:
        raise ValueError(f"unknown marker shape {shape!r}")
    return body + f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="1.1" fill="#1a1a1a" />'


#: Approximate advance width of one character at the 9px label size. Used only
#: to keep point labels from landing on top of each other; a crude box is
#: enough for that and needs no font metrics.
_LABEL_CHAR_W: float = 5.2
_LABEL_H: float = 10.0

#: Where a point's label may go, in preference order: (dx, dy, text-anchor).
_LABEL_OFFSETS: tuple[tuple[float, float, str], ...] = (
    (8.0, 3.5, "start"),
    (-8.0, 3.5, "end"),
    (0.0, -9.0, "middle"),
    (0.0, 14.5, "middle"),
    (8.0, -7.0, "start"),
    (-8.0, -7.0, "end"),
    (8.0, 13.0, "start"),
    (-8.0, 13.0, "end"),
)


def _label_box(
    text: str, x: float, y: float, anchor: str
) -> tuple[float, float, float, float]:
    w = _LABEL_CHAR_W * len(text)
    if anchor == "start":
        x0 = x
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x - w / 2.0
    return (x0, y - _LABEL_H + 2.0, x0 + w, y + 2.0)


def _overlaps(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _place_label(
    text: str,
    cx: float,
    cy: float,
    taken: list[tuple[float, float, float, float]],
    bounds: tuple[float, float, float, float],
) -> tuple[float, float, str]:
    """First offset whose box clears everything placed so far and the frame.

    Greedy and deterministic. With eight points a greedy pass is enough, and a
    deterministic one keeps the SVG byte-stable across re-runs.
    """
    fallback = None
    for dx, dy, anchor in _LABEL_OFFSETS:
        x, y = cx + dx, cy + dy
        box = _label_box(text, x, y, anchor)
        inside = (
            box[0] >= bounds[0] - 2
            and box[2] <= bounds[2] + 2
            and box[1] >= bounds[1]
            and box[3] <= bounds[3]
        )
        if fallback is None:
            fallback = (x, y, anchor)
        if inside and not any(_overlaps(box, t) for t in taken):
            taken.append(box)
            return x, y, anchor
    x, y, anchor = fallback  # type: ignore[misc]
    taken.append(_label_box(text, x, y, anchor))
    return x, y, anchor


def _panel_svg(
    *,
    ox: float,
    oy: float,
    w: float,
    h: float,
    title: str,
    x_label: str,
    y_label: str,
    points: Sequence[tuple[str, str, float, float]],
    zero_line: bool,
) -> list[str]:
    """One scatter panel. `points` is (label, marker shape, x, y)."""
    xs = [p[2] for p in points]
    ys = [p[3] for p in points]
    xlo, xhi = min(xs), max(xs)
    ylo, yhi = min(ys), max(ys)
    if zero_line:
        ylo, yhi = min(ylo, 0.0), max(yhi, 0.0)
    xpad = (xhi - xlo) * 0.14 or 0.01
    ypad = (yhi - ylo) * 0.14 or 0.01
    xlo, xhi = xlo - xpad, xhi + xpad
    ylo, yhi = ylo - ypad, yhi + ypad

    def px(v: float) -> float:
        return ox + (v - xlo) / (xhi - xlo) * w

    def py(v: float) -> float:
        return oy + h - (v - ylo) / (yhi - ylo) * h

    out: list[str] = []
    out.append(
        f'<text x="{ox:.1f}" y="{oy - 14:.1f}" class="ptitle">{_esc(title)}</text>'
    )
    out.append(
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{w:.1f}" height="{h:.1f}" '
        'fill="#ffffff" stroke="#9a9a9a" stroke-width="1" />'
    )
    x_dp = 3 if (xhi - xlo) < 0.25 else 2
    for t in _nice_ticks(xlo, xhi):
        x = px(t)
        out.append(
            f'<line x1="{x:.2f}" y1="{oy + h:.1f}" x2="{x:.2f}" '
            f'y2="{oy + h + 4:.1f}" stroke="#9a9a9a" stroke-width="1" />'
        )
        out.append(
            f'<text x="{x:.2f}" y="{oy + h + 16:.1f}" class="tick" '
            f'text-anchor="middle">{t:.{x_dp}f}</text>'
        )
    for t in _nice_ticks(ylo, yhi):
        y = py(t)
        out.append(
            f'<line x1="{ox - 4:.1f}" y1="{y:.2f}" x2="{ox:.1f}" y2="{y:.2f}" '
            'stroke="#9a9a9a" stroke-width="1" />'
        )
        out.append(
            f'<text x="{ox - 7:.1f}" y="{y + 3.5:.2f}" class="tick" '
            f'text-anchor="end">{t:.3f}</text>'
        )
    taken: list[tuple[float, float, float, float]] = []
    bounds = (ox + 1, oy + 1, ox + w - 1, oy + h - 1)
    if zero_line and ylo <= 0.0 <= yhi:
        y0 = py(0.0)
        out.append(
            f'<line x1="{ox:.1f}" y1="{y0:.2f}" x2="{ox + w:.1f}" y2="{y0:.2f}" '
            'stroke="#666666" stroke-width="1" stroke-dasharray="4 3" />'
        )
        note = "condition mean"
        out.append(
            f'<text x="{ox + 4:.1f}" y="{y0 - 4:.2f}" class="tick" '
            f'text-anchor="start">{note}</text>'
        )
        taken.append(_label_box(note, ox + 4, y0 - 4, "start"))
    # Markers are obstacles for every label, so a label placed early cannot
    # land on a point placed later.
    for _label, _shape, xv, yv in points:
        cx, cy = px(xv), py(yv)
        taken.append((cx - 7, cy - 7, cx + 7, cy + 7))
    for label, shape, xv, yv in points:
        cx, cy = px(xv), py(yv)
        out.append(_marker_svg(shape, cx, cy))
        tx, ty, anchor = _place_label(label, cx, cy, taken, bounds)
        out.append(
            f'<text x="{tx:.2f}" y="{ty:.2f}" class="plabel" '
            f'text-anchor="{anchor}">{_esc(label)}</text>'
        )
    out.append(
        f'<text x="{ox + w / 2:.1f}" y="{oy + h + 34:.1f}" class="axis" '
        f'text-anchor="middle">{_esc(x_label)}</text>'
    )
    lx, ly = ox - 46, oy + h / 2
    out.append(
        f'<text x="{lx:.1f}" y="{ly:.1f}" class="axis" text-anchor="middle" '
        f'transform="rotate(-90 {lx:.1f} {ly:.1f})">{_esc(y_label)}</text>'
    )
    return out


def build_svg(rows: Sequence[Mapping[str, Any]], *, subtitle: str) -> str:
    """The three-panel figure, hand-written since matplotlib is not
    importable in this environment. Encoding is shape plus per-point text
    label, never colour, so the panels read the same in greyscale.
    """
    width, height = 1340, 510
    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">'
    )
    parts.append(
        "<style>"
        "text{font-family:'DejaVu Sans',Helvetica,Arial,sans-serif;fill:#1a1a1a}"
        ".title{font-size:16px;font-weight:bold}"
        ".sub{font-size:11px;fill:#444444}"
        ".ptitle{font-size:12px;font-weight:bold}"
        ".axis{font-size:11px}"
        ".tick{font-size:9px;fill:#444444}"
        ".plabel{font-size:9px}"
        ".legend{font-size:11px}"
        "</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#ffffff" />')
    parts.append(
        '<text x="24" y="26" class="title">Training signal against '
        "generalisation, one point per tuning run</text>"
    )
    parts.append(f'<text x="24" y="44" class="sub">{_esc(subtitle)}</text>')

    legend_x = 24.0
    for cond in CONDITIONS:
        parts.append(_marker_svg(MARKERS[cond], legend_x + 6, 64))
        parts.append(
            f'<text x="{legend_x + 17:.1f}" y="67.5" class="legend">'
            f"tuned on {_esc(cond)}</text>"
        )
        legend_x += 170.0

    panel_w, panel_h = 320.0, 300.0
    top = 112.0
    ox_i, ox_ii, ox_iii = 92.0, 512.0, 932.0
    xs_range = [(r["label"], r["marker"], r["x_range"]) for r in rows]
    xs_sd = [(r["label"], r["marker"], r["x_sd"]) for r in rows]

    parts += _panel_svg(
        ox=ox_i,
        oy=top,
        w=panel_w,
        h=panel_h,
        title="(i) spread against out-of-condition generalisation",
        x_label="x_range: spread of the 30 screen-tier scores",
        y_label="y_ooc: condition-centred mean, two untrained conditions",
        points=[(l, m, x, r["y_ooc"]) for (l, m, x), r in zip(xs_range, rows)],
        zero_line=True,
    )
    parts += _panel_svg(
        ox=ox_ii,
        oy=top,
        w=panel_w,
        h=panel_h,
        title="(ii) spread against own-condition winner quality",
        x_label="x_range: spread of the 30 screen-tier scores",
        y_label="own-condition confirmation score",
        points=[
            (l, m, x, r["own_condition_confirmation_score"])
            for (l, m, x), r in zip(xs_range, rows)
        ],
        zero_line=False,
    )
    parts += _panel_svg(
        ox=ox_iii,
        oy=top,
        w=panel_w,
        h=panel_h,
        title="(iii) sensitivity: standard deviation in place of spread",
        x_label="x_sd: standard deviation of the 30 screen-tier scores",
        y_label="y_ooc: condition-centred mean, two untrained conditions",
        points=[(l, m, x, r["y_ooc"]) for (l, m, x), r in zip(xs_sd, rows)],
        zero_line=True,
    )

    parts.append(
        '<text x="24" y="490" class="sub">Test-side scores recomputed from '
        "cached records at w_rel = 0.30, protocol violations excluded, seeds "
        "{1, 2} averaged within scenario then a plain mean over scenarios "
        "(descriptive). No intervals: eight points are a picture.</text>"
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def _git_commit(repo: Path) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - git absence is not an analysis failure
        return "unknown"


@dataclass(frozen=True)
class CellResult:
    """One (run, evaluation condition) test-side cell."""

    scenario_mean: float
    cell_mean: float
    n_cells_grid: int
    n_excluded_violations: int
    n_scenarios: int
    n_surviving_reported: int
    source_report: str
    family: str
    seeds: tuple[int, ...]
    scenario_ids: tuple[str, ...]
    policy_hash: str
    config_hash: str


def load_cell(
    report: TestEvalReport,
    *,
    family: str,
    condition: str,
    label: str,
    weights,
    w_rel: float = W_REL,
    seeds: Sequence[int] = SEEDS,
) -> CellResult:
    """Re-score one row of one test-evaluation report from its cached records.

    The full grid is read and `rescore_records` re-derives the protocol
    violations, so the exclusion is recomputed rather than inherited; the
    runner's own surviving-cell count is then a cross-check on that
    recomputation and is asserted here.
    """
    row = report.one(family=family, condition=condition, label=label)
    if tuple(int(s) for s in row.seeds) != tuple(int(s) for s in seeds):
        raise ValueError(
            f"{row.key}: this row ran seeds {list(row.seeds)}, and this figure "
            f"is held at seeds {list(seeds)}; refusing to mix seed blocks "
            "across the columns of one plot"
        )
    scoring = rescore_records(row.records(), weights=weights, w_rel=w_rel)
    surviving = scoring.n_cells - scoring.n_excluded
    if surviving != len(row.per_cell_ids):
        raise ValueError(
            f"{row.key}: recomputed {surviving} surviving cells, the report "
            f"records {len(row.per_cell_ids)}; refusing to score a block whose "
            "violation set does not reproduce"
        )
    return CellResult(
        scenario_mean=scoring.scenario_mean_creditor,
        cell_mean=scoring.cell_mean_creditor,
        n_cells_grid=scoring.n_cells,
        n_excluded_violations=scoring.n_excluded,
        n_scenarios=len(scoring.by_scenario_creditor),
        n_surviving_reported=len(row.per_cell_ids),
        source_report=report.name,
        family=family,
        seeds=tuple(int(s) for s in row.seeds),
        scenario_ids=tuple(row.scenario_ids),
        policy_hash=row.policy_hash,
        config_hash=row.config_hash,
    )


def verify_hash_agreement(reports: Mapping[str, TestEvalReport]) -> dict:
    """Blocks A and B must name the same policies in both finals reports.

    This is what licenses taking A and B from the two-seed report rather than
    narrowing the S=3 report: if the hashes agree, the two reports point at the
    same cached policies and the only difference is the seed block.
    """
    two, s3 = reports["two_seed"], reports["s3"]
    checked, mismatches = 0, []
    for family in ("A", "B"):
        for condition in ("staller", "distressed"):
            for row in two.select(family=family, condition=condition):
                if not s3.has(family=family, condition=condition, label=row.label):
                    mismatches.append(f"{family}.{condition}.{row.label}: absent from S=3")
                    continue
                other = s3.one(family=family, condition=condition, label=row.label)
                checked += 1
                if (row.policy_hash, row.config_hash) != (
                    other.policy_hash,
                    other.config_hash,
                ):
                    mismatches.append(
                        f"{family}.{condition}.{row.label}: policy/config hash differs"
                    )
    return {
        "rows_checked": checked,
        "mismatches": mismatches,
        "agreed": not mismatches,
        "note": (
            "blocks A and B carry identical policy_hash/config_hash pairs in "
            "the two-seed finals report and the S=3 report, so reading them "
            "from the two-seed report is a change of seed block only"
        ),
    }


def secondary_panel_availability(
    reports: Mapping[str, TestEvalReport],
    *,
    labels: Sequence[str] = BASELINE_LABELS,
) -> dict:
    """Do CMA-ES and random search have any non-training-condition test cell?

    They were evaluated on staller only, which is their training condition, so
    the panel cannot be drawn. Verified against the loader rather than assumed,
    and stated with its reason rather than silently omitted.
    """
    per_label: dict[str, dict] = {}
    for label in labels:
        found_in, non_training = [], []
        for key, report in sorted(reports.items()):
            for row in report.rows:
                if row.label != label:
                    continue
                found_in.append(f"{report.name}:{row.family}:{row.condition}")
                if row.condition != "staller":
                    non_training.append(f"{report.name}:{row.family}:{row.condition}")
        per_label[label] = {
            "training_condition": "staller",
            "rows_found": sorted(set(found_in)),
            "non_training_condition_rows": sorted(set(non_training)),
            "has_non_training_cell": bool(non_training),
        }
    drawable = all(v["has_non_training_cell"] for v in per_label.values())
    return {
        "requested": (
            "a secondary panel for the three CMA-ES and two random-search runs"
        ),
        "condition_for_drawing": (
            "every one of the five runs must have test cells on at least one "
            "evaluation condition it was not tuned on"
        ),
        "condition_met": drawable,
        "drawn": drawable,
        "reason_if_not_drawn": (
            ""
            if drawable
            else (
                "the CMA-ES and random-search winners were test-evaluated on "
                "the staller condition only, which is their training "
                "condition, so none of the five has an out-of-condition score "
                "and no out-of-condition axis exists to plot them against"
            )
        ),
        "per_label": per_label,
    }


def verify_split_membership(
    scenario_ids: Sequence[str], *, splits_path: Optional[Path] = None
) -> dict:
    """Every scenario scored here belongs to the held-out split.

    Uses the pure `splits.load_split_assignment`, which reads data/splits.json
    and nothing else. `splits.load_scenarios(split="test")` is never called, so
    results/test_set_ledger.md is not written: this analysis scores cached
    records and needs no access to the held-out scenarios themselves.
    """
    assignment = load_split_assignment(splits_path)
    wrong = sorted(
        {sid for sid in scenario_ids if assignment.get(sid) != "test"}
    )
    return {
        "n_scenario_ids": len(set(scenario_ids)),
        "all_in_test_split": not wrong,
        "not_in_test_split": wrong,
        "ledger_written": False,
        "how": "splits.load_split_assignment only; load_scenarios is never called",
    }


def verify_known_spreads(
    spreads: Mapping[str, float],
    *,
    known: Mapping[str, float] = KNOWN_COOPERATIVE_SPREADS,
) -> dict:
    """The cooperative pair's spreads against the figures asserted in advance."""
    rows = []
    for label, expected in sorted(known.items()):
        got = float(spreads[label])
        rows.append(
            {
                "run": label,
                "expected": expected,
                "computed": got,
                "computed_rounded_4dp": round(got, 4),
                "reproduced": round(got, 4) == round(expected, 4),
            }
        )
    return {
        "rows": rows,
        "all_reproduced": all(r["reproduced"] for r in rows),
        "policy": "a mismatch is reported, never adjusted to",
    }


def verify_staller_curves(
    curves: Mapping[str, Sequence[float]], results_dir: Path
) -> dict:
    """The staller BO screen curves against results/analysis_report.json.

    An independent artefact wrote those curves out at RQ1 time. Reading the
    spread ordering back off it is a cross-check that this script is reading
    the same 30 numbers the rest of the analysis read.
    """
    path = results_dir / "analysis_report.json"
    if not path.exists():
        return {"available": False, "reason": f"{path.name} is not present"}
    raw = json.loads(path.read_text())
    try:
        recorded = {
            c["run"]: [float(v) for v in c["observed"]]
            for c in raw["rq1"]["per_arm"]["bo"]["learning_curves"]
        }
    except (KeyError, TypeError):  # pragma: no cover - shape drift
        return {"available": False, "reason": "no rq1.per_arm.bo.learning_curves block"}
    rows, mismatches = [], []
    for tag, scores in sorted(curves.items()):
        if tag not in recorded:
            continue
        same = list(scores) == recorded[tag]
        rows.append(
            {
                "run": tag,
                "identical": same,
                "spread_here": spread(scores),
                "spread_recorded": spread(recorded[tag]),
            }
        )
        if not same:
            mismatches.append(tag)
    order_here = descending_order(
        [r["run"] for r in rows], [r["spread_here"] for r in rows]
    )
    order_recorded = descending_order(
        [r["run"] for r in rows], [r["spread_recorded"] for r in rows]
    )
    return {
        "available": True,
        "source": path.name,
        "rows": rows,
        "curves_identical": not mismatches,
        "mismatches": mismatches,
        "spread_order_here": order_here,
        "spread_order_recorded": order_recorded,
        "spread_order_agrees": order_here == order_recorded,
        "policy": "a mismatch is reported, never adjusted to",
    }


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------

def build_report(
    results_dir: Path,
    weights,
    *,
    specs: Sequence[RunSpec] = RUN_SPECS,
    generated_utc: Optional[str] = None,
) -> dict:
    """Everything, from the reports on disk to the finished report dict."""
    run_reports: dict[str, RunReport] = {}
    curves: dict[str, tuple[float, ...]] = {}
    for spec in specs:
        rep = load_run_report(results_dir / spec.tuning_report)
        if rep.condition != spec.training_condition:
            raise ValueError(
                f"{spec.label}: {spec.tuning_report} declares condition "
                f"{rep.condition!r}, expected {spec.training_condition!r}"
            )
        run_reports[spec.label] = rep
        curves[spec.label] = screen_scores(rep)

    test_reports = {
        key: load_test_eval_report(results_dir / name)
        for key, name in TEST_REPORTS.items()
    }

    cells: dict[str, dict[str, CellResult]] = {}
    for spec in specs:
        cells[spec.label] = {}
        for condition in CONDITIONS:
            key, family = cell_source(spec, condition)
            cells[spec.label][condition] = load_cell(
                test_reports[key],
                family=family,
                condition=condition,
                label=spec.label,
                weights=weights,
            )

    raw = {
        label: {c: cells[label][c].scenario_mean for c in CONDITIONS}
        for label in cells
    }
    raw_cell_mean = {
        label: {c: cells[label][c].cell_mean for c in CONDITIONS} for label in cells
    }
    centres = condition_centres(raw)
    centred = centre_by_condition(raw, centres)

    rows: list[dict] = []
    for spec in specs:
        scores = curves[spec.label]
        rep = run_reports[spec.label]
        y_ooc = out_of_condition_mean(centred[spec.label], spec.training_condition)
        rows.append(
            {
                "label": spec.label,
                "arm": spec.arm,
                "training_condition": spec.training_condition,
                "marker": spec.marker,
                "tuning_report": spec.tuning_report,
                "n_screen_scores": len(scores),
                "x_range": spread(scores),
                "x_sd": sample_sd(scores),
                "x_screen_min": min(scores),
                "x_screen_max": max(scores),
                "own_condition_confirmation_score": rep.winner_score_reported,
                "test_scores_by_condition": dict(raw[spec.label]),
                "test_scores_by_condition_cell_mean_diagnostic": dict(
                    raw_cell_mean[spec.label]
                ),
                "centred_scores_by_condition": dict(centred[spec.label]),
                "out_of_condition_columns": [
                    c for c in CONDITIONS if c != spec.training_condition
                ],
                "y_ooc": y_ooc,
                "y_all": all_condition_mean(raw[spec.label]),
                "y_ooc_uncentred_diagnostic": sum(
                    raw[spec.label][c]
                    for c in CONDITIONS
                    if c != spec.training_condition
                )
                / 2.0,
                "y_ooc_uncentred_cell_mean_diagnostic": sum(
                    raw_cell_mean[spec.label][c]
                    for c in CONDITIONS
                    if c != spec.training_condition
                )
                / 2.0,
                "cells": {
                    c: {
                        "scenario_mean_creditor_reward": cells[spec.label][c].scenario_mean,
                        "cell_mean_creditor_reward": cells[spec.label][c].cell_mean,
                        "source_report": cells[spec.label][c].source_report,
                        "family": cells[spec.label][c].family,
                        "seeds": list(cells[spec.label][c].seeds),
                        "n_scenarios": cells[spec.label][c].n_scenarios,
                        "n_cells_grid": cells[spec.label][c].n_cells_grid,
                        "n_excluded_protocol_violations": cells[spec.label][
                            c
                        ].n_excluded_violations,
                        "policy_hash": cells[spec.label][c].policy_hash,
                        "config_hash": cells[spec.label][c].config_hash,
                    }
                    for c in CONDITIONS
                },
            }
        )

    labels = [r["label"] for r in rows]
    x_range = [r["x_range"] for r in rows]
    x_sd = [r["x_sd"] for r in rows]
    y_ooc = [r["y_ooc"] for r in rows]
    own = [r["own_condition_confirmation_score"] for r in rows]

    rho_i = spearman(x_range, y_ooc)
    loo_i = leave_one_out_spearman(x_range, y_ooc)
    rho_iii = spearman(x_sd, y_ooc)
    loo_iii = leave_one_out_spearman(x_sd, y_ooc)
    rho_ii = spearman(x_range, own)

    by_arm = {}
    for arm in THREE_RUN_ARMS + ("cooperative_pair",):
        idx = [i for i, r in enumerate(rows) if r["arm"] == arm]
        by_arm[arm] = arm_ordering(
            [labels[i] for i in idx],
            [x_range[i] for i in idx],
            [y_ooc[i] for i in idx],
        )

    strict_verdicts = [
        by_arm[a]["verdict_strict_permutation"] for a in THREE_RUN_ARMS
    ]
    loose_verdicts = [
        by_arm[a]["verdict_sign_of_within_arm_rank_correlation"]
        for a in THREE_RUN_ARMS
    ]
    classification_strict = classify(rho_i, loo_i, strict_verdicts)
    classification_loose = classify(rho_i, loo_i, loose_verdicts)

    all_scenarios = sorted(
        {
            sid
            for label in cells
            for c in CONDITIONS
            for sid in cells[label][c].scenario_ids
        }
    )

    return {
        "schema_version": 1,
        "report": "run_level_generalisation",
        "generated_utc": (
            generated_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
        "git_commit": _git_commit(_REPO),
        "banner": BANNER,
        "cost_usd": 0.0,
        "api_calls": 0,
        "test_split_touched": False,
        "question": (
            "Across the eight Bayesian-optimisation tuning runs, does a run "
            "that saw more spread in its objective during the search generalise "
            "better to the conditions it was not tuned on?"
        ),
        "provenance": {
            "cell_register": (
                "all non-violation cells of the named report rows, seeds {1, 2}"
            ),
            "seed_set": list(SEEDS),
            "seed_note": (
                "the cooperative column exists at two seeds only, so the whole "
                "figure is held at seeds {1, 2}; no column is mixed-seed"
            ),
            "w_rel": W_REL,
            "weights_version": weights.weights_version,
            "estimator": (
                "seeds averaged within scenario, then the plain mean over "
                "scenarios (descriptive)"
            ),
            "intervals": (
                "none anywhere in this report; eight points are a picture, not "
                "an estimate"
            ),
            "violations": (
                "protocol violations are excluded by analysis.rescore_records "
                "and counted per cell"
            ),
            "training_signal": (
                "search.scores, the screen-tier candidate scores in evaluation "
                f"order, {EXPECTED_N_SCREEN} per run"
            ),
            "own_condition_confirmation_score": (
                "confirm.winner_score as recorded by the tuning run, the "
                "confirm-tier score of the selected winner on its own condition"
            ),
            "excluded_runs": (
                "the 30 July staller pilot at E=35 is not among these eight; "
                "the spread statistic is only comparable at a matched budget"
            ),
            "source_reports": {k: v for k, v in TEST_REPORTS.items()},
            "figure_backend": FIGURE_BACKEND,
        },
        "runs": rows,
        "condition_centres": centres,
        "correlations": {
            "note": (
                "Spearman rank correlation, ties by average rank, implemented "
                "in this script. NO p-VALUES: with eight points a p-value "
                "would invite a significance reading the design does not intend."
            ),
            "panel_i_x_range_vs_y_ooc": {
                "spearman": rho_i,
                "n": len(rows),
                "leave_one_out": [
                    {"dropped": labels[k], "spearman": loo_i[k]}
                    for k in range(len(rows))
                ],
                "leave_one_out_min": min(loo_i),
                "leave_one_out_max": max(loo_i),
            },
            "panel_iii_x_sd_vs_y_ooc": {
                "spearman": rho_iii,
                "n": len(rows),
                "leave_one_out_min": min(loo_iii),
                "leave_one_out_max": max(loo_iii),
            },
            "panel_ii_x_range_vs_own_confirmation_diagnostic": {
                "spearman": rho_ii,
                "n": len(rows),
                "note": (
                    "diagnostic only, and not part of the classification rule: "
                    "it asks whether spread merely tracks winner quality"
                ),
            },
        },
        "within_arm_orderings": by_arm,
        "classification": {
            "rule": CLASSIFICATION_RULE,
            "applied_mechanically": True,
            "note": (
                "the category is the rule's output on the numbers, not a "
                "judgement; final wording is the design layer's"
            ),
            "primary_reading_strict_permutation": classification_strict,
            "alternative_reading_sign_of_within_arm_correlation": classification_loose,
            "reading_note": (
                "'matches' and 'reversed' admit two mechanical readings on a "
                "three-run arm and the two readings disagree on this data. "
                "STRICT reads the ordering as the whole permutation: matches "
                "means the generalisation ordering IS the spread ordering, "
                "reversed means it is exactly that ordering read backwards, "
                "and a partial agreement is mixed. LOOSE reads the sign of the "
                "within-arm rank correlation. Both outputs are reported "
                "unreconciled; which the rule intends is the design layer's to "
                "settle."
            ),
        },
        "known_in_advance": {
            "claim": (
                "the cooperative within-arm comparison was known before this "
                "plot was made and is not a result of it"
            ),
            "spreads": dict(KNOWN_COOPERATIVE_SPREADS),
            "out_of_condition_means_as_asserted": dict(
                KNOWN_COOPERATIVE_OOC_CELL_MEAN
            ),
            "out_of_condition_means_recomputed_scenario_mean": {
                r["label"]: r["y_ooc_uncentred_diagnostic"]
                for r in rows
                if r["arm"] == "cooperative_pair"
            },
            "out_of_condition_means_recomputed_cell_mean": {
                r["label"]: r["y_ooc_uncentred_cell_mean_diagnostic"]
                for r in rows
                if r["arm"] == "cooperative_pair"
            },
            "reconciliation_note": (
                "the asserted figures are the CELL mean; this report's "
                "estimator is the SCENARIO mean, and the two differ only where "
                "a protocol violation unbalances one scenario's seeds "
                "(coop_20260821 on staller). Both are shown; neither is "
                "adjusted to the other."
            ),
        },
        "secondary_panel_cmaes_and_random": secondary_panel_availability(test_reports),
        "checks": {
            "known_cooperative_spreads": verify_known_spreads(
                {r["label"]: r["x_range"] for r in rows}
            ),
            "staller_screen_curves": verify_staller_curves(
                {
                    run_reports[r["label"]].tag: curves[r["label"]]
                    for r in rows
                    if r["arm"] == "staller_arm"
                },
                results_dir,
            ),
            "block_a_b_hash_agreement": verify_hash_agreement(test_reports),
            "split_membership": verify_split_membership(all_scenarios),
        },
    }


#: Recorded in the provenance block: matplotlib is not importable here, so
#: the SVG is hand-written.
def _figure_backend() -> str:
    try:  # pragma: no cover - environment probe
        import matplotlib  # noqa: F401
    except Exception:
        return (
            "hand-written SVG (matplotlib is not importable in this "
            "environment and no package was installed)"
        )
    return "hand-written SVG (chosen for byte-stability; matplotlib is present)"


FIGURE_BACKEND = _figure_backend()


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _sentence(text: str) -> str:
    """A note written as a clause, rendered as a sentence."""
    t = str(text).strip()
    if not t:
        return t
    t = t[0].upper() + t[1:]
    return t if t.endswith((".", "!", "?")) else t + "."


def _n(v: float, dp: int = 4) -> str:
    return "n/a" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{dp}f}"


def render_markdown(report: Mapping[str, Any], *, svg_path: str) -> str:
    p = report["provenance"]
    lines: list[str] = []
    add = lines.append
    add("# Run-level training signal against generalisation")
    add("")
    add(
        f"Generated {report['generated_utc']}. Cost "
        f"{report['cost_usd']:.2f} USD, {report['api_calls']} API calls."
    )
    add("")
    add("> **" + report["banner"] + "**")
    add("")
    add(report["question"])
    add("")
    add("## Provenance")
    add("")
    add(f"- Cell register: {p['cell_register']}.")
    add(
        f"- Seed set: {{{', '.join(str(s) for s in p['seed_set'])}}}. "
        + _sentence(p["seed_note"])
    )
    add(f"- Weight: w_rel = {p['w_rel']:.2f}, weights {p['weights_version']}.")
    add(f"- Estimator: {p['estimator']}. Plain means are DESCRIPTIVE.")
    add(f"- Intervals: {p['intervals']}.")
    add(f"- Violations: {p['violations']}.")
    add(f"- Training signal: {p['training_signal']}.")
    add(f"- Own-condition score: {p['own_condition_confirmation_score']}.")
    add(f"- Excluded: {p['excluded_runs']}.")
    add(f"- Figure: `{svg_path}`, {p['figure_backend']}.")
    add(
        "- Source reports: "
        + ", ".join(f"{k} = `{v}`" for k, v in sorted(p["source_reports"].items()))
        + "."
    )
    add("")
    add("## The eight runs")
    add("")
    add(
        "| run | tuned on | x_range | x_sd | y_ooc (centred) | y_all "
        "(uncentred) | own-condition confirmation |"
    )
    add("| --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for r in report["runs"]:
        add(
            f"| {r['label']} | {r['training_condition']} | {_n(r['x_range'])} | "
            f"{_n(r['x_sd'])} | {r['y_ooc']:+.4f} | {_n(r['y_all'])} | "
            f"{_n(r['own_condition_confirmation_score'])} |"
        )
    add("")
    add("### Test-side cells, descriptive plain means")
    add("")
    add(
        "| run | "
        + " | ".join(CONDITIONS)
        + " | cells excluded as protocol violations |"
    )
    add("| --- | " + " | ".join("---:" for _ in CONDITIONS) + " | --- |")
    for r in report["runs"]:
        excl = ", ".join(
            f"{c} {r['cells'][c]['n_excluded_protocol_violations']}/"
            f"{r['cells'][c]['n_cells_grid']}"
            for c in CONDITIONS
        )
        add(
            f"| {r['label']} | "
            + " | ".join(_n(r["test_scores_by_condition"][c]) for c in CONDITIONS)
            + f" | {excl} |"
        )
    add("")
    add(
        "Condition centres subtracted: "
        + ", ".join(
            f"{c} {_n(report['condition_centres'][c])}" for c in CONDITIONS
        )
        + " (the mean over all eight winners in that condition)."
    )
    add("")
    add("## Rank correlations")
    add("")
    corr = report["correlations"]
    add(corr["note"])
    add("")
    i = corr["panel_i_x_range_vs_y_ooc"]
    add(
        f"- Panel (i), x_range against y_ooc: Spearman {_n(i['spearman'])} "
        f"over n = {i['n']}. Leave-one-out range "
        f"[{_n(i['leave_one_out_min'])}, {_n(i['leave_one_out_max'])}]."
    )
    add(
        "  - by dropped run: "
        + ", ".join(
            f"{d['dropped']} {_n(d['spearman'])}" for d in i["leave_one_out"]
        )
        + "."
    )
    iii = corr["panel_iii_x_sd_vs_y_ooc"]
    add(
        f"- Panel (iii), x_sd against y_ooc: Spearman {_n(iii['spearman'])}. "
        f"Leave-one-out range [{_n(iii['leave_one_out_min'])}, "
        f"{_n(iii['leave_one_out_max'])}]."
    )
    ii = corr["panel_ii_x_range_vs_own_confirmation_diagnostic"]
    add(
        f"- Panel (ii), x_range against the own-condition confirmation score: "
        f"Spearman {_n(ii['spearman'])}. " + _sentence(ii["note"])
    )
    add("")
    add("## Within-arm orderings")
    add("")
    for arm, blk in report["within_arm_orderings"].items():
        add(
            f"- **{arm}**: {blk['triple']}. Within-arm Spearman "
            f"{_n(blk['within_arm_spearman'])}; strict verdict "
            f"{blk['verdict_strict_permutation']}, sign-of-correlation verdict "
            f"{blk['verdict_sign_of_within_arm_rank_correlation']}."
        )
    add("")
    add("## Classification")
    add("")
    cls = report["classification"]
    add(f"The pre-fixed rule: {cls['rule']}")
    add("")
    strict = cls["primary_reading_strict_permutation"]
    loose = cls["alternative_reading_sign_of_within_arm_correlation"]
    add(
        f"- Applied under the STRICT reading of the ordering verdicts, the "
        f"rule outputs **{strict['category']}**."
    )
    add(
        f"- Applied under the LOOSE reading, the rule outputs "
        f"**{loose['category']}**."
    )
    add("")
    add(_sentence(cls["reading_note"]))
    add("")
    add("Clause by clause, strict reading:")
    for k, v in strict["clauses"].items():
        add(f"- {k}: {v}")
    add("")
    add(_sentence(cls["note"]) )
    add("")
    add("## Known in advance")
    add("")
    k = report["known_in_advance"]
    add(f"{k['claim'].capitalize()}.")
    add("")
    add("| run | spread | out-of-condition mean, as asserted (cell mean) | "
        "recomputed, cell mean | recomputed, scenario mean (this report) |")
    add("| --- | ---: | ---: | ---: | ---: |")
    for label in sorted(k["spreads"]):
        add(
            f"| {label} | {k['spreads'][label]:.4f} | "
            f"{k['out_of_condition_means_as_asserted'][label]:.4f} | "
            f"{_n(k['out_of_condition_means_recomputed_cell_mean'][label])} | "
            f"{_n(k['out_of_condition_means_recomputed_scenario_mean'][label])} |"
        )
    add("")
    add(_sentence(k["reconciliation_note"]))
    add("")
    add("## Secondary panel for CMA-ES and random search")
    add("")
    sec = report["secondary_panel_cmaes_and_random"]
    add(f"Requested: {sec['requested']}.")
    add(f"Condition for drawing it: {sec['condition_for_drawing']}.")
    add(f"Condition met: {sec['condition_met']}. Drawn: {sec['drawn']}.")
    if not sec["drawn"]:
        add("")
        add(f"Reason for the exclusion: {sec['reason_if_not_drawn']}.")
        add("")
        add("| run | evaluation conditions with test cells |")
        add("| --- | --- |")
        for label in BASELINE_LABELS:
            conds = sorted(
                {row.split(":")[-1] for row in sec["per_label"][label]["rows_found"]}
            )
            add(f"| {label} | {', '.join(conds) or 'none'} |")
    add("")
    add("## Checks")
    add("")
    ch = report["checks"]
    ks = ch["known_cooperative_spreads"]
    add(
        f"- Known cooperative spreads reproduced: {ks['all_reproduced']} ("
        + ", ".join(
            f"{r['run']} expected {r['expected']:.4f}, computed "
            f"{r['computed_rounded_4dp']:.4f}"
            for r in ks["rows"]
        )
        + f"). Policy: {ks['policy']}."
    )
    sc = ch["staller_screen_curves"]
    if sc.get("available"):
        add(
            f"- Staller BO screen curves against `{sc['source']}`: identical "
            f"{sc['curves_identical']}, spread ordering agrees "
            f"{sc['spread_order_agrees']} ("
            + " > ".join(sc["spread_order_here"])
            + ")."
        )
    else:
        add(f"- Staller BO screen curve cross-check unavailable: {sc.get('reason')}.")
    ha = ch["block_a_b_hash_agreement"]
    add(
        f"- Blocks A and B, two-seed report against the S=3 report: "
        f"{ha['rows_checked']} rows checked, hashes agree {ha['agreed']}. "
        f"{ha['note']}."
    )
    sm = ch["split_membership"]
    add(
        f"- Split membership: {sm['n_scenario_ids']} scenario ids, all in the "
        f"test split {sm['all_in_test_split']}. Ledger written: "
        f"{sm['ledger_written']}. {sm['how']}."
    )
    add("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def write_outputs(
    report: Mapping[str, Any],
    *,
    out_json: Path,
    out_svg: Path,
    out_md: Path,
) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n")
    subtitle = (
        f"Eight BO tuning runs. Test-side scores at w_rel = "
        f"{report['provenance']['w_rel']:.2f}, seeds "
        f"{{{', '.join(str(s) for s in report['provenance']['seed_set'])}}}, "
        f"weights {report['provenance']['weights_version']}."
    )
    out_svg.write_text(build_svg(report["runs"], subtitle=subtitle))
    try:
        shown = str(out_svg.resolve().relative_to(_REPO))
    except ValueError:
        shown = str(out_svg)
    out_md.write_text(render_markdown(report, svg_path=shown))


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results-dir", default=str(_REPO / "results"))
    ap.add_argument("--weights", default=str(_REPO / "config" / "weights.json"))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)
    report = build_report(results_dir, weights)

    out_json = results_dir / "run_level_generalisation.json"
    out_svg = results_dir / "figures" / "run_level_generalisation.svg"
    out_md = results_dir / "run_level_generalisation_summary.md"
    write_outputs(report, out_json=out_json, out_svg=out_svg, out_md=out_md)

    if not args.quiet:
        print(BANNER)
        print()
        print(
            f"{'run':16s}{'x_range':>10s}{'x_sd':>9s}{'y_ooc':>10s}"
            f"{'y_all':>9s}{'own':>9s}"
        )
        for r in report["runs"]:
            print(
                f"{r['label']:16s}{r['x_range']:10.4f}{r['x_sd']:9.4f}"
                f"{r['y_ooc']:+10.4f}{r['y_all']:9.4f}"
                f"{r['own_condition_confirmation_score']:9.4f}"
            )
        print()
        i = report["correlations"]["panel_i_x_range_vs_y_ooc"]
        iii = report["correlations"]["panel_iii_x_sd_vs_y_ooc"]
        print(
            f"panel (i)   Spearman {i['spearman']:+.4f}  leave-one-out "
            f"[{i['leave_one_out_min']:+.4f}, {i['leave_one_out_max']:+.4f}]"
        )
        print(f"panel (iii) Spearman {iii['spearman']:+.4f}")
        for arm, blk in report["within_arm_orderings"].items():
            print(f"{arm}: {blk['triple']}")
        cls = report["classification"]
        print(
            "classification: "
            f"{cls['primary_reading_strict_permutation']['category']} (strict "
            "reading), "
            f"{cls['alternative_reading_sign_of_within_arm_correlation']['category']}"
            " (loose reading)"
        )
        sec = report["secondary_panel_cmaes_and_random"]
        print(f"secondary panel drawn: {sec['drawn']}")
        checks = report["checks"]
        print(
            "checks: cooperative spreads reproduced "
            f"{checks['known_cooperative_spreads']['all_reproduced']}, "
            "staller curves agree "
            f"{checks['staller_screen_curves'].get('curves_identical')}, "
            f"A/B hashes agree {checks['block_a_b_hash_agreement']['agreed']}, "
            "all scenarios in test split "
            f"{checks['split_membership']['all_in_test_split']}"
        )
        print()
        print(f"wrote {out_json}")
        print(f"wrote {out_svg}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
