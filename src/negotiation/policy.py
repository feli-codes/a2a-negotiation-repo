"""Policy engine: creditor row-stochastic transition matrix over tactical states.

C3 revision (2026-07-29): the tuning-side creditor world is four states
{S2, S3, S4, S5}. S1 was merged into S2 after the C6 manipulation check found
the Yielding posture unreachable at two model tiers (COMMS_LOG 2026-07-28
DESIGN CHANGE). Row-softmax maps four unconstrained logits per row to
probabilities with the diagonal logit fixed at 0 for identifiability, giving
4 rows x 3 free = 12 transition parameters. The initial-state distribution is
over {S2, S3, S4}, S5 being excluded from the opener support on realism
grounds, adding 2 free opener parameters for 14 in total.

The four-state creditor prior is the C5 default with the S1 column folded into
S2, given verbatim in the docs/design/C3_Policy_Parameterisation.md revision
note. The per-type tilts are the same directional mass-shifts on the
four-state matrix.

The C6 apparatus (c6_*.py) is one-shot historical evidence and still works in
the pre-merge five-state world, so it carries its own frozen state list rather
than importing CREDITOR_STATES from here.

The debtor side is unchanged: five states, fixed-debtor-v2 for Step 1.
"""

from __future__ import annotations

import math
import random
from typing import Literal

# Tuning-side creditor state list, post-S1-merge (2026-07-29 DESIGN CHANGE).
CREDITOR_STATES: list[str] = ["S2", "S3", "S4", "S5"]
DEBTOR_STATES: list[str] = ["D1", "D2", "D3", "D4", "D5"]

DebtorType = Literal["cooperative", "staller", "distressed"]


# ---------------------------------------------------------------------------
# C5 default creditor prior after the S1 merge.
#
# Rows = current state (S2..S5), columns = next state (S2..S5), rows sum to 1.
# Folding the S1 column into S2 preserves the row sums, so no renormalisation
# is needed. Given verbatim in the docs/design/C3_Policy_Parameterisation.md
# revision note (2026-07-29).
# ---------------------------------------------------------------------------

DEFAULT_CREDITOR_PRIOR: list[list[float]] = [
    [0.55, 0.20, 0.20, 0.05],  # from S2 Firm  (opener)
    [0.25, 0.30, 0.25, 0.20],  # from S3 Statutory
    [0.33, 0.12, 0.45, 0.10],  # from S4 Trading
    [0.10, 0.15, 0.30, 0.45],  # from S5 Legal
]


# ---------------------------------------------------------------------------
# fixed-debtor-v1 (Phase2 Part 5b)
#
# One common posture matrix for all three debtor types in Step 1. Type
# differences are carried entirely by the private reservation, the ability
# field and the type-dependent delay value in the reward. The Step 2 tuned
# debtor starts from uniform logits, not from this matrix.
#
# The version tag lives in the debtor side of config_hash, not in
# fragment_set_version, which stays phase2-v1.
# ---------------------------------------------------------------------------

FIXED_DEBTOR_V1_VERSION = "fixed-debtor-v1"

FIXED_DEBTOR_V1_MATRIX: list[list[float]] = [
    [0.25, 0.45, 0.20, 0.08, 0.02],  # from D1 Conceding
    [0.10, 0.45, 0.25, 0.15, 0.05],  # from D2 Cooperative  (opener)
    [0.10, 0.30, 0.35, 0.18, 0.07],  # from D3 Compromising
    [0.05, 0.15, 0.25, 0.40, 0.15],  # from D4 Firm
    [0.02, 0.10, 0.20, 0.30, 0.38],  # from D5 Resisting
]

# fixed-debtor-v2 (Phase2 Part 5b, 2026-07-28 DESIGN CHANGE). A firmer debtor
# that engages but does not fold: from the D2 opener only 35% of the mass stays
# soft (D1/D2), self-persistence in the firm states is high, and outright
# conceding is rare. It supersedes v1, whose cooperative centre of gravity made
# every pilot negotiation settle and left H3 no breakdown variance to register.
FIXED_DEBTOR_V2_VERSION = "fixed-debtor-v2"

