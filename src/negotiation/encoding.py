"""14-dimensional creditor-policy encoding for the tuning loop.

Per docs/design/C3_Policy_Parameterisation.md (revision note, 2026-07-29) and
docs/design/F2F3F4_Optimiser_Mechanics.md Section 1.1, the tuning-side
creditor policy is:

- a four-state row-stochastic transition matrix over {S2, S3, S4, S5},
  represented as 12 free logits (one logit per row fixed at zero on the
  diagonal for identifiability); and
- a three-state opener distribution over {S2, S3, S4} (S5 excluded from the
  opener support on realism grounds), represented as 2 free logits (S2's
  logit fixed at zero).

Total 14 free parameters. Both blocks use the softmax reparameterisation, so
the search space is unconstrained real numbers on a compact box
`BOX = [-4, +4] ** 14`, which BoTorch normalises to the unit cube.

The 14-vector layout is (row-major, diagonals skipped, opener last):

    theta[0..2]   S2 row: logits for [S3, S4, S5]
    theta[3..5]   S3 row: logits for [S2, S4, S5]
    theta[6..8]   S4 row: logits for [S2, S3, S5]
    theta[9..11]  S5 row: logits for [S2, S3, S4]
    theta[12..13] opener: logits for [S3, S4]

The C5 four-state informed prior maps to a well-behaved warm-start point
whose logits all lie comfortably inside the box (magnitudes below 2.5).
"""

from __future__ import annotations

import math
from typing import Sequence

from .policy import (
    CREDITOR_INITIAL_PRIOR,
    CREDITOR_STATES,
    DEFAULT_CREDITOR_PRIOR,
    logits_to_matrix,
    matrix_to_logits,
)

# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------

N_STATES: int = 4  # tuning-side creditor state count (S2, S3, S4, S5)
N_TRANSITION_PARAMS: int = N_STATES * (N_STATES - 1)  # 12
N_OPENER_STATES: int = 3  # opener support {S2, S3, S4}
N_OPENER_PARAMS: int = N_OPENER_STATES - 1  # 2 (S2 logit fixed at 0)
N_PARAMS: int = N_TRANSITION_PARAMS + N_OPENER_PARAMS  # 14

BOX_LOW: float = -4.0
BOX_HIGH: float = 4.0

_LOG_EPS = 1e-9

_OPENER_STATE_NAMES: list[str] = ["S2", "S3", "S4"]

if CREDITOR_STATES != ["S2", "S3", "S4", "S5"]:
    # A bare `assert` here would vanish under `python -O`, letting the fixed
    # row/column layout below drift out of step with policy.py.
    raise RuntimeError(
        "encoding.py assumes the four-state creditor world {S2,S3,S4,S5}; "
        f"got {CREDITOR_STATES!r}."
    )


# ---------------------------------------------------------------------------
# Layout helpers
# ---------------------------------------------------------------------------

def _free_cols_for_row(i: int) -> list[int]:
    return [j for j in range(N_STATES) if j != i]


# ---------------------------------------------------------------------------
# Transition block: matrix <-> 12 free logits
# ---------------------------------------------------------------------------

def matrix_to_transition_theta(matrix: Sequence[Sequence[float]]) -> list[float]:
    """4x4 row-stochastic matrix -> 12-vector of free logits (diagonals fixed at 0).

    Raises ValueError if any free logit falls outside [BOX_LOW, BOX_HIGH]. A
    near-zero off-diagonal cell produces a logit near the _LOG_EPS floor
    (about -20.7), so such a matrix is rejected rather than silently accepted
    out of bounds.
    """
    if len(matrix) != N_STATES or any(len(row) != N_STATES for row in matrix):
        raise ValueError(
            f"matrix_to_transition_theta: expected {N_STATES}x{N_STATES} matrix"
        )
    logits = matrix_to_logits([list(r) for r in matrix])
    out: list[float] = []
    for i in range(N_STATES):
        for j in _free_cols_for_row(i):
            value = logits[i][j]
            if not (BOX_LOW <= value <= BOX_HIGH):
                raise ValueError(
                    "matrix_to_transition_theta: logit for cell "
                    f"{CREDITOR_STATES[i]}->{CREDITOR_STATES[j]} is "
                    f"{value:.3f}, outside the design box "
                    f"[{BOX_LOW}, {BOX_HIGH}]"
                )
            out.append(value)
    return out


def transition_theta_to_matrix(theta: Sequence[float]) -> list[list[float]]:
    """12-vector of free logits -> 4x4 row-stochastic matrix."""
    if len(theta) != N_TRANSITION_PARAMS:
        raise ValueError(
            f"transition_theta_to_matrix: expected {N_TRANSITION_PARAMS} params, "
            f"got {len(theta)}"
        )
    logits: list[list[float]] = [[0.0] * N_STATES for _ in range(N_STATES)]
    k = 0
    for i in range(N_STATES):
        for j in _free_cols_for_row(i):
            logits[i][j] = theta[k]
            k += 1
    return logits_to_matrix(logits)


