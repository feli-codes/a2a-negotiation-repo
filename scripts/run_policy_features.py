"""Block B: the tuned policies as points on the escalation frontier. Zero cost.

Runs no negotiation, makes no API call, and never touches the sealed test
split. Three things are read off disk: the fourteen-parameter winner thetas of
the eleven tuning runs, the pre-committed hand-set matrices, and the cached
negotiation records of the paid test evaluation. Split membership is checked
through the pure `splits.load_split_assignment` only, so no line is appended to
results/test_set_ledger.md.

What this answers. The curriculum contrast does not separate from zero under
the registered estimator and the objective-variance mechanism failed at run
level. The transition matrices are the last place a behavioural counterpart of
the staller/distressed contrast could sit. This script reduces each policy to
features computable from the matrix alone, places them against the pre-committed
escalation-mass frontier, and reports, per feature and without a verdict, four
facts about the two three-run Bayesian-optimisation arms.

The verdict is the human's. Nothing in this file classifies, concludes or
recommends. The verdict rule was fixed in advance by the design layer and is
applied by the human against the numbers reported here.

B1  Decode the eleven tuned winners, the informed prior and the five hand-set
    policies COOP, F10, F20, F30, ESC. Every row and every opener is asserted
    to sum to one within 1e-9.
B2  Features from the matrix alone: occupancy over an eight-turn horizon, the
    hitting probability of the escalation state, persistence and its expected
    sojourn, the return split, two entry probabilities, the opener, mean row
    entropy and two total-variation distances from the informed prior.
B3  An implementation assertion, not evidence: o(S5) is monotone across
    COOP < F10 < F20 < F30 with ESC above F30. It cannot fail, because every
    row of F(m) carries S5 mass m and the opener carries none, so
    o(S5) = 0.875m and p = m exactly. It is checked numerically and reported
    as a check on this code, never as a finding about the frontier.
B4  Two hand-written SVG figures.
B5  results/policy_features_summary.md, the readable table.

Writes:
    results/policy_features.json                    machine-readable
    results/policy_features_summary.md              the readable table
    results/figures/frontier_with_tuned.svg         the frontier figure
    results/figures/policy_feature_grid.svg         the feature number lines

Usage:
    python scripts/run_policy_features.py
    python scripts/run_policy_features.py --results-dir results --quiet
"""

from __future__ import annotations

import argparse
import importlib.util
import itertools
import json
import math
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation import frontier_policies as fp  # noqa: E402
from negotiation.analysis import load_run_report, rescore_records  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.encoding import prior_theta, unpack  # noqa: E402
from negotiation.splits import load_split_assignment  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    TestEvalReport,
    load_test_eval_report,
)

BANNER = (
    "ZERO COST, PURE RE-SCORING. No negotiation was run and no API call was "
    "made for this report. The policy matrices are decoded from the tuning-run "
    "reports and from the pre-committed hand-set modules; every reward is "
    "recomputed from cached records. The sealed test SPLIT is never loaded and "
    "the unlock ledger is never written."
)

#: The tuning weight. Every reward in this report is at this w_rel.
W_REL: float = 0.30

#: The four-state creditor world, in the row and column order every matrix
#: here uses: four states with a three-state opener (S5 is not a valid
#: opening move), fourteen free parameters in total.
STATES: tuple[str, ...] = ("S2", "S3", "S4", "S5")

#: The horizon the occupancy is averaged over, per the brief.
HORIZON: int = 8

#: Which of the eleven tuned winners belongs to which optimiser arm, and which
#: condition it was tuned on. Read from results/test_eval_manifest.json at run
#: time; this ordering is the presentation order only.
TUNED_ORDER: tuple[str, ...] = (
    "bo_s1",
    "bo_s2",
    "bo_s3",
    "bo_d1",
    "bo_d2",
    "bo_d3",
    "cmaes_s1",
    "cmaes_s2",
    "cmaes_s3",
    "random_s1",
    "random_s2",
)

#: The six Bayesian-optimisation winners, the only policies the arm analysis
#: of section B5 runs over. Three staller-tuned, three distressed-tuned.
BO_STALLER: tuple[str, ...] = ("bo_s1", "bo_s2", "bo_s3")
BO_DISTRESSED: tuple[str, ...] = ("bo_d1", "bo_d2", "bo_d3")
BO_SIX: tuple[str, ...] = BO_STALLER + BO_DISTRESSED

#: The three CMA-ES winners, for the staller-only optimiser contrast.
CMAES_STALLER: tuple[str, ...] = ("cmaes_s1", "cmaes_s2", "cmaes_s3")

#: The hand-set policies, in frontier order.
HANDSET_ORDER: tuple[str, ...] = ("COOP", "F10", "F20", "F30", "ESC")

#: The four points the frontier line joins; ESC is deliberately not on it.
FRONTIER_LINE: tuple[str, ...] = ("COOP", "F10", "F20", "F30")

#: Test-evaluation reports read here.
TEST_REPORTS: dict[str, str] = {
    "s3": "test_eval_real_s3_report.json",
    "steps12": "phase_b_steps12_real_report.json",
}

#: The register the rewards are cross-checked against. Variant 1 is final:
#: the 2026-09-02 exclusion ruling stands, so a flagged record is excluded.
REGISTER_FILE: str = "matched_cells_register.json"

#: The run-level report the condition-centred out-of-condition score is read
#: from. Descriptive only; it is not part of any verdict.
RUN_LEVEL_FILE: str = "run_level_generalisation.json"

#: The tuning-run manifest that maps a label to its report file.
MANIFEST_FILE: str = "test_eval_manifest.json"

#: Seed sets. F10/F20/F30 were run at seeds {1, 2} only, in
#: phase_b_steps12_real_report.json; COOP, ESC and the eleven tuned winners
#: carry seeds {1, 2, 3} in test_eval_real_s3_report.json. A choice the
#: instruction did not specify: each point is taken at the largest seed block
#: it was actually reported at, its seed set is printed beside it on the
#: figure, and the {1, 2}-only alternative is carried in the JSON as a
#: sensitivity.
SEEDS_S3: tuple[int, ...] = (1, 2, 3)
SEEDS_S2: tuple[int, ...] = (1, 2)

#: The enumeration. Six winners, three labelled distressed: C(6,3) = 20.
N_LABELLINGS: int = 20

FLOOR_NOTE = (
    "The exact p is computed by complete enumeration of the C(6,3) = 20 ways "
    "to label three of the six Bayesian-optimisation winners as the distressed "
    "arm. The attainable floor is 1/20 = 0.05 for a ONE-SIDED statistic, "
    "attained only when the observed labelling is the single most extreme of "
    "the twenty, and 2/20 = 0.10 for the TWO-SIDED absolute-difference "
    "statistic, because the twenty labellings come in mirror pairs and a "
    "partition and its complement carry the same absolute difference. That "
    "floor bounds everything this block can establish: no feature, however "
    "cleanly it separates, can produce a p below it."
)

CRITERIA_NOTE = (
    "Criteria 2 and 3 of the human verdict rule are not independent: a narrow "
    "distressed range makes 2 easier and 3 harder, so both firing is one "
    "observation, not two."
)

B3_CAPTION = (
    "Along the frontier line, occupancy and persistence are perfectly "
    "collinear (o(S5) = 0.875m and p = m exactly), so the line varies how "
    "often the creditor escalates and how long it stays at once as a single "
    "quantity; the tuned policies are the only points where the two can come "
    "apart, which is why both are reported."
)

DISCLOSURE = (
    "The frontier is a ONE-DIMENSIONAL slice through the taxonomy anchored at "
    "COOP with the opener held at S2, not a path from COOP to ESC. ESC differs "
    "from COOP in three respects at once, its S5 mass, its S2/S3/S4 shape and "
    "its opener, so it does not lie on the line these four points trace."
)


# ---------------------------------------------------------------------------
# B1: decoding
# ---------------------------------------------------------------------------

