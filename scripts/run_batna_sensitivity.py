"""The design section 3.3 BATNA sensitivity. Zero cost, no API call.

Pure re-scoring over the cached negotiation records of the sealed 50-scenario
test evaluation. Runs no negotiation, makes no API call, spends nothing, and
NEVER unlocks the test split: the block D rows are read through
`test_eval_loader`, whose strata come from data/splits.json joined against
data/benchmark.json rather than from `load_scenarios(split="test")`, which
would append a line to results/test_set_ledger.md for an access that is not
happening. config/weights.json is likewise never written; every perturbation
is an in-memory `with_overrides` copy.

RQ3's mechanism rests on the creditor's court-fallback parameters, whose levels
are admitted design choices (config/weights.json says so in its own note, and
delta_court = 0.80 has no recorded derivation), and the breakdown path those
parameters govern carries the bulk of the reward variance. If the
COOP-minus-ESC finding held only at one arbitrary setting of those levels it
would not be a finding. So the five parameter groups are perturbed by plus and
minus 50 per cent, one at a time and then at all thirty-two joint corners, the
block D records re-scored at each setting, and the survival criterion the
design layer fixed in advance of any number existing is evaluated.

Writes:
    results/batna_sensitivity_report.json
    results/batna_sensitivity_summary.md

Usage:
    python scripts/run_batna_sensitivity.py
    python scripts/run_batna_sensitivity.py --quiet
"""

from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import (  # noqa: E402
    W_REL_TUNED,
    interquartile_mean,
    rescore_records,
)
from negotiation.config import Weights, load_weights, with_overrides  # noqa: E402
from negotiation.schemas import Resolution  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    Cell,
    TestEvalLoaderError,
    TestEvalRow,
    load_test_eval_report,
    test_scenario_strata,
)

# ---------------------------------------------------------------------------
# What is perturbed, and what the criterion is
# ---------------------------------------------------------------------------

#: The sealed-test evaluation report carrying block D at three seeds.
SOURCE_REPORT = "test_eval_real_s3_report.json"

#: Where the RQ3 baseline this sensitivity is anchored to lives.
BASELINE_REPORT = "test_side_analysis_report.json"

CONDITIONS: tuple[str, ...] = ("staller", "distressed")
ARMS: tuple[str, ...] = ("COOP", "ESC")

SEED_SETS: dict[str, tuple[int, ...]] = {"S2": (1, 2), "S3": (1, 2, 3)}

#: The criterion is evaluated at the tuned central w_rel and the full seed
#: block; the other three sweep points are supplementary.
HEADLINE_W_REL = W_REL_TUNED
HEADLINE_SEED_SET = "S3"
W_REL_GRID: tuple[float, ...] = (0.0, 0.15, 0.30, 0.60)

#: The two perturbation factors, applied multiplicatively to every value in a
#: group. Plus and minus 50 per cent, exactly as commissioned.
FACTORS: tuple[float, ...] = (0.5, 1.5)

#: The five parameter groups, by the dotted path `with_overrides` takes. The
#: `int_valued` flag marks the one group whose pydantic type is dict[str, int]
#: and whose scaled values therefore have to be rounded.
GROUPS: dict[str, dict[str, Any]] = {
    "p_enforce": {
        "path": "batna_creditor.p_enforce_by_ability",
        "kind": "dict",
        "int_valued": False,
        "side": "creditor",
        "what": "probability the creditor enforces a judgment, by debtor ability to pay",
    },
    "p_ccj": {
        "path": "debtor.p_ccj_by_ability",
        "kind": "dict",
        "int_valued": False,
        "side": "debtor",
        "what": "probability of a county court judgment against the debtor, by ability to pay",
    },
    "delta_court": {
        "path": "batna_creditor.delta_court",
        "kind": "scalar",
        "int_valued": False,
        "side": "creditor",
        "what": "the creditor's discounted recovery on a satisfied judgment",
    },
    "c_court": {
        "path": "batna_creditor.c_court_by_size_band",
        "kind": "dict",
        "int_valued": False,
        "side": "creditor",
        "what": "the creditor's court cost, by invoice size band",
    },
    "court_days": {
        "path": "batna_court_days",
        "kind": "dict",
        "int_valued": True,
        "side": "debtor",
        "what": "the type-conditional court delay in days",
    },
}

GROUP_ORDER: tuple[str, ...] = tuple(GROUPS)

#: Quoted verbatim from the COMMS_LOG design entry of 2026-08-23, paragraph
#: "AND THE BATNA SENSITIVITY", so the criterion this report is judged against
#: cannot drift from the one that was set.
SURVIVAL_CRITERION_VERBATIM = (
    "SURVIVAL CRITERION, FIXED NOW AND BEFORE THE NUMBERS EXIST, so it cannot "
    "be read as chosen afterwards: sign preservation of COOP minus ESC in BOTH "
    "conditions, and preservation of the ordering that the distressed effect "
    "exceeds the staller one. No magnitude threshold, because there is no "
    "basis for one."
)

SURVIVAL_CRITERION_PROVENANCE = (
    "COMMS_LOG.md, design entry of 2026-08-23 headed "
    "'2026-08-23 DESIGN: THE TEST-SIDE ANALYSIS PASS IS COMMISSIONED. THE RQ4 "
    "ESTIMATOR QUESTION IS RULED. ZERO COST, AND IT IS NOW THE CRITICAL PATH.', "
    "paragraph 'AND THE BATNA SENSITIVITY'. The criterion was written by the "
    "design layer BEFORE this script existed and before any perturbed number "
    "had been computed; nothing in it was chosen after seeing a result."
)

BANNER = (
    "BATNA SENSITIVITY, design section 3.3. ZERO COST, NO API CALL, NO UNLOCK. "
    "Every figure is a re-scoring of the already-cached records of the sealed "
    "50-scenario test evaluation through reward.score under perturbed "
    "court-fallback weights held in memory only. config/weights.json is FROZEN "
    "and is never written; results/test_set_ledger.md is never appended to; no "
    "negotiation is run and no token is spent."
)

# ---------------------------------------------------------------------------
# Standing notes and disclosures
# ---------------------------------------------------------------------------

TIMEOUT_DISCLOSURE = (
    "'BREAKDOWN' HERE MEANS TIMEOUT. reward.score routes both broken_down and "
    "timeout outcomes down the same court-fallback branch, and in these block D "
    "caches EVERY non-settled record is a TIMEOUT: the debtor never emitted a "
    "walk_away. The perturbations therefore bite through timeouts, not through "
    "walk-aways. A reader meeting the word 'breakdown' in the reward code "
    "should read it as 'the court-fallback path', which is reached here only by "
    "running out of rounds."
)

INVARIANCE_DISCLOSURE = (
    "SETTLED RECORDS ARE BATNA-INVARIANT BY CONSTRUCTION. None of the five "
    "perturbed groups appears anywhere in the settlement branch of "
    "reward.score, so a settled cell scores identically at every setting in "
    "this grid. The COOP-minus-ESC contrast can move only through the "
    "NON-SETTLED cells, whose counts per condition and per arm are reported "
    "below. That asymmetry is itself the mechanism under test: ESC times out "
    "far more often than COOP, so ESC carries far more exposure to the "
    "court-fallback parameters than COOP does."
)