FIXED_DEBTOR_V2_MATRIX: list[list[float]] = [
    [0.20, 0.35, 0.25, 0.15, 0.05],  # from D1 Conceding
    [0.05, 0.30, 0.30, 0.25, 0.10],  # from D2 Cooperative  (opener)
    [0.05, 0.15, 0.35, 0.30, 0.15],  # from D3 Compromising
    [0.02, 0.08, 0.25, 0.40, 0.25],  # from D4 Firm
    [0.02, 0.05, 0.15, 0.33, 0.45],  # from D5 Resisting
]

# Creditor initial-state distribution (C5, 2026-07-28 DESIGN CHANGE, adjusted
# for the S1 merge on 2026-07-29). The opening state is drawn from a tuned
# distribution warm-started from this prior. S5 is excluded from the opener
# support on realism grounds but stays reachable from position 2 onward through
# the transition matrix, so it carries zero opening mass.
CREDITOR_INITIAL_PRIOR: list[float] = [0.55, 0.28, 0.17, 0.0]


# ---------------------------------------------------------------------------
# Softmax pre-image and forward map
# ---------------------------------------------------------------------------

_LOG_EPS = 1e-9  # floor to avoid log(0) on tilted matrices with a zero cell


def _row_softmax(logits: list[float]) -> list[float]:
    m = max(logits)
    exps = [math.exp(l - m) for l in logits]
    s = sum(exps)
    return [e / s for e in exps]


def logits_to_matrix(logits: list[list[float]]) -> list[list[float]]:
    return [_row_softmax(row) for row in logits]


def matrix_to_logits(matrix: list[list[float]]) -> list[list[float]]:
    """Pre-image under row-softmax with the diagonal logit fixed at 0.

    logits[i][i] = 0; logits[i][j] = log(P[i][j] / P[i][i]) for j != i.
    Any pre-image reproducing the input to three decimals passes the
    DESIGN identifiability criterion.
    """
    n = len(matrix)
    out = [[0.0] * n for _ in range(n)]
    for i, row in enumerate(matrix):
        p_ii = max(row[i], _LOG_EPS)
        for j, p_ij in enumerate(row):
            if j == i:
                out[i][j] = 0.0
            else:
                out[i][j] = math.log(max(p_ij, _LOG_EPS) / p_ii)
    return out


# ---------------------------------------------------------------------------
# Per-type tilts, applied to the default prior
#
# Directional only: the magnitudes below are the implementer's choice within
# the design ranges ("roughly 0.05", "0.05 to 0.10", "about 0.10"). BO tunes
# each matrix from its own warm start.
# ---------------------------------------------------------------------------

_S = {name: i for i, name in enumerate(CREDITOR_STATES)}


def _shift_mass(matrix: list[list[float]], row: int, src: int, dst: int, amount: float) -> None:
    """Move `amount` from column `src` to column `dst` in row `row`, in place.
    Clamps at zero so no cell goes negative and the row still sums to 1.
    """
    actual = min(amount, matrix[row][src])
    matrix[row][src] -= actual
    matrix[row][dst] += actual