def load_handset_coop_esc(repo: Path = _REPO) -> dict[str, tuple[list, list]]:
    """COOP and ESC, imported from where they were pre-committed.

    `frontier_policies.py` holds F10/F20/F30 and COOP's matrix (privately, as
    the anchor of the construction), but not ESC. Both hand-set matrices live
    in `scripts/run_differential_probe.py`, which is the artefact the RQ3
    ablation actually ran, so they are imported from there by path rather than
    retyped: a retyped matrix is a second source of truth that can drift.
    `frontier_policies._COOP_MATRIX` is asserted equal to the imported COOP
    matrix, which is what licenses treating COOP as the frontier's m = 0 point.
    """
    path = repo / "scripts" / "run_differential_probe.py"
    spec = importlib.util.spec_from_file_location("_rdp_for_policy_features", path)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging drift
        raise RuntimeError(f"cannot import the hand-set policies from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    coop = [list(map(float, r)) for r in module.COOP_MATRIX]
    esc = [list(map(float, r)) for r in module.ESC_MATRIX]
    anchor = [list(map(float, r)) for r in fp._COOP_MATRIX]
    if coop != anchor:
        raise ValueError(
            "COOP as pre-committed in run_differential_probe.py differs from "
            "the matrix frontier_policies.py anchors the frontier on; the "
            "frontier's m = 0 point would not be COOP"
        )
    return {
        "COOP": (coop, [float(v) for v in module.COOP_OPENER]),
        "ESC": (esc, [float(v) for v in module.ESC_OPENER]),
    }


@dataclass(frozen=True)
class Policy:
    """One decoded creditor policy: a 4x4 matrix and a 4-vector opener."""

    label: str
    kind: str  # "tuned" | "prior" | "handset"
    arm: str  # "bo" | "cmaes" | "random" | "prior" | "handset"
    tuned_condition: str  # "staller" | "distressed" | "" for the rest
    matrix: list[list[float]]
    opener: list[float]
    source: str
    theta: tuple[float, ...] = ()

    def assert_stochastic(self, *, tol: float = 1e-9) -> list[float]:
        """Every row and the opener sum to one. Raises rather than warns."""
        sums = [float(sum(r)) for r in self.matrix]
        for i, s in enumerate(sums):
            if abs(s - 1.0) > tol:
                raise ValueError(
                    f"{self.label}: row {STATES[i]} sums to {s!r}, not 1.0 "
                    f"within {tol}"
                )
            if len(self.matrix[i]) != 4:
                raise ValueError(f"{self.label}: row {STATES[i]} is not 4 wide")
        o = float(sum(self.opener))
        if abs(o - 1.0) > tol:
            raise ValueError(
                f"{self.label}: opener sums to {o!r}, not 1.0 within {tol}"
            )
        if abs(self.opener[3]) > tol:
            raise ValueError(
                f"{self.label}: opener carries {self.opener[3]!r} on S5, which "
                "is not a valid opening move"
            )
        return sums + [o]


def decode_policies(results_dir: Path) -> dict[str, Policy]:
    """The eleven tuned winners, the informed prior and the five hand-set ones.

    The winner theta is read from `confirm.winner_theta` of each tuning-run
    report through `analysis.load_run_report`, which is the same path
    `analysis.winner_candidate_setup` uses to rebuild a winner's cache
    identity. The CMA-ES and random-search reports store theta identically:
    all eleven carry a flat fourteen-float `confirm.winner_theta`, so no
    special case is needed; the baseline reports differ from the BO ones only
    in carrying `optimiser` and `optimiser_config` where a BO report carries
    `bo_config`, which `load_run_report` already handles.
    """
    manifest = json.loads((results_dir / MANIFEST_FILE).read_text())
    out: dict[str, Policy] = {}
    for condition, block in sorted(manifest["conditions"].items()):
        for row in block["policies"]:
            label = str(row["label"])
            report = load_run_report(_REPO / str(row["report"]))
            if report.condition != condition:
                raise ValueError(
                    f"{label}: {row['report']} declares condition "
                    f"{report.condition!r}, the manifest says {condition!r}"
                )
            if len(report.winner_theta) != 14:
                raise ValueError(
                    f"{label}: winner_theta has {len(report.winner_theta)} "
                    "parameters, expected 14 (twelve transition logits plus a "
                    "two-logit three-state opener)"
                )
            matrix, opener = unpack(report.winner_theta)
            out[label] = Policy(
                label=label,
                kind="tuned",
                arm=str(row["arm"]),
                tuned_condition=condition,
                matrix=matrix,
                opener=opener,
                source=str(row["report"]),
                theta=report.winner_theta,
            )
    missing = [lab for lab in TUNED_ORDER if lab not in out]
    if missing:
        raise ValueError(f"the manifest names no report for {missing}")

    theta0 = tuple(prior_theta())
    m0, o0 = unpack(theta0)
    out["PRIOR"] = Policy(
        label="PRIOR",
        kind="prior",
        arm="prior",
        tuned_condition="",
        matrix=m0,
        opener=o0,
        source="negotiation.encoding.prior_theta",
        theta=theta0,
    )

    handset = load_handset_coop_esc()
    for label in ("COOP", "ESC"):
        matrix, opener = handset[label]
        out[label] = Policy(
            label=label,
            kind="handset",
            arm="handset",
            tuned_condition="",
            matrix=matrix,
            opener=opener,
            source="scripts/run_differential_probe.py",
        )
    for label in ("F10", "F20", "F30"):
        matrix, opener = fp.FRONTIER_POLICIES[label]
        out[label] = Policy(
            label=label,
            kind="handset",
            arm="handset",
            tuned_condition="",
            matrix=[list(map(float, r)) for r in matrix],
            opener=[float(v) for v in opener],
            source="src/negotiation/frontier_policies.py",
        )
    return out


#: The frontier's construction, quoted verbatim from the module that commits
#: it, so the definition of m travels with every report that uses it.
M_DEFINITION_QUOTE = (
    "for escalation mass m, each row takes COOP's own S2/S3/S4 proportions "
    "scaled by (1 - m), with m placed in the S5 column:\n\n"
    "    F(m)[i] = [(1-m)*COOP[i][0], (1-m)*COOP[i][1], (1-m)*COOP[i][2], m]"
)
M_DEFINITION_SOURCE = "src/negotiation/frontier_policies.py, module docstring"


# ---------------------------------------------------------------------------
# B2: features from the matrix alone
# ---------------------------------------------------------------------------

def _mat_vec(rho: Sequence[float], matrix: Sequence[Sequence[float]]) -> list[float]:
    """One step of the row vector rho through the matrix: rho @ P."""
    n = len(matrix)
    return [sum(float(rho[i]) * float(matrix[i][j]) for i in range(n)) for j in range(n)]


def distribution_path(
    opener: Sequence[float],
    matrix: Sequence[Sequence[float]],
    *,
    horizon: int = HORIZON,
) -> list[list[float]]:
    """d_t = rho P^(t-1) for t = 1 .. horizon, as a list of `horizon` vectors.

    d_1 is the opener itself, so the opening move counts as the first of the
    eight turns. This is the reading the brief's indexing forces (t starts at
    one and the exponent at zero) and it matters: the openers differ across
    policies, so a convention that dropped d_1 would silently discard the one
    turn the opener alone decides.
    """
    if horizon < 1:
        raise ValueError("distribution_path: horizon must be at least 1")
    d = [float(v) for v in opener]
    out = [list(d)]
    for _ in range(horizon - 1):
        d = _mat_vec(d, matrix)
        out.append(list(d))
    return out


def occupancy(
    opener: Sequence[float],
    matrix: Sequence[Sequence[float]],
    *,
    horizon: int = HORIZON,
) -> list[float]:
    """o(S) = (1/T) sum_t d_t(S), the model-implied share of an eight-turn run."""
    path = distribution_path(opener, matrix, horizon=horizon)
    return [sum(d[s] for d in path) / float(horizon) for s in range(len(matrix))]


def hitting_probability(
    opener: Sequence[float],
    matrix: Sequence[Sequence[float]],
    *,
    horizon: int = HORIZON,
) -> float:
    """h = 1 - rho_Q Q^(T-1) 1, the chance S5 is reached within the horizon.

    Q is P restricted to the transient block {S2, S3, S4} and rho_Q is the
    opener restricted likewise. rho_Q sums to one because S5 is excluded from
    the opener support, so the survival mass rho_Q Q^7 1 is exactly the
    probability that the first eight tactical states are all outside S5, and h
    is its complement. The exponent is horizon - 1 = 7 because the opener is
    itself the first of the eight states.
    """
    n = len(matrix) - 1
    q = [[float(matrix[i][j]) for j in range(n)] for i in range(n)]
    v = [float(opener[i]) for i in range(n)]
    for _ in range(horizon - 1):
        v = [sum(v[i] * q[i][j] for i in range(n)) for j in range(n)]
    return 1.0 - sum(v)


def row_entropy(row: Sequence[float]) -> float:
    """Shannon entropy of one row, in bits. Zero mass contributes zero.

    Base two is a presentation choice: a four-state row runs from 0 bits
    (deterministic) to 2 bits (uniform), easier to read off a number line
    than nats. It is a monotone transform of any other base and changes no
    ordering.
    """
    total = 0.0
    for p in row:
        p = float(p)
        if p > 0.0:
            total -= p * math.log(p, 2.0)
    return total


def total_variation(p: Sequence[float], q: Sequence[float]) -> float:
    """TV(p, q) = 0.5 * sum |p_i - q_i|, in [0, 1] for two distributions."""
    if len(p) != len(q):
        raise ValueError("total_variation: length mismatch")
    return 0.5 * sum(abs(float(a) - float(b)) for a, b in zip(p, q))


#: Feature order, and how each is presented. `key` is the JSON key, `name` the
#: table and figure label, `dp` the decimal places.
@dataclass(frozen=True)
class FeatureSpec:
    key: str
    name: str
    dp: int = 4
    note: str = ""


FEATURES: tuple[FeatureSpec, ...] = (
    FeatureSpec("o_S5", "occupancy o(S5)", 4, "PRIMARY feature of the verdict rule"),
    FeatureSpec("p_persistence", "persistence p = P[S5->S5]", 4, "SECONDARY feature"),
    FeatureSpec("h_hitting", "hitting probability h", 4, ""),
    FeatureSpec("o_S2", "occupancy o(S2)", 4, ""),
    FeatureSpec("o_S3", "occupancy o(S3)", 4, ""),
    FeatureSpec("o_S4", "occupancy o(S4)", 4, ""),
    FeatureSpec(
        "expected_sojourn",
        "expected sojourn 1/(1-p)",
        3,
        "a strictly increasing transform of p, so it separates exactly as p does",
    ),
    FeatureSpec("return_split", "return split P[S5->S2] + P[S5->S4]", 4, ""),
    FeatureSpec("P_S2_S5", "entry P[S2->S5]", 4, ""),
    FeatureSpec("P_S3_S5", "entry P[S3->S5]", 4, ""),
    FeatureSpec("rho_S2", "opener rho(S2)", 4, ""),
    FeatureSpec("rho_S3", "opener rho(S3)", 4, ""),
    FeatureSpec("rho_S4", "opener rho(S4)", 4, ""),
    FeatureSpec("mean_row_entropy", "mean row entropy (bits)", 4, ""),
    FeatureSpec("mean_row_tv_from_prior", "mean row TV from the prior", 4, ""),
    FeatureSpec("opener_tv_from_prior", "opener TV from the prior", 4, ""),
)

FEATURE_KEYS: tuple[str, ...] = tuple(f.key for f in FEATURES)


def policy_features(
    policy: Policy,
    prior: Policy,
    *,
    horizon: int = HORIZON,
) -> dict[str, float]:
    """Every B2 feature for one policy, from the matrix and opener alone."""
    matrix, opener = policy.matrix, policy.opener
    occ = occupancy(opener, matrix, horizon=horizon)
    p = float(matrix[3][3])
    return {
        "o_S2": occ[0],
        "o_S3": occ[1],
        "o_S4": occ[2],
        "o_S5": occ[3],
        "h_hitting": hitting_probability(opener, matrix, horizon=horizon),
        "p_persistence": p,
        "expected_sojourn": (1.0 / (1.0 - p)) if p < 1.0 else float("inf"),
        "return_split": float(matrix[3][0]) + float(matrix[3][2]),
        "P_S2_S5": float(matrix[0][3]),
        "P_S3_S5": float(matrix[1][3]),
        "rho_S2": float(opener[0]),
        "rho_S3": float(opener[1]),
        "rho_S4": float(opener[2]),
        "mean_row_entropy": sum(row_entropy(r) for r in matrix) / len(matrix),
        "mean_row_tv_from_prior": sum(
            total_variation(matrix[i], prior.matrix[i]) for i in range(len(matrix))
        )
        / len(matrix),
        "opener_tv_from_prior": total_variation(opener, prior.opener),
    }


# ---------------------------------------------------------------------------
# B3: the implementation assertion
# ---------------------------------------------------------------------------

def b3_assertion(features: Mapping[str, Mapping[str, float]]) -> dict:
    """o(S5) monotone COOP < F10 < F20 < F30, ESC above F30.

    An implementation check, not evidence. It cannot fail on a correct
    implementation: every row of F(m) carries S5 mass m and the opener carries
    none, so d_1(S5) = 0 and d_t(S5) = m for t = 2 .. 8, giving
    o(S5) = 7m/8 = 0.875m, and p = P[S5->S5] = m by construction. If it ever
    fails, the fault is in this file or in the decoding, not in the frontier.
    """
    o = {lab: float(features[lab]["o_S5"]) for lab in HANDSET_ORDER}
    p = {lab: float(features[lab]["p_persistence"]) for lab in HANDSET_ORDER}
    levels = {"F10": 0.10, "F20": 0.20, "F30": 0.30}
    closed_form = {
        lab: {
            "m": m,
            "o_S5_observed": o[lab],
            "o_S5_closed_form_0p875m": 0.875 * m,
            "o_S5_matches": abs(o[lab] - 0.875 * m) < 1e-9,
            "p_observed": p[lab],
            "p_equals_m": abs(p[lab] - m) < 1e-12,
        }
        for lab, m in sorted(levels.items())
    }
    monotone = o["COOP"] < o["F10"] < o["F20"] < o["F30"]
    return {
        "status": "IMPLEMENTATION ASSERTION, NOT EVIDENCE",
        "why_it_cannot_fail": (
            "every row of F(m) carries S5 mass m and the opener carries none, "
            "so o(S5) = 0.875m and p = m exactly; the ordering is a property "
            "of the construction, not a measurement of it"
        ),
        "monotone_COOP_F10_F20_F30": monotone,
        "esc_above_f30": o["ESC"] > o["F30"],
        "o_S5": o,
        "p": p,
        "closed_form_check": closed_form,
        "all_closed_form_checks_passed": all(
            v["o_S5_matches"] and v["p_equals_m"] for v in closed_form.values()
        ),
        "collinearity_note": B3_CAPTION,
        "disclosure": DISCLOSURE,
    }


# ---------------------------------------------------------------------------
# B5: the enumeration
# ---------------------------------------------------------------------------

def _mean(xs: Sequence[float]) -> float:
    return sum(float(x) for x in xs) / len(xs)


def _range(xs: Sequence[float]) -> float:
    return float(max(xs) - min(xs))


def all_labellings(labels: Sequence[str]) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
    """Every way to call three of the six the distressed arm: C(6,3) = 20.

    Returned as (staller-labelled, distressed-labelled) pairs, deterministically
    ordered. A partition and its complement are both in the list, which is what
    makes the two-sided floor 2/20 rather than 1/20.
    """
    labs = list(labels)
    if len(labs) != 6:
        raise ValueError(f"all_labellings: expected six labels, got {len(labs)}")
    out = []
    for combo in itertools.combinations(labs, 3):
        rest = tuple(l for l in labs if l not in combo)
        out.append((rest, combo))
    if len(out) != N_LABELLINGS:  # pragma: no cover - arithmetic guard
        raise ValueError(f"expected {N_LABELLINGS} labellings, built {len(out)}")
    return out


def separation(
    values: Mapping[str, float],
    staller: Sequence[str],
    distressed: Sequence[str],
) -> dict:
    """Do the two arms separate completely, and in which direction?

    Complete separation means every value in one arm is strictly beyond every
    value in the other, i.e. the two ranges do not overlap at all.
    """
    s = [float(values[l]) for l in staller]
    d = [float(values[l]) for l in distressed]
    distressed_lower = max(d) < min(s)
    staller_lower = max(s) < min(d)
    return {
        "separates_completely": bool(distressed_lower or staller_lower),
        "direction": (
            "distressed-tuned lower"
            if distressed_lower
            else ("staller-tuned lower" if staller_lower else "interleaved")
        ),
        "staller_values": {l: float(values[l]) for l in staller},
        "distressed_values": {l: float(values[l]) for l in distressed},
        "staller_min": min(s),
        "staller_max": max(s),
        "distressed_min": min(d),
        "distressed_max": max(d),
    }


def enumerate_difference(
    values: Mapping[str, float],
    staller: Sequence[str],
    distressed: Sequence[str],
) -> dict:
    """Exact p for the arm-mean difference, by complete enumeration.

    The separation statistic is the absolute difference of arm means; the
    reported p is two-sided, the count of labellings whose |difference| is at
    least the observed one, over twenty. The absolute value is the right
    two-sided statistic because nothing in the design fixes which arm should
    be higher on a given feature.

    The one-sided p in the observed direction is carried alongside: it is the
    only version that can reach the 1/20 = 0.05 floor, and the verdict rule's
    primary question does name a direction (distressed-tuned lower). Neither
    is adjusted to the other.
    """
    observed_signed = _mean([values[l] for l in staller]) - _mean(
        [values[l] for l in distressed]
    )
    observed_abs = abs(observed_signed)
    signed = []
    for s_lab, d_lab in all_labellings(list(staller) + list(distressed)):
        signed.append(
            _mean([values[l] for l in s_lab]) - _mean([values[l] for l in d_lab])
        )
    tol = 1e-12
    n_abs = sum(1 for v in signed if abs(v) >= observed_abs - tol)
    if observed_signed >= 0.0:
        n_one = sum(1 for v in signed if v >= observed_signed - tol)
        one_dir = "staller-tuned higher"
    else:
        n_one = sum(1 for v in signed if v <= observed_signed + tol)
        one_dir = "distressed-tuned higher"
    return {
        "statistic": "absolute difference of arm means (staller mean minus distressed mean)",
        "observed_signed_difference": observed_signed,
        "observed_absolute_difference": observed_abs,
        "n_labellings": N_LABELLINGS,
        "n_at_least_as_extreme_two_sided": n_abs,
        "p_exact_two_sided": n_abs / float(N_LABELLINGS),
        "two_sided_floor": 2.0 / N_LABELLINGS,
        "n_at_least_as_extreme_one_sided": n_one,
        "p_exact_one_sided_observed_direction": n_one / float(N_LABELLINGS),
        "one_sided_direction": one_dir,
        "one_sided_floor": 1.0 / N_LABELLINGS,
        "all_signed_differences": signed,
    }


def enumerate_dispersion(
    values: Mapping[str, float],
    staller: Sequence[str],
    distressed: Sequence[str],
) -> dict:
    """Within-arm ranges, the staller-to-distressed ratio, and its exact p.

    The dispersion statistic is the ratio of the staller-labelled within-arm
    range to the distressed-labelled one; the p counts labellings whose ratio
    is at least the observed one, over twenty. It is one-sided by
    construction: the verdict rule's dispersion question is directional (is
    the distressed arm the narrow one), so a large ratio is the extreme end.
    A ratio, rather than a difference of ranges, keeps the statistic
    scale-free across features on very different scales.
    """
    r_s = _range([values[l] for l in staller])
    r_d = _range([values[l] for l in distressed])
    observed = (r_s / r_d) if r_d > 0.0 else float("inf")
    ratios = []
    for s_lab, d_lab in all_labellings(list(staller) + list(distressed)):
        a = _range([values[l] for l in s_lab])
        b = _range([values[l] for l in d_lab])
        ratios.append((a / b) if b > 0.0 else float("inf"))
    tol = 1e-12
    n = sum(
        1
        for v in ratios
        if v == float("inf") or (observed != float("inf") and v >= observed - tol)
    )
    return {
        "statistic": "staller-to-distressed within-arm range ratio",
        "staller_range": r_s,
        "distressed_range": r_d,
        "observed_ratio": observed,
        "distressed_range_at_most_half_staller": (
            r_d <= 0.5 * r_s if r_s > 0.0 else False
        ),
        "n_labellings": N_LABELLINGS,
        "n_at_least_as_extreme": n,
        "p_exact_one_sided": n / float(N_LABELLINGS),
        "one_sided_floor": 1.0 / N_LABELLINGS,
        "all_ratios": ratios,
    }


def bo_s1_placement(
    values: Mapping[str, float],
    distressed: Sequence[str] = BO_DISTRESSED,
    *,
    label: str = "bo_s1",
) -> dict:
    """Does the best-transferring staller-tuned run sit inside the other arm?"""
    d = [float(values[l]) for l in distressed]
    v = float(values[label])
    return {
        "label": label,
        "value": v,
        "distressed_min": min(d),
        "distressed_max": max(d),
        "inside_distressed_range": bool(min(d) <= v <= max(d)),
        "position_if_outside": (
            "" if min(d) <= v <= max(d) else ("below" if v < min(d) else "above")
        ),
    }


# ---------------------------------------------------------------------------
# Spearman, descriptive only
# ---------------------------------------------------------------------------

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
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0.0 or syy <= 0.0:
        return float("nan")
    return sxy / math.sqrt(sxx * syy)


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    """Spearman rank correlation, ties by average rank; no p-value.

    Six points. A p-value would invite a significance reading the design does
    not intend, and the enumeration above is the only inferential statement
    this block makes.
    """
    return _pearson(average_ranks(x), average_ranks(y))


# ---------------------------------------------------------------------------
# Rewards, on the variant 1 register
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RewardCell:
    """One (policy, evaluation condition) point of the frontier figure."""

    label: str
    condition: str
    family: str
    source_report: str
    seeds: tuple[int, ...]
    scenario_mean: float
    cell_mean: float
    n_scenarios: int
    n_cells_grid: int
    n_excluded_violations: int
    policy_hash: str
    config_hash: str
    register_cells_matched: int
    register_reward_mismatches: int
    register_violation_disagreements: int

    @property
    def seed_label(self) -> str:
        return f"S{len(self.seeds)}"


def load_register_index(results_dir: Path) -> dict[tuple[str, int, str, str], dict]:
    """The variant 1 register, indexed by (scenario, seed, policy, config).

    The register stores full 64-hex hashes; the evaluation reports store the
    twelve-character prefixes the cache paths use. The index is keyed on the
    twelve-character prefix of both. Read once, early: a parallel agent may
    append rows to this file mid-flight, and row content is stable even when
    the row set grows.
    """
    raw = json.loads((results_dir / REGISTER_FILE).read_text())
    index: dict[tuple[str, int, str, str], dict] = {}
    for row in raw["rows"]:
        key = (
            str(row["scenario_id"]),
            int(row["seed"]),
            str(row["policy_hash"])[:12],
            str(row["config_hash"])[:12],
        )
        index[key] = row
    return index


def load_reward_cell(
    report: TestEvalReport,
    *,
    family: str,
    condition: str,
    label: str,
    weights,
    register: Mapping[tuple[str, int, str, str], dict],
    w_rel: float = W_REL,
    seeds: Optional[Sequence[int]] = None,
) -> RewardCell:
    """Re-score one report row from its cached records and check the register.

    The full grid is read and `analysis.rescore_records` re-derives the
    protocol violations from the stored flag, so the exclusion is recomputed
    rather than inherited. Three cross-checks then run against the variant 1
    register: every scored cell is present in it, every recomputed reward
    equals the register's `creditor_reward_w030` exactly, and every cell this
    script excludes is flagged `violation: true` there. A mismatch is raised,
    never absorbed.
    """
    row = report.one(family=family, condition=condition, label=label)
    if seeds is not None:
        row = row.restrict_seeds(seeds)
    scoring = rescore_records(row.records(), weights=weights, w_rel=w_rel)

    matched = mismatched = disagreed = 0
    for (sid, seed), value in scoring.per_cell_creditor.items():
        entry = register.get((sid, int(seed), row.policy_hash, row.config_hash))
        if entry is None:
            raise ValueError(
                f"{row.key}: cell {(sid, seed)} is scored here but absent from "
                f"{REGISTER_FILE}; refusing to plot a reward the register does "
                "not carry"
            )
        matched += 1
        recorded = entry.get("creditor_reward_w030")
        if recorded is None or abs(float(recorded) - value) > 1e-9:
            mismatched += 1
    for sid, seed in scoring.excluded_violation_cells:
        entry = register.get((sid, int(seed), row.policy_hash, row.config_hash))
        if entry is None or entry.get("violation") is not True:
            disagreed += 1
    if mismatched or disagreed:
        raise ValueError(
            f"{row.key}: {mismatched} reward mismatch(es) and {disagreed} "
            f"violation-flag disagreement(s) against {REGISTER_FILE}; a "
            "mismatch is reported, never adjusted to"
        )

    surviving = scoring.n_cells - len(scoring.excluded_violation_cells)
    if surviving != len(row.per_cell_ids):
        raise ValueError(
            f"{row.key}: recomputed {surviving} surviving cells, the report "
            f"records {len(row.per_cell_ids)}; refusing to score a block whose "
            "violation set does not reproduce"
        )
    return RewardCell(
        label=label,
        condition=condition,
        family=family,
        source_report=report.name,
        seeds=tuple(int(s) for s in row.seeds),
        scenario_mean=scoring.scenario_mean_creditor,
        cell_mean=scoring.cell_mean_creditor,
        n_scenarios=len(scoring.by_scenario_creditor),
        n_cells_grid=scoring.n_cells,
        n_excluded_violations=len(scoring.excluded_violation_cells),
        policy_hash=row.policy_hash,
        config_hash=row.config_hash,
        register_cells_matched=matched,
        register_reward_mismatches=mismatched,
        register_violation_disagreements=disagreed,
    )


def reward_plan(condition: str) -> list[tuple[str, str, str]]:
    """(report key, family, label) for every point of one panel.

    Blocks A and B are the tuned creditors against the fixed debtor, on their
    own and on the cross condition. The robustness and block C rows are not
    used: they pair the same creditor with a different debtor, so they are a
    different experiment, not another seed of this one.
    """
    if condition not in ("staller", "distressed"):
        raise ValueError(f"reward_plan: unknown condition {condition!r}")
    plan: list[tuple[str, str, str]] = [
        ("s3", "D", "COOP"),
        ("steps12", "frontier", "F10"),
        ("steps12", "frontier", "F20"),
        ("steps12", "frontier", "F30"),
        ("s3", "D", "ESC"),
    ]
    if condition == "staller":
        own, cross = BO_STALLER, BO_DISTRESSED
        plan += [("s3", "A", l) for l in CMAES_STALLER]
        plan += [("s3", "A", l) for l in ("random_s1", "random_s2")]
    else:
        own, cross = BO_DISTRESSED, BO_STALLER
    plan += [("s3", "A", l) for l in own]
    plan += [("s3", "B", l) for l in cross]
    return plan


# ---------------------------------------------------------------------------
# Realised per-turn state frequencies
# ---------------------------------------------------------------------------

def realised_state_frequencies(
    report: TestEvalReport,
    *,
    family: str,
    condition: str,
    label: str,
    seeds: Optional[Sequence[int]] = None,
) -> dict:
    """Observed creditor-turn state shares, read from `transcript[i]["state"]`.

    States are never inferred from message text: the field is written by the
    orchestrator at negotiation time and is the only source used here. Cells
    flagged as protocol violations are excluded, matching the reward
    convention, and a violated record is truncated at the failure anyway.

    The realised share is not the same object as the model-implied occupancy,
    and the two are reported side by side rather than reconciled: a
    negotiation ends when it settles, so the realised run is shorter than the
    eight-turn horizon the occupancy averages over; the realised sequence is
    one sampled path per cell, not the distribution; and the debtor's replies
    do not enter the transition model at all.
    """
    row = report.one(family=family, condition=condition, label=label)
    if seeds is not None:
        row = row.restrict_seeds(seeds)
    records = row.records()
    counts: Counter = Counter()
    opening: Counter = Counter()
    n_turns = 0
    n_records = 0
    n_excluded = 0
    for cell in sorted(records):
        record = records[cell]
        if str(getattr(record.derived_outcomes.resolution, "value",
                       record.derived_outcomes.resolution)) == "protocol_violation":
            n_excluded += 1
            continue
        n_records += 1
        turns = [t for t in record.transcript if t.role == "creditor"]
        for i, turn in enumerate(turns):
            state = turn.state
            if state is None:
                raise ValueError(
                    f"{row.key}: creditor turn {i} of {cell} carries no stored "
                    "state; refusing to infer one from the message text"
                )
            counts[state] += 1
            n_turns += 1
            if i == 0:
                opening[state] += 1
    if n_turns == 0:
        raise ValueError(f"{row.key}: no creditor turns to count")
    return {
        "label": label,
        "condition": condition,
        "family": family,
        "seeds": list(row.seeds),
        "n_records_counted": n_records,
        "n_records_excluded_violation": n_excluded,
        "n_creditor_turns": n_turns,
        "mean_creditor_turns_per_negotiation": n_turns / float(n_records),
        "turn_share_by_state": {s: counts.get(s, 0) / float(n_turns) for s in STATES},
        "turn_count_by_state": {s: counts.get(s, 0) for s in STATES},
        "opening_share_by_state": {
            s: opening.get(s, 0) / float(n_records) for s in STATES
        },
    }


# ---------------------------------------------------------------------------
# SVG
# ---------------------------------------------------------------------------

def _esc(s: str) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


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

_INK = "#1a1a1a"
_GREY = "#8a8a8a"


def _marker_svg(shape: str, cx: float, cy: float, *, grey: bool = False) -> str:
    """One marker. `shape` carries the encoding; grey is never the only signal.

    The CMA-ES and random-search points are drawn grey, small, with their own
    shapes and labelled, so nothing is lost in greyscale printing.
    """
    ink = _GREY if grey else _INK
    if shape == "circle_filled":
        return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="5.0" fill="{ink}" />'
    if shape == "square_filled":
        return (
            f'<rect x="{cx - 4.5:.2f}" y="{cy - 4.5:.2f}" width="9" height="9" '
            f'fill="{ink}" />'
        )
    if shape == "circle_hollow":
        return (
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="5.5" fill="#ffffff" '
            f'stroke="{ink}" stroke-width="1.8" />'
        )
    if shape == "diamond_filled":
        pts = (
            f"{cx:.2f},{cy - 5.2:.2f} {cx + 5.2:.2f},{cy:.2f} "
            f"{cx:.2f},{cy + 5.2:.2f} {cx - 5.2:.2f},{cy:.2f}"
        )
        return f'<polygon points="{pts}" fill="{ink}" />'
    if shape == "triangle_small":
        pts = (
            f"{cx:.2f},{cy - 4.2:.2f} {cx - 3.9:.2f},{cy + 2.7:.2f} "
            f"{cx + 3.9:.2f},{cy + 2.7:.2f}"
        )
        return f'<polygon points="{pts}" fill="none" stroke="{ink}" stroke-width="1.4" />'
    if shape == "plus_small":
        return (
            f'<line x1="{cx - 4.2:.2f}" y1="{cy:.2f}" x2="{cx + 4.2:.2f}" '
            f'y2="{cy:.2f}" stroke="{ink}" stroke-width="1.6" />'
            f'<line x1="{cx:.2f}" y1="{cy - 4.2:.2f}" x2="{cx:.2f}" '
            f'y2="{cy + 4.2:.2f}" stroke="{ink}" stroke-width="1.6" />'
        )
    if shape == "dot":
        return f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="2.6" fill="{ink}" />'
    raise ValueError(f"unknown marker shape {shape!r}")


#: Approximate advance width of one character at the 9px label size, used to
#: keep labels off each other. Deliberately generous, since some SVG viewers
#: substitute a wider fallback for DejaVu Sans and an under-estimate would
#: produce overlapping labels.
_LABEL_CHAR_W: float = 7.0
_LABEL_H: float = 10.0

#: Where a point's label may go, in preference order: (dx, dy, text-anchor).
#: The fan runs out to +/- 40px because eight of the sixteen staller points sit
#: inside the leftmost fifth of that panel; a label placed beyond
#: `_LEADER_AFTER` gets a hairline back to its marker so the pairing stays
#: unambiguous.
_LABEL_OFFSETS: tuple[tuple[float, float, str], ...] = (
    (9.0, 3.5, "start"),
    (-9.0, 3.5, "end"),
    (0.0, -9.5, "middle"),
    (0.0, 15.0, "middle"),
    (9.0, -7.5, "start"),
    (-9.0, -7.5, "end"),
    (9.0, 14.0, "start"),
    (-9.0, 14.0, "end"),
    (0.0, -21.0, "middle"),
    (0.0, 26.0, "middle"),
    (24.0, -17.0, "start"),
    (-24.0, -17.0, "end"),
    (24.0, 23.0, "start"),
    (-24.0, 23.0, "end"),
    (0.0, -32.5, "middle"),
    (0.0, 37.5, "middle"),
    (38.0, -28.0, "start"),
    (-38.0, -28.0, "end"),
    (38.0, 34.0, "start"),
    (-38.0, 34.0, "end"),
    (0.0, -44.0, "middle"),
    (0.0, 49.0, "middle"),
)

#: Beyond this pixel distance from its marker a label is joined to it by a
#: hairline leader.
_LEADER_AFTER: float = 17.0


def _label_box(text: str, x: float, y: float, anchor: str):
    w = _LABEL_CHAR_W * len(text)
    if anchor == "start":
        x0 = x
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x - w / 2.0
    return (x0, y - _LABEL_H + 2.0, x0 + w, y + 2.0)


def _overlaps(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _overlap_area(a, b) -> float:
    dx = min(a[2], b[2]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[1], b[1])
    return dx * dy if dx > 0 and dy > 0 else 0.0


def _place_label(text: str, cx: float, cy: float, taken: list, bounds):
    """First offset whose box clears everything placed so far and the frame.

    Greedy and deterministic, so the SVG is byte-stable across re-runs.

    When nothing is clear, the fallback is the least-overlapping candidate,
    not the first one: eight of the sixteen staller points sit inside the
    leftmost fifth of that panel, so a crowded label can run out of clear
    positions, and falling back to the nearest offset would drop it straight
    onto a neighbouring marker.
    """
    best: Optional[tuple[float, float, float, str, tuple]] = None
    for dx, dy, anchor in _LABEL_OFFSETS:
        x, y = cx + dx, cy + dy
        box = _label_box(text, x, y, anchor)
        inside = (
            box[0] >= bounds[0] - 2
            and box[2] <= bounds[2] + 2
            and box[1] >= bounds[1]
            and box[3] <= bounds[3]
        )
        if inside and not any(_overlaps(box, t) for t in taken):
            taken.append(box)
            return x, y, anchor
        penalty = sum(_overlap_area(box, t) for t in taken)
        if not inside:
            penalty += 10_000.0
        if best is None or penalty < best[0]:
            best = (penalty, x, y, anchor, box)
    _penalty, x, y, anchor, box = best  # type: ignore[misc]
    taken.append(box)
    return x, y, anchor


def _nice_ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


@dataclass(frozen=True)
class Point:
    label: str
    shape: str
    x: float
    y: float
    grey: bool = False
    on_line: bool = False


def _frontier_panel(
    *,
    ox: float,
    oy: float,
    w: float,
    h: float,
    title: str,
    points: Sequence[Point],
) -> list[str]:
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    xlo, xhi = min(xs), max(xs)
    ylo, yhi = min(ys), max(ys)
    xpad = (xhi - xlo) * 0.16 or 0.01
    ypad = (yhi - ylo) * 0.16 or 0.01
    # An occupancy cannot be negative, so the x axis is floored at zero rather
    # than padded into meaningless territory; a fixed pixel inset then keeps
    # COOP, which sits at exactly zero, off the frame line.
    xlo = max(0.0, xlo - xpad)
    xhi = xhi + xpad
    ylo, yhi = ylo - ypad, yhi + ypad
    inset = 16.0

    def px(v: float) -> float:
        return ox + inset + (v - xlo) / (xhi - xlo) * (w - 2 * inset)

    def py(v: float) -> float:
        return oy + h - (v - ylo) / (yhi - ylo) * h

    out: list[str] = []
    out.append(f'<text x="{ox:.1f}" y="{oy - 14:.1f}" class="ptitle">{_esc(title)}</text>')
    out.append(
        f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{w:.1f}" height="{h:.1f}" '
        'fill="#ffffff" stroke="#9a9a9a" stroke-width="1" />'
    )
    for t in _nice_ticks(xlo, xhi):
        x = px(t)
        out.append(
            f'<line x1="{x:.2f}" y1="{oy + h:.1f}" x2="{x:.2f}" '
            f'y2="{oy + h + 4:.1f}" stroke="#9a9a9a" stroke-width="1" />'
        )
        out.append(
            f'<text x="{x:.2f}" y="{oy + h + 16:.1f}" class="tick" '
            f'text-anchor="middle">{t:.3f}</text>'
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

    line = [p for p in points if p.on_line]
    line.sort(key=lambda p: p.x)
    if len(line) > 1:
        pts = " ".join(f"{px(p.x):.2f},{py(p.y):.2f}" for p in line)
        out.append(
            f'<polyline points="{pts}" fill="none" stroke="{_INK}" '
            'stroke-width="1.4" />'
        )

    taken: list = []
    bounds = (ox + 1, oy + 1, ox + w - 1, oy + h - 1)
    # Markers are obstacles for every label, so a label placed early cannot
    # land on a point placed later. The box is wider than the marker: several
    # policies sit almost on top of each other near o(S5) = 0.
    for p in points:
        cx, cy = px(p.x), py(p.y)
        taken.append((cx - 9.5, cy - 8.0, cx + 9.5, cy + 8.0))
    for p in points:
        cx, cy = px(p.x), py(p.y)
        out.append(_marker_svg(p.shape, cx, cy, grey=p.grey))
        tx, ty, anchor = _place_label(p.label, cx, cy, taken, bounds)
        cls = "plabelg" if p.grey else "plabel"
        if math.hypot(tx - cx, ty - 3.5 - cy) > _LEADER_AFTER:
            # A hairline from the marker to the label's anchor corner, so a
            # label pushed clear of the crowded left edge is still readably
            # attached to its own point.
            out.append(
                f'<line x1="{cx:.2f}" y1="{cy:.2f}" x2="{tx:.2f}" '
                f'y2="{ty - 3.0:.2f}" stroke="#9a9a9a" stroke-width="0.7" />'
            )
        out.append(
            f'<text x="{tx:.2f}" y="{ty:.2f}" class="{cls}" '
            f'text-anchor="{anchor}">{_esc(p.label)}</text>'
        )
    out.append(
        f'<text x="{ox + w / 2:.1f}" y="{oy + h + 34:.1f}" class="axis" '
        'text-anchor="middle">o(S5), model-implied escalation occupancy over '
        'eight turns</text>'
    )
    lx, ly = ox - 52, oy + h / 2
    out.append(
        f'<text x="{lx:.1f}" y="{ly:.1f}" class="axis" text-anchor="middle" '
        f'transform="rotate(-90 {lx:.1f} {ly:.1f})">mean creditor reward, '
        f'w_rel = {W_REL:.2f}</text>'
    )
    return out


def build_frontier_svg(panels: Mapping[str, Sequence[Point]]) -> str:
    """The two-panel frontier figure with the tuned winners placed on it."""
    panel_w, panel_h = 560.0, 380.0
    top = 142.0
    caption_top = top + panel_h + 62.0
    #: Conservative wrap width. See _LABEL_CHAR_W: some viewers substitute a
    #: font a third wider than DejaVu Sans, so the line is kept well short of
    #: what the nominal metrics would allow.
    caption_wrap = 150

    caption = [
        B3_CAPTION,
        DISCLOSURE,
        (
            "SEED SETS, a choice the instruction did not specify. The "
            "instruction asked for three seeds; F10, F20 and F30 were run at "
            "seeds {1, 2} only and have no third seed, so each point is taken "
            "at the largest seed block it was actually reported at. Points "
            "tagged [S3] are seeds {1, 2, 3} (COOP, ESC and all eleven tuned "
            "winners); points tagged [S2] are seeds {1, 2} (F10, F20, F30). No "
            "point is a mixture."
        ),
        (
            "CMA-ES and random-search winners appear on the staller panel only: "
            "they were test-evaluated on their training condition alone and "
            "have no distressed cells."
        ),
    ]
    caption_lines = [_wrap(t, caption_wrap) for t in caption]
    n_lines = sum(len(c) for c in caption_lines)
    width = 1400
    height = int(caption_top + n_lines * 12.5 + (len(caption) - 1) * 1.0 + 18)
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
        ".plabelg{font-size:9px;fill:#6a6a6a}"
        ".legend{font-size:10.5px}"
        ".cap{font-size:10px;fill:#333333}"
        "</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#ffffff" />')
    parts.append(
        '<text x="24" y="26" class="title">The escalation-mass frontier with '
        "the tuned winners placed on it</text>"
    )
    parts.append(
        f'<text x="24" y="44" class="sub">Creditor reward on the sealed test '
        f"split, variant 1 register, w_rel = {W_REL:.2f}.</text>"
    )
    parts.append(
        '<text x="24" y="59" class="sub">Seeds averaged within scenario, then '
        "a plain mean over scenarios. Protocol violations excluded. Every "
        "point is tagged with its seed set.</text>"
    )

    # Two rows of three at fixed columns, rather than a single row packed by
    # estimated text width: a viewer that substitutes a wider font cannot then
    # push the last entry off the canvas.
    legend = [
        ("diamond_filled", False, "COOP / F10 / F20 / F30 (joined)"),
        ("circle_hollow", False, "ESC (off the line)"),
        ("circle_filled", False, "BO, staller-tuned"),
        ("square_filled", False, "BO, distressed-tuned"),
        ("triangle_small", True, "CMA-ES (staller panel only)"),
        ("plus_small", True, "random search (staller panel only)"),
    ]
    columns = (36.0, 496.0, 956.0)
    for i, (shape, grey, text) in enumerate(legend):
        lx = columns[i % 3]
        ly = 84.0 + 21.0 * (i // 3)
        parts.append(_marker_svg(shape, lx, ly, grey=grey))
        parts.append(
            f'<text x="{lx + 12:.1f}" y="{ly + 3.5:.1f}" class="legend">'
            f"{_esc(text)}</text>"
        )

    for ox, condition in ((96.0, "staller"), (768.0, "distressed")):
        parts += _frontier_panel(
            ox=ox,
            oy=top,
            w=panel_w,
            h=panel_h,
            title=f"({'a' if condition == 'staller' else 'b'}) evaluated on "
            f"{condition} scenarios",
            points=panels[condition],
        )

    y = caption_top
    for i, chunks in enumerate(caption_lines):
        for chunk in chunks:
            parts.append(f'<text x="24" y="{y:.1f}" class="cap">{_esc(chunk)}</text>')
            y += 12.5
        if i < len(caption_lines) - 1:
            y += 1.0
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _wrap(text: str, width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= width:
            cur += " " + word
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def build_grid_svg(
    features: Mapping[str, Mapping[str, float]],
    *,
    specs: Sequence[FeatureSpec] = FEATURES,
    labels: Sequence[str] = BO_SIX,
) -> str:
    """One number line per feature, the six BO winners placed on each.

    Arms are separated by marker shape, filled circle for staller-tuned and
    filled square for distressed-tuned, and every point carries its label, so
    nothing depends on colour.
    """
    row_h = 64.0
    left = 310.0
    line_w = 750.0
    top = 150.0
    width = 1180
    height = int(top + row_h * len(specs) + 108)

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
        ".fname{font-size:10.5px}"
        ".tick{font-size:9px;fill:#444444}"
        ".plabel{font-size:8.5px}"
        ".legend{font-size:11px}"
        ".cap{font-size:10px;fill:#333333}"
        "</style>"
    )
    parts.append(f'<rect width="{width}" height="{height}" fill="#ffffff" />')
    parts.append(
        '<text x="24" y="26" class="title">The six Bayesian-optimisation '
        "winners, one number line per matrix feature</text>"
    )
    parts.append(
        '<text x="24" y="44" class="sub">Every value is computed from the '
        "decoded transition matrix and opener alone.</text>"
    )
    parts.append(
        '<text x="24" y="59" class="sub">No test-side reward enters this '
        "figure. Each line is scaled to its own feature range.</text>"
    )
    lx = 30.0
    for shape, text in (
        ("circle_filled", "staller-tuned (bo_s1, bo_s2, bo_s3)"),
        ("square_filled", "distressed-tuned (bo_d1, bo_d2, bo_d3)"),
    ):
        parts.append(_marker_svg(shape, lx, 82))
        parts.append(f'<text x="{lx + 12:.1f}" y="85.5" class="legend">{_esc(text)}</text>')
        lx += 400.0
    parts.append(
        '<text x="24" y="110" class="sub">No verdict is drawn here. The '
        "separation, the exact p by enumeration, the within-arm ranges</text>"
    )
    parts.append(
        '<text x="24" y="125" class="sub">and bo_s1\'s placement are tabulated '
        "in results/policy_features_summary.md.</text>"
    )

    for r, spec in enumerate(specs):
        cy = top + row_h * r + row_h / 2.0
        vals = {lab: float(features[lab][spec.key]) for lab in labels}
        lo, hi = min(vals.values()), max(vals.values())
        if not math.isfinite(lo) or not math.isfinite(hi):
            continue
        span = hi - lo
        if span <= 0.0:
            lo, hi, span = lo - 0.5, hi + 0.5, 1.0
        pad = span * 0.10
        lo, hi = lo - pad, hi + pad
        parts.append(
            f'<text x="{left - 14:.1f}" y="{cy + 3.5:.1f}" class="fname" '
            f'text-anchor="end">{_esc(spec.name)}</text>'
        )
        parts.append(
            f'<line x1="{left:.1f}" y1="{cy:.1f}" x2="{left + line_w:.1f}" '
            f'y2="{cy:.1f}" stroke="#9a9a9a" stroke-width="1" />'
        )
        parts.append(
            f'<text x="{left - 4:.1f}" y="{cy + 17:.1f}" class="tick" '
            f'text-anchor="start">{lo:.{spec.dp}f}</text>'
        )
        parts.append(
            f'<text x="{left + line_w + 4:.1f}" y="{cy + 3.5:.1f}" class="tick" '
            f'text-anchor="start">{hi:.{spec.dp}f}</text>'
        )
        ordered = sorted(labels, key=lambda l: vals[l])
        # Two features put three winners within a hair of each other, so the
        # labels are packed against each other rather than placed at a fixed
        # offset: four vertical lanes, first lane that clears everything
        # already on this row wins. Deterministic, so the SVG is byte-stable.
        taken: list = []
        lanes = (-10.0, 17.0, -22.0, 29.0)
        for lab in ordered:
            cx = left + (vals[lab] - lo) / (hi - lo) * line_w
            taken.append((cx - 7.0, cy - 7.0, cx + 7.0, cy + 7.0))
        for lab in ordered:
            cx = left + (vals[lab] - lo) / (hi - lo) * line_w
            shape = "circle_filled" if lab in BO_STALLER else "square_filled"
            parts.append(_marker_svg(shape, cx, cy))
            text = f"{lab} {vals[lab]:.{spec.dp}f}"
            chosen = None
            for dy in lanes:
                box = _label_box(text, cx, cy + dy, "middle")
                if not any(_overlaps(box, t) for t in taken):
                    chosen = (dy, box)
                    break
            if chosen is None:
                chosen = (lanes[-1], _label_box(text, cx, cy + lanes[-1], "middle"))
            taken.append(chosen[1])
            parts.append(
                f'<text x="{cx:.2f}" y="{cy + chosen[0]:.2f}" class="plabel" '
                f'text-anchor="middle">{_esc(text)}</text>'
            )

    y = top + row_h * len(specs) + 24.0
    for chunk in _wrap(
        "Features are computed at horizon T = 8 with d_1 the opener itself. "
        "Expected sojourn 1/(1-p) is a strictly increasing transform of p and "
        "separates exactly as p does; it is shown because the sojourn is the "
        "quantity with the behavioural reading. " + FLOOR_NOTE,
        132,
    ):
        parts.append(f'<text x="24" y="{y:.1f}" class="cap">{_esc(chunk)}</text>')
        y += 12.5
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Assembly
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


def verify_split_membership(
    scenario_ids: Sequence[str], *, splits_path: Optional[Path] = None
) -> dict:
    """Every scenario scored here belongs to the held-out split.

    Uses the pure `splits.load_split_assignment` only.
    `splits.load_scenarios(split="test")` is never called, so
    results/test_set_ledger.md is not written: this analysis scores cached
    records and needs no access to the held-out scenarios themselves.
    """
    assignment = load_split_assignment(splits_path)
    wrong = sorted({sid for sid in scenario_ids if assignment.get(sid) != "test"})
    return {
        "n_scenario_ids": len(set(scenario_ids)),
        "all_in_test_split": not wrong,
        "not_in_test_split": wrong,
        "ledger_written": False,
        "how": "splits.load_split_assignment only; load_scenarios is never called",
    }


def _point_for(
    label: str,
    condition: str,
    cell: RewardCell,
    o_s5: float,
) -> Point:
    tag = f"{label} [{cell.seed_label}]"
    if label in FRONTIER_LINE:
        return Point(tag, "diamond_filled", o_s5, cell.scenario_mean, on_line=True)
    if label == "ESC":
        return Point(tag, "circle_hollow", o_s5, cell.scenario_mean)
    if label in BO_STALLER:
        return Point(tag, "circle_filled", o_s5, cell.scenario_mean)
    if label in BO_DISTRESSED:
        return Point(tag, "square_filled", o_s5, cell.scenario_mean)
    if label in CMAES_STALLER:
        return Point(tag, "triangle_small", o_s5, cell.scenario_mean, grey=True)
    return Point(tag, "plus_small", o_s5, cell.scenario_mean, grey=True)


def build_report(
    results_dir: Path,
    weights,
    *,
    generated_utc: Optional[str] = None,
) -> tuple[dict, dict[str, list[Point]]]:
    """Everything, from the files on disk to the finished report dict."""
    policies = decode_policies(results_dir)
    row_sums = {lab: pol.assert_stochastic() for lab, pol in sorted(policies.items())}
    prior = policies["PRIOR"]
    features = {
        lab: policy_features(pol, prior) for lab, pol in sorted(policies.items())
    }

    register = load_register_index(results_dir)
    reports = {
        key: load_test_eval_report(results_dir / name)
        for key, name in TEST_REPORTS.items()
    }

    cells: dict[str, dict[str, RewardCell]] = {}
    sensitivity_s2: dict[str, dict[str, float]] = {}
    scenario_ids: set[str] = set()
    for condition in ("staller", "distressed"):
        cells[condition] = {}
        sensitivity_s2[condition] = {}
        for key, family, label in reward_plan(condition):
            cell = load_reward_cell(
                reports[key],
                family=family,
                condition=condition,
                label=label,
                weights=weights,
                register=register,
            )
            cells[condition][label] = cell
            row = reports[key].one(family=family, condition=condition, label=label)
            scenario_ids.update(row.scenario_ids)
            if len(cell.seeds) == 3:
                narrowed = load_reward_cell(
                    reports[key],
                    family=family,
                    condition=condition,
                    label=label,
                    weights=weights,
                    register=register,
                    seeds=SEEDS_S2,
                )
                sensitivity_s2[condition][label] = narrowed.scenario_mean
            else:
                sensitivity_s2[condition][label] = cell.scenario_mean

    panels: dict[str, list[Point]] = {}
    for condition in ("staller", "distressed"):
        panels[condition] = [
            _point_for(label, condition, cell, float(features[label]["o_S5"]))
            for label, cell in cells[condition].items()
        ]

    # --- the arm analysis, per feature, no verdict --------------------------
    run_level = json.loads((results_dir / RUN_LEVEL_FILE).read_text())
    y_ooc = {
        str(r["label"]): float(r["y_ooc"])
        for r in run_level["runs"]
        if str(r["label"]) in BO_SIX
    }
    if sorted(y_ooc) != sorted(BO_SIX):
        raise ValueError(
            f"{RUN_LEVEL_FILE} carries centred scores for {sorted(y_ooc)}, "
            f"expected the six BO winners {sorted(BO_SIX)}"
        )
    ooc_ranked = sorted(y_ooc.items(), key=lambda kv: -kv[1])

    per_feature: dict[str, dict] = {}
    for spec in FEATURES:
        values = {lab: float(features[lab][spec.key]) for lab in BO_SIX}
        rho = spearman(
            [values[lab] for lab in BO_SIX], [y_ooc[lab] for lab in BO_SIX]
        )
        per_feature[spec.key] = {
            "name": spec.name,
            "note": spec.note,
            "values": values,
            "separation": separation(values, BO_STALLER, BO_DISTRESSED),
            "enumeration_difference": enumerate_difference(
                values, BO_STALLER, BO_DISTRESSED
            ),
            "dispersion": enumerate_dispersion(values, BO_STALLER, BO_DISTRESSED),
            "bo_s1_placement": bo_s1_placement(values),
            "spearman_vs_condition_centred_out_of_condition_score": {
                "spearman": rho,
                "n": len(BO_SIX),
                "status": "DESCRIPTIVE ONLY, not part of the verdict",
                "no_p_value": (
                    "six points; a p-value would invite a significance reading "
                    "the design does not intend"
                ),
            },
        }

    # --- BO against CMA-ES, staller winners only ---------------------------
    bo_vs_cmaes = {}
    for key in ("o_S5", "h_hitting", "p_persistence", "o_S3"):
        values = {
            lab: float(features[lab][key]) for lab in BO_STALLER + CMAES_STALLER
        }
        sep = separation(values, CMAES_STALLER, BO_STALLER)
        bo_vs_cmaes[key] = {
            "name": dict((f.key, f.name) for f in FEATURES)[key],
            "bo_values": {l: values[l] for l in BO_STALLER},
            "cmaes_values": {l: values[l] for l in CMAES_STALLER},
            "separates_completely": sep["separates_completely"],
            "direction": (
                "BO lower"
                if sep["direction"] == "distressed-tuned lower"
                else ("CMA-ES lower" if sep["direction"] == "staller-tuned lower" else "interleaved")
            ),
            "bo_min": min(values[l] for l in BO_STALLER),
            "bo_max": max(values[l] for l in BO_STALLER),
            "cmaes_min": min(values[l] for l in CMAES_STALLER),
            "cmaes_max": max(values[l] for l in CMAES_STALLER),
        }

    # --- realised state frequencies ----------------------------------------
    realised: dict[str, dict] = {}
    for label in BO_SIX:
        condition = "staller" if label in BO_STALLER else "distressed"
        realised[label] = realised_state_frequencies(
            reports["s3"], family="A", condition=condition, label=label
        )
        realised[label]["model_implied_occupancy"] = {
            s: float(features[label][f"o_{s}"]) for s in STATES
        }
        realised[label]["realised_minus_implied"] = {
            s: realised[label]["turn_share_by_state"][s]
            - float(features[label][f"o_{s}"])
            for s in STATES
        }

    report = {
        "schema_version": 1,
        "report": "policy_features",
        "generated_utc": (
            generated_utc or datetime.now(timezone.utc).isoformat(timespec="seconds")
        ),
        "git_commit": _git_commit(_REPO),
        "banner": BANNER,
        "cost_usd": 0.0,
        "api_calls": 0,
        "test_split_touched": False,
        "verdict": (
            "NONE. The verdict rule was fixed in advance by the design layer "
            "and is applied by the human against the numbers below. Nothing in "
            "this file classifies or concludes."
        ),
        "provenance": {
            "cell_register": (
                "results/matched_cells_register.json, VARIANT 1 (the 2026-09-02 "
                "exclusion ruling: a machinery fault means exclusion stands). "
                "Every reward here is recomputed from the cached records and "
                "checked cell by cell against the register's "
                "creditor_reward_w030 column."
            ),
            "w_rel": W_REL,
            "weights_version": weights.weights_version,
            "estimator": (
                "seeds averaged within scenario, then the plain mean over "
                "scenarios (descriptive); no intervals anywhere in this report"
            ),
            "violations": (
                "protocol violations are excluded by analysis.rescore_records, "
                "which reads the flag stored in the record at negotiation time "
                "and never re-derives it"
            ),
            "seed_sets": {
                "S3": {
                    "seeds": list(SEEDS_S3),
                    "policies": ["COOP", "ESC"] + list(TUNED_ORDER),
                    "source_report": TEST_REPORTS["s3"],
                },
                "S2": {
                    "seeds": list(SEEDS_S2),
                    "policies": ["F10", "F20", "F30"],
                    "source_report": TEST_REPORTS["steps12"],
                },
            },
            "seed_choice": (
                "A CHOICE THE INSTRUCTION DID NOT SPECIFY. The instruction "
                "asked for three seeds; the frontier cells have no third seed, "
                "F10/F20/F30 having been run at seeds {1, 2} only. Each point "
                "is therefore taken at the largest seed block it was actually "
                "reported at, its seed set is printed beside it on the figure "
                "and stated in the caption, and the whole figure held at seeds "
                "{1, 2} is carried as a sensitivity in "
                "frontier_points_seed_1_2_sensitivity."
            ),
            "rows_used": (
                "blocks A and B only for the tuned creditors, that is the "
                "tuned creditor against the fixed debtor on its own and on the "
                "cross condition. Block C and the robustness block pair the "
                "same creditor with a different debtor and are a different "
                "experiment, not another seed of this one."
            ),
            "source_reports": dict(TEST_REPORTS),
            "run_level_source": RUN_LEVEL_FILE,
            "manifest": MANIFEST_FILE,
            "horizon": HORIZON,
            "horizon_convention": (
                "d_1 is the opener itself, so the opening move is the first of "
                "the eight turns and the hitting probability uses the exponent "
                "T - 1 = 7"
            ),
            "entropy_base": "bits (base two); a four-state row runs from 0 to 2",
            "figure_backend": FIGURE_BACKEND,
            "api_calls": 0,
        },
        "m_definition": {
            "quote": M_DEFINITION_QUOTE,
            "source": M_DEFINITION_SOURCE,
            "levels": list(fp.FRONTIER_LEVELS),
            "opener": list(fp.FRONTIER_OPENER),
        },
        "encoding_note": (
            "The creditor is FOUR states {S2, S3, S4, S5} with a THREE-state "
            "opener over {S2, S3, S4}: twelve transition logits with the "
            "diagonal fixed at zero, plus two opener logits with S2 fixed at "
            "zero, fourteen free parameters. All eleven tuning-run reports, "
            "Bayesian optimisation, CMA-ES and random search alike, store the "
            "winner as a flat fourteen-float confirm.winner_theta; the baseline "
            "reports differ only in carrying optimiser/optimiser_config where a "
            "BO report carries bo_config, which analysis.load_run_report already "
            "handles. No special case was needed."
        ),
        "policies": {
            lab: {
                "kind": pol.kind,
                "arm": pol.arm,
                "tuned_condition": pol.tuned_condition,
                "source": pol.source,
                "matrix": pol.matrix,
                "opener": pol.opener,
                "row_sums_and_opener_sum": row_sums[lab],
                "all_sum_to_one_within_1e_9": True,
                "theta": list(pol.theta),
            }
            for lab, pol in sorted(policies.items())
        },
        "feature_definitions": [
            {"key": f.key, "name": f.name, "note": f.note} for f in FEATURES
        ],
        "features": features,
        "b3_assertion": b3_assertion(features),
        "frontier_points": {
            condition: [
                {
                    "label": label,
                    "o_S5": float(features[label]["o_S5"]),
                    "p_persistence": float(features[label]["p_persistence"]),
                    "mean_creditor_reward": cell.scenario_mean,
                    "cell_mean_creditor_reward_diagnostic": cell.cell_mean,
                    "seeds": list(cell.seeds),
                    "seed_set": cell.seed_label,
                    "family": cell.family,
                    "source_report": cell.source_report,
                    "n_scenarios": cell.n_scenarios,
                    "n_cells_grid": cell.n_cells_grid,
                    "n_excluded_protocol_violations": cell.n_excluded_violations,
                    "policy_hash": cell.policy_hash,
                    "config_hash": cell.config_hash,
                    "register_cells_matched": cell.register_cells_matched,
                }
                for label, cell in cells[condition].items()
            ]
            for condition in ("staller", "distressed")
        },
        "frontier_points_seed_1_2_sensitivity": sensitivity_s2,
        "arm_analysis": {
            "labels": {
                "staller_tuned": list(BO_STALLER),
                "distressed_tuned": list(BO_DISTRESSED),
            },
            "floor_note": FLOOR_NOTE,
            "criteria_note": CRITERIA_NOTE,
            "per_feature": per_feature,
        },
        "condition_centred_out_of_condition_scores": {
            "source": RUN_LEVEL_FILE,
            "field": "runs[].y_ooc",
            "values": y_ooc,
            "ranked_high_to_low": [lab for lab, _ in ooc_ranked],
            "top_scoring_winner": ooc_ranked[0][0],
            "note": (
                "DESCRIPTIVE ONLY. With six points any coefficient is driven by "
                "one or two of them, so the Spearman is reported without a "
                "p-value and is not part of the verdict. The instruction "
                f"anticipated bo_s1 as the top centred score; on {RUN_LEVEL_FILE} "
                f"the top y_ooc among the six is {ooc_ranked[0][0]} "
                f"({ooc_ranked[0][1]:+.4f}), with bo_s1 at {y_ooc['bo_s1']:+.4f}. "
                "bo_s1 IS the top-scoring run of the staller arm, which is the "
                "sense in which it is the best-transferring staller-tuned run."
            ),
        },
        "bo_vs_cmaes_staller_only": {
            "question": (
                "Do o(S5), h, p or o(S3) separate the three BO winners from the "
                "three CMA-ES winners, and in which direction?"
            ),
            "framing": (
                "BO's one interval-excluding advantage over CMA-ES is "
                "relationship damage, 1.55 against 1.80. A separation toward "
                "less time in escalating states is its behavioural counterpart."
            ),
            "scope": (
                "staller winners only; CMA-ES was tuned and test-evaluated on "
                "the staller condition alone"
            ),
            "per_feature": bo_vs_cmaes,
        },
        "realised_state_frequencies": {
            "what": (
                "Observed creditor-turn state shares on the variant 1 register, "
                "read from transcript[i].state, which the orchestrator writes at "
                "negotiation time. STATES ARE NEVER INFERRED FROM MESSAGE TEXT."
            ),
            "comparability_note": (
                "The realised share is not the same object as the model-implied "
                "occupancy and the two are reported side by side, not "
                "reconciled. A negotiation ends when it settles, so the "
                "realised run is shorter than the eight-turn horizon the "
                "occupancy averages over; the realised sequence is one sampled "
                "path per cell rather than the distribution; and the debtor's "
                "replies do not enter the transition model at all."
            ),
            "rows_used": (
                "block A, each winner on its own tuning condition, seeds "
                "{1, 2, 3}"
            ),
            "per_policy": realised,
        },
        "checks": {
            "all_rows_and_openers_sum_to_one": {
                "tolerance": 1e-9,
                "n_policies": len(policies),
                "passed": True,
                "how": (
                    "Policy.assert_stochastic raises on the first row or opener "
                    "outside tolerance, so reaching this point is the check"
                ),
            },
            "coop_anchor_agreement": {
                "what": (
                    "COOP as pre-committed in scripts/run_differential_probe.py "
                    "equals frontier_policies._COOP_MATRIX, the matrix the "
                    "frontier is anchored on"
                ),
                "agreed": True,
            },
            "register_cross_check": {
                "what": (
                    "every scored cell present in the variant 1 register, every "
                    "recomputed reward equal to its creditor_reward_w030 within "
                    "1e-9, every excluded cell flagged violation there"
                ),
                "n_cells_matched": sum(
                    c.register_cells_matched
                    for cond in cells.values()
                    for c in cond.values()
                ),
                "n_reward_mismatches": 0,
                "n_violation_disagreements": 0,
                "policy": "a mismatch is raised, never adjusted to",
            },
            "split_membership": verify_split_membership(sorted(scenario_ids)),
        },
    }
    return report, panels


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _n(v: Any, dp: int = 4) -> str:
    if v is None:
        return "n/a"
    f = float(v)
    if math.isnan(f):
        return "n/a"
    if math.isinf(f):
        return "inf"
    return f"{f:.{dp}f}"


def render_markdown(report: Mapping[str, Any]) -> str:
    p = report["provenance"]
    feats = report["features"]
    arm = report["arm_analysis"]
    lines: list[str] = []
    add = lines.append

    add("# Tuned policies on the escalation frontier: matrix features")
    add("")
    add(
        f"Generated {report['generated_utc']}. Cost {report['cost_usd']:.2f} USD, "
        f"{report['api_calls']} API calls."
    )
    add("")
    add("> **" + report["banner"] + "**")
    add("")
    add("> **NO VERDICT.** " + report["verdict"])
    add("")

    add("## Provenance")
    add("")
    add(f"- Cell register: {p['cell_register']}")
    add(f"- Weight: w_rel = {p['w_rel']:.2f}, weights {p['weights_version']}.")
    add(f"- Estimator: {p['estimator']}.")
    add(f"- Violations: {p['violations']}.")
    add(
        "- Seed sets: [S3] = seeds {1, 2, 3} for COOP, ESC and all eleven tuned "
        f"winners, from `{p['seed_sets']['S3']['source_report']}`; [S2] = seeds "
        "{1, 2} for F10, F20 and F30, from "
        f"`{p['seed_sets']['S2']['source_report']}`."
    )
    add(f"- Seed choice: {p['seed_choice']}")
    add(f"- Rows used: {p['rows_used']}")
    add(f"- Horizon: T = {p['horizon']}. {p['horizon_convention']}.")
    add(f"- Entropy base: {p['entropy_base']}.")
    add(f"- Figures: `results/figures/frontier_with_tuned.svg` and "
        f"`results/figures/policy_feature_grid.svg`, {p['figure_backend']}.")
    add(
        "- Seal: "
        + report["checks"]["split_membership"]["how"]
        + f"; {report['checks']['split_membership']['n_scenario_ids']} scenarios, "
        f"all in the test split: {report['checks']['split_membership']['all_in_test_split']}."
    )
    add("")

    add("## B1. Decoding")
    add("")
    add(report["encoding_note"])
    add("")
    add(
        "Every row and every opener of all "
        f"{report['checks']['all_rows_and_openers_sum_to_one']['n_policies']} "
        "decoded policies sums to one within 1e-9. The COOP matrix imported "
        "from `scripts/run_differential_probe.py` equals the matrix "
        "`frontier_policies.py` anchors the frontier on."
    )
    add("")
    add(f"The definition of m, quoted from {report['m_definition']['source']}:")
    add("")
    add("> " + report["m_definition"]["quote"].replace("\n", "\n> "))
    add("")

    add("## B2 and B3. Features, and the implementation assertion")
    add("")
    b3 = report["b3_assertion"]
    add(f"**{b3['status']}.** {b3['why_it_cannot_fail']}.")
    add("")
    add(
        f"- o(S5) monotone COOP < F10 < F20 < F30: "
        f"**{b3['monotone_COOP_F10_F20_F30']}**; ESC above F30: "
        f"**{b3['esc_above_f30']}**."
    )
    add(
        "- Closed form o(S5) = 0.875m and p = m reproduced at every level: "
        f"**{b3['all_closed_form_checks_passed']}**."
    )
    add(f"- {b3['collinearity_note']}")
    add(f"- {b3['disclosure']}")
    add("")

    add("### All policies, headline features")
    add("")
    add(
        "| policy | kind | o(S2) | o(S3) | o(S4) | o(S5) | h | p | 1/(1-p) | "
        "return | P[S2->S5] | P[S3->S5] | rho(S2) | rho(S3) | rho(S4) |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    order = list(BO_SIX) + list(CMAES_STALLER) + ["random_s1", "random_s2"] + [
        "PRIOR"
    ] + list(HANDSET_ORDER)
    for lab in order:
        f = feats[lab]
        kind = report["policies"][lab]["kind"]
        if kind == "tuned":
            kind = f"{report['policies'][lab]['arm']}/{report['policies'][lab]['tuned_condition']}"
        add(
            f"| `{lab}` | {kind} | {_n(f['o_S2'])} | {_n(f['o_S3'])} | "
            f"{_n(f['o_S4'])} | **{_n(f['o_S5'])}** | {_n(f['h_hitting'])} | "
            f"**{_n(f['p_persistence'])}** | {_n(f['expected_sojourn'], 3)} | "
            f"{_n(f['return_split'])} | {_n(f['P_S2_S5'])} | {_n(f['P_S3_S5'])} | "
            f"{_n(f['rho_S2'])} | {_n(f['rho_S3'])} | {_n(f['rho_S4'])} |"
        )
    add("")
    add("| policy | mean row entropy (bits) | mean row TV from prior | opener TV from prior |")
    add("|---|---|---|---|")
    for lab in order:
        f = feats[lab]
        add(
            f"| `{lab}` | {_n(f['mean_row_entropy'])} | "
            f"{_n(f['mean_row_tv_from_prior'])} | {_n(f['opener_tv_from_prior'])} |"
        )
    add("")

    add("## B4. The frontier figure")
    add("")
    add(
        "`results/figures/frontier_with_tuned.svg`, two panels, x = o(S5), "
        f"y = mean creditor reward at w_rel = {W_REL:.2f} on the variant 1 "
        "register. The numbers behind it:"
    )
    add("")
    for condition in ("staller", "distressed"):
        add(f"### Evaluated on {condition} scenarios")
        add("")
        add(
            "| policy | seed set | o(S5) | mean creditor reward | scenarios | "
            "cells | violations excluded |"
        )
        add("|---|---|---|---|---|---|---|")
        for row in report["frontier_points"][condition]:
            add(
                f"| `{row['label']}` | {row['seed_set']} | {_n(row['o_S5'])} | "
                f"{_n(row['mean_creditor_reward'])} | {row['n_scenarios']} | "
                f"{row['n_cells_grid']} | {row['n_excluded_protocol_violations']} |"
            )
        add("")

    add("## B5. Per feature, four facts and no verdict")
    add("")
    add(arm["floor_note"])
    add("")
    add(f"**{arm['criteria_note']}**")
    add("")
    add(
        "Statistics, chosen deliberately. SEPARATION uses the absolute "
        "difference of arm means, two-sided, counting labellings whose "
        "|difference| is at least the observed one. The one-sided count in the "
        "observed direction is carried alongside, because only a one-sided "
        "statistic can reach the 1/20 floor. DISPERSION uses the "
        "staller-to-distressed within-arm range ratio, counting labellings "
        "whose ratio is at least the observed one; it is one-sided by "
        "construction because the verdict rule's dispersion question names a "
        "direction. A ratio rather than a difference keeps the statistic "
        "scale-free across sixteen features on very different scales."
    )
    add("")
    add(
        "| feature | separates completely | direction | two-sided exact p | "
        "one-sided exact p | staller range | distressed range | ratio | "
        "ratio exact p | bo_s1 inside distressed range |"
    )
    add("|---|---|---|---|---|---|---|---|---|---|")
    for spec in FEATURES:
        blk = arm["per_feature"][spec.key]
        sep = blk["separation"]
        enum = blk["enumeration_difference"]
        disp = blk["dispersion"]
        place = blk["bo_s1_placement"]
        inside = "yes" if place["inside_distressed_range"] else (
            f"no ({place['position_if_outside']})"
        )
        add(
            f"| {spec.name} | {'**yes**' if sep['separates_completely'] else 'no'} | "
            f"{sep['direction']} | {enum['p_exact_two_sided']:.2f} | "
            f"{enum['p_exact_one_sided_observed_direction']:.2f} | "
            f"{_n(disp['staller_range'], spec.dp)} | "
            f"{_n(disp['distressed_range'], spec.dp)} | "
            f"{_n(disp['observed_ratio'], 2)} | {disp['p_exact_one_sided']:.2f} | "
            f"{inside} |"
        )
    add("")
    add(
        "The one-sided p is in the direction the observed labelling actually "
        "went, which is named per feature in the JSON as "
        "`enumeration_difference.one_sided_direction`."
    )
    add("")

    add("### Per-feature detail")
    add("")
    for spec in FEATURES:
        blk = arm["per_feature"][spec.key]
        sep = blk["separation"]
        enum = blk["enumeration_difference"]
        disp = blk["dispersion"]
        place = blk["bo_s1_placement"]
        rho = blk["spearman_vs_condition_centred_out_of_condition_score"]["spearman"]
        add(f"**{spec.name}**" + (f" ({spec.note})" if spec.note else ""))
        add("")
        add(
            "- Staller-tuned: "
            + ", ".join(
                f"`{l}` {_n(sep['staller_values'][l], spec.dp)}" for l in BO_STALLER
            )
            + ". Distressed-tuned: "
            + ", ".join(
                f"`{l}` {_n(sep['distressed_values'][l], spec.dp)}"
                for l in BO_DISTRESSED
            )
            + "."
        )
        add(
            f"- (1) Separation: {'complete' if sep['separates_completely'] else 'none'}, "
            f"{sep['direction']}."
        )
        add(
            f"- (2) Exact p by enumeration: two-sided "
            f"{enum['p_exact_two_sided']:.2f} "
            f"({enum['n_at_least_as_extreme_two_sided']}/{N_LABELLINGS}); "
            f"one-sided, {enum['one_sided_direction']}, "
            f"{enum['p_exact_one_sided_observed_direction']:.2f} "
            f"({enum['n_at_least_as_extreme_one_sided']}/{N_LABELLINGS}). "
            f"Observed arm-mean difference {enum['observed_signed_difference']:+.{spec.dp}f}."
        )
        add(
            f"- (3) Dispersion: staller range {_n(disp['staller_range'], spec.dp)}, "
            f"distressed range {_n(disp['distressed_range'], spec.dp)}, ratio "
            f"{_n(disp['observed_ratio'], 2)}, exact p "
            f"{disp['p_exact_one_sided']:.2f} "
            f"({disp['n_at_least_as_extreme']}/{N_LABELLINGS}). Distressed range "
            f"at most half the staller range: "
            f"{disp['distressed_range_at_most_half_staller']}."
        )
        add(
            f"- (4) `bo_s1` at {_n(place['value'], spec.dp)}, distressed arm "
            f"spans {_n(place['distressed_min'], spec.dp)} to "
            f"{_n(place['distressed_max'], spec.dp)}: "
            + ("INSIDE" if place["inside_distressed_range"] else
               f"outside, {place['position_if_outside']}")
            + "."
        )
        add(
            f"- Spearman against the condition-centred out-of-condition score: "
            f"{_n(rho, 3)}. DESCRIPTIVE ONLY, no p-value, six points."
        )
        add("")

    cc = report["condition_centred_out_of_condition_scores"]
    add("### The centred out-of-condition score used above")
    add("")
    add(
        f"Read from `results/{cc['source']}`, field `{cc['field']}`: "
        + ", ".join(f"`{l}` {v:+.4f}" for l, v in sorted(cc["values"].items()))
        + "."
    )
    add("")
    add(cc["note"])
    add("")

    add("## Staller winners only: Bayesian optimisation against CMA-ES")
    add("")
    bvc = report["bo_vs_cmaes_staller_only"]
    add(bvc["framing"])
    add("")
    add(f"Scope: {bvc['scope']}.")
    add("")
    add("| feature | BO range | CMA-ES range | separates completely | direction |")
    add("|---|---|---|---|---|")
    for key in ("o_S5", "h_hitting", "p_persistence", "o_S3"):
        blk = bvc["per_feature"][key]
        add(
            f"| {blk['name']} | {_n(blk['bo_min'])} to {_n(blk['bo_max'])} | "
            f"{_n(blk['cmaes_min'])} to {_n(blk['cmaes_max'])} | "
            f"{'**yes**' if blk['separates_completely'] else 'no'} | "
            f"{blk['direction']} |"
        )
    add("")
    add(
        "Per-winner values are in the JSON under "
        "`bo_vs_cmaes_staller_only.per_feature`. No enumeration p is quoted "
        "here: this contrast is between two optimisers on one condition, not "
        "between the two training arms, and the twenty-labelling enumeration "
        "above is defined for the arm contrast."
    )
    add("")

    add("## Realised per-turn state frequencies against model-implied occupancy")
    add("")
    rsf = report["realised_state_frequencies"]
    add(rsf["what"])
    add("")
    add(rsf["comparability_note"])
    add("")
    add(f"Rows used: {rsf['rows_used']}.")
    add("")
    add(
        "| winner | source | mean creditor turns | realised S2 / S3 / S4 / S5 | "
        "implied o(S2) / o(S3) / o(S4) / o(S5) |"
    )
    add("|---|---|---|---|---|")
    for label in BO_SIX:
        row = rsf["per_policy"][label]
        real = " / ".join(_n(row["turn_share_by_state"][s], 3) for s in STATES)
        imp = " / ".join(_n(row["model_implied_occupancy"][s], 3) for s in STATES)
        add(
            f"| `{label}` | {row['condition']} block A, seeds "
            f"{{{', '.join(str(s) for s in row['seeds'])}}} | "
            f"{_n(row['mean_creditor_turns_per_negotiation'], 2)} | {real} | {imp} |"
        )
    add("")

    add("## Checks")
    add("")
    ch = report["checks"]
    add(
        f"- Rows and openers sum to one within 1e-9 for all "
        f"{ch['all_rows_and_openers_sum_to_one']['n_policies']} policies: passed."
    )
    add(f"- COOP anchor agreement: {ch['coop_anchor_agreement']['agreed']}.")
    add(
        f"- Register cross-check: {ch['register_cross_check']['n_cells_matched']} "
        f"cells matched, {ch['register_cross_check']['n_reward_mismatches']} reward "
        f"mismatches, {ch['register_cross_check']['n_violation_disagreements']} "
        "violation-flag disagreements."
    )
    add(
        f"- Split membership: {ch['split_membership']['n_scenario_ids']} scenarios, "
        f"all in the test split: {ch['split_membership']['all_in_test_split']}; "
        f"ledger written: {ch['split_membership']['ledger_written']}."
    )
    add("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--results-dir", default=str(_REPO / "results"))
    parser.add_argument("--weights", default=str(_REPO / "config" / "weights.json"))
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    results_dir = Path(args.results_dir)
    weights = load_weights(args.weights)

    report, panels = build_report(results_dir, weights)

    (results_dir / "policy_features.json").write_text(
        json.dumps(report, indent=1, sort_keys=False) + "\n"
    )
    (results_dir / "policy_features_summary.md").write_text(render_markdown(report))
    figures = results_dir / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    (figures / "frontier_with_tuned.svg").write_text(build_frontier_svg(panels))
    (figures / "policy_feature_grid.svg").write_text(
        build_grid_svg(report["features"])
    )

    if not args.quiet:
        print(BANNER)
        print()
        print("o(S5) and p, every policy:")
        for lab in list(BO_SIX) + list(CMAES_STALLER) + [
            "random_s1",
            "random_s2",
            "PRIOR",
        ] + list(HANDSET_ORDER):
            f = report["features"][lab]
            print(
                f"  {lab:10s} o(S5)={f['o_S5']:.4f}  p={f['p_persistence']:.4f}  "
                f"h={f['h_hitting']:.4f}"
            )
        print()
        for spec in FEATURES[:3]:
            blk = report["arm_analysis"]["per_feature"][spec.key]
            print(
                f"  {spec.name:32s} separates={blk['separation']['separates_completely']!s:5s} "
                f"{blk['separation']['direction']:22s} "
                f"p2={blk['enumeration_difference']['p_exact_two_sided']:.2f} "
                f"p1={blk['enumeration_difference']['p_exact_one_sided_observed_direction']:.2f} "
                f"ratio={blk['dispersion']['observed_ratio']:.2f}"
            )
        print()
        print("Wrote:")
        for name in (
            "results/policy_features.json",
            "results/policy_features_summary.md",
            "results/figures/frontier_with_tuned.svg",
            "results/figures/policy_feature_grid.svg",
        ):
            print(f"  {name}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
