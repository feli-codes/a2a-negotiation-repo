"""Tests for the 20-dimensional debtor-policy encoding (debtor_encoding.py).

Mirrors test_encoding.py: pack/unpack round-trip, warm starts inside the
[-4, +4] box, row-stochasticity after unpack, diagonal pinning, and rejection
of malformed inputs. The one structural difference from the creditor side is
that there is no opener block, so the tests assert that too.
"""

from __future__ import annotations

import random

import pytest

from negotiation.debtor_encoding import (
    BOX_BOUNDS,
    BOX_HIGH,
    BOX_LOW,
    N_OPENER_PARAMS,
    N_PARAMS,
    N_STATES,
    N_TRANSITION_PARAMS,
    WARM_STARTS,
    clip_to_box,
    fixed_debtor_v2_theta,
    matrix_to_theta,
    pack,
    prior_theta,
    theta_in_box,
    theta_to_logits,
    theta_to_matrix,
    uniform_theta,
    unpack,
    unpack_to_logits,
    warm_start_theta,
)
from negotiation.policy import (
    DEBTOR_STATES,
    FIXED_DEBTOR_V1_MATRIX,
    FIXED_DEBTOR_V2_MATRIX,
    fixed_debtor_v2_logits,
    logits_to_matrix,
)
from negotiation.prompts import DEBTOR_OPENER


def _rows_close(a, b, tol=5e-4):
    for ra, rb in zip(a, b):
        assert len(ra) == len(rb)
        for x, y in zip(ra, rb):
            assert abs(x - y) < tol, f"|{x}-{y}| >= {tol}"


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------

def test_dimensions_are_five_state_and_twenty_total():
    assert N_STATES == 5
    assert N_TRANSITION_PARAMS == 20
    assert N_PARAMS == 20
    assert len(BOX_BOUNDS) == 20
    assert BOX_BOUNDS[0] == (-4.0, 4.0)


def test_there_are_no_opener_parameters_because_d2_is_fixed():
    """Phase9 Section 2.3: 'Fixed openers: creditor S2, debtor D2'. The
    creditor opener became tunable on 2026-07-28; the debtor's did not."""
    assert N_OPENER_PARAMS == 0
    assert N_PARAMS == N_TRANSITION_PARAMS
    assert DEBTOR_OPENER == "D2"


def test_state_list_matches_policy_module():
    assert DEBTOR_STATES == ["D1", "D2", "D3", "D4", "D5"]


# ---------------------------------------------------------------------------
# Round trips
# ---------------------------------------------------------------------------

def test_fixed_debtor_v2_round_trip_reproduces_the_matrix_to_three_decimals():
    """The DESIGN identifiability criterion, applied to the debtor side."""
    theta = fixed_debtor_v2_theta()
    assert len(theta) == N_PARAMS
    _rows_close(theta_to_matrix(theta), FIXED_DEBTOR_V2_MATRIX, tol=5e-4)


def test_fixed_debtor_v2_round_trip_is_exact_not_merely_close():
    theta = fixed_debtor_v2_theta()
    reconstructed = theta_to_matrix(theta)
    worst = max(
        abs(reconstructed[i][j] - FIXED_DEBTOR_V2_MATRIX[i][j])
        for i in range(N_STATES)
        for j in range(N_STATES)
    )
    assert worst < 1e-12, f"worst cell error {worst}"


def test_fixed_debtor_v2_warm_start_lies_inside_the_design_box():
    """No cell of the v2 matrix is zero, so no logit is driven to the log
    floor and nothing escapes [-4, +4]. Guards against a future edit to the
    matrix that would silently produce an unrepresentable warm start."""
    theta = fixed_debtor_v2_theta()
    assert theta_in_box(theta), f"fixed-debtor-v2 escapes box: {theta}"
    assert min(theta) > -3.2
    assert max(theta) < 1.0


def test_fixed_debtor_v2_theta_agrees_with_policy_fixed_debtor_v2_logits():
    """The Step 2 encoding and the Step 1 policy helper must produce the same
    logits, or the paired-baseline cells would land on a different policy_hash
    and Step 1's cached records would be re-paid for."""
    assert theta_to_logits(fixed_debtor_v2_theta()) == fixed_debtor_v2_logits()


def test_v1_matrix_also_round_trips_inside_the_box():
    """v1 is superseded but is still a valid 5x5; the encoding must not be
    accidentally specialised to v2's particular numbers."""
    theta = matrix_to_theta(FIXED_DEBTOR_V1_MATRIX)
    assert theta_in_box(theta)
    _rows_close(theta_to_matrix(theta), FIXED_DEBTOR_V1_MATRIX)


def test_pack_unpack_round_trip():
    theta = pack(FIXED_DEBTOR_V2_MATRIX)
    assert theta == fixed_debtor_v2_theta()
    _rows_close(unpack(theta), FIXED_DEBTOR_V2_MATRIX)