def apply_type_tilt(matrix: list[list[float]], debtor_type: DebtorType) -> list[list[float]]:
    """Return a tilted copy of `matrix` per the C5 per-type spec.

    Operates on the four-state (S2..S5) matrix, so shifts that sourced from the
    S1 column in the five-state world are omitted. Directions and magnitudes
    otherwise follow COMMS_LOG 2026-07-22 DESIGN ANSWER.
    """
    m = [row[:] for row in matrix]
    if debtor_type == "cooperative":
        # In S2 and S3, move ~0.05 from statutory/legal columns into de-escalation
        # columns. Split evenly: S3 -> S2 (0.05) and S5 -> S4 (0.05).
        for row_state in ("S2", "S3"):
            r = _S[row_state]
            _shift_mass(m, r, _S["S3"], _S["S2"], 0.05)
            _shift_mass(m, r, _S["S5"], _S["S4"], 0.05)
    elif debtor_type == "staller":
        # In S2, shift ~0.075 from S2 into S3 (delay tactics call for earlier
        # statutory leverage). In S3, shift 0.10 from de-escalation columns
        # into S5.
        _shift_mass(m, _S["S2"], _S["S2"], _S["S3"], 0.075)
        _shift_mass(m, _S["S3"], _S["S2"], _S["S5"], 0.10)
    elif debtor_type == "distressed":
        # In S3 and S5, shift about 0.10 from S5 into S4 and S2. Split 0.05
        # each into S4 and S2.
        for row_state in ("S3", "S5"):
            r = _S[row_state]
            _shift_mass(m, r, _S["S5"], _S["S4"], 0.05)
            _shift_mass(m, r, _S["S5"], _S["S2"], 0.05)
    else:
        raise ValueError(f"policy: unknown debtor_type {debtor_type!r}")
    return m


# ---------------------------------------------------------------------------
# Warm-start helpers for BO
# ---------------------------------------------------------------------------

def default_creditor_prior_logits(debtor_type: DebtorType | None = None) -> list[list[float]]:
    """Warm-start creditor logits: C5 default optionally tilted by debtor type."""
    matrix = DEFAULT_CREDITOR_PRIOR
    if debtor_type is not None:
        matrix = apply_type_tilt(matrix, debtor_type)
    return matrix_to_logits(matrix)


def uniform_debtor_logits() -> list[list[float]]:
    """Debtor logits at milestone 2: uniform (per DESIGN ANSWER)."""
    return [[0.0] * 5 for _ in range(5)]


def fixed_debtor_v1_logits() -> list[list[float]]:
    """Pre-image of the Phase2 Part 5b FIXED_DEBTOR_V1_MATRIX.

    Superseded by v2 for Step 1. The version tag goes into the debtor side of
    config_hash, so editing a matrix without minting a new tag would silently
    reuse cached records drawn under the old one.
    """
    return matrix_to_logits(FIXED_DEBTOR_V1_MATRIX)


def fixed_debtor_v2_logits() -> list[list[float]]:
    """Pre-image of the fixed-debtor-v2 matrix (the firmer Step 1 debtor)."""
    return matrix_to_logits(FIXED_DEBTOR_V2_MATRIX)


# ---------------------------------------------------------------------------
# Seeded per-turn sampling
# ---------------------------------------------------------------------------

def sample_state_from_probs(
    probs: list[float],
    rng: random.Random,
    state_names: list[str],
) -> str:
    """Sample a state directly from a probability vector (not logits).

    Used for the creditor's opening state, which is drawn from the C5
    initial-state distribution rather than from a transition row. `probs`
    and `state_names` are aligned and `probs` sums to 1.
    """
    r = rng.random()
    cum = 0.0
    for name, p in zip(state_names, probs):
        cum += p
        if r <= cum:
            return name
    return state_names[-1]


def sample_next_state(
    current_state: str,
    logits: list[list[float]],
    rng: random.Random,
    state_names: list[str],
) -> str:
    """Sample the next state from the current state's row using rng.

    The RNG is passed in explicitly so the caller controls the seed stream
    (common random numbers across candidates within a run).
    """
    if current_state not in state_names:
        raise KeyError(f"policy: unknown current_state {current_state!r}")
    row_idx = state_names.index(current_state)
    probs = _row_softmax(logits[row_idx])
    r = rng.random()
    cum = 0.0
    for j, p in enumerate(probs):
        cum += p
        if r <= cum:
            return state_names[j]
    return state_names[-1]
