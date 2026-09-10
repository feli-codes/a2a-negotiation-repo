"""20-dimensional debtor-policy encoding for the Step 2 best-response loop.

Step 2 freezes the creditor at its Step 1 winner and tunes the debtor. Per
docs/design/Phase9_Build_Handoff.md Section 2.3 ("Debtor policy (Step 2): same
construction over D1 to D5"; "Fixed openers: creditor S2, debtor D2") the
tuning-side debtor policy is:

- a five-state row-stochastic transition matrix over {D1, D2, D3, D4, D5},
  represented as 20 free logits (one logit per row fixed at zero on the
  diagonal for identifiability); and
- no opener parameters. The creditor's opener became tunable on 2026-07-28,
  the debtor's did not, so the debtor opener is still the fixed D2 constant
  `prompts.DEBTOR_OPENER` and the search space is 20 parameters, not 24. The
  import-time check below fails loudly if that ever stops holding.

The parameters are softmax-reparameterised exactly as the creditor's are, so
the search space is unconstrained real numbers on the compact box
`BOX = [-4, +4] ** 20`, which BoTorch normalises to the unit cube.

The 20-vector layout is (row-major, diagonals skipped):

    theta[0..3]    D1 row: logits for [D2, D3, D4, D5]
    theta[4..7]    D2 row: logits for [D1, D3, D4, D5]
    theta[8..11]   D3 row: logits for [D1, D2, D4, D5]
    theta[12..15]  D4 row: logits for [D1, D2, D3, D5]
    theta[16..19]  D5 row: logits for [D1, D2, D3, D4]

Warm start. Two are available. Uniform logits are what
docs/design/Phase2_State_Fragments.md Part 5b specifies; the pre-image of
`policy.FIXED_DEBTOR_V2_MATRIX` puts the first evaluation on the exact
opponent the Step 1 creditor was tuned against, which makes the
exploitability gap's baseline term an observed point of the Step 2 run. The
design layer ruled for the fixed-debtor-v2 pre-image (deviation D4, COMMS_LOG
2026-08-04), so that is the Step 2 driver's default and uniform remains
available as `--warm-start uniform`.
"""

from __future__ import annotations

from typing import Sequence

from .policy import (
    DEBTOR_STATES,
    FIXED_DEBTOR_V2_MATRIX,
    logits_to_matrix,
    matrix_to_logits,
)
from .prompts import DEBTOR_OPENER

# ---------------------------------------------------------------------------
# Dimensions
# ---------------------------------------------------------------------------

N_STATES: int = 5  # tuning-side debtor state count (D1..D5)
N_TRANSITION_PARAMS: int = N_STATES * (N_STATES - 1)  # 20
N_OPENER_PARAMS: int = 0  # the debtor opener is fixed at D2, so nothing is tuned
N_PARAMS: int = N_TRANSITION_PARAMS + N_OPENER_PARAMS  # 20

BOX_LOW: float = -4.0
BOX_HIGH: float = 4.0

if DEBTOR_STATES != ["D1", "D2", "D3", "D4", "D5"]:
    # A bare `assert` would vanish under `python -O`, letting the fixed
    # row/column layout above drift out of step with policy.py.
    raise RuntimeError(
        "debtor_encoding.py assumes the five-state debtor world "
        f"{{D1..D5}}; got {DEBTOR_STATES!r}."
    )

if DEBTOR_OPENER != "D2":
    raise RuntimeError(
        "debtor_encoding.py assumes the debtor opener is the FIXED D2 "
        f"(Phase9 Section 2.3); prompts.DEBTOR_OPENER is {DEBTOR_OPENER!r}. "
        "If the debtor opener has become tunable this encoding needs opener "
        "parameters and the dimension is no longer 20; that is a DESIGN "
        "change, not an implementation detail."
    )


# ---------------------------------------------------------------------------
# Layout helpers
# ---------------------------------------------------------------------------

def _free_cols_for_row(i: int) -> list[int]:
    return [j for j in range(N_STATES) if j != i]


# ---------------------------------------------------------------------------
# Transition block: matrix <-> 20 free logits
# ---------------------------------------------------------------------------

def matrix_to_theta(matrix: Sequence[Sequence[float]]) -> list[float]:
    """5x5 row-stochastic matrix -> 20-vector of free logits (diagonals at 0).

    Raises ValueError if any free logit falls outside [BOX_LOW, BOX_HIGH]. A
    near-zero off-diagonal cell produces a logit near policy.py's _LOG_EPS
    floor (about -20.7), so such a matrix is rejected rather than silently
    clipped into a different policy.
    """
    if len(matrix) != N_STATES or any(len(row) != N_STATES for row in matrix):
        raise ValueError(
            f"matrix_to_theta: expected {N_STATES}x{N_STATES} matrix"
        )
    logits = matrix_to_logits([list(r) for r in matrix])
    out: list[float] = []
    for i in range(N_STATES):
        for j in _free_cols_for_row(i):
            value = logits[i][j]
            if not (BOX_LOW <= value <= BOX_HIGH):
                raise ValueError(
                    "matrix_to_theta: logit for cell "
                    f"{DEBTOR_STATES[i]}->{DEBTOR_STATES[j]} is {value:.3f}, "
                    f"outside the design box [{BOX_LOW}, {BOX_HIGH}]"
                )
            out.append(value)
    return out


