"""Phase B step 4 driver: one NashConv creditor best-response BO run.

The mirror of the Step 1 driver. Where run_step1_condition.py tunes a creditor
against the fixed scripted debtor (fixed-debtor-v2), this driver tunes a
creditor against a frozen best-responding debtor: the Step 2 winner of the same
condition, specifically the replicate that achieved the higher debtor utility,
which PREREGISTRATION_PHASE_B.md section 3.4 and A1.3 fix as `br_s1` (staller)
and `br_d1` (distressed) on the committed figures.

What the run measures, per Amendment 3 (A3.1 to A3.4), which corrected section
3.4 before any Phase B result existed. Write

    P1 = (pi_c*, pi_d_BR), the tuned creditor against its best-responding debtor.

This run computes BR_c(pi_d_BR), the creditor-side best response at P1, from
which the analysis layer reads the creditor deviation gain

    delta_c(P1) = BR_c(pi_d_BR) - u_c(pi_c*, pi_d_BR)

as one term of NashConv(P1) = delta_c(P1) + delta_d(P1), with delta_d(P1) taken
as approximately zero, the debtor having already best-responded, and that
approximation stated rather than silent. The driver only records the search: it
computes no gain and touches no Phase A figure. The funded runs measure
delta_c(P1) only (COMMS_LOG 2026-08-20).

Comparability is the point. The searched creditor lives in the same
14-dimensional box with the same informed-prior warm start, the same E=30
(12 Sobol plus the prior, deviation D1), the same screen-then-confirm tiers on
a fresh per-run CRN schedule from the per-type train pool, and the same batch
executor as the fifteen Phase A Step 1 runs, so the only difference from a
Step 1 run is the opponent. Only the confirm-tier winner is designated, never a
screen argmax.

The incumbent baseline (2026-08-22 design answer, option (b)). The subtrahend
of delta_c(P1) is u_c(pi_c_star, pi_d_BR), the incumbent creditor: the tuned
Step 1 winner the frozen debtor best-responded to. It is loaded from the Step 1
report the frozen debtor's own Step 2 report names in its frozen_creditor
block, cross-checked against the manifest's designated frozen creditor for the
condition and against the theta the Step 2 report recorded; any mismatch is
refused. It enters the confirm stage only, never the screen, as a
never-selectable baseline row: it cannot win, enter the finalist ranking, or
perturb finalist selection, the winner being re-derived over the tuned
finalists alone by the Step 2 ruling-Q3 construction. The reported delta_c(P1)
is the confirmed winner minus the incumbent on the shared surviving confirm
cells, paired cell by cell as run_test_evaluation.paired_gap pairs the block C
rows, which makes it a matched-cell within-run difference on one CRN schedule
at one fidelity and preserves the one-sidedness of the NashConv lower bound.

Cache discipline. Records go to a new cache family (default
<out-dir>/nashconv_cache), NEVER to a tuning or test cache root; a --cache-dir
inside or under one of those roots is refused by resolved ancestry. Within the
records, the frozen debtor's logits enter `policy_hash` exactly as the fixed
debtor's do (objective._candidate_setup), so a NashConv cell cannot collide
with a fixed-debtor cell even if the two caches were merged: the keys differ
unless the debtor parameters are numerically identical, in which case they are
the same negotiation.

Budget (the Step 1 unit, plus the option (b) incumbent confirm row):

    screen    E evaluations x (10 scenarios x 2 seeds) = 600 negotiations
    confirm   3 finalists   x (25x3 minus the 20 already cached) = 165
    incumbent 1 baseline row x (25x3, nothing reusable: the search warm
              start is the informed prior, not pi_c_star) = 75
    total     840 negotiations per run, about 22.18 USD at the 0.0264 forecast

Mock mode (the default) runs the whole thing end to end against the
deterministic mock at zero tokens and zero cost. Real mode additionally
requires --i-understand-this-spends-money and an ANTHROPIC_API_KEY in .env,
and is refused if the forecast exceeds the run cap.

Usage:
    # mock, zero cost, full E=30 run against the committed br_s1
    python scripts/run_nashconv_creditor_br.py --debtor-type staller \\
        --br-debtor-report results/step2_staller_20260904_real_report.json \\
        --br-debtor-label br_s1 --rng-seed 20261004

    # tiny mock smoke test (synthetic report and manifest via --manifest)
    python scripts/run_nashconv_creditor_br.py --br-debtor-report REPORT \\
        --manifest MANIFEST --n-total-evaluations 3 --n-screen-scenarios 2 \\
        --n-confirm-scenarios 3 --batch-size 2

    # the real run (spends money; seeds are DESIGN's to fix)
    python scripts/run_nashconv_creditor_br.py --real \\
        --i-understand-this-spends-money --debtor-type staller \\
        --br-debtor-report results/step2_staller_20260904_real_report.json \\
        --br-debtor-label br_s1 --rng-seed RNG --sobol-seed SOBOL \\
        --run-cap 30 --phase-a-cap 610

    # resume an interrupted run from its checkpoint
    python scripts/run_nashconv_creditor_br.py --real \\
        --i-understand-this-spends-money --resume ...
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation.batch_exec import MockWaveBackend  # noqa: E402
from negotiation.bo_loop import BOConfig, bo_run, confirm_finalists  # noqa: E402
from negotiation.br_objective import (  # noqa: E402
    FrozenCreditor,
    FrozenDebtor,
    frozen_debtor_policy_hash,
    load_frozen_creditor,
    load_frozen_debtor,
)
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.encoding import N_PARAMS as N_CREDITOR_PARAMS  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.objective import (  # noqa: E402
    build_tier_plan,
    evaluate_policies_batched,
)
from negotiation.policy import FIXED_DEBTOR_V2_VERSION  # noqa: E402
from negotiation.splits import load_scenarios  # noqa: E402


# The negotiator model is fixed by the C6 manipulation-check gate and is NEVER
# upgraded (Phase9 invariant 1).
NEGOTIATOR_MODEL = "claude-haiku-4-5-20251001"
ROUND_CAP = 8  # COMMS_LOG 2026-07-28, Phase1 B5
# The Step 1 forecast figure, kept for comparability with the fifteen Phase A
# tuning runs this driver mirrors. Measured unit costs have ranged 0.0232
# (cooperative probe) to 0.0317 (Step 2); the report measures against this.
UNIT_COST_FORECAST_USD = 0.0264
DEFAULT_RUN_CAP_USD = 30.0
# The Phase A and B ceiling, raised to 610 by hand and verified in COMMS_LOG
# 2026-08-20. Anything above it is flagged below, as the Step 2 driver flags
# its dead 1,000 cap.
DEFAULT_PHASE_B_CAP_USD = 610.0

# Section 3.4 funds one run per TUNED condition. Cooperative is refused at the
# parser: no best-responding debtor exists for it (Step 2 never ran there),
# so there is no P1 profile to search against.
CONDITIONS = ["staller", "distressed"]

#: The frozen opponents, fixed by PREREGISTRATION_PHASE_B.md section 3.4 ("the
#: replicate that achieved the higher debtor utility"), which A1.3 pins to
#: these manifest labels on the committed figures, before any Phase B result.
#: They may NEVER be substituted; a label or report that does not match is
#: refused. Same construction as run_test_evaluation.py's
#: COMMON_ADVERSARY_LABELS, which pins the identical designation for block R.
BR_DEBTOR_LABELS: dict[str, str] = {
    "staller": "br_s1",
    "distressed": "br_d1",
}

#: Where the label-to-report designation lives: the final test-evaluation
#: manifest assembled 2026-08-09, the artefact that defines br_s1 and br_d1.
DEFAULT_MANIFEST = _REPO / "results" / "test_eval_manifest.json"

#: Cache roots this driver must NEVER write into or under, by resolved
#: ancestry (the run_test_evaluation.py discipline). NashConv records are their
#: own family: neither tuning cells selected on by Phase A (step1, step2,
#: differential and the shared "cache") nor held-out test cells
#: (test_eval_cache). Mixing them would let an analysis confuse the three.
FORBIDDEN_CACHE_ROOTS: tuple[str, ...] = (
    "cache",
    "step1_cache",
    "step2_cache",
    "test_eval_cache",
    "differential_cache",
    "f2_rerun",
    "c6",
    "calibration",
    "c6_frozen_prefixes",
)
DEFAULT_CACHE_DIRNAME = "nashconv_cache"


def forbidden_cache_ancestor(cache_dir: Path) -> Optional[Path]:
    """The forbidden cache root `cache_dir` sits in or under, if any.

    Ancestry, not basename, symlink-resolved first: the same rule, for the same
    reason, as run_test_evaluation.forbidden_cache_ancestor. A nested path such
    as results/step1_cache/nashconv is inside a tuning cache, and writing
    NashConv records there would mix opponent families as surely as writing to
    the root would.
    """
    resolved = Path(cache_dir).resolve()
    for candidate in (resolved, *resolved.parents):
        if candidate.name in FORBIDDEN_CACHE_ROOTS:
            return candidate
    return None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--mock",
        dest="mock",
        action="store_true",
        default=True,
        help="deterministic mock clients, zero tokens, zero cost (DEFAULT)",
    )
    mode.add_argument(
        "--real",
        dest="mock",
        action="store_false",
        help="real Anthropic Batch API; SPENDS MONEY",
    )
    p.add_argument(
        "--i-understand-this-spends-money",
        dest="confirm_spend",
        action="store_true",
        help="required with --real",
    )
    # cooperative is deliberately not a choice: no best-responding debtor
    # exists for it, so section 3.4 funds no NashConv run there.
    p.add_argument("--debtor-type", default="staller", choices=CONDITIONS)
    p.add_argument(
        "--br-debtor-report",
        required=True,
        help="Step 2 condition report JSON; confirm.winner_theta is frozen as the opponent",
    )
    p.add_argument(
        "--br-debtor-label",
        default=None,
        help=(
            "manifest label of the frozen debtor; default (and the ONLY "
            "accepted value per section 3.4 and A1.3) is br_s1 for staller, "
            "br_d1 for distressed. Checked against the manifest's designation "
            "of that label; any mismatch is refused"
        ),
    )
    p.add_argument(
        "--manifest",
        default=None,
        help=(
            "manifest JSON that designates the br debtor labels; default "
            "results/test_eval_manifest.json (the committed designation)"
        ),
    )
    p.add_argument(
        "--allow-mock-frozen-debtor",
        action="store_true",
        help=(
            "permit a mock-mode Step 2 report as the frozen debtor (and a "
            "mock-mode Step 1 report as the incumbent creditor) in a REAL run"
        ),
    )
    p.add_argument(
        "--no-incumbent-baseline",
        dest="incumbent_baseline",
        action="store_false",
        default=True,
        help=(
            "drop the incumbent creditor pi_c_star from the confirmation "
            "stage, leaving delta_c(P1) uncomputable. With it ON (the "
            "default, per the 2026-08-22 DESIGN ANSWER, OPTION (b)) the "
            "incumbent is confirmed as a NEVER-SELECTABLE baseline on the "
            "finalists' own confirm cells, so delta_c(P1) is a matched-cell "
            "within-run difference exactly as delta_d is. Off exists for "
            "regression tests and rehearsals only; a real run without it "
            "deviates from the DESIGN ANSWER and must say so"
        ),
    )
    p.add_argument(
        "--rng-seed",
        type=int,
        default=20261004,
        help="draws this run's fresh CRN (scenario, seed) schedule; one per replicate",
    )
    p.add_argument("--resume", action="store_true", help="continue from the checkpoint")

    # Optimiser sizing (defaults are the locked spec; overridable for tests).
    # E=30, Sobol 12 (deviation D1, 2026-08-03 DESIGN RULING 1), identical to
    # every Step 1 run for comparability.
    p.add_argument("--n-total-evaluations", "-E", type=int, default=30)
    p.add_argument("--n-initial-sobol", type=int, default=12)
    p.add_argument("--batch-size", type=int, default=4, help="q for qLogNEI")
    p.add_argument("--n-finalists", type=int, default=3)
    p.add_argument("--n-screen-scenarios", type=int, default=10)
    p.add_argument("--n-confirm-scenarios", type=int, default=25)
    p.add_argument("--screen-seeds", default="1,2")
    p.add_argument("--confirm-seeds", default="1,2,3")
    p.add_argument("--sobol-seed", type=int, default=20261004)
    p.add_argument("--acqf-num-restarts", type=int, default=10)
    p.add_argument("--acqf-raw-samples", type=int, default=512)
    p.add_argument("--acqf-mc-samples", type=int, default=128)

    # Batch execution.
    p.add_argument(
        "--prefetch-chunk",
        type=int,
        default=4,
        help="candidates generated per executor run (wave width = chunk x cells)",
    )
    p.add_argument(
        "--max-concurrent",
        type=int,
        default=None,
        help="cap on simultaneously live negotiations (default: no cap)",
    )
    p.add_argument("--poll-interval", type=float, default=30.0)
    p.add_argument("--max-item-retries", type=int, default=2)
    p.add_argument("--model", default=NEGOTIATOR_MODEL)

    # Budget.
    p.add_argument("--run-cap", type=float, default=DEFAULT_RUN_CAP_USD)
    p.add_argument(
        "--phase-a-cap",
        type=float,
        default=None,
        help="default: PHASE_A_BUDGET_CAP env or 610 USD (the verified Phase A+B ceiling)",
    )

    # Paths.
    p.add_argument(
        "--weights",
        default=None,
        help="weights JSON; default config/weights.json (the pre-registration artefact)",
    )
    p.add_argument("--out-dir", default="results")
    p.add_argument("--tag", default=None, help="run tag; default nashconv_<type>_<seed>_<mode>")
    p.add_argument(
        "--cache-dir",
        default=None,
        help=(
            f"default <out-dir>/{DEFAULT_CACHE_DIRNAME}; a NEW cache family. "
            "Never a tuning or test cache root (refused by ancestry)"
        ),
    )
    p.add_argument("--report", default=None, help="default <out-dir>/<tag>_report.json")

    # Examiner (real mode only).
    p.add_argument("--vertex-project", default=None, help="default GOOGLE_CLOUD_PROJECT")
    p.add_argument("--vertex-location", default=None, help="default GOOGLE_CLOUD_LOCATION or us-central1")
    p.add_argument("--examiner-ledger", default=None, help="default <out-dir>/spend_totals_google.json")
    return p


def _seeds(raw: str) -> tuple[int, ...]:
    return tuple(int(s) for s in raw.split(",") if s.strip())


# ---------------------------------------------------------------------------
# Shared guards, imported from the BO driver rather than duplicated
# ---------------------------------------------------------------------------

_SHARED_MODULE_NAME = "_step1_driver_shared"


def _load_bo_driver():
    """Import `scripts/run_step1_condition.py` by path.

    The mechanism run_step2_condition.py and run_baseline_condition.py use,
    including the `sys.modules` cache under the same shared name, so the BO
    driver is executed at most once whichever caller imports it first. The
    budget arithmetic, the reward-coverage check, the orchestration base, the
    real backend and examiner builders, the run-level violation alarm and the
    ledger counter are deliberately not copied here: this driver mirrors the
    wiring Step 1 tunes under, so a drifted copy would stop meaning the same
    thing as Step 1's.
    """
    existing = sys.modules.get(_SHARED_MODULE_NAME)
    if existing is not None:
        return existing
    path = _REPO / "scripts" / "run_step1_condition.py"
    spec = importlib.util.spec_from_file_location(_SHARED_MODULE_NAME, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot import the BO driver from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_SHARED_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


_BO = _load_bo_driver()

# Re-exported so this driver's guards are the BO driver's guards, byte for byte.
negotiation_budget = _BO.negotiation_budget
unmapped_reward_keys = _BO.unmapped_reward_keys
_orch_base = _BO._orch_base
_build_real_backend = _BO._build_real_backend
_build_real_examiner = _BO._build_real_examiner
_count_negotiations = _BO._count_negotiations


_STEP2_MODULE_NAME = "_step2_driver_shared"


def _load_step2_driver():
    """Import `scripts/run_step2_condition.py` by path, for its winner rule.

    `select_tuned_winner` is the ruling-Q3 selection rule: the incumbent is
    confirmed alongside the finalists but can NEVER be designated the winner.
    The 2026-08-22 design answer (option (b)) makes delta_c(P1) the same
    construction as delta_d, so the selection rule is the Step 2 driver's own
    function by import rather than a copy that could drift on this side of the
    profile.
    """
    existing = sys.modules.get(_STEP2_MODULE_NAME)
    if existing is not None:
        return existing
    path = _REPO / "scripts" / "run_step2_condition.py"
    spec = importlib.util.spec_from_file_location(_STEP2_MODULE_NAME, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot import the Step 2 driver from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_STEP2_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


_S2 = _load_step2_driver()
select_tuned_winner = _S2.select_tuned_winner


# ---------------------------------------------------------------------------
# Frozen-debtor designation and identity guards
# ---------------------------------------------------------------------------

def verify_br_debtor_designation(
    *,
    manifest_path: Path,
    condition: str,
    label: str,
    report_path: Path,
) -> None:
    """Refuse unless (condition, label, report) matches the committed manifest.

    Section 3.4 fixes the opponent as the best-responding debtor replicate with
    the higher debtor utility; A1.3 pins that to `br_s1` (staller) and `br_d1`
    (distressed) on the committed figures. The manifest is the artefact that
    defines those labels, so the check is a lookup against it and never an
    inference from the report's contents: a mislabelled report would swap the
    P1 profile, and the resulting number would not be the registered
    experiment. Raises ValueError on any mismatch, which the driver turns into
    a refusal.
    """
    pinned = BR_DEBTOR_LABELS.get(condition)
    if pinned is None:  # pragma: no cover - the parser already refuses
        raise ValueError(
            f"verify_br_debtor_designation: no NashConv run is funded for "
            f"condition {condition!r}; section 3.4 funds {sorted(BR_DEBTOR_LABELS)}"
        )
    if label != pinned:
        raise ValueError(
            f"the frozen debtor for condition {condition!r} is FIXED as "
            f"{pinned!r} by PREREGISTRATION_PHASE_B.md section 3.4 and A1.3 "
            f"(the replicate with the higher debtor utility); got label "
            f"{label!r}. The designation was committed before any Phase B "
            "result and may not be substituted."
        )
    if not manifest_path.exists():
        raise ValueError(
            f"manifest {manifest_path} does not exist, so the label "
            f"{label!r} cannot be checked against its committed designation; "
            "refusing rather than trusting the report path alone"
        )
    manifest = json.loads(manifest_path.read_text())
    block = (manifest.get("conditions") or {}).get(condition)
    if not isinstance(block, dict):
        raise ValueError(
            f"manifest {manifest_path} has no condition {condition!r}"
        )
    entries = block.get("br_debtors") or []
    matches = [e for e in entries if isinstance(e, dict) and e.get("label") == label]
    if not matches:
        raise ValueError(
            f"manifest {manifest_path} designates no best-response debtor "
            f"labelled {label!r} under condition {condition!r} (found "
            f"{[e.get('label') for e in entries if isinstance(e, dict)]})"
        )
    designated = Path(str(matches[0].get("report") or ""))
    if not designated.is_absolute():
        designated = manifest_path.resolve().parent.parent / designated
    if designated.resolve() != Path(report_path).resolve():
        raise ValueError(
            f"label {label!r} is designated by {manifest_path} as "
            f"{matches[0].get('report')!r}, but --br-debtor-report is "
            f"{report_path}. The two must be the same file; a different "
            "report under the committed label would silently swap the P1 "
            "profile."
        )


def load_incumbent_creditor(
    *,
    frozen: FrozenDebtor,
    manifest_path: Path,
    condition: str,
    br_report_path: Path,
) -> FrozenCreditor:
    """Load and cross-check the incumbent creditor pi_c_star (option (b)).

    The 2026-08-22 design answer fixes the incumbent as the frozen creditor the
    best-responding debtor was tuned against: its theta and provenance come
    from the Step 1 report that the same Step 2 report's frozen_creditor block
    names, loaded through `load_frozen_creditor` rather than by re-reading a
    bare theta. Three cross-checks, each a refusal on mismatch:

    1. The Step 2 report must NAME its frozen creditor; without the source
       there is no incumbent to load and no delta_c(P1) to report.
    2. That report must BE the designated frozen creditor the manifest names
       for this condition: a debtor tuned against a non-designated creditor
       would put a different P1 profile under the registered label.
    3. The theta the Step 1 report designates today must equal the theta the
       Step 2 report recorded when it froze it: if the file on disk moved, the
       subtrahend would silently stop being the creditor of P1.
    """
    responded_raw = frozen.provenance.get("best_responded_to_report")
    if not responded_raw:
        raise ValueError(
            f"the Step 2 report {br_report_path} does not record which "
            "creditor its debtor best-responded to "
            "(frozen_creditor.report_path), so the incumbent pi_c_star cannot "
            "be identified and delta_c(P1) cannot be a matched-cell "
            "within-run difference (2026-08-22 DESIGN ANSWER, OPTION (b)). "
            "Refusing rather than substituting a subtrahend."
        )
    responded = Path(str(responded_raw))
    if not responded.is_absolute():
        responded = _REPO / responded
    manifest = json.loads(manifest_path.read_text())
    block = (manifest.get("conditions") or {}).get(condition) or {}
    designated_raw = block.get("designated_frozen_creditor")
    if not designated_raw:
        raise ValueError(
            f"manifest {manifest_path} names no designated_frozen_creditor "
            f"for condition {condition!r}, so the incumbent pi_c_star cannot "
            "be cross-checked against the committed designation; refusing "
            "rather than trusting the Step 2 report's word alone "
            "(2026-08-22 DESIGN ANSWER, OPTION (b))."
        )
    designated = Path(str(designated_raw))
    if not designated.is_absolute():
        designated = manifest_path.resolve().parent.parent / designated
    if designated.resolve() != responded.resolve():
        raise ValueError(
            f"the frozen debtor best-responded to {responded}, but the "
            f"manifest {manifest_path} designates "
            f"{designated_raw!r} as the frozen creditor for condition "
            f"{condition!r}. The incumbent of delta_c(P1) must be the "
            "designated creditor of the P1 profile; a mismatch means the "
            "wrong subtrahend and is refused, never worked around."
        )
    incumbent = load_frozen_creditor(responded)
    incumbent_condition = incumbent.provenance.get("debtor_type")
    if incumbent_condition is not None and incumbent_condition != condition:
        raise ValueError(
            f"the incumbent creditor report {responded} was tuned on "
            f"condition {incumbent_condition!r} but this run's condition is "
            f"{condition!r}; the P1 profile is per-condition and may not mix."
        )
    recorded = frozen.provenance.get("best_responded_to_theta")
    if recorded is None:
        raise ValueError(
            f"the Step 2 report {br_report_path} records no "
            "frozen_creditor.theta, so the incumbent loaded from "
            f"{responded} cannot be confirmed as the SAME policy the debtor "
            "best-responded to; refusing rather than assuming the file "
            "never moved."
        )
    if [float(v) for v in recorded] != [float(v) for v in incumbent.theta]:
        raise ValueError(
            f"the Step 1 report {responded} designates a confirm winner theta "
            "that does NOT equal the frozen_creditor.theta recorded in "
            f"{br_report_path}. The report on disk no longer designates the "
            "creditor this debtor best-responded to, so the incumbent row "
            "would measure the wrong policy; refusing loudly."
        )
    incumbent.provenance["designated_by_manifest"] = str(designated_raw)
    # The manifest label (bo_s2, bo_d2) is the identifier every results table
    # uses (2026-08-22 design answer); the Step 1 tag stays in source_tag. It
    # is resolved by matching the designated report path against the manifest's
    # own policies list, never guessed.
    manifest_label = None
    for entry in block.get("policies", []):
        if not isinstance(entry, dict):
            continue
        entry_report = Path(str(entry.get("report", "")))
        if not entry_report.is_absolute():
            entry_report = manifest_path.resolve().parent.parent / entry_report
        if entry_report.resolve() == responded.resolve():
            manifest_label = entry.get("label")
            break
    if not manifest_label:
        raise ValueError(
            f"the designated creditor report {responded} appears in no "
            f"policies entry of {manifest_path} for condition {condition!r}, "
            "so its manifest label (the identifier the results tables use) "
            "cannot be resolved; refusing rather than labelling the "
            "incumbent by guesswork."
        )
    incumbent.provenance["manifest_label"] = str(manifest_label)
    return incumbent


def winner_minus_incumbent_gap(winner_row: Any, incumbent_row: Any) -> dict:
    """delta_c(P1): confirmed winner minus incumbent on shared surviving cells.

    The 2026-08-22 design answer (option (b)) fixes the construction as the
    block C paired gap of run_test_evaluation.py: pairing over the intersection
    of the two rows' surviving cells, per-cell differences, and the dropped
    cells counted rather than hidden. That function reads debtor-side utilities
    the Step 1-shaped EvalResult does not carry, so the construction is
    mirrored here rather than imported; a test holds the two implementations to
    the same arithmetic on the creditor side so they cannot drift apart.

    Both rows run the same (scenario, seed) confirm schedule; the surviving
    sets can differ only by per-row protocol-violation exclusions.
    """
    winner_ids = [tuple(cid) for cid in winner_row.per_cell_ids]
    incumbent_ids = [tuple(cid) for cid in incumbent_row.per_cell_ids]
    winner_rewards = dict(zip(winner_ids, winner_row.per_cell_rewards))
    incumbent_rewards = dict(zip(incumbent_ids, incumbent_row.per_cell_rewards))
    shared = [cid for cid in winner_ids if cid in incumbent_rewards]
    if not shared:
        raise RuntimeError(
            "winner_minus_incumbent_gap: the winner and incumbent rows share "
            "no surviving confirm cell; delta_c(P1) cannot be paired"
        )
    diffs = [winner_rewards[c] - incumbent_rewards[c] for c in shared]
    n = len(shared)
    return {
        "winner_minus_incumbent": sum(diffs) / n,
        "n_shared_cells": n,
        "mean_winner_on_shared": sum(winner_rewards[c] for c in shared) / n,
        "mean_incumbent_on_shared": sum(incumbent_rewards[c] for c in shared) / n,
        "n_dropped_winner_only": len(
            [c for c in winner_ids if c not in incumbent_rewards]
        ),
        "n_dropped_incumbent_only": len(
            [c for c in incumbent_ids if c not in winner_rewards]
        ),
        "shared_cell_ids": [[c[0], c[1]] for c in shared],
        "computed_rule": (
            "mean over the SHARED surviving confirm cells of (confirmed "
            "winner creditor reward minus incumbent creditor reward), paired "
            "cell by cell over the intersection of the two rows' surviving "
            "cells, exactly as the block C paired gap "
            "(run_test_evaluation.paired_gap) is computed; "
            "protocol-violation exclusions are per row and dropped cells are "
            "counted, never hidden"
        ),
    }


def _frozen_debtor_permits_real_run(
    frozen_mode: Optional[str], allow_mock_frozen_debtor: bool
) -> bool:
    """False unless the frozen debtor is confirmed real or the operator has
    explicitly overridden that with --allow-mock-frozen-debtor.

    A missing mode is treated as mock, never as real: the same hole the Step 2
    driver closed for its frozen creditor.
    """
    if allow_mock_frozen_debtor:
        return True
    return frozen_mode == "real"


def assert_checkpoint_is_creditor_dimensional(checkpoint_path: Path) -> None:
    """Refuse to resume a checkpoint written in a different search space.

    bo_loop's fingerprint covers the BOConfig, the search tier and the
    TierPlan, but not the dimension, so a 20-dimensional Step 2 checkpoint
    could carry an identical fingerprint. The Step 2 driver's guard reversed:
    this search is the 14-dimensional creditor space.
    """
    if not checkpoint_path.exists():
        return
    data = json.loads(checkpoint_path.read_text())
    for field in ("thetas", "pending_batch"):
        for theta in data.get(field, []):
            if len(theta) != N_CREDITOR_PARAMS:
                raise SystemExit(
                    f"REFUSED: {checkpoint_path} holds {len(theta)}-dimensional "
                    f"points but this is the {N_CREDITOR_PARAMS}-dimensional "
                    "creditor search space. That checkpoint belongs to a "
                    "different run; resuming it would mix two designs."
                )


def assert_resume_matches_frozen_debtor(
    *,
    sidecar_path: Path,
    frozen: FrozenDebtor,
    frozen_hash: str,
    resume: bool,
    incumbent: Optional[FrozenCreditor] = None,
) -> None:
    """Pin the frozen opponent, and the incumbent, to the checkpoint.

    bo_loop's fingerprint knows nothing about the opponent, so a run started
    against br_s1 would resume cleanly under a different --br-debtor-report and
    the evaluation history would mix scores against two different debtors: the
    cache keys differ, so the cells would be regenerated, but the GP would be
    fitted on the mixture. The sidecar records the frozen debtor's identity
    hash at run start and a resume must match it exactly. It is written before
    the search starts, so it exists on any resume of any run this driver began.

    The incumbent pi_c_star is pinned the same way (2026-08-22 design answer,
    option (b)): its theta is part of what the run's report will subtract, so a
    resume under a different incumbent would change delta_c(P1) mid-history. A
    sidecar written before the incumbent existed carries no incumbent key and
    is accepted; one that carries the key must match.
    """
    incumbent_theta = (
        None if incumbent is None else [float(v) for v in incumbent.theta]
    )
    payload = {
        "frozen_debtor_policy_hash": frozen_hash,
        "label": frozen.provenance.get("label"),
        "report_path": frozen.provenance.get("report_path"),
        "tag": frozen.provenance.get("tag"),
        "incumbent_theta": incumbent_theta,
        "incumbent_report_path": (
            None
            if incumbent is None
            else incumbent.provenance.get("report_path")
        ),
    }
    if resume:
        if not sidecar_path.exists():
            raise SystemExit(
                f"REFUSED: --resume but {sidecar_path} is missing, so the "
                "frozen debtor the checkpoint was searched against cannot be "
                "confirmed. Refusing rather than resuming a paid history "
                "against a possibly different opponent."
            )
        stored = json.loads(sidecar_path.read_text())
        stored_hash = stored.get("frozen_debtor_policy_hash")
        if stored_hash != frozen_hash:
            raise SystemExit(
                f"REFUSED: {sidecar_path} records frozen debtor "
                f"{stored.get('label')!r} ({str(stored_hash)[:12]}, from "
                f"{stored.get('report_path')!r}) but this invocation freezes "
                f"{frozen.provenance.get('label')!r} ({frozen_hash[:12]}, from "
                f"{frozen.provenance.get('report_path')!r}). Resuming would "
                "mix scores against two different opponents into one "
                "evaluation history."
            )
        if "incumbent_theta" in stored and stored["incumbent_theta"] != incumbent_theta:
            raise SystemExit(
                f"REFUSED: {sidecar_path} records incumbent "
                f"{stored.get('incumbent_report_path')!r} but this invocation "
                "loads "
                f"{None if incumbent is None else incumbent.provenance.get('report_path')!r}. "
                "Resuming under a different incumbent baseline would silently "
                "change the subtrahend of delta_c(P1) mid-run "
                "(2026-08-22 DESIGN ANSWER, OPTION (b))."
            )
    else:
        sidecar_path.write_text(json.dumps(payload, indent=2))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv(_REPO / ".env")

    mode = "mock" if args.mock else "real"
    if args.tag is None:
        args.tag = f"nashconv_{args.debtor_type}_{args.rng_seed}_{mode}"
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = (
        Path(args.cache_dir) if args.cache_dir else out_dir / DEFAULT_CACHE_DIRNAME
    )
    checkpoint_path = out_dir / f"{args.tag}_bo_state.json"
    sidecar_path = out_dir / f"{args.tag}_frozen_debtor.json"
    report_path = Path(args.report) if args.report else out_dir / f"{args.tag}_report.json"

    # --- Cache-family discipline: never inside a tuning or test cache. ---
    ancestor = forbidden_cache_ancestor(cache_dir)
    if ancestor is not None:
        print(
            f"REFUSED: --cache-dir {cache_dir} resolves inside the "
            f"{ancestor.name!r} cache root ({ancestor}). NashConv records are "
            "their own cache family; writing them into a tuning or test cache "
            "would mix opponent families the analysis must keep apart. Use "
            f"the default <out-dir>/{DEFAULT_CACHE_DIRNAME} or another new root."
        )
        return 2

    screen_seeds = _seeds(args.screen_seeds)
    confirm_seeds = _seeds(args.confirm_seeds)

    # --- The frozen debtor: designation first, then the report itself. ---
    br_label = args.br_debtor_label or BR_DEBTOR_LABELS[args.debtor_type]
    manifest_path = Path(args.manifest) if args.manifest else DEFAULT_MANIFEST
    br_report_path = Path(args.br_debtor_report)
    if not br_report_path.is_absolute():
        br_report_path = _REPO / br_report_path
    try:
        verify_br_debtor_designation(
            manifest_path=manifest_path,
            condition=args.debtor_type,
            label=br_label,
            report_path=br_report_path,
        )
        frozen = load_frozen_debtor(br_report_path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"REFUSED: {exc}")
        return 2
    frozen.provenance["label"] = br_label
    frozen_mode = frozen.provenance.get("mode")
    frozen_condition = frozen.provenance.get("condition")
    if frozen_condition is not None and frozen_condition != args.debtor_type:
        print(
            f"REFUSED: the frozen debtor best-responded on condition "
            f"{frozen_condition!r} but --debtor-type is {args.debtor_type!r}. "
            "Section 3.4 fixes the opponent as the best-responding debtor "
            "FROM THAT CONDITION."
        )
        return 2
    if not args.mock and not _frozen_debtor_permits_real_run(
        frozen_mode, args.allow_mock_frozen_debtor
    ):
        print(
            "REFUSED: the frozen debtor comes from a MOCK Step 2 report, or "
            "its mode could not be confirmed real "
            f"({br_report_path}, mode={frozen_mode!r}). Best-responding to a "
            "mock-tuned or unconfirmed policy with real money is almost "
            "certainly a mistake; pass --allow-mock-frozen-debtor if it is "
            "deliberate."
        )
        return 2

    # --- The incumbent pi_c_star (2026-08-22 DESIGN ANSWER, OPTION (b)). ---
    incumbent: Optional[FrozenCreditor] = None
    if args.incumbent_baseline:
        try:
            incumbent = load_incumbent_creditor(
                frozen=frozen,
                manifest_path=manifest_path,
                condition=args.debtor_type,
                br_report_path=br_report_path,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"REFUSED: {exc}")
            return 2
        incumbent_mode = incumbent.provenance.get("mode")
        if not args.mock and not _frozen_debtor_permits_real_run(
            incumbent_mode, args.allow_mock_frozen_debtor
        ):
            print(
                "REFUSED: the incumbent creditor comes from a MOCK Step 1 "
                "report, or its mode could not be confirmed real "
                f"({incumbent.provenance.get('report_path')}, "
                f"mode={incumbent_mode!r}). Subtracting a mock-tuned or "
                "unconfirmed baseline in a real run is almost certainly a "
                "mistake; pass --allow-mock-frozen-debtor if it is deliberate."
            )
            return 2
    else:
        print(
            "NOTE: --no-incumbent-baseline. The incumbent pi_c_star is NOT "
            "confirmed and delta_c(P1) will not be computed. This deviates "
            "from the 2026-08-22 DESIGN ANSWER (OPTION (b)) and exists for "
            "regression tests and rehearsals only."
        )

    # --- Plan: one fresh CRN schedule per run, from the per-type TRAIN pool. ---
    train = load_scenarios("train")
    scenarios_by_id = {r["scenario_id"]: r for r in train}
    weights_path = Path(args.weights) if args.weights else _REPO / "config" / "weights.json"
    weights = load_weights(weights_path)
    plan = build_tier_plan(
        debtor_type=args.debtor_type,
        train_pool=train,
        rng_seed=args.rng_seed,
        n_screen_scenarios=args.n_screen_scenarios,
        n_confirm_scenarios=args.n_confirm_scenarios,
        screen_seeds=screen_seeds,
        confirm_seeds=confirm_seeds,
    )
    bo_config = BOConfig(
        n_initial_sobol=args.n_initial_sobol,
        include_prior_point=True,
        sobol_seed=args.sobol_seed,
        n_total_evaluations=args.n_total_evaluations,
        batch_size=args.batch_size,
        n_finalists=args.n_finalists,
        acqf_num_restarts=args.acqf_num_restarts,
        acqf_raw_samples=args.acqf_raw_samples,
        acqf_mc_samples=args.acqf_mc_samples,
    )

    budget = negotiation_budget(
        n_evaluations=bo_config.n_total_evaluations,
        n_screen_cells=len(plan.screen_cells()),
        n_confirm_cells=len(plan.confirm_cells()),
        n_finalists=bo_config.n_finalists,
    )
    # The option (b) incumbent row: one extra confirm-stage candidate on the
    # full confirm cell block. Unlike Step 2's incumbent, which is the D4 warm
    # start and whose screen records are already paid for, this search
    # warm-starts at the informed prior rather than at pi_c_star, so nothing is
    # reusable: about 75 new cells per run at the locked defaults.
    incumbent_negotiations = (
        len(plan.confirm_cells()) if incumbent is not None else 0
    )
    budget["incumbent_baseline_negotiations"] = incumbent_negotiations
    budget["incumbent_baseline_tier"] = (
        "confirm" if incumbent is not None else None
    )
    budget["total_negotiations"] += incumbent_negotiations
    forecast_usd = budget["total_negotiations"] * UNIT_COST_FORECAST_USD

    phase_a_cap = args.phase_a_cap
    cap_source = "--phase-a-cap"
    if phase_a_cap is None:
        env_cap = os.environ.get("PHASE_A_BUDGET_CAP")
        if env_cap is not None:
            phase_a_cap = float(env_cap)
            cap_source = "PHASE_A_BUDGET_CAP env"
        else:
            phase_a_cap = DEFAULT_PHASE_B_CAP_USD
            cap_source = "default"
    phase_a_cap_warning = None
    if phase_a_cap > DEFAULT_PHASE_B_CAP_USD:
        phase_a_cap_warning = (
            f"WARNING: the budget cap in force is {phase_a_cap:.0f} USD, "
            f"above the {DEFAULT_PHASE_B_CAP_USD:.0f} USD ceiling verified in "
            f"COMMS_LOG 2026-08-20. It came from {cap_source}. Pass "
            "--phase-a-cap 610 explicitly, as the Phase B launches do."
        )

    run_id = f"{args.tag}-{int(time.time())}"
    cost_logger = CostLogger(
        ledger_path=out_dir / f"{args.tag}_cost_log.jsonl",
        totals_path=out_dir / "spend_totals.json",
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )

    # The frozen debtor's own identity hash, under the same fragment set the
    # run's records will carry, so the report pins which opponent every cell
    # was played against.
    orch_probe = _orch_base(args.model if not args.mock else "mock", "probe")
    frozen_hash = frozen_debtor_policy_hash(frozen, orch_probe.fragment_set_version)

    # --- Pre-flight summary. ---
    print("=" * 72)
    print(f"NASHCONV CREDITOR BEST RESPONSE  [{mode.upper()}]  tag={args.tag}")
    print("=" * 72)
    print(f"  condition          : {args.debtor_type}")
    print(f"  frozen debtor      : {br_label}  ({br_report_path})")
    print(
        f"                       tag={frozen.provenance.get('tag')} "
        f"mode={frozen_mode} policy_hash={frozen_hash[:12]}"
    )
    print(
        f"                       best-responded to "
        f"{frozen.provenance.get('best_responded_to_tag')}"
    )
    print(
        f"  tuned side         : CREDITOR, {N_CREDITOR_PARAMS} params "
        "(same box and informed prior as Step 1)"
    )
    print("  objective          : mean CREDITOR reward (maximised)")
    print(
        "  quantity fed       : delta_c(P1) per PREREGISTRATION_PHASE_B.md "
        "Amendment 3 (A3.2)"
    )
    if incumbent is not None:
        print(
            f"  incumbent pi_c*    : {incumbent.provenance.get('tag')}  "
            f"({incumbent.provenance.get('report_path')})"
        )
        print(
            "                       confirm-stage baseline row, NEVER "
            "selectable (2026-08-22 DESIGN ANSWER, OPTION (b))"
        )
    else:
        print(
            "  incumbent pi_c*    : ABSENT (--no-incumbent-baseline); "
            "delta_c(P1) will not be computed"
        )
    print(f"  CRN rng_seed       : {args.rng_seed}  (fresh schedule per run)")
    print(f"  negotiator model   : {args.model if not args.mock else 'mock'}")
    print(f"  round cap          : {ROUND_CAP}")
    print(
        f"  screen tier        : {len(plan.screen_scenario_ids)} scenarios x "
        f"{len(screen_seeds)} seeds = {len(plan.screen_cells())} cells"
    )
    print(
        f"  confirm tier       : {len(plan.confirm_scenario_ids)} scenarios x "
        f"{len(confirm_seeds)} seeds = {len(plan.confirm_cells())} cells"
    )
    print(
        f"  optimiser          : E={bo_config.n_total_evaluations} "
        f"({bo_config.n_initial_sobol} Sobol + prior), q={bo_config.batch_size}, "
        f"{bo_config.n_finalists} finalists"
    )
    print(
        f"  negotiation budget : {budget['screen_negotiations']} screen + "
        f"{budget['confirm_negotiations']} confirm top-up + "
        f"{budget['incumbent_baseline_negotiations']} incumbent baseline = "
        f"{budget['total_negotiations']}"
    )
    print(
        f"  forecast cost      : {forecast_usd:.2f} USD "
        f"at {UNIT_COST_FORECAST_USD:.4f} USD/negotiation (batch-adjusted)"
    )
    print(f"  run cap            : {args.run_cap:.2f} USD")
    print(
        f"  budget cap         : {phase_a_cap:.2f} USD "
        f"(spent so far {cost_logger.phase_a_total_usd:.2f})"
    )
    print(f"  weights            : {weights.weights_version} ({weights.status})")
    print(f"  cache              : {cache_dir}  (NashConv family)")
    print(f"  checkpoint         : {checkpoint_path}  (resume={args.resume})")
    print("=" * 72)
    if phase_a_cap_warning:
        print(phase_a_cap_warning)
        print("=" * 72)

    # --- Reward-coverage pre-flight. ---
    plan_scenarios = [scenarios_by_id[sid] for sid in plan.confirm_scenario_ids]
    unmapped = unmapped_reward_keys(plan_scenarios, weights)
    if unmapped:
        print("REWARD COVERAGE GAP: the weights table cannot score every scenario")
        for field, values in unmapped.items():
            print(f"  {field}: missing {values}")
        print(
            "  These fields are read on the breakdown/timeout reward path,\n"
            "  which applies to every terminal outcome since the 2026-07-29\n"
            "  reward correction; a negotiation that times out on one of these\n"
            "  scenarios raises KeyError mid-run. This is a DESIGN question; it\n"
            "  must be answered before any paid run."
        )
        if not args.mock:
            print("REFUSED: not spending money on a run that cannot score its own cells.")
            return 2
        print("  Continuing anyway: mock mode is free. Expect a KeyError if a")
        print("  mock negotiation times out on an unmapped scenario.")
        print("=" * 72)

    if args.mock:
        print("MOCK MODE: deterministic clients, zero tokens, zero cost.")
    else:
        if not args.confirm_spend:
            print(
                "REFUSED: --real requires --i-understand-this-spends-money.\n"
                f"This run is forecast to spend about {forecast_usd:.2f} USD."
            )
            return 2
        if forecast_usd > args.run_cap:
            print(
                f"REFUSED: forecast {forecast_usd:.2f} USD exceeds the run cap "
                f"{args.run_cap:.2f} USD. Raise --run-cap deliberately, or "
                "reduce the budget."
            )
            return 2
        headroom = cost_logger.headroom_usd()
        if headroom is not None and headroom < forecast_usd:
            print(
                f"REFUSED: forecast {forecast_usd:.2f} USD exceeds the remaining "
                f"cap headroom {headroom:.2f} USD."
            )
            return 2

    if not args.resume and checkpoint_path.exists():
        print(
            f"REFUSED: {checkpoint_path} exists. Pass --resume to continue that "
            "run, or delete the checkpoint to start a fresh one. (Refusing "
            "protects a paid-for evaluation history from being silently "
            "overwritten.)"
        )
        return 2
    try:
        assert_checkpoint_is_creditor_dimensional(checkpoint_path)
        assert_resume_matches_frozen_debtor(
            sidecar_path=sidecar_path,
            frozen=frozen,
            frozen_hash=frozen_hash,
            resume=args.resume,
            incumbent=incumbent,
        )
    except SystemExit as exc:
        print(str(exc))
        return 2

    # --- Clients, examiner, backend. ---
    if args.mock:
        examiner = None  # evaluate_policies_batched routes to the mock brief judge
        examiner_model_id = "mock"
        backend: Any = MockWaveBackend(
            creditor_client=MockClient(),
            debtor_client=MockClient(),
            cost_logger=cost_logger,
            run_id=run_id,
        )
    else:
        examiner = _build_real_examiner(args, out_dir)
        examiner_model_id = examiner.model_id
        backend = _build_real_backend(args, cost_logger, run_id, out_dir)

    orch_base = _orch_base(
        args.model if not args.mock else "mock", examiner_model_id
    )
    cache = NegotiationCache(cache_dir)

    # --- Evaluators. ---
    stats = {"evaluations": 0, "cells": 0, "cache_hits": 0, "violations": 0}

    def batched(thetas: list[list[float]], tier: str) -> list:
        results = evaluate_policies_batched(
            thetas=thetas,
            tier=tier,  # type: ignore[arg-type]
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch_base,
            backend=backend,
            examiner=examiner,
            max_concurrent=args.max_concurrent,
            frozen_debtor=frozen,
        )
        stats["evaluations"] += len(results)
        stats["cells"] += sum(r.cells_evaluated for r in results)
        stats["cache_hits"] += sum(r.cache_hits for r in results)
        stats["violations"] += sum(len(r.excluded_violation_ids) for r in results)
        # Run-level 2 per cent protocol-violation alarm (2026-07-23 ruling,
        # kept by the 2026-07-30 ruling 5). The per-candidate 20 per cent
        # guard lives in the evaluator itself.
        run_rate = stats["violations"] / stats["cells"] if stats["cells"] else 0.0
        if _BO.violation_alarm_should_trip(stats["violations"], stats["cells"]):
            raise RuntimeError(
                f"run-level protocol-violation alarm: {stats['violations']} of "
                f"{stats['cells']} cells ({run_rate:.1%}) exceed the 2 percent "
                "threshold; halting the run for investigation"
            )
        return results

    def prefetch(thetas: list[list[float]], tier: str = "screen") -> None:
        """Generate a whole cohort of candidates in wide waves."""
        chunk = max(1, args.prefetch_chunk)
        for i in range(0, len(thetas), chunk):
            batched(thetas[i : i + chunk], tier)

    def screen_evaluator(theta: list[float]) -> float:
        return batched([list(theta)], "screen")[0].mean_creditor_reward

    # Every confirm-tier EvalResult, kept so the incumbent's and the winner's
    # per-cell data can be reported without re-evaluating them, which would
    # double-count their cells in `stats`. The Step 2 driver's construction.
    confirm_results: dict[tuple[float, ...], Any] = {}

    def confirm_evaluator(theta: list[float]) -> float:
        result_ = batched([list(theta)], "confirm")[0]
        confirm_results[tuple(result_.theta)] = result_
        return result_.mean_creditor_reward

    # --- Search, then confirm, in the 14-dimensional creditor space. ---
    started = time.time()
    result = bo_run(
        evaluator=screen_evaluator,
        config=bo_config,
        checkpoint_path=checkpoint_path,
        tier_plan=plan,
        search_tier="screen",
        batch_prefetch=lambda thetas: prefetch(thetas, "screen"),
    )
    print(
        f"screen done: {len(result.thetas)} evaluations, "
        f"best observed {result.best_observed_score:.4f}"
    )

    # Confirmation NEVER selects on the screen tier alone: the finalists are
    # re-scored at F2 and the winner is the confirm-tier argmax over the tuned
    # finalists. Under the 2026-08-22 design answer (option (b)) the incumbent
    # pi_c_star is confirmed alongside them, in the same stage on the same
    # cells, as the Step 2 driver confirms its incumbent under ruling Q3:
    # bo_loop.confirm_finalists is left untouched, taking an explicit candidate
    # list; its whole-list argmax is deliberately discarded because it ranges
    # over the incumbent too; and `select_tuned_winner`, the Step 2 driver's
    # own function by import, re-derives the winner over the tuned finalists
    # alone. The incumbent cannot win, enter the finalist ranking, or perturb
    # finalist selection, the finalists having been fixed by the screen search
    # before it was appended.
    incumbent_theta = (
        None if incumbent is None else [float(v) for v in incumbent.theta]
    )
    confirm_candidates = [list(t) for t in result.finalists]
    n_tuned_finalists = len(confirm_candidates)
    if incumbent_theta is not None:
        confirm_candidates.append(list(incumbent_theta))
    prefetch(confirm_candidates, "confirm")
    _, all_confirm_scores, _ = confirm_finalists(
        confirm_candidates, confirm_evaluator
    )
    selection = select_tuned_winner(
        candidates=confirm_candidates,
        scores=all_confirm_scores,
        n_tuned=n_tuned_finalists,
        incumbent_index=(None if incumbent_theta is None else n_tuned_finalists),
    )
    best_theta = selection["winner_theta"]
    confirm_scores = selection["tuned_scores"]
    best_i = selection["winner_index"]
    print(f"confirm done: scores {[round(s, 4) for s in confirm_scores]}")

    # --- delta_c(P1): winner minus incumbent on the SHARED surviving cells. ---
    incumbent_block = None
    delta_c_p1 = None
    if incumbent_theta is not None:
        incumbent_result = confirm_results[tuple(incumbent_theta)]
        winner_result = confirm_results[tuple(best_theta)]
        delta_c_p1 = winner_minus_incumbent_gap(winner_result, incumbent_result)
        delta_c_p1["statement"] = (
            "delta_c(P1) is a MATCHED-CELL WITHIN-RUN difference: the "
            "confirmed winner minus the incumbent creditor pi_c_star on the "
            "shared surviving confirm cells of this run's own CRN schedule, "
            "at the same fidelity, per the 2026-08-22 DESIGN ANSWER "
            "(OPTION (b)), the same construction as delta_d"
        )
        incumbent_block = {
            "role": "incumbent_baseline_never_selectable_as_winner",
            "label": incumbent.provenance.get("manifest_label"),
            "theta": list(incumbent.theta),
            "source_report": incumbent.provenance.get("report_path"),
            "source_tag": incumbent.provenance.get("tag"),
            "source_mode": incumbent.provenance.get("mode"),
            "designated_by_manifest": incumbent.provenance.get(
                "designated_by_manifest"
            ),
            "step1_confirmed_score": incumbent.provenance.get("winner_score"),
            "policy_hash": incumbent_result.policy_hash,
            "config_hash": incumbent_result.config_hash,
            "tier": "confirm",
            "confirmed_alongside_finalists": True,
            "mean_creditor_reward": incumbent_result.mean_creditor_reward,
            "n_cells": incumbent_result.cells_evaluated,
            "cache_hits": incumbent_result.cache_hits,
            "n_violations_excluded": len(
                incumbent_result.excluded_violation_ids
            ),
            "per_cell_ids": [
                [sid, seed] for sid, seed in incumbent_result.per_cell_ids
            ],
            "per_cell_creditor_rewards": list(
                incumbent_result.per_cell_rewards
            ),
            "is_also_a_tuned_finalist": any(
                list(t) == list(incumbent_theta)
                for t in confirm_candidates[:n_tuned_finalists]
            ),
        }
        print(
            f"confirm baseline (incumbent pi_c*): "
            f"{selection['incumbent_score']:.4f}; delta_c(P1) "
            f"{delta_c_p1['winner_minus_incumbent']:+.4f} on "
            f"{delta_c_p1['n_shared_cells']} shared cells"
        )
        if selection["incumbent_outperformed_all_tuned"]:
            print("=" * 72)
            print(
                "RESULT: the INCUMBENT out-confirmed every tuned finalist "
                f"({selection['incumbent_score']:.4f} against the best tuned "
                f"{selection['winner_score']:.4f}), so delta_c(P1) is "
                "NEGATIVE: the approximate best response found nothing above "
                "the incumbent. The incumbent is a baseline and is NOT "
                "selectable as the winner; the best TUNED finalist is "
                "designated. A negative delta_c(P1) is itself a result about "
                "the search (the true delta_c is bounded below by it), not an "
                "error."
            )
            print("=" * 72)

    # --- Report. ---
    ledger_path = out_dir / f"{args.tag}_cost_log.jsonl"
    n_paid_negotiations = _count_negotiations(ledger_path, run_id)
    total_cost = cost_logger.run_total_usd
    report = {
        "tag": args.tag,
        "mode": mode,
        "step": "nashconv_creditor_br",
        "run_id": run_id,
        "wall_clock_s": round(time.time() - started, 1),
        "condition": args.debtor_type,
        "debtor_type": args.debtor_type,
        "tuned_side": "creditor",
        "n_search_dimensions": N_CREDITOR_PARAMS,
        "rng_seed": args.rng_seed,
        "negotiator_model": args.model if not args.mock else "mock",
        "examiner_model": examiner_model_id,
        "round_cap": ROUND_CAP,
        # The Q2-ruled family tag carried by config_hash; the debtor actually
        # playing is the frozen_debtor block below, pinned by policy hash.
        "debtor_policy_version_tag": FIXED_DEBTOR_V2_VERSION,
        "weights_version": weights.weights_version,
        "frozen_debtor": {
            "label": br_label,
            "policy_hash": frozen_hash,
            "theta": list(frozen.theta),
            **{k: v for k, v in frozen.provenance.items() if k != "label"},
        },
        "nashconv": {
            # The construction this run feeds, fixed by PREREGISTRATION_
            # PHASE_B.md section 3.4 as corrected by Amendment 3 (A3.1 to
            # A3.4): this search computes BR_c at the profile P1 = (tuned
            # creditor, best-responding debtor). The analysis layer computes
            # the creditor-side deviation gain delta_c(P1); the driver only
            # records the search.
            "quantity_fed": "delta_c(P1)",
            "profile": "P1 = (tuned creditor, best-responding debtor)",
            "authority": (
                "PREREGISTRATION_PHASE_B.md section 3.4 as corrected by "
                "Amendment 3 (A3.2), with the subtrahend's provenance fixed "
                "by the 2026-08-22 DESIGN ANSWER (OPTION (b)); the funded "
                "runs measure delta_c(P1) only, and delta_d(P1) is taken as "
                "approximately zero with that approximation stated, so every "
                "P1 figure is a lower bound in one further respect"
            ),
            "computed_here": (
                "BR_c search, plus the matched-cell within-run delta_c(P1) "
                "against the incumbent baseline (2026-08-22 DESIGN ANSWER, "
                "OPTION (b)); aggregation across runs stays with the "
                "analysis layer"
            ),
            "br_creditor_reward": None,  # filled below from the confirm winner
            # Winner minus incumbent on the shared surviving confirm cells, a
            # matched-cell within-run difference per the 2026-08-22 design
            # answer. None only under --no-incumbent-baseline.
            "delta_c_p1": delta_c_p1,
        },
        "tier_plan": {
            "screen_scenario_ids": list(plan.screen_scenario_ids),
            "confirm_scenario_ids": list(plan.confirm_scenario_ids),
            "screen_seeds": list(plan.screen_seeds),
            "confirm_seeds": list(plan.confirm_seeds),
            "screen_cells": len(plan.screen_cells()),
            "confirm_cells": len(plan.confirm_cells()),
        },
        "bo_config": {
            "n_total_evaluations": bo_config.n_total_evaluations,
            "n_initial_sobol": bo_config.n_initial_sobol,
            "batch_size": bo_config.batch_size,
            "n_finalists": bo_config.n_finalists,
            "sobol_seed": bo_config.sobol_seed,
        },
        "budget_forecast": {
            **budget,
            "unit_cost_forecast_usd": UNIT_COST_FORECAST_USD,
            "forecast_cost_usd": round(forecast_usd, 2),
        },
        "measured": {
            "total_cost_usd": round(total_cost, 4),
            "negotiations_paid": n_paid_negotiations,
            "unit_cost_usd": (
                round(total_cost / n_paid_negotiations, 6)
                if n_paid_negotiations
                else None
            ),
            "unit_cost_vs_forecast": (
                round((total_cost / n_paid_negotiations) / UNIT_COST_FORECAST_USD, 3)
                if n_paid_negotiations
                else None
            ),
            "cells_requested": stats["cells"],
            "cache_hits": stats["cache_hits"],
            "cache_hit_fraction": (
                round(stats["cache_hits"] / stats["cells"], 4) if stats["cells"] else 0.0
            ),
            "evaluations_scored": stats["evaluations"],
            "protocol_violations_excluded": stats["violations"],
            "protocol_violation_rate": (
                round(stats["violations"] / stats["cells"], 4)
                if stats["cells"]
                else 0.0
            ),
            "waves_resolved": getattr(backend, "waves_resolved", None),
            "wave_sizes": getattr(backend, "wave_sizes", None),
            "prompt_cache_hit_rate": round(cost_logger.cache_hit_rate, 4),
            "phase_a_total_usd": round(cost_logger.phase_a_total_usd, 4),
        },
        "search": {
            "scores": result.scores,
            "best_observed_score": result.best_observed_score,
            "best_observed_theta": result.best_observed_theta,
            "finalists": [list(t) for t in result.finalists],
            "finalist_posterior_means": result.finalist_posterior_means,
        },
        "confirm": {
            # Tuned finalists only. The incumbent was confirmed in the same
            # stage on the same cells, but it is a baseline: it is reported
            # under incumbent_creditor and can never be the winner.
            "scores": confirm_scores,
            "winner_index": best_i,
            "winner_theta": list(best_theta),
            "winner_score": confirm_scores[best_i],
            "winner_is_tuned_finalist": True,
            "n_candidates_confirmed": len(confirm_candidates),
            "n_tuned_finalists": n_tuned_finalists,
            "incumbent_confirmed": incumbent_theta is not None,
            "incumbent_score": selection["incumbent_score"],
            "incumbent_outperformed_all_tuned": selection[
                "incumbent_outperformed_all_tuned"
            ],
        },
        # The option (b) baseline row: pi_c_star, confirm stage only, never
        # selectable. None only under --no-incumbent-baseline.
        "incumbent_creditor": incumbent_block,
    }
    report["nashconv"]["br_creditor_reward"] = confirm_scores[best_i]
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["measured"], indent=2))
    print(json.dumps(report["nashconv"], indent=2))
    print(f"report written: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