DEBTOR_SIDE_DISCLOSURE = (
    "TWO OF THE FIVE GROUPS CANNOT MOVE THIS QUANTITY, AND ARE PERTURBED "
    "ANYWAY. p_ccj and batna_court_days enter the DEBTOR's utility only; the "
    "creditor's reward, which is the whole of the COOP-minus-ESC contrast, does "
    "not read either of them. Their rows are therefore expected to reproduce "
    "the baseline exactly, and the thirty-two joint corners collapse to eight "
    "distinct creditor-side settings. Both are run and reported in full rather "
    "than silently dropped, because 'this parameter provably cannot affect the "
    "result' is a stronger statement when the number is shown, and because a "
    "non-zero divergence in one of those rows would be a bug in this script."
)

PRODUCT_DEGENERACY_DISCLOSURE = (
    "p_enforce AND delta_court ENTER THE CREDITOR REWARD ONLY AS THEIR PRODUCT "
    "(u_c = p_enforce x delta_court - c_court - w_rel x rel on the "
    "court-fallback path), so scaling either group by the same factor is "
    "arithmetically the same perturbation and their one-at-a-time rows are "
    "exact duplicates. Combined with the two creditor-inert groups this makes "
    "the effective creditor-side design a 3 x 3 one over (the product factor, "
    "the cost factor), not a 32-point corner set. The full grid is reported as "
    "commissioned; the duplication is stated here so a reader does not mistake "
    "two identical rows for a coincidence or a copy-paste error."
)

DELTA_COURT_DISCLOSURE = (
    "delta_court AT 1.5x IS 1.20, WHICH EXCEEDS FULL RECOVERY OF PRINCIPAL. "
    "The reward normalises a fully recovered invoice to R = 1.0, so a "
    "discounted court recovery of 1.20 is economically impossible: it would "
    "mean winning at court is worth more than being paid in full. The "
    "commissioned grid says plus and minus 50 per cent on every group with no "
    "carve-out, so it is APPLIED AS SPECIFIED and disclosed rather than "
    "silently clipped to 1.0. The consequence is that the +50 per cent "
    "delta_court rows are a HARDER test than the design needs: they hand the "
    "court fallback a payoff no real creditor could obtain, which shrinks the "
    "settlement advantage that drives the COOP-minus-ESC contrast. If the "
    "criterion survives there it survives a fortiori at any admissible value."
)

ROUNDING_DISCLOSURE = (
    "batna_court_days IS TYPED dict[str, int], SO SCALED VALUES ARE ROUNDED. "
    "Rounding is HALF AWAY FROM ZERO, implemented as int(x + 0.5) on the "
    "non-negative day counts, NOT Python's banker's round(), which would send "
    "22.5 to 22 and 67.5 to 68 inconsistently. The exact integers used are "
    "listed in the disclosures block of the JSON report. This affects the "
    "debtor's utility only and cannot move the creditor contrast."
)

PROBABILITY_RANGE_DISCLOSURE = (
    "EVERY PERTURBED PROBABILITY STAYS INSIDE [0, 1] AT BOTH FACTORS, and the "
    "script ASSERTS it rather than assuming it. The binding case is p_enforce "
    "for a healthy debtor: 0.65 x 1.5 = 0.975, which is admissible though "
    "implausibly high. No clipping is applied anywhere and none is needed."
)

POINT_ESTIMATE_DISCLOSURE = (
    "THE CRITERION IS DEFINED ON POINT ESTIMATES AND THIS REPORT CARRIES NO "
    "BOOTSTRAP INTERVALS. That is deliberate, not an omission. The criterion is "
    "sign preservation and ordering preservation of the point estimate, so an "
    "interval enters no clause of it; and the baseline's stratified bootstrap "
    "intervals already exist, computed once at the unperturbed weights, in "
    f"results/{BASELINE_REPORT} under rq3. Recomputing 43 x 4 x 2 intervals "
    "here would add no information to the decision the criterion governs and "
    "would invite reading a sensitivity grid as 43 independent inference "
    "problems, which it is not."
)

ESTIMATOR_NOTE = (
    "ESTIMATOR, MATCHING THE RQ3 CONVENTION EXACTLY. Per condition: both arms "
    "are restricted to the MATCHED surviving cells (a protocol violation on one "
    "arm removes the cell from both before either is scored), evaluation seeds "
    "are averaged within a scenario, and the arms are differenced per scenario. "
    "Two summaries of that per-scenario difference series are carried side by "
    f"side, both cross-checked against results/{BASELINE_REPORT}: the PROMOTED "
    "estimate, which is the plain mean over scenarios (this is what the "
    "test-side report promotes for RQ3, where the single fixed policy per side "
    "makes the outer bootstrap stage degenerate, so its stated point estimate "
    "is the unit's own value), and the INTERPOLATED INTERQUARTILE MEAN over the "
    "per-scenario differences. The criterion is evaluated on the promoted "
    "estimate and re-evaluated on the interquartile mean; both verdicts are "
    "reported, and a divergence between them would itself be a finding."
)

SEED_SET_NOTE = (
    "SEED COUNTS. S2 is seeds {1,2}, S3 is seeds {1,2,3}; the S=2 column is "
    "taken by narrowing the same three-seed rows, never by mixing report "
    "families. Seeds are averaged inside the score and are never counted as "
    "replicates. THE CRITERION IS EVALUATED ON S=3, because S=3 is the complete "
    "evaluation the 2026-08-19 third-seed top-up paid for and S=2 is a strict "
    "subset of it; S=2 is shown throughout only for the uniform "
    "both-seed-counts presentation convention this project reports under."
)


# ---------------------------------------------------------------------------
# Perturbation construction
# ---------------------------------------------------------------------------

def _round_half_away_from_zero(x: float) -> int:
    """int(x + 0.5) on a non-negative value: 22.5 -> 23, 67.5 -> 68."""
    if x < 0:  # pragma: no cover - no negative day count exists
        return -int(-x + 0.5)
    return int(x + 0.5)


def scale_group(weights: Weights, group: str, factor: float) -> tuple[str, Any]:
    """The (dotted path, replacement value) that scales one group by `factor`."""
    spec = GROUPS[group]
    path = spec["path"]
    current: Any = weights
    for part in path.split("."):
        current = getattr(current, part)
    if spec["kind"] == "scalar":
        return path, float(current) * factor
    if spec["int_valued"]:
        return path, {k: _round_half_away_from_zero(v * factor) for k, v in current.items()}
    return path, {k: float(v) * factor for k, v in current.items()}


def build_overrides(weights: Weights, factors: Mapping[str, float]) -> dict[str, Any]:
    """The `with_overrides` mapping for a setting, given per-group factors."""
    out: dict[str, Any] = {}
    for group, factor in factors.items():
        path, value = scale_group(weights, group, factor)
        out[path] = value
    return out


