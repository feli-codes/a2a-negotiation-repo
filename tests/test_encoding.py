"""Tests for the 14-dimensional policy encoding (encoding.py).

Covers: pack/unpack round-trip, warm-start values inside the [-4, +4] box,
row-stochasticity after unpack, opener always keeps S5 at zero, and rejection
of malformed inputs.
"""

from __future__ import annotations

import math
import random

import pytest

from negotiation.encoding import (
    BOX_BOUNDS,
    BOX_HIGH,
    BOX_LOW,
    N_OPENER_PARAMS,
    N_PARAMS,
    N_STATES,
    N_TRANSITION_PARAMS,
    clip_to_box,
    matrix_to_transition_theta,
    opener_to_theta,
    pack,
    prior_theta,
    theta_in_box,
    theta_to_opener,
    transition_theta_to_logits,
    transition_theta_to_matrix,
    unpack,
    unpack_to_logits_and_opener,
)
from negotiation.policy import (
    CREDITOR_INITIAL_PRIOR,
    DEFAULT_CREDITOR_PRIOR,
    apply_type_tilt,
    logits_to_matrix,
)


def _rows_close(a, b, tol=5e-4):
    for ra, rb in zip(a, b):
        assert len(ra) == len(rb)
        for x, y in zip(ra, rb):
            assert abs(x - y) < tol, f"|{x}-{y}| >= {tol}"


def test_dimensions_are_four_state_and_fourteen_total():
    assert N_STATES == 4
    assert N_TRANSITION_PARAMS == 12
    assert N_OPENER_PARAMS == 2
    assert N_PARAMS == 14
    assert len(BOX_BOUNDS) == 14


def test_prior_theta_is_length_fourteen_and_inside_box():
    theta = prior_theta()
    assert len(theta) == N_PARAMS
    assert theta_in_box(theta), f"prior_theta escapes box: {theta}"
    # All logits should be modest in magnitude (below ~2.5) since the prior
    # rows have no single entry above 0.55 and none below ~0.05.
    assert all(abs(t) < 3.0 for t in theta), f"prior_theta has large logit: {theta}"


def test_matrix_transition_round_trip_reproduces_prior_to_three_decimals():
    theta = matrix_to_transition_theta(DEFAULT_CREDITOR_PRIOR)
    assert len(theta) == N_TRANSITION_PARAMS
    reconstructed = transition_theta_to_matrix(theta)
    _rows_close(reconstructed, DEFAULT_CREDITOR_PRIOR)


def test_transition_theta_to_matrix_is_row_stochastic():
    rng = random.Random(0)
    theta = [rng.uniform(-3, 3) for _ in range(N_TRANSITION_PARAMS)]
    m = transition_theta_to_matrix(theta)
    for row in m:
        assert abs(sum(row) - 1.0) < 1e-9
        for p in row:
            assert 0.0 <= p <= 1.0


def test_transition_theta_to_logits_keeps_diagonal_zero():
    rng = random.Random(1)
    theta = [rng.uniform(-3, 3) for _ in range(N_TRANSITION_PARAMS)]
    logits = transition_theta_to_logits(theta)
    for i in range(N_STATES):
        assert logits[i][i] == 0.0
    # Softmax of these logits must give the same matrix as transition_theta_to_matrix.
    _rows_close(logits_to_matrix(logits), transition_theta_to_matrix(theta))


def test_opener_round_trip_reproduces_prior():
    theta_opener = opener_to_theta(CREDITOR_INITIAL_PRIOR)
    assert len(theta_opener) == N_OPENER_PARAMS
    round_trip = theta_to_opener(theta_opener)
    for a, b in zip(round_trip, CREDITOR_INITIAL_PRIOR):
        assert abs(a - b) < 5e-4


def test_opener_always_zeros_s5_after_unpack():
    rng = random.Random(2)
    for _ in range(20):
        theta_opener = [rng.uniform(-4, 4) for _ in range(N_OPENER_PARAMS)]
        probs = theta_to_opener(theta_opener)
        assert len(probs) == N_STATES
        assert probs[3] == 0.0
        assert abs(sum(probs) - 1.0) < 1e-9