def test_unpack_to_logits_matches_unpack():
    rng = random.Random(3)
    theta = [rng.uniform(-2, 2) for _ in range(N_PARAMS)]
    matrix = unpack(theta)
    logits = unpack_to_logits(theta)
    _rows_close(logits_to_matrix(logits), matrix)


# ---------------------------------------------------------------------------
# Structural properties
# ---------------------------------------------------------------------------

def test_theta_to_matrix_is_row_stochastic():
    rng = random.Random(0)
    theta = [rng.uniform(-3, 3) for _ in range(N_PARAMS)]
    m = theta_to_matrix(theta)
    assert len(m) == N_STATES
    for row in m:
        assert len(row) == N_STATES
        assert abs(sum(row) - 1.0) < 1e-9
        for p in row:
            assert 0.0 <= p <= 1.0


def test_theta_to_logits_keeps_diagonal_zero():
    rng = random.Random(1)
    theta = [rng.uniform(-3, 3) for _ in range(N_PARAMS)]
    logits = theta_to_logits(theta)
    for i in range(N_STATES):
        assert logits[i][i] == 0.0
    _rows_close(logits_to_matrix(logits), theta_to_matrix(theta))


def test_layout_is_row_major_with_diagonals_skipped():
    """theta[0..3] is the D1 row, theta[4..7] the D2 row, and so on."""
    theta = [0.0] * N_PARAMS
    theta[0] = 5.0  # D1 -> D2
    logits = theta_to_logits(theta)
    assert logits[0][1] == 5.0
    assert all(logits[0][j] == 0.0 for j in (0, 2, 3, 4))

    theta = [0.0] * N_PARAMS
    theta[19] = 5.0  # last free cell of the D5 row: D5 -> D4
    logits = theta_to_logits(theta)
    assert logits[4][3] == 5.0


def test_random_theta_in_box_gives_a_valid_policy():
    rng = random.Random(4)
    theta = [rng.uniform(BOX_LOW, BOX_HIGH) for _ in range(N_PARAMS)]
    for row in theta_to_matrix(theta):
        assert abs(sum(row) - 1.0) < 1e-9
        assert all(0.0 <= p <= 1.0 for p in row)


# ---------------------------------------------------------------------------
# Warm starts
# ---------------------------------------------------------------------------

def test_uniform_warm_start_is_all_zero_and_gives_uniform_rows():
    theta = uniform_theta()
    assert theta == [0.0] * N_PARAMS
    for row in theta_to_matrix(theta):
        for p in row:
            assert abs(p - 0.2) < 1e-12


def test_prior_theta_is_the_uniform_point_the_driver_overrides_per_d4():
    """prior_theta remains the uniform point (the Phase2 Part 5b text), but
    since deviation D4 (2026-08-04 DESIGN ANSWER, Q1) the Step 2 driver
    rebinds the warm start to the fixed-debtor-v2 pre-image by default;
    prior_theta is only reached under an explicit --warm-start uniform."""
    assert prior_theta() == uniform_theta()
    assert theta_in_box(prior_theta())


def test_warm_start_theta_selects_both_documented_options():
    assert warm_start_theta("uniform") == uniform_theta()
    assert warm_start_theta("fixed-debtor-v2") == fixed_debtor_v2_theta()
    assert set(WARM_STARTS) == {"uniform", "fixed-debtor-v2"}


def test_warm_start_theta_rejects_an_unknown_name():
    with pytest.raises(ValueError, match="unknown warm start"):
        warm_start_theta("informed-prior")


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------

def test_matrix_to_theta_rejects_wrong_shape():
    with pytest.raises(ValueError):
        matrix_to_theta([[0.2] * 5] * 4)  # 4 rows
    with pytest.raises(ValueError):
        matrix_to_theta([[0.25] * 4] * 5)  # 4 columns


def test_theta_to_logits_rejects_wrong_length():
    with pytest.raises(ValueError):
        theta_to_logits([0.0] * (N_PARAMS - 1))
    with pytest.raises(ValueError):
        theta_to_logits([0.0] * (N_PARAMS + 1))


def test_matrix_to_theta_rejects_a_matrix_with_a_zero_cell():
    """A zero off-diagonal cell has no representable logit inside the box; it
    must raise rather than hand BoTorch a point at the log floor."""
    zeroed = [row[:] for row in FIXED_DEBTOR_V2_MATRIX]
    zeroed[0][4] = 0.0
    zeroed[0][1] += 0.05  # keep the row summing to 1
    with pytest.raises(ValueError, match="D1->D5"):
        matrix_to_theta(zeroed)


def test_clip_to_box_clamps_outliers():
    theta = [BOX_HIGH + 5, BOX_LOW - 5] + [0.0] * (N_PARAMS - 2)
    clipped = clip_to_box(theta)
    assert clipped[0] == BOX_HIGH
    assert clipped[1] == BOX_LOW
    assert theta_in_box(clipped)
