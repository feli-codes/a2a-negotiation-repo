"""Statistical utilities for C6 Test A / B / C.

Every function returns explicit (point, ci_low, ci_high) or a dataclass;
no p-only outputs, per the effect-size-first requirement in C6 Part 3.2.
scipy carries the heavy lifting where a stable implementation exists;
Wilson, Cliff's delta with bootstrap CI, Newcombe paired risk difference,
and matched-pairs rank-biserial are hand-rolled here because their
canonical forms are short.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable, Sequence

from scipy import stats  # scipy is already in requirements.lock via BoTorch


# ---------------------------------------------------------------------------
# Wilson 95% CI for a proportion.
# Point estimate p_hat = k / n; interval per Wilson (1927).
# Used for every accuracy, recall, precision, and rate in C6 Part 4.
# ---------------------------------------------------------------------------

@dataclass
class WilsonCI:
    p: float
    low: float
    high: float
    n: int


def wilson_ci(successes: int, n: int, confidence: float = 0.95) -> WilsonCI:
    if n <= 0:
        return WilsonCI(p=0.0, low=0.0, high=0.0, n=0)
    alpha = 1.0 - confidence
    z = stats.norm.ppf(1.0 - alpha / 2.0)
    p_hat = successes / n
    denom = 1.0 + z * z / n
    centre = (p_hat + z * z / (2.0 * n)) / denom
    half = (
        z
        * math.sqrt((p_hat * (1.0 - p_hat) + z * z / (4.0 * n)) / n)
        / denom
    )
    return WilsonCI(p=p_hat, low=max(0.0, centre - half), high=min(1.0, centre + half), n=n)


# ---------------------------------------------------------------------------
# Cohen's kappa. C6 G1.2 keys on this.
# For balanced marginals (as C6 forces at 0.20 each), kappa reduces to
# (accuracy - 0.20) / 0.80; this general form works for any marginals.
# ---------------------------------------------------------------------------

def cohens_kappa(y_true: Sequence, y_pred: Sequence) -> float:
    if len(y_true) != len(y_pred):
        raise ValueError("cohens_kappa: y_true and y_pred lengths differ")
    if not y_true:
        return 0.0
    labels = sorted(set(list(y_true) + list(y_pred)))
    idx = {lbl: i for i, lbl in enumerate(labels)}
    k = len(labels)
    conf = [[0] * k for _ in range(k)]
    for a, b in zip(y_true, y_pred):
        conf[idx[a]][idx[b]] += 1
    n = len(y_true)
    po = sum(conf[i][i] for i in range(k)) / n
    row_totals = [sum(row) for row in conf]
    col_totals = [sum(conf[i][j] for i in range(k)) for j in range(k)]
    pe = sum(row_totals[i] * col_totals[i] for i in range(k)) / (n * n)
    if pe >= 1.0:
        return 1.0
    return (po - pe) / (1.0 - pe)


# ---------------------------------------------------------------------------
# Cliff's delta with bootstrap 95% CI. C6 G2.9, G2.11.
# Bands: negligible < 0.15, small 0.15-0.33, medium 0.33-0.47, large >= 0.47
# (Romano et al. conventional thresholds, per C6 Part 3.2).
# ---------------------------------------------------------------------------

@dataclass
class CliffDelta:
    delta: float
    ci_low: float
    ci_high: float
    magnitude: str  # negligible | small | medium | large


def cliffs_delta(
    a: Sequence[float],
    b: Sequence[float],
    *,
    n_bootstrap: int = 2000,
    rng_seed: int = 0,
) -> CliffDelta:
    """Point estimate + percentile bootstrap CI on Cliff's delta.

    delta > 0 => a stochastically greater than b.
    """
    a_list = list(a)
    b_list = list(b)
    d = _cliff_point(a_list, b_list)

    rng = random.Random(rng_seed)
    boots: list[float] = []
    n_a, n_b = len(a_list), len(b_list)
    if n_a == 0 or n_b == 0:
        return CliffDelta(delta=0.0, ci_low=0.0, ci_high=0.0, magnitude="negligible")
    for _ in range(n_bootstrap):
        sa = [a_list[rng.randrange(n_a)] for _ in range(n_a)]
        sb = [b_list[rng.randrange(n_b)] for _ in range(n_b)]
        boots.append(_cliff_point(sa, sb))
    boots.sort()
    low = boots[int(0.025 * n_bootstrap)]
    high = boots[int(0.975 * n_bootstrap) - 1]
    return CliffDelta(delta=d, ci_low=low, ci_high=high, magnitude=_cliff_band(abs(d)))


def _cliff_point(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b:
        return 0.0
    greater = 0
    less = 0
    for x in a:
        for y in b:
            if x > y:
                greater += 1
            elif x < y:
                less += 1
    return (greater - less) / (len(a) * len(b))


def _cliff_band(abs_d: float) -> str:
    if abs_d < 0.15:
        return "negligible"
    if abs_d < 0.33:
        return "small"
    if abs_d < 0.47:
        return "medium"
    return "large"


# ---------------------------------------------------------------------------
# McNemar's exact test on paired binary outcomes.
# For a 2x2 discordant-cell table (b, c), returns exact two-sided p.
# ---------------------------------------------------------------------------

def mcnemar_exact(b: int, c: int) -> float:
    """Exact two-sided McNemar p-value from discordant counts (b, c)."""
    n = b + c
    if n == 0:
        return 1.0
    smaller = min(b, c)
    # Two-sided: 2 * binomial tail from 0..smaller at p=0.5, capped at 1
    p_one = sum(math.comb(n, k) * (0.5 ** n) for k in range(smaller + 1))
    return min(1.0, 2.0 * p_one)


# ---------------------------------------------------------------------------
# Newcombe method for a paired-proportion risk difference 95% CI.
# C6 G2.3 keys on this (S5 vs S3 risk difference >= 0.70 with lower bound
# >= 0.50). Uses the hybrid score method (Method 10 in Newcombe 1998).
# ---------------------------------------------------------------------------

@dataclass
class RiskDifference:
    diff: float
    ci_low: float
    ci_high: float


def paired_risk_difference_ci(
    successes_a: Sequence[bool],
    successes_b: Sequence[bool],
    confidence: float = 0.95,
) -> RiskDifference:
    """Newcombe hybrid-score interval for a - b on paired binary data."""
    if len(successes_a) != len(successes_b):
        raise ValueError("paired_risk_difference_ci: sequence length mismatch")
    n = len(successes_a)
    if n == 0:
        return RiskDifference(0.0, 0.0, 0.0)
    a_count = sum(1 for x in successes_a if x)
    b_count = sum(1 for x in successes_b if x)
    p_a = a_count / n
    p_b = b_count / n
    diff = p_a - p_b

    ci_a = wilson_ci(a_count, n, confidence)
    ci_b = wilson_ci(b_count, n, confidence)

    # Correlation between a and b
    if n > 1:
        a_arr = [1 if x else 0 for x in successes_a]
        b_arr = [1 if x else 0 for x in successes_b]
        mean_a, mean_b = sum(a_arr) / n, sum(b_arr) / n
        cov = sum((a_arr[i] - mean_a) * (b_arr[i] - mean_b) for i in range(n)) / n
        var_a = sum((a_arr[i] - mean_a) ** 2 for i in range(n)) / n
        var_b = sum((b_arr[i] - mean_b) ** 2 for i in range(n)) / n
        if var_a > 0 and var_b > 0:
            phi = cov / math.sqrt(var_a * var_b)
        else:
            phi = 0.0
    else:
        phi = 0.0

    l1, u1 = ci_a.low, ci_a.high
    l2, u2 = ci_b.low, ci_b.high
    delta_low = math.sqrt(max(0.0, (p_a - l1) ** 2 - 2 * phi * (p_a - l1) * (u2 - p_b) + (u2 - p_b) ** 2))
    delta_high = math.sqrt(max(0.0, (u1 - p_a) ** 2 - 2 * phi * (u1 - p_a) * (p_b - l2) + (p_b - l2) ** 2))
    return RiskDifference(
        diff=diff,
        ci_low=max(-1.0, diff - delta_low),
        ci_high=min(1.0, diff + delta_high),
    )


# ---------------------------------------------------------------------------
# Cochran's Q: omnibus test that k paired binary treatments have the same
# success rate. C6 uses this as the F4-F7 omnibus.
# ---------------------------------------------------------------------------

@dataclass
class CochranQ:
    q: float
    df: int
    p_value: float


def cochrans_q(matrix: Sequence[Sequence[bool]]) -> CochranQ:
    """matrix: n rows (subjects) x k columns (treatments), boolean cells.

    Returns Q, df=k-1, and asymptotic chi-square p-value.
    """
    if not matrix or not matrix[0]:
        return CochranQ(q=0.0, df=0, p_value=1.0)
    n = len(matrix)
    k = len(matrix[0])
    cols = [sum(1 for row in matrix if row[j]) for j in range(k)]
    rows = [sum(1 for cell in row if cell) for row in matrix]
    grand = sum(cols)
    denom = k * grand - sum(r * r for r in rows)
    if denom == 0:
        return CochranQ(q=0.0, df=k - 1, p_value=1.0)
    numer = (k - 1) * (k * sum(c * c for c in cols) - grand * grand)
    q = numer / denom
    p = 1.0 - stats.chi2.cdf(q, df=k - 1)
    return CochranQ(q=q, df=k - 1, p_value=p)


# ---------------------------------------------------------------------------
# Friedman test + Kendall's W. C6 G2.8 (F1 proposed_days omnibus).
# ---------------------------------------------------------------------------

@dataclass
class FriedmanResult:
    statistic: float
    p_value: float
    kendalls_w: float
    df: int


def friedman_and_kendalls_w(
    matrix: Sequence[Sequence[float]],
) -> FriedmanResult:
    """matrix: n rows (blocks) x k columns (treatments)."""
    if not matrix or not matrix[0]:
        return FriedmanResult(statistic=0.0, p_value=1.0, kendalls_w=0.0, df=0)
    n = len(matrix)
    k = len(matrix[0])
    columns = list(zip(*matrix))
    result = stats.friedmanchisquare(*columns)
    # Kendall's W = chi-square / (n * (k - 1))
    w = result.statistic / (n * (k - 1)) if n > 0 and k > 1 else 0.0
    return FriedmanResult(
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        kendalls_w=w,
        df=k - 1,
    )


# ---------------------------------------------------------------------------
# Wilcoxon signed-rank with matched-pairs rank-biserial as effect size.
# ---------------------------------------------------------------------------

@dataclass
class WilcoxonResult:
    statistic: float
    p_value: float
    rank_biserial: float


def wilcoxon_signed_rank(
    a: Sequence[float], b: Sequence[float]
) -> WilcoxonResult:
    """Wilcoxon signed-rank with matched-pairs rank-biserial correlation.

    Rank-biserial = (W_pos - W_neg) / (W_pos + W_neg).
    """
    if len(a) != len(b):
        raise ValueError("wilcoxon_signed_rank: length mismatch")
    diffs = [ai - bi for ai, bi in zip(a, b) if ai != bi]
    if not diffs:
        return WilcoxonResult(statistic=0.0, p_value=1.0, rank_biserial=0.0)
    result = stats.wilcoxon(diffs, zero_method="wilcox", correction=False, alternative="two-sided")
    abs_diffs = [abs(d) for d in diffs]
    ranks = _average_ranks(abs_diffs)
    w_pos = sum(r for d, r in zip(diffs, ranks) if d > 0)
    w_neg = sum(r for d, r in zip(diffs, ranks) if d < 0)
    total = w_pos + w_neg
    rb = (w_pos - w_neg) / total if total > 0 else 0.0
    return WilcoxonResult(
        statistic=float(result.statistic),
        p_value=float(result.pvalue),
        rank_biserial=rb,
    )


def _average_ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1  # ranks are 1-based; average of ties
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


# ---------------------------------------------------------------------------
# Holm-Bonferroni correction over a family of p-values.
# ---------------------------------------------------------------------------

def holm_bonferroni(p_values: Sequence[float]) -> list[float]:
    """Return adjusted p-values (same order as input)."""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [0.0] * m
    running_max = 0.0
    for rank, i in enumerate(order):
        raw = p_values[i] * (m - rank)
        raw = min(1.0, raw)
        running_max = max(running_max, raw)
        adjusted[i] = running_max
    return adjusted