def build_settings() -> list[dict[str, Any]]:
    """The 43 settings: baseline, 10 one-at-a-time, 32 joint corners."""
    settings: list[dict[str, Any]] = [
        {"id": "baseline", "kind": "baseline", "factors": {}, "n_groups_perturbed": 0}
    ]
    for group in GROUP_ORDER:
        for factor in FACTORS:
            settings.append(
                {
                    "id": f"single:{group}@{factor:g}",
                    "kind": "single",
                    "factors": {group: factor},
                    "n_groups_perturbed": 1,
                }
            )
    for combo in itertools.product(FACTORS, repeat=len(GROUP_ORDER)):
        factors = dict(zip(GROUP_ORDER, combo))
        label = "".join("L" if f == 0.5 else "H" for f in combo)
        settings.append(
            {
                "id": f"corner:{label}",
                "kind": "corner",
                "factors": factors,
                "n_groups_perturbed": len(GROUP_ORDER),
            }
        )
    return settings


def assert_probabilities_in_range(weights: Weights) -> dict[str, Any]:
    """Every perturbed probability must stay inside [0, 1]. Asserted, not assumed."""
    checked: dict[str, float] = {}
    for group in ("p_enforce", "p_ccj"):
        for factor in FACTORS:
            _path, value = scale_group(weights, group, factor)
            for key, v in value.items():
                checked[f"{group}@{factor:g}:{key}"] = v
                if not (0.0 <= v <= 1.0):
                    raise ValueError(
                        f"BATNA sensitivity: {group} {key} at factor {factor} is "
                        f"{v}, outside [0, 1]; the grid as commissioned would "
                        "produce an inadmissible probability"
                    )
    return {
        "all_within_unit_interval": True,
        "max_probability_reached": max(checked.values()),
        "max_probability_at": max(checked, key=lambda k: checked[k]),
        "values": checked,
    }


# ---------------------------------------------------------------------------
# The block D corpus
# ---------------------------------------------------------------------------

