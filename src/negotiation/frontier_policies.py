"""Phase B fixed-policy frontier: three hand-set creditor policies.

Pre-committed under PREREGISTRATION_PHASE_B.md section 3.1, which requires that
"Exact matrices are committed BEFORE execution and are not adjusted after any
result is seen". This module is that commitment, authored before any frontier
negotiation was run.

Phase A's claim that optimisation adds little over competent fixed conduct
rests on a single hand-set policy, COOP, at one point in a fourteen-dimensional
space. Three further points establish where the escalation cliff falls and how
much reward is reachable without optimisation. Per section 3.1 no comparative
claim is drawn from any single frontier point: the object of interest is the
shape of the curve.

The construction is single-variable by design. The taxonomy's escalation state
is S5, and section 3.1 specifies three interpolating points at approximately
0.10, 0.20 and 0.30 escalation mass with the remainder distributed as in COOP.
For escalation mass m, each row takes COOP's own S2, S3 and S4 proportions
scaled by (1 - m), with m in the S5 column:

    F(m)[i] = [(1-m)*COOP[i][0], (1-m)*COOP[i][1], (1-m)*COOP[i][2], m]

COOP's first three entries sum to 1.0 in every row, its S5 mass being zero, so
every F(m) row sums to 1.0. This is verified at import time.

The opener is deliberately held at COOP's. COOP opens on S2 and ESC on S3, so
holding it fixed makes the frontier a one-dimensional family in which
escalation mass is the only thing that varies, which is what locating a cliff
requires; letting the opener move would confound the transition-matrix effect
with an opening-move effect across only three points.

That has a consequence which MUST be disclosed wherever the frontier is
reported: ESC differs from COOP in three respects at once (its S5 mass, its S2
to S4 shape, and its opener), and this family varies only the first, so ESC
does not lie on the line these three points trace. The frontier is a
one-dimensional slice anchored at COOP, not a path from COOP to ESC.

Row and column order is [S2, S3, S4, S5], matching
scripts/run_differential_probe.py and the post-S1-merge four-state world.
"""

from __future__ import annotations

# COOP's transition matrix, reproduced verbatim from
# scripts/run_differential_probe.py so the frontier is anchored on the exact
# artefact used in the RQ3 ablation rather than on a re-derivation of it.
_COOP_MATRIX = [
    [0.60, 0.05, 0.35, 0.00],
    [0.60, 0.10, 0.30, 0.00],
    [0.50, 0.05, 0.45, 0.00],
    [0.60, 0.05, 0.35, 0.00],
]

# COOP's degenerate opener over [S2, S3, S4, S5]. S5 is not a valid opener.
FRONTIER_OPENER = [1.0, 0.0, 0.0, 0.0]  # S2

# The three pre-committed escalation-mass levels.
FRONTIER_LEVELS = (0.10, 0.20, 0.30)


def _build(m: float) -> list[list[float]]:
    """COOP's S2/S3/S4 proportions scaled by (1-m), with m in the S5 column."""
    return [[round((1.0 - m) * row[0], 6),
             round((1.0 - m) * row[1], 6),
             round((1.0 - m) * row[2], 6),
             m] for row in _COOP_MATRIX]


# Written out literally as well as constructed, so the committed numbers are
# readable in the diff and in the appendix without running code. Verified
# identical to _build() at import time.
F10_MATRIX = [
    [0.540, 0.045, 0.315, 0.10],
    [0.540, 0.090, 0.270, 0.10],
    [0.450, 0.045, 0.405, 0.10],
    [0.540, 0.045, 0.315, 0.10],
]
F20_MATRIX = [
    [0.480, 0.040, 0.280, 0.20],
    [0.480, 0.080, 0.240, 0.20],
    [0.400, 0.040, 0.360, 0.20],
    [0.480, 0.040, 0.280, 0.20],
]
F30_MATRIX = [
    [0.420, 0.035, 0.245, 0.30],
    [0.420, 0.070, 0.210, 0.30],
    [0.350, 0.035, 0.315, 0.30],
    [0.420, 0.035, 0.245, 0.30],
]

FRONTIER_POLICIES: dict[str, tuple[list[list[float]], list[float]]] = {
    "F10": (F10_MATRIX, FRONTIER_OPENER),
    "F20": (F20_MATRIX, FRONTIER_OPENER),
    "F30": (F30_MATRIX, FRONTIER_OPENER),
}


def _self_check() -> None:
    """Fail loudly at import rather than silently at spend time."""
    for level, (label, (matrix, opener)) in zip(
        FRONTIER_LEVELS, sorted(FRONTIER_POLICIES.items())
    ):
        if matrix != _build(level):
            raise ValueError(
                f"{label}: literal matrix disagrees with the construction at m={level}"
            )
        for i, row in enumerate(matrix):
            if len(row) != 4:
                raise ValueError(f"{label} row {i}: expected 4 columns, got {len(row)}")
            if abs(sum(row) - 1.0) > 1e-9:
                raise ValueError(f"{label} row {i}: sums to {sum(row)!r}, not 1.0")
            if abs(row[3] - level) > 1e-12:
                raise ValueError(
                    f"{label} row {i}: S5 mass {row[3]!r}, expected {level!r}"
                )
        if len(opener) != 4 or abs(sum(opener) - 1.0) > 1e-9:
            raise ValueError(f"{label}: opener {opener!r} is not a distribution")
        if opener[3] != 0.0:
            raise ValueError(f"{label}: S5 is not a valid opener")


_self_check()
