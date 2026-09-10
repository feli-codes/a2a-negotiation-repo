import pytest

from negotiation.c6_stats import (
    cliffs_delta,
    cochrans_q,
    cohens_kappa,
    friedman_and_kendalls_w,
    holm_bonferroni,
    mcnemar_exact,
    paired_risk_difference_ci,
    wilcoxon_signed_rank,
    wilson_ci,
)


def test_wilson_matches_hand_computed():
    # 50/50 successes, Wilson 95% is roughly (0.375, 0.625).
    ci = wilson_ci(25, 50)
    assert ci.p == 0.5
    assert 0.36 < ci.low < 0.39
    assert 0.61 < ci.high < 0.64


def test_wilson_at_zero_and_full():
    lo = wilson_ci(0, 30)
    assert lo.p == 0.0 and lo.low == 0.0 and lo.high > 0.0
    hi = wilson_ci(30, 30)
    assert hi.p == 1.0 and hi.low < 1.0 and hi.high == pytest.approx(1.0, abs=1e-6)


def test_cohens_kappa_perfect_agreement():
    assert cohens_kappa(["a", "b", "c"], ["a", "b", "c"]) == 1.0


def test_cohens_kappa_no_better_than_chance():
    # 5-way balanced classifier that guesses uniformly random labels
    # should sit near 0 in expectation; the deterministic 20% marginals
    # case gives kappa = (acc - 0.20) / 0.80.
    y = ["S1", "S2", "S3", "S4", "S5"] * 10
    pred = ["S1"] * 50  # 20% accuracy, matches marginal prior
    k = cohens_kappa(y, pred)
    assert -1e-9 <= k <= 0.02  # essentially zero


def test_cliffs_delta_large_positive():
    a = list(range(100, 200))
    b = list(range(0, 100))
    r = cliffs_delta(a, b, n_bootstrap=200)
    assert r.delta == 1.0
    assert r.magnitude == "large"


def test_cliffs_delta_negligible_when_distributions_identical():
    a = list(range(100))
    b = list(range(100))
    r = cliffs_delta(a, b, n_bootstrap=200)
    assert abs(r.delta) < 0.05
    assert r.magnitude == "negligible"


def test_mcnemar_exact_symmetric_around_p_half():
    # b == c: p = 1
    assert mcnemar_exact(5, 5) == 1.0
    # Highly asymmetric: p small
    assert mcnemar_exact(10, 0) < 0.01
    # Empty: p = 1 (no evidence)
    assert mcnemar_exact(0, 0) == 1.0


def test_paired_risk_difference_ci_matches_sign_and_direction():
    a = [True] * 40 + [False] * 10
    b = [False] * 40 + [True] * 10
    r = paired_risk_difference_ci(a, b)
    assert r.diff == pytest.approx(0.6, abs=1e-9)
    assert r.ci_low > 0.0
    assert r.ci_high < 1.0


def test_cochrans_q_zero_when_all_columns_equal():
    m = [[True, True, True]] * 10 + [[False, False, False]] * 10
    q = cochrans_q(m)
    assert q.q == 0.0
    assert q.df == 2
    assert q.p_value == 1.0


def test_cochrans_q_nonzero_when_columns_diverge():
    m = [[True, False, True] for _ in range(20)]
    q = cochrans_q(m)
    assert q.q > 0.0
    assert q.p_value < 0.05


def test_friedman_detects_column_ordering():
    # Every row has the same monotone ordering
    m = [[1.0, 2.0, 3.0, 4.0, 5.0] for _ in range(30)]
    r = friedman_and_kendalls_w(m)
    assert r.p_value < 1e-6
    assert r.kendalls_w == pytest.approx(1.0, abs=1e-9)


def test_wilcoxon_returns_effect_and_pvalue():
    a = [10, 12, 14, 16, 18, 20, 22, 24, 26, 28]
    b = [5, 6, 7, 8, 9, 10, 11, 12, 13, 14]
    r = wilcoxon_signed_rank(a, b)
    assert r.p_value < 0.05
    assert r.rank_biserial > 0.9  # a strictly greater than b


def test_holm_bonferroni_monotone_and_capped():
    raw = [0.01, 0.04, 0.03, 0.005]
    adj = holm_bonferroni(raw)
    # Adjusted values are non-decreasing when read in sorted order
    ordered = sorted(range(len(raw)), key=lambda i: raw[i])
    for a, b in zip(ordered, ordered[1:]):
        assert adj[a] <= adj[b] + 1e-12
    assert all(0.0 <= p <= 1.0 for p in adj)


def test_holm_bonferroni_empty():
    assert holm_bonferroni([]) == []