def theta_to_matrix(theta: Sequence[float]) -> list[list[float]]:
    """20-vector of free logits -> 5x5 row-stochastic matrix."""
    return logits_to_matrix(theta_to_logits(theta))


def theta_to_logits(theta: Sequence[float]) -> list[list[float]]:
    """20-vector -> 5x5 logit matrix (diagonal fixed at 0).

    The orchestrator's `sample_next_state` applies the row softmax itself, so
    it wants logits rather than probabilities.
    """
    if len(theta) != N_PARAMS:
        raise ValueError(
            f"theta_to_logits: expected {N_PARAMS} params, got {len(theta)}"
        )
    logits: list[list[float]] = [[0.0] * N_STATES for _ in range(N_STATES)]
    k = 0
    for i in range(N_STATES):
        for j in _free_cols_for_row(i):
            logits[i][j] = float(theta[k])
            k += 1
    return logits


# ---------------------------------------------------------------------------
# pack / unpack (named to mirror encoding.py, even though there is no opener
# block on the debtor side)
# ---------------------------------------------------------------------------

def pack(matrix: Sequence[Sequence[float]]) -> list[float]:
    """5x5 matrix -> 20-vector theta. No opener block: D2 is fixed."""
    return matrix_to_theta(matrix)


def unpack(theta: Sequence[float]) -> list[list[float]]:
    """20-vector theta -> 5x5 transition matrix. No opener block: D2 is fixed."""
    return theta_to_matrix(theta)


def unpack_to_logits(theta: Sequence[float]) -> list[list[float]]:
    """20-vector -> 5x5 logits with the diagonal at 0 (orchestrator interface)."""
    return theta_to_logits(theta)


# ---------------------------------------------------------------------------
# Warm starts and box
# ---------------------------------------------------------------------------

def uniform_theta() -> list[float]:
    """All-zero logits: every row uniform over D1..D5.

    The warm start named by docs/design/Phase2_State_Fragments.md Part 5b,
    superseded as the default by deviation D4.
    """
    return [0.0] * N_PARAMS


def fixed_debtor_v2_theta() -> list[float]:
    """Pre-image of `policy.FIXED_DEBTOR_V2_MATRIX` as a 20-vector.

    The Step 1 opponent, expressed in the Step 2 search space, and the ruled
    default warm start (deviation D4). test_debtor_encoding.py checks that it
    round-trips to the published matrix and lies inside the design box.
    """
    return matrix_to_theta(FIXED_DEBTOR_V2_MATRIX)


#: Selectable warm starts for the Step 2 driver, which defaults to
#: `fixed-debtor-v2` per deviation D4.
WARM_STARTS: dict[str, str] = {
    "uniform": "uniform_theta",
    "fixed-debtor-v2": "fixed_debtor_v2_theta",
}


def warm_start_theta(name: str = "uniform") -> list[float]:
    """Return the named warm-start 20-vector."""
    if name == "uniform":
        return uniform_theta()
    if name == "fixed-debtor-v2":
        return fixed_debtor_v2_theta()
    raise ValueError(
        f"warm_start_theta: unknown warm start {name!r}; "
        f"known: {sorted(WARM_STARTS)}"
    )


def prior_theta() -> list[float]:
    """The uniform warm start.

    Named to mirror `encoding.prior_theta`, the symbol bo_loop.py reads for its
    informed-prior initial-design point. The Step 2 driver passes the D4 ruled
    warm start explicitly rather than falling back on this default.
    """
    return uniform_theta()


BOX_BOUNDS: list[tuple[float, float]] = [(BOX_LOW, BOX_HIGH)] * N_PARAMS


def clip_to_box(theta: Sequence[float]) -> list[float]:
    """Clamp a theta vector to the [-4, +4] box on every coordinate."""
    return [max(BOX_LOW, min(BOX_HIGH, float(t))) for t in theta]


def theta_in_box(theta: Sequence[float], *, tol: float = 0.0) -> bool:
    return all((BOX_LOW - tol) <= t <= (BOX_HIGH + tol) for t in theta)


__all__ = [
    "N_STATES",
    "N_TRANSITION_PARAMS",
    "N_OPENER_PARAMS",
    "N_PARAMS",
    "BOX_LOW",
    "BOX_HIGH",
    "BOX_BOUNDS",
    "matrix_to_theta",
    "theta_to_matrix",
    "theta_to_logits",
    "pack",
    "unpack",
    "unpack_to_logits",
    "uniform_theta",
    "fixed_debtor_v2_theta",
    "warm_start_theta",
    "WARM_STARTS",
    "prior_theta",
    "clip_to_box",
    "theta_in_box",
]