def test_opener_to_theta_refuses_nonzero_s5_mass():
    bad = [0.5, 0.2, 0.2, 0.1]
    with pytest.raises(ValueError):
        opener_to_theta(bad)


def test_pack_unpack_round_trip_on_prior():
    theta = pack(DEFAULT_CREDITOR_PRIOR, CREDITOR_INITIAL_PRIOR)
    assert len(theta) == N_PARAMS
    matrix, opener = unpack(theta)
    _rows_close(matrix, DEFAULT_CREDITOR_PRIOR)
    for a, b in zip(opener, CREDITOR_INITIAL_PRIOR):
        assert abs(a - b) < 5e-4


def test_unpack_to_logits_and_opener_matches_unpack():
    rng = random.Random(3)
    theta = [rng.uniform(-2, 2) for _ in range(N_PARAMS)]
    matrix, opener_a = unpack(theta)
    logits, opener_b = unpack_to_logits_and_opener(theta)
    _rows_close(logits_to_matrix(logits), matrix)
    assert opener_a == opener_b


def test_prior_theta_uses_prior_verbatim():
    """The warm-start point must reproduce the informed prior and opener
    row-by-row when passed through unpack. This is what the BO loop treats as
    an evaluated point, so it must not drift."""
    theta = prior_theta()
    matrix, opener = unpack(theta)
    _rows_close(matrix, DEFAULT_CREDITOR_PRIOR)
    for a, b in zip(opener, CREDITOR_INITIAL_PRIOR):
        assert abs(a - b) < 5e-4


def test_clip_to_box_clamps_outliers():
    theta = [BOX_HIGH + 5, BOX_LOW - 5] + [0.0] * (N_PARAMS - 2)
    clipped = clip_to_box(theta)
    assert clipped[0] == BOX_HIGH
    assert clipped[1] == BOX_LOW
    assert all(BOX_LOW <= t <= BOX_HIGH for t in clipped)


def test_random_theta_in_box_gives_valid_policy():
    rng = random.Random(4)
    theta = [rng.uniform(BOX_LOW, BOX_HIGH) for _ in range(N_PARAMS)]
    matrix, opener = unpack(theta)
    # Transition: row-stochastic
    for row in matrix:
        assert abs(sum(row) - 1.0) < 1e-9
        for p in row:
            assert 0.0 <= p <= 1.0
    # Opener: sums to 1, S5 zero.
    assert abs(sum(opener) - 1.0) < 1e-9
    assert opener[3] == 0.0
    assert all(0.0 <= p <= 1.0 for p in opener)


def test_pack_rejects_wrong_matrix_shape():
    bad = [[0.25] * 4] * 3  # 3 rows instead of 4
    with pytest.raises(ValueError):
        matrix_to_transition_theta(bad)


def test_unpack_rejects_wrong_length():
    with pytest.raises(ValueError):
        unpack([0.0] * (N_PARAMS - 1))


def test_matrix_to_transition_theta_rejects_cooperative_tilt_out_of_box_cell():
    """The cooperative per-type tilt zeroes the S2->S5 cell (moves all its
    mass into S4), so its pre-image logit sits at the _LOG_EPS floor (about
    -20.7), far outside the design box. matrix_to_transition_theta must
    raise rather than silently hand BoTorch a point outside [-4, +4].
    """
    coop = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, "cooperative")
    with pytest.raises(ValueError, match="S2->S5"):
        matrix_to_transition_theta(coop)


def test_matrix_to_transition_theta_accepts_staller_and_distressed_tilts():
    """The staller and distressed tilts move mass between cells but never
    zero one out, so both round-trip inside the box (unlike cooperative)."""
    for debtor_type in ("staller", "distressed"):
        tilted = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, debtor_type)
        theta = matrix_to_transition_theta(tilted)
        assert theta_in_box(theta), f"{debtor_type} tilt escapes box: {theta}"