def transition_theta_to_logits(theta: Sequence[float]) -> list[list[float]]:
    """12-vector -> 4x4 logit matrix (diagonal fixed at 0).

    The orchestrator's `sample_next_state` applies the row softmax itself, so
    it wants logits rather than probabilities.
    """
    if len(theta) != N_TRANSITION_PARAMS:
        raise ValueError(
            f"transition_theta_to_logits: expected {N_TRANSITION_PARAMS} params, "
            f"got {len(theta)}"
        )
    logits: list[list[float]] = [[0.0] * N_STATES for _ in range(N_STATES)]
    k = 0
    for i in range(N_STATES):
        for j in _free_cols_for_row(i):
            logits[i][j] = theta[k]
            k += 1
    return logits


# ---------------------------------------------------------------------------
# Opener block: probability vector <-> 2 free logits
# ---------------------------------------------------------------------------

def opener_to_theta(opener_probs: Sequence[float]) -> list[float]:
    """4-vector opener probs [S2,S3,S4,S5] (S5 must be zero) -> 2 free logits.

    Uses a 3-state softmax over {S2, S3, S4} with S2's logit fixed at 0:
        theta[0] = log(P[S3] / P[S2]); theta[1] = log(P[S4] / P[S2]).
    """
    if len(opener_probs) != N_STATES:
        raise ValueError(
            f"opener_to_theta: expected 4-vector, got {len(opener_probs)}"
        )
    if opener_probs[3] != 0.0:
        raise ValueError(
            f"opener_to_theta: S5 opener mass must be zero, got {opener_probs[3]}"
        )
    p_s2 = max(opener_probs[0], _LOG_EPS)
    p_s3 = max(opener_probs[1], _LOG_EPS)
    p_s4 = max(opener_probs[2], _LOG_EPS)
    return [math.log(p_s3 / p_s2), math.log(p_s4 / p_s2)]


def theta_to_opener(theta: Sequence[float]) -> list[float]:
    """2-vector of free opener logits -> 4-vector opener probs [S2,S3,S4,S5] (S5=0)."""
    if len(theta) != N_OPENER_PARAMS:
        raise ValueError(
            f"theta_to_opener: expected {N_OPENER_PARAMS} params, got {len(theta)}"
        )
    logits3 = [0.0, float(theta[0]), float(theta[1])]  # S2, S3, S4
    m = max(logits3)
    exps = [math.exp(l - m) for l in logits3]
    s = sum(exps)
    probs3 = [e / s for e in exps]
    return [probs3[0], probs3[1], probs3[2], 0.0]  # S5 stays out of the opener


# ---------------------------------------------------------------------------
# Full pack / unpack
# ---------------------------------------------------------------------------

def pack(
    matrix: Sequence[Sequence[float]], opener_probs: Sequence[float]
) -> list[float]:
    """(4x4 matrix, 4-vector opener) -> 14-vector theta.

    The opener 4-vector is over the same [S2,S3,S4,S5] state order as the
    transition matrix, with S5 always zero (excluded from the opener support).
    """
    return list(matrix_to_transition_theta(matrix)) + list(
        opener_to_theta(opener_probs)
    )


def unpack(theta: Sequence[float]) -> tuple[list[list[float]], list[float]]:
    """14-vector theta -> (4x4 transition matrix, 4-vector opener probs)."""
    if len(theta) != N_PARAMS:
        raise ValueError(f"unpack: expected {N_PARAMS} params, got {len(theta)}")
    matrix = transition_theta_to_matrix(theta[:N_TRANSITION_PARAMS])
    opener = theta_to_opener(theta[N_TRANSITION_PARAMS:])
    return matrix, opener


def unpack_to_logits_and_opener(
    theta: Sequence[float],
) -> tuple[list[list[float]], list[float]]:
    """14-vector -> (4x4 logits with diagonal 0, 4-vector opener probs).

    Convenience for the orchestrator, which passes logits to
    `sample_next_state` and probabilities to `sample_state_from_probs`.
    """
    if len(theta) != N_PARAMS:
        raise ValueError(f"unpack: expected {N_PARAMS} params, got {len(theta)}")
    logits = transition_theta_to_logits(theta[:N_TRANSITION_PARAMS])
    opener = theta_to_opener(theta[N_TRANSITION_PARAMS:])
    return logits, opener


# ---------------------------------------------------------------------------
# Warm start and box
# ---------------------------------------------------------------------------

def prior_theta() -> list[float]:
    """Warm-start 14-vector from the C5 four-state prior and the opener prior."""
    return pack(DEFAULT_CREDITOR_PRIOR, CREDITOR_INITIAL_PRIOR)


BOX_BOUNDS: list[tuple[float, float]] = [(BOX_LOW, BOX_HIGH)] * N_PARAMS


def clip_to_box(theta: Sequence[float]) -> list[float]:
    """Clamp a theta vector to the [-4, +4] box on every coordinate."""
    return [max(BOX_LOW, min(BOX_HIGH, float(t))) for t in theta]


def theta_in_box(theta: Sequence[float], *, tol: float = 0.0) -> bool:
    return all((BOX_LOW - tol) <= t <= (BOX_HIGH + tol) for t in theta)