class BlockDCorpus:
    """Block D's COOP and ESC records for both conditions, read once.

    Everything downstream is arithmetic over these records. The matched-cell
    sets are computed once as well: `rescore_records` excludes a cell purely on
    `resolution == PROTOCOL_VIOLATION`, which no weight can change, so the
    matched sets are invariant across the whole perturbation grid.
    """

    def __init__(self, results_dir: Path, *, source_report: str = SOURCE_REPORT):
        self.results_dir = Path(results_dir)
        path = self.results_dir / source_report
        if not path.exists():
            raise TestEvalLoaderError(
                f"BlockDCorpus: required report {path} does not exist"
            )
        self.report = load_test_eval_report(path)
        self.strata = test_scenario_strata()
        self.rows: dict[tuple[str, str], TestEvalRow] = {}
        self.records: dict[tuple[str, str], dict[Cell, Any]] = {}
        for condition in CONDITIONS:
            for arm in ARMS:
                row = self.report.one(family="D", condition=condition, label=arm)
                self.rows[(condition, arm)] = row
                self.records[(condition, arm)] = row.records()
        self.n_records_read = sum(len(v) for v in self.records.values())

    # -- cell selection ----------------------------------------------------

    def cells(self, condition: str, arm: str, seeds: Sequence[int]) -> dict[Cell, Any]:
        keep = {int(s) for s in seeds}
        return {c: r for c, r in self.records[(condition, arm)].items() if c[1] in keep}

    def surviving(self, condition: str, arm: str, seeds: Sequence[int]) -> set[Cell]:
        return {
            c
            for c, r in self.cells(condition, arm, seeds).items()
            if r.derived_outcomes.resolution != Resolution.PROTOCOL_VIOLATION
        }

    def matched(self, condition: str, seeds: Sequence[int]) -> list[Cell]:
        a = self.surviving(condition, "COOP", seeds)
        b = self.surviving(condition, "ESC", seeds)
        matched = sorted(a & b)
        if not matched:  # pragma: no cover - the paid run cannot be this broken
            raise TestEvalLoaderError(
                f"block D {condition}: COOP and ESC share no surviving cell"
            )
        return matched

    # -- the contrast ------------------------------------------------------

    def contrast(
        self,
        condition: str,
        *,
        weights: Weights,
        w_rel: float,
        seeds: Sequence[int],
    ) -> dict[str, Any]:
        """COOP minus ESC creditor reward, the RQ3 convention exactly."""
        matched = self.matched(condition, seeds)
        sa = rescore_records(
            {c: self.records[(condition, "COOP")][c] for c in matched},
            weights=weights,
            w_rel=w_rel,
        )
        sb = rescore_records(
            {c: self.records[(condition, "ESC")][c] for c in matched},
            weights=weights,
            w_rel=w_rel,
        )
        common = sorted(set(sa.by_scenario_creditor) & set(sb.by_scenario_creditor))
        diffs = [
            sa.by_scenario_creditor[sid] - sb.by_scenario_creditor[sid] for sid in common
        ]
        return {
            "promoted": sum(diffs) / len(diffs),
            "iqm": interquartile_mean(diffs, method="interpolated"),
            "n_matched_cells": len(matched),
            "n_scenarios": len(common),
            "coop_scenario_mean": sa.scenario_mean_creditor,
            "esc_scenario_mean": sb.scenario_mean_creditor,
        }

    # -- descriptive counts ------------------------------------------------

    def outcome_counts(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for condition in CONDITIONS:
            per_arm: dict[str, Any] = {}
            for arm in ARMS:
                recs = self.records[(condition, arm)]
                by_res: dict[str, int] = {}
                for r in recs.values():
                    key = r.derived_outcomes.resolution.value
                    by_res[key] = by_res.get(key, 0) + 1
                non_settled = [
                    c
                    for c, r in recs.items()
                    if r.derived_outcomes.resolution
                    not in (Resolution.SETTLED, Resolution.PROTOCOL_VIOLATION)
                ]
                per_arm[arm] = {
                    "n_grid_cells": len(recs),
                    "by_resolution": dict(sorted(by_res.items())),
                    "n_non_settled_cells": len(non_settled),
                    "n_non_settled_scenarios": len({c[0] for c in non_settled}),
                    "n_settled_cells": by_res.get("settled", 0),
                    "n_protocol_violations": by_res.get("protocol_violation", 0),
                    "all_non_settled_are_timeouts": set(by_res) - {
                        "settled",
                        "protocol_violation",
                    }
                    <= {"timeout"},
                }
            matched_s3 = self.matched(condition, SEED_SETS["S3"])
            matched_set = set(matched_s3)
            per_arm_matched = {}
            for arm in ARMS:
                recs = self.records[(condition, arm)]
                ns = [
                    c
                    for c in matched_s3
                    if recs[c].derived_outcomes.resolution
                    not in (Resolution.SETTLED, Resolution.PROTOCOL_VIOLATION)
                ]
                per_arm_matched[arm] = {
                    "n_non_settled_matched_cells": len(ns),
                    "share_of_matched_cells": len(ns) / len(matched_s3),
                }
            movable = sorted(
                c
                for c in matched_set
                if any(
                    self.records[(condition, arm)][c].derived_outcomes.resolution
                    not in (Resolution.SETTLED, Resolution.PROTOCOL_VIOLATION)
                    for arm in ARMS
                )
            )
            out[condition] = {
                "n_scenarios": len(self.rows[(condition, "COOP")].scenario_ids),
                "per_arm": per_arm,
                "matched_S3": {
                    "n_matched_cells": len(matched_s3),
                    "per_arm": per_arm_matched,
                    "n_cells_the_perturbation_can_move": len(movable),
                    "n_scenarios_the_perturbation_can_move": len(
                        {c[0] for c in movable}
                    ),
                },
            }
        return out


# ---------------------------------------------------------------------------
# Criterion evaluation
# ---------------------------------------------------------------------------

def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


def evaluate_criterion(
    staller: float, distressed: float, *, baseline_staller: float, baseline_distressed: float
) -> dict[str, Any]:
    """The two clauses, exactly as fixed, with the margin on each."""
    clause_a = (
        _sign(staller) == _sign(baseline_staller)
        and _sign(distressed) == _sign(baseline_distressed)
        and _sign(staller) != 0
        and _sign(distressed) != 0
    )
    clause_b = distressed > staller
    return {
        "clause_a_sign_preserved_both_conditions": bool(clause_a),
        "clause_b_distressed_exceeds_staller": bool(clause_b),
        "passes": bool(clause_a and clause_b),
        "sign_staller": _sign(staller),
        "sign_distressed": _sign(distressed),
        # How far each clause is from failing: clause (a) fails when a contrast
        # reaches zero, so its margin is the smaller absolute contrast, and
        # clause (b) fails when the ordering ties, so its margin is the gap.
        "margin_clause_a": min(abs(staller), abs(distressed)),
        "margin_clause_b": distressed - staller,
    }


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def _git_commit(repo: Path) -> Optional[str]:
    try:
        return (
            subprocess.run(
                ["git", "-C", str(repo), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            or None
        )
    except Exception:  # pragma: no cover - provenance is best effort
        return None


def _baseline_rq3(results_dir: Path) -> dict[str, Any]:
    """The RQ3 figures this sensitivity is anchored to, read from the test-side report."""
    path = results_dir / BASELINE_REPORT
    if not path.exists():
        return {"available": False, "reason": f"{path} does not exist"}
    rq3 = json.loads(path.read_text())["rq3"]
    out: dict[str, Any] = {
        "available": True,
        "source": str(path.name),
        "pointer_for_intervals": (
            f"results/{BASELINE_REPORT}, key rq3.by_seed_set.<S2|S3>."
            "by_condition.<condition>.coop_minus_esc.scenario_stage_only, which "
            "carries the 95 per cent stratified bootstrap interval. No interval "
            "is recomputed here."
        ),
        "by_seed_set": {},
    }
    for seed_label in SEED_SETS:
        per_condition = {}
        for condition in CONDITIONS:
            blk = rq3["by_seed_set"][seed_label]["by_condition"][condition][
                "coop_minus_esc"
            ]
            boot = blk["scenario_stage_only"]
            per_condition[condition] = {
                "promoted_point_estimate": boot["point_estimate"],
                "ci_low": boot["ci_low"],
                "ci_high": boot["ci_high"],
                "point_iqm": blk["point_iqm"],
                "n_matched_cells": blk["n_matched_cells"],
                "n_scenarios": blk["n_scenarios"],
            }
        out["by_seed_set"][seed_label] = per_condition
    return out


def build_cross_check(
    corpus: BlockDCorpus, base_weights: Weights, baseline: Mapping
) -> dict[str, Any]:
    """The unperturbed grid point must reproduce the published RQ3 numbers exactly."""
    out: dict[str, Any] = {
        "what": (
            "At the unperturbed weights and w_rel = 0.30 this script's COOP "
            "minus ESC estimates must equal the RQ3 estimates already published "
            f"in results/{BASELINE_REPORT} to 1e-9, on BOTH estimators and BOTH "
            "seed counts. If they do not, the sensitivity is measuring a "
            "different quantity from the finding it claims to be testing."
        ),
        "tolerance": 1e-9,
        "checks": [],
    }
    if not baseline.get("available"):
        out["passed"] = None
        out["reason"] = baseline.get("reason")
        return out
    worst = 0.0
    for seed_label, seeds in SEED_SETS.items():
        for condition in CONDITIONS:
            got = corpus.contrast(
                condition, weights=base_weights, w_rel=HEADLINE_W_REL, seeds=seeds
            )
            want = baseline["by_seed_set"][seed_label][condition]
            for name, a, b in (
                ("promoted", got["promoted"], want["promoted_point_estimate"]),
                ("iqm", got["iqm"], want["point_iqm"]),
            ):
                div = abs(a - b)
                worst = max(worst, div)
                out["checks"].append(
                    {
                        "seed_set": seed_label,
                        "condition": condition,
                        "estimator": name,
                        "recomputed": a,
                        "published": b,
                        "divergence": div,
                        "within_tolerance": div <= 1e-9,
                    }
                )
            for name, a, b in (
                ("n_matched_cells", got["n_matched_cells"], want["n_matched_cells"]),
                ("n_scenarios", got["n_scenarios"], want["n_scenarios"]),
            ):
                out["checks"].append(
                    {
                        "seed_set": seed_label,
                        "condition": condition,
                        "estimator": name,
                        "recomputed": a,
                        "published": b,
                        "divergence": abs(a - b),
                        "within_tolerance": a == b,
                    }
                )
    out["max_absolute_divergence"] = worst
    out["passed"] = all(c["within_tolerance"] for c in out["checks"])
    return out


def build_grid(
    corpus: BlockDCorpus, base_weights: Weights, settings: Sequence[Mapping]
) -> dict[str, Any]:
    """Every setting x w_rel x seed set x condition, with the criterion attached."""
    # The baseline contrasts each cell of the grid is judged against: same
    # w_rel, same seed set, unperturbed weights.
    base: dict[tuple[str, str, str], float] = {}
    base_iqm: dict[tuple[str, str, str], float] = {}
    for w_rel in W_REL_GRID:
        for seed_label, seeds in SEED_SETS.items():
            for condition in CONDITIONS:
                c = corpus.contrast(
                    condition, weights=base_weights, w_rel=w_rel, seeds=seeds
                )
                base[(f"{w_rel:g}", seed_label, condition)] = c["promoted"]
                base_iqm[(f"{w_rel:g}", seed_label, condition)] = c["iqm"]

    rows: list[dict[str, Any]] = []
    for setting in settings:
        overrides = build_overrides(base_weights, setting["factors"])
        weights = with_overrides(base_weights, overrides) if overrides else base_weights
        entry: dict[str, Any] = {
            "id": setting["id"],
            "kind": setting["kind"],
            "factors": dict(setting["factors"]),
            "n_groups_perturbed": setting["n_groups_perturbed"],
            "overrides": {k: v for k, v in overrides.items()},
            "by_w_rel": {},
        }
        for w_rel in W_REL_GRID:
            per_seed_set: dict[str, Any] = {}
            for seed_label, seeds in SEED_SETS.items():
                per_condition: dict[str, Any] = {}
                for condition in CONDITIONS:
                    c = corpus.contrast(
                        condition, weights=weights, w_rel=w_rel, seeds=seeds
                    )
                    key = (f"{w_rel:g}", seed_label, condition)
                    c["divergence_from_baseline_promoted"] = c["promoted"] - base[key]
                    c["divergence_from_baseline_iqm"] = c["iqm"] - base_iqm[key]
                    per_condition[condition] = c
                crit = evaluate_criterion(
                    per_condition["staller"]["promoted"],
                    per_condition["distressed"]["promoted"],
                    baseline_staller=base[(f"{w_rel:g}", seed_label, "staller")],
                    baseline_distressed=base[(f"{w_rel:g}", seed_label, "distressed")],
                )
                crit_iqm = evaluate_criterion(
                    per_condition["staller"]["iqm"],
                    per_condition["distressed"]["iqm"],
                    baseline_staller=base_iqm[(f"{w_rel:g}", seed_label, "staller")],
                    baseline_distressed=base_iqm[(f"{w_rel:g}", seed_label, "distressed")],
                )
                per_seed_set[seed_label] = {
                    "seeds": list(seeds),
                    "by_condition": per_condition,
                    "criterion_on_promoted_estimate": crit,
                    "criterion_on_interquartile_mean": crit_iqm,
                    "criterion_agrees_across_estimators": (
                        crit["passes"] == crit_iqm["passes"]
                    ),
                }
            entry["by_w_rel"][f"{w_rel:g}"] = per_seed_set
        rows.append(entry)
    return {
        "w_rel_grid": list(W_REL_GRID),
        "by_w_rel_keys": [f"{w:g}" for w in W_REL_GRID],
        "seed_sets": {k: list(v) for k, v in SEED_SETS.items()},
        "headline": {
            "w_rel": HEADLINE_W_REL,
            "seed_set": HEADLINE_SEED_SET,
            "estimator": "promoted (plain mean over per-scenario differences)",
        },
        "n_settings": len(rows),
        "settings": rows,
    }


def _headline(entry: Mapping) -> Mapping:
    return entry["by_w_rel"][f"{HEADLINE_W_REL:g}"][HEADLINE_SEED_SET]


def build_verdict(grid: Mapping) -> dict[str, Any]:
    """The one number the chapter needs, plus every failing setting named."""
    perturbed = [e for e in grid["settings"] if e["kind"] != "baseline"]
    failures: list[dict[str, Any]] = []
    for entry in perturbed:
        h = _headline(entry)
        crit = h["criterion_on_promoted_estimate"]
        if crit["passes"]:
            continue
        failures.append(
            {
                "id": entry["id"],
                "factors": entry["factors"],
                "coop_minus_esc_staller": h["by_condition"]["staller"]["promoted"],
                "coop_minus_esc_distressed": h["by_condition"]["distressed"]["promoted"],
                "clause_a_sign_preserved_both_conditions": crit[
                    "clause_a_sign_preserved_both_conditions"
                ],
                "clause_b_distressed_exceeds_staller": crit[
                    "clause_b_distressed_exceeds_staller"
                ],
                "margin_clause_a": crit["margin_clause_a"],
                "margin_clause_b": crit["margin_clause_b"],
                "which_clause_failed": [
                    name
                    for name, ok in (
                        ("a_sign", crit["clause_a_sign_preserved_both_conditions"]),
                        ("b_ordering", crit["clause_b_distressed_exceeds_staller"]),
                    )
                    if not ok
                ],
            }
        )

    def _worst(key: str) -> dict[str, Any]:
        best = min(perturbed, key=lambda e: _headline(e)["criterion_on_promoted_estimate"][key])
        h = _headline(best)
        return {
            "id": best["id"],
            "factors": best["factors"],
            "value": h["criterion_on_promoted_estimate"][key],
            "coop_minus_esc_staller": h["by_condition"]["staller"]["promoted"],
            "coop_minus_esc_distressed": h["by_condition"]["distressed"]["promoted"],
        }

    # Survival across the whole sweep, not just the headline cell.
    all_cells_pass = True
    failing_supplementary: list[dict[str, Any]] = []
    for entry in perturbed:
        for w_key, per_seed in entry["by_w_rel"].items():
            for seed_label, blk in per_seed.items():
                if not blk["criterion_on_promoted_estimate"]["passes"]:
                    all_cells_pass = False
                    failing_supplementary.append(
                        {"id": entry["id"], "w_rel": w_key, "seed_set": seed_label}
                    )

    return {
        "headline": {
            "w_rel": HEADLINE_W_REL,
            "seed_set": HEADLINE_SEED_SET,
            "estimator": "promoted",
            "n_perturbed_settings": len(perturbed),
            "n_passing": len(perturbed) - len(failures),
            "n_failing": len(failures),
            "survives": len(failures) == 0,
        },
        "failing_settings": failures,
        "worst_case": {
            "what": (
                "The perturbation that comes closest to breaking each clause at "
                "the headline setting. Clause (a) is closest to failing where "
                "the smaller of the two contrasts is smallest; clause (b) where "
                "the distressed-minus-staller gap is smallest."
            ),
            "closest_to_failing_clause_a_sign": _worst("margin_clause_a"),
            "closest_to_failing_clause_b_ordering": _worst("margin_clause_b"),
        },
        "across_the_whole_sweep": {
            "what": (
                "The criterion re-evaluated at every one of the 4 w_rel points "
                "and both seed counts, which is supplementary: the criterion is "
                "defined at w_rel = 0.30 and S = 3."
            ),
            "n_cells": len(perturbed) * len(W_REL_GRID) * len(SEED_SETS),
            "all_pass": all_cells_pass,
            "failing_cells": failing_supplementary,
        },
        "estimator_concordance": {
            "what": (
                "Whether the promoted estimate and the interquartile mean reach "
                "the same verdict at the headline setting."
            ),
            "n_settings_where_verdicts_disagree": sum(
                1
                for e in perturbed
                if not _headline(e)["criterion_agrees_across_estimators"]
            ),
            "disagreeing_settings": [
                e["id"]
                for e in perturbed
                if not _headline(e)["criterion_agrees_across_estimators"]
            ],
        },
    }


def build_disclosures(base_weights: Weights) -> dict[str, Any]:
    court_days = {
        f"{factor:g}x": scale_group(base_weights, "court_days", factor)[1]
        for factor in FACTORS
    }
    return {
        "timeout_not_walk_away": TIMEOUT_DISCLOSURE,
        "settled_records_are_invariant": INVARIANCE_DISCLOSURE,
        "two_groups_are_creditor_inert": DEBTOR_SIDE_DISCLOSURE,
        "p_enforce_and_delta_court_enter_as_a_product": PRODUCT_DEGENERACY_DISCLOSURE,
        "delta_court_above_one": {
            "note": DELTA_COURT_DISCLOSURE,
            "baseline": base_weights.batna_creditor.delta_court,
            "at_0.5x": scale_group(base_weights, "delta_court", 0.5)[1],
            "at_1.5x": scale_group(base_weights, "delta_court", 1.5)[1],
            "full_recovery_reference_R": 1.0,
            "applied_as_specified": True,
            "clipped": False,
        },
        "court_day_rounding": {
            "note": ROUNDING_DISCLOSURE,
            "rule": "int(x + 0.5), half away from zero",
            "baseline": dict(base_weights.batna_court_days),
            "exact_integers_used": court_days,
            "unrounded": {
                f"{factor:g}x": {
                    k: v * factor for k, v in base_weights.batna_court_days.items()
                }
                for factor in FACTORS
            },
        },
        "probabilities_in_range": {
            "note": PROBABILITY_RANGE_DISCLOSURE,
            **assert_probabilities_in_range(base_weights),
        },
        "criterion_on_point_estimates": POINT_ESTIMATE_DISCLOSURE,
        "seed_count_choice": SEED_SET_NOTE,
        "estimator_convention": ESTIMATOR_NOTE,
    }


def build_decisions(results_dir: Path) -> list[dict[str, str]]:
    return [
        {
            "decision": "The criterion is evaluated at w_rel = 0.30 and S = 3.",
            "why": (
                "w_rel = 0.30 is the tuned central value every headline figure "
                "in this project is reported at, and S = 3 is the complete "
                "evaluation the third-seed top-up paid for. The remaining three "
                "w_rel points and the S = 2 column are computed and printed as "
                "supplementary, because a sensitivity that holds at every "
                "weight is a stronger statement than one checked at a single "
                "point, and they cost nothing."
            ),
        },
        {
            "decision": (
                "The criterion is applied to the PROMOTED point estimate, with "
                "the interquartile mean carried alongside and its verdict "
                "reported."
            ),
            "why": (
                "The promoted estimate is what the test-side report states as "
                "the RQ3 point estimate, so it is the quantity the finding "
                "under test is made of. The interquartile mean of the same "
                "per-scenario difference series is the project's general point "
                "estimator, so it is reported too; if the two ever disagreed "
                "about survival that disagreement would be the finding, and it "
                "is checked explicitly."
            ),
        },
        {
            "decision": (
                "delta_court at 1.5x (= 1.20) is applied unclipped, and "
                "disclosed."
            ),
            "why": (
                "The commissioned grid is plus and minus 50 per cent on every "
                "group with no carve-out. Clipping to 1.0 would be a design "
                "change made silently inside an implementation; applying it and "
                "saying so keeps the decision boundary intact and makes the "
                "test strictly harder rather than easier."
            ),
        },
        {
            "decision": (
                "The two debtor-side groups are perturbed and reported even "
                "though they cannot move the creditor contrast."
            ),
            "why": (
                "Their rows are a running self-check on the script: a non-zero "
                "divergence in a p_ccj or court_days row would prove the "
                "perturbation machinery was writing into the wrong field. The "
                "grid is also then the one the design layer commissioned, "
                "rather than a pruned version of it chosen by the implementer."
            ),
        },
        {
            "decision": "No bootstrap intervals are computed in this report.",
            "why": POINT_ESTIMATE_DISCLOSURE,
        },
        {
            "decision": (
                "Matched cells are computed once and reused across the whole "
                "grid."
            ),
            "why": (
                "rescore_records excludes a cell on resolution == "
                "PROTOCOL_VIOLATION alone, which no weight setting can change, "
                "so the matched-cell set is invariant across the grid by "
                "construction. Recomputing it per setting would be identical "
                "work; asserting the invariance in the tests is the safeguard."
            ),
        },
        {
            "decision": (
                "config/weights.json is read and never written; the sealed-test "
                "ledger is never touched."
            ),
            "why": (
                "All perturbation is an in-memory with_overrides deep copy, and "
                f"the block D rows are read through test_eval_loader, which "
                "joins data/splits.json against data/benchmark.json rather than "
                "calling load_scenarios(split='test'). Both properties are "
                "asserted in tests/test_batna_sensitivity.py."
            ),
        },
    ]


def build_report(
    corpus: BlockDCorpus,
    base_weights: Weights,
    *,
    results_dir: Path,
    weights_path: Path,
    repo: Path = _REPO,
) -> dict[str, Any]:
    settings = build_settings()
    baseline = _baseline_rq3(results_dir)
    grid = build_grid(corpus, base_weights, settings)
    report: dict[str, Any] = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "banner": BANNER,
        "survival_criterion": {
            "verbatim": SURVIVAL_CRITERION_VERBATIM,
            "provenance": SURVIVAL_CRITERION_PROVENANCE,
            "fixed_before_computation": True,
            "clause_a": (
                "sign preservation of COOP minus ESC in BOTH conditions "
                "(staller and distressed)"
            ),
            "clause_b": (
                "preservation of the ordering that the distressed effect "
                "exceeds the staller one"
            ),
            "magnitude_threshold": None,
            "evaluated_at": {
                "w_rel": HEADLINE_W_REL,
                "seed_set": HEADLINE_SEED_SET,
                "estimator": "promoted point estimate",
            },
        },
        "provenance": {
            "git_commit": _git_commit(repo),
            "results_dir": str(results_dir),
            "source_report": SOURCE_REPORT,
            "source_report_tag": corpus.report.tag,
            "source_report_generated_utc": corpus.report.generated_utc,
            "cache_root": str(corpus.report.cache_root),
            "weights_file": str(weights_path),
            "weights_version": base_weights.weights_version,
            "weights_status": base_weights.status,
            "block": "blocks.D, the fixed untuned COOP and ESC ablation policies",
            "policy_hashes": {
                f"{condition}:{arm}": corpus.rows[(condition, arm)].policy_hash
                for condition in CONDITIONS
                for arm in ARMS
            },
            "config_hashes": {
                f"{condition}:{arm}": corpus.rows[(condition, arm)].config_hash
                for condition in CONDITIONS
                for arm in ARMS
            },
            "n_cached_records_read": corpus.n_records_read,
            "n_test_scenarios_in_strata_map": len(corpus.strata),
            "api_calls": 0,
            "usd_spent": 0.0,
            "test_split_unlocked": False,
            "weights_file_written": False,
        },
        "decisions": build_decisions(results_dir),
        "perturbation_design": {
            "groups": {
                name: {
                    "path": spec["path"],
                    "kind": spec["kind"],
                    "enters": spec["side"],
                    "what": spec["what"],
                    "baseline": (
                        scale_group(base_weights, name, 1.0)[1]
                        if spec["kind"] == "scalar"
                        else dict(scale_group(base_weights, name, 1.0)[1])
                    ),
                }
                for name, spec in GROUPS.items()
            },
            "factors": list(FACTORS),
            "n_settings": len(settings),
            "composition": {
                "baseline": 1,
                "one_at_a_time": len(GROUPS) * len(FACTORS),
                "joint_corners": len(FACTORS) ** len(GROUPS),
            },
            "corner_label_key": (
                "corner:XXXXX reads L (0.5x) or H (1.5x) for the five groups in "
                "the order " + ", ".join(GROUP_ORDER)
            ),
        },
        "baseline_rq3": baseline,
        "cross_check": build_cross_check(corpus, base_weights, baseline),
        "record_and_cell_counts": corpus.outcome_counts(),
        "grid": grid,
        "verdict": build_verdict(grid),
        "disclosures": build_disclosures(base_weights),
    }
    return report


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _f(x: Optional[float], nd: int = 4) -> str:
    return "n/a" if x is None else f"{x:+.{nd}f}"


def _tick(ok: bool) -> str:
    return "yes" if ok else "NO"


def _table(report: Mapping, w_key: str, seed_label: str) -> list[str]:
    lines = [
        "| setting | COOP-ESC staller | sign | COOP-ESC distressed | sign | "
        "distressed > staller | criterion |",
        "| --- | ---: | :---: | ---: | :---: | :---: | :---: |",
    ]
    for entry in report["grid"]["settings"]:
        blk = entry["by_w_rel"][w_key][seed_label]
        st = blk["by_condition"]["staller"]["promoted"]
        di = blk["by_condition"]["distressed"]["promoted"]
        crit = blk["criterion_on_promoted_estimate"]
        lines.append(
            f"| `{entry['id']}` | {_f(st)} | {'+' if st > 0 else '-'} | "
            f"{_f(di)} | {'+' if di > 0 else '-'} | "
            f"{_tick(crit['clause_b_distressed_exceeds_staller'])} | "
            f"{'PASS' if crit['passes'] else 'FAIL'} |"
        )
    return lines


def render_markdown(report: Mapping) -> str:
    lines: list[str] = []
    add = lines.append

    add("# BATNA sensitivity, design section 3.3")
    add("")
    add(report["banner"])
    add("")
    add(f"Generated {report['generated_utc']}.")
    add("")

    # -- verdict ----------------------------------------------------------
    v = report["verdict"]["headline"]
    add("## Verdict")
    add("")
    add(
        f"**RQ3 {'SURVIVES' if v['survives'] else 'DOES NOT SURVIVE'} the BATNA "
        f"sensitivity.** {v['n_passing']} of {v['n_perturbed_settings']} perturbed "
        f"settings satisfy both clauses of the pre-fixed criterion at "
        f"w_rel = {v['w_rel']:g}, {v['seed_set']}."
    )
    add("")
    sweep = report["verdict"]["across_the_whole_sweep"]
    add(
        f"Across the whole supplementary sweep ({sweep['n_cells']} setting x w_rel x "
        f"seed-count cells), the criterion "
        f"{'holds everywhere' if sweep['all_pass'] else 'FAILS in ' + str(len(sweep['failing_cells'])) + ' cells'}."
    )
    conc = report["verdict"]["estimator_concordance"]
    add("")
    n_dis = conc["n_settings_where_verdicts_disagree"]
    add(
        "The promoted estimate and the interquartile mean reach the same verdict "
        + (
            "in every setting."
            if n_dis == 0
            else f"in all but {n_dis} setting(s): "
            + ", ".join(conc["disagreeing_settings"])
            + "."
        )
    )
    add("")

    # -- criterion --------------------------------------------------------
    crit = report["survival_criterion"]
    add("## The survival criterion, quoted verbatim")
    add("")
    add("> " + crit["verbatim"])
    add("")
    add(f"Provenance: {crit['provenance']}")
    add("")
    add(
        f"Evaluated at w_rel = {crit['evaluated_at']['w_rel']:g}, "
        f"{crit['evaluated_at']['seed_set']}, on the "
        f"{crit['evaluated_at']['estimator']}."
    )
    add("")

    # -- baseline ---------------------------------------------------------
    add("## The baseline this is anchored to")
    add("")
    base = report["baseline_rq3"]
    if base.get("available"):
        add(
            "| seed set | condition | COOP minus ESC | 95 per cent interval | "
            "interquartile mean | matched cells | scenarios |"
        )
        add("| --- | --- | ---: | :---: | ---: | ---: | ---: |")
        for seed_label in report["grid"]["seed_sets"]:
            for condition in ("staller", "distressed"):
                b = base["by_seed_set"][seed_label][condition]
                add(
                    f"| {seed_label} | {condition} | "
                    f"{_f(b['promoted_point_estimate'])} | "
                    f"[{_f(b['ci_low'])}, {_f(b['ci_high'])}] | "
                    f"{_f(b['point_iqm'])} | {b['n_matched_cells']} | "
                    f"{b['n_scenarios']} |"
                )
        add("")
        add(base["pointer_for_intervals"])
    else:
        add(f"Not available: {base.get('reason')}")
    add("")
    cc = report["cross_check"]
    add(
        f"Cross-check at the unperturbed weights: "
        f"{'PASSED' if cc.get('passed') else 'FAILED'}, maximum absolute "
        f"divergence {cc.get('max_absolute_divergence', float('nan')):.3e} against a "
        f"tolerance of {cc['tolerance']:g}, over {len(cc['checks'])} checks."
    )
    add("")

    # -- mechanism counts -------------------------------------------------
    add("## What the perturbation can move")
    add("")
    add(report["disclosures"]["settled_records_are_invariant"])
    add("")
    add(
        "| condition | arm | grid cells | settled | timeout | violations | "
        "non-settled cells | non-settled scenarios |"
    )
    add("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for condition, blk in report["record_and_cell_counts"].items():
        for arm, a in blk["per_arm"].items():
            add(
                f"| {condition} | {arm} | {a['n_grid_cells']} | "
                f"{a['by_resolution'].get('settled', 0)} | "
                f"{a['by_resolution'].get('timeout', 0)} | "
                f"{a['n_protocol_violations']} | {a['n_non_settled_cells']} | "
                f"{a['n_non_settled_scenarios']} |"
            )
    add("")
    add("| condition | matched cells (S3) | non-settled COOP | non-settled ESC | movable cells |")
    add("| --- | ---: | ---: | ---: | ---: |")
    for condition, blk in report["record_and_cell_counts"].items():
        m = blk["matched_S3"]
        add(
            f"| {condition} | {m['n_matched_cells']} | "
            f"{m['per_arm']['COOP']['n_non_settled_matched_cells']} | "
            f"{m['per_arm']['ESC']['n_non_settled_matched_cells']} | "
            f"{m['n_cells_the_perturbation_can_move']} |"
        )
    add("")
    add(report["disclosures"]["timeout_not_walk_away"])
    add("")

    # -- the headline table ------------------------------------------------
    add(
        f"## The grid at w_rel = {HEADLINE_W_REL:g}, {HEADLINE_SEED_SET} "
        "(the criterion setting)"
    )
    add("")
    add(report["perturbation_design"]["corner_label_key"] + ".")
    add("")
    lines += _table(report, f"{HEADLINE_W_REL:g}", HEADLINE_SEED_SET)
    add("")

    # -- worst case --------------------------------------------------------
    add("## Worst case")
    add("")
    wc = report["verdict"]["worst_case"]
    add(wc["what"])
    add("")
    a = wc["closest_to_failing_clause_a_sign"]
    b = wc["closest_to_failing_clause_b_ordering"]
    add(
        f"- Clause (a), sign: closest is `{a['id']}`, where the smaller contrast "
        f"is still {_f(a['value'])} (staller {_f(a['coop_minus_esc_staller'])}, "
        f"distressed {_f(a['coop_minus_esc_distressed'])})."
    )
    add(
        f"- Clause (b), ordering: closest is `{b['id']}`, where distressed minus "
        f"staller is {_f(b['value'])} (staller {_f(b['coop_minus_esc_staller'])}, "
        f"distressed {_f(b['coop_minus_esc_distressed'])})."
    )
    add("")
    fails = report["verdict"]["failing_settings"]
    if fails:
        add("### Settings that fail the criterion")
        add("")
        add("| setting | staller | distressed | clause failed | margin (a) | margin (b) |")
        add("| --- | ---: | ---: | --- | ---: | ---: |")
        for f in fails:
            add(
                f"| `{f['id']}` | {_f(f['coop_minus_esc_staller'])} | "
                f"{_f(f['coop_minus_esc_distressed'])} | "
                f"{', '.join(f['which_clause_failed'])} | "
                f"{_f(f['margin_clause_a'])} | {_f(f['margin_clause_b'])} |"
            )
    else:
        add("No perturbed setting fails either clause at the criterion setting.")
    add("")

    # -- supplementary -----------------------------------------------------
    add("## Supplementary: the other w_rel points and the S = 2 column")
    add("")
    add(report["disclosures"]["seed_count_choice"])
    add("")
    add(
        "| w_rel | seed set | settings passing | staller range | distressed range |"
    )
    add("| ---: | --- | ---: | :---: | :---: |")
    for w_key in report["grid"]["by_w_rel_keys"]:
        for seed_label in report["grid"]["seed_sets"]:
            perturbed = [e for e in report["grid"]["settings"] if e["kind"] != "baseline"]
            n_pass = sum(
                1
                for e in perturbed
                if e["by_w_rel"][w_key][seed_label]["criterion_on_promoted_estimate"][
                    "passes"
                ]
            )
            st = [
                e["by_w_rel"][w_key][seed_label]["by_condition"]["staller"]["promoted"]
                for e in perturbed
            ]
            di = [
                e["by_w_rel"][w_key][seed_label]["by_condition"]["distressed"]["promoted"]
                for e in perturbed
            ]
            add(
                f"| {w_key} | {seed_label} | {n_pass}/{len(perturbed)} | "
                f"[{_f(min(st))}, {_f(max(st))}] | "
                f"[{_f(min(di))}, {_f(max(di))}] |"
            )
    add("")
    for w_key in report["grid"]["by_w_rel_keys"]:
        for seed_label in report["grid"]["seed_sets"]:
            if w_key == f"{HEADLINE_W_REL:g}" and seed_label == HEADLINE_SEED_SET:
                continue
            add(f"### w_rel = {w_key}, {seed_label}")
            add("")
            lines += _table(report, w_key, seed_label)
            add("")

    # -- disclosures -------------------------------------------------------
    add("## Disclosures")
    add("")
    d = report["disclosures"]
    add(f"1. {d['delta_court_above_one']['note']}")
    add("")
    add(
        f"   Values used: baseline {d['delta_court_above_one']['baseline']:.6g}, "
        f"0.5x = {d['delta_court_above_one']['at_0.5x']:.6g}, "
        f"1.5x = {d['delta_court_above_one']['at_1.5x']:.6g}. (The JSON report "
        "carries the exact binary floats these display values round.)"
    )
    add("")
    add(f"2. {d['court_day_rounding']['note']}")
    add("")
    add(f"   Baseline: {d['court_day_rounding']['baseline']}.")
    add(
        f"   At 0.5x: {d['court_day_rounding']['exact_integers_used']['0.5x']}. "
        f"At 1.5x: {d['court_day_rounding']['exact_integers_used']['1.5x']}."
    )
    add("")
    add(f"3. {d['probabilities_in_range']['note']}")
    add("")
    add(
        f"   Largest perturbed probability reached: "
        f"{d['probabilities_in_range']['max_probability_reached']:.6g} "
        f"({d['probabilities_in_range']['max_probability_at']})."
    )
    add("")
    add(f"4. {d['criterion_on_point_estimates']}")
    add("")
    add(f"5. {d['seed_count_choice']}")
    add("")
    add(f"6. {d['two_groups_are_creditor_inert']}")
    add("")
    add(f"7. {d['p_enforce_and_delta_court_enter_as_a_product']}")
    add("")
    add(f"8. {d['estimator_convention']}")
    add("")

    # -- decisions ---------------------------------------------------------
    add("## Decisions")
    add("")
    for i, dec in enumerate(report["decisions"], 1):
        add(f"{i}. **{dec['decision']}** {dec['why']}")
        add("")

    # -- counts ------------------------------------------------------------
    p = report["provenance"]
    add("## Provenance and counts")
    add("")
    add(f"- Source report: `{p['source_report']}` (tag `{p['source_report_tag']}`).")
    add(f"- Cache root: `{p['cache_root']}`.")
    add(f"- Cached records read: {p['n_cached_records_read']}.")
    add(f"- Weights: `{p['weights_file']}`, version {p['weights_version']}.")
    add(f"- Settings evaluated: {report['grid']['n_settings']}.")
    add(f"- API calls: {p['api_calls']}. USD spent: {p['usd_spent']:.2f}.")
    add(
        f"- Test split unlocked: {p['test_split_unlocked']}. Weights file "
        f"written: {p['weights_file_written']}."
    )
    add("")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--results-dir", default=str(_REPO / "results"))
    p.add_argument("--weights", default=str(_REPO / "config" / "weights.json"))
    p.add_argument("--out-json", default=None)
    p.add_argument("--out-md", default=None)
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    weights_path = Path(args.weights)
    base_weights = load_weights(weights_path)

    corpus = BlockDCorpus(results_dir)
    report = build_report(
        corpus,
        base_weights,
        results_dir=results_dir,
        weights_path=weights_path,
    )
    out_json = (
        Path(args.out_json)
        if args.out_json
        else results_dir / "batna_sensitivity_report.json"
    )
    out_md = (
        Path(args.out_md)
        if args.out_md
        else results_dir / "batna_sensitivity_summary.md"
    )
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(report, indent=2, sort_keys=False))
    out_md.write_text(render_markdown(report))

    if not args.quiet:
        v = report["verdict"]["headline"]
        cc = report["cross_check"]
        print(BANNER)
        print()
        print(f"records read:        {report['provenance']['n_cached_records_read']}")
        print(f"settings evaluated:  {report['grid']['n_settings']}")
        print(
            f"baseline crosscheck: {'PASSED' if cc.get('passed') else 'FAILED'} "
            f"(max div {cc.get('max_absolute_divergence', float('nan')):.3e})"
        )
        print(
            f"criterion at w_rel {v['w_rel']:g}, {v['seed_set']}: "
            f"{v['n_passing']}/{v['n_perturbed_settings']} pass -> "
            f"{'RQ3 SURVIVES' if v['survives'] else 'RQ3 DOES NOT SURVIVE'}"
        )
        for f in report["verdict"]["failing_settings"]:
            print(
                f"  FAIL {f['id']}: staller {f['coop_minus_esc_staller']:+.4f}, "
                f"distressed {f['coop_minus_esc_distressed']:+.4f} "
                f"({', '.join(f['which_clause_failed'])})"
            )
        wc = report["verdict"]["worst_case"]
        print(
            f"closest to (a):      {wc['closest_to_failing_clause_a_sign']['id']} "
            f"({wc['closest_to_failing_clause_a_sign']['value']:+.4f})"
        )
        print(
            f"closest to (b):      {wc['closest_to_failing_clause_b_ordering']['id']} "
            f"({wc['closest_to_failing_clause_b_ordering']['value']:+.4f})"
        )
        print()
        print(f"wrote {out_json}")
        print(f"wrote {out_md}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
