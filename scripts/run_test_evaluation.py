"""Final test-set evaluation runner: the sealed 50-scenario split, once.

This is the last paid stage of Phase A. Every tuned policy the programme
produced is scored on the sealed test scenarios, in one batch, behind one
explicit unlock, with every access appended to the test-set ledger
(PREREGISTRATION Section 4: "The test set is unlocked exactly once, in a
single batch, after this document is signed, and every access is recorded in
a ledger reported as an appendix").

The grid (COMMS_LOG 2026-08-03 code note as corrected by the 2026-08-04
costing entry, which re-sized the test split from the authoritative
data/splits.json: 18 staller / 15 distressed / 17 cooperative):

  Block A  tuned creditors against the fixed debtor on their own condition.
           RQ1 uplift and the outcome descriptors.
  Block B  BO policies cross-evaluated on the other condition. RQ2.
  Block C  the designated frozen creditor against its best-response debtors,
           own condition. RQ4 exploitability. The vs-fixed side of each pair
           is already a block A cell, since the designated creditor is one of
           the block A policies, so it is shared through the cache and costs
           nothing extra; see `_block_c` and the A/C sharing test.
  Block D  the RQ3 ablation: the two fixed, untuned hand-set creditor
           policies (COOP and ESC, imported from run_differential_probe.py)
           on both conditions' test scenarios. The 2026-08-03 ruling 4 moved
           this row from the train pool onto the test pool inside this single
           unlock, because fixed policies were never selected on anything and
           carry no optimism to guard against. It is part of the default
           grid, not an optional row.
  Optional the cooperative descriptive row and the distressed seed top-up,
           both priced but not included by default.
  Block F  Phase B, opt-in via --include-frontier: the three pre-committed
           fixed-policy frontier creditors (F10/F20/F30, imported from
           src/negotiation/frontier_policies.py) against the fixed debtor on
           all three conditions' test scenarios, at the base --seeds block
           (PREREGISTRATION_PHASE_B.md sections 3.1 and A4.3).
  Block R  Phase B, opt-in via --include-robustness: the robustness transfer
           matrix (A1.3). Every tuned BO creditor against the fixed common
           adversary of each condition (br_s1 staller, br_d1 distressed) on
           that condition's test scenarios, at the base --seeds block. The
           paired fall against fixed-debtor-v2 is reported wherever the
           baseline cells already sit in this run's cache; nothing is ever
           generated just to complete a pair.
  Coop X   Phase B, opt-in via --include-coop-cross with one or more
           --coop-cross-report paths: the section 3.3 cross-evaluation. Each
           named cooperative-tuned Step 1 run's confirmed winner is evaluated
           against fixed-debtor-v2 on all three conditions' test scenarios at
           the base --seeds block, by the block F execution path. Rows are
           labelled coop_<rng_seed>, deterministic from report content. Per
           policy, out_of_condition_mean (the mean creditor reward over the
           staller and distressed conditions only) is computed and stored:
           the section 5 / Amendment 5 straddle test reads that quantity, and
           the A5.2 rule itself is applied by the design layer from these
           rows plus the existing staller-tuned figures, never here.

Authoritative arithmetic at the 0.0317 USD measured unit cost:
  blocks A+B+C = 354 cells; S=2 -> 708 negotiations = 22.44 USD;
                             S=3 -> 1,062 negotiations = 33.67 USD.
  block D      = 2 policies x (18 + 15) = 66 cells; S=2 -> 132 = 4.18 USD.
  The design layer's 4.30 USD ablation figure was computed on the deprecated
  split sizes (21 staller + 13 distressed = 34 scenarios: 136 negotiations =
  4.31); on the authoritative 33 scenarios the same row is 132 = 4.18.
  Whole default grid at S=2: 840 negotiations = 26.63 USD.
  Optional cooperative row: 6 BO policies x 17 = 102 cells; S=3 -> 306 =
  9.70 USD.

What is parameterised, and why. Four decisions in that code note were ruled on
2026-08-03 (rulings 1 to 4). They stay CLI-settable so a later ruling needs no
code change, but the defaults here are the rulings:

  1. seed count           --seeds, default 1,2 (ruling 1: S=2 planned, the
                          third seed being the first call on surviving margin)
  2. exploitability target the designated frozen creditor is named per
                          condition in the manifest, by report path; nothing
                          is inferred, so ruling 2 (the median confirmed score
                          of the N=3 BO winners, recorded before the unlock)
                          is applied upstream and recorded here
  3. reasoning mode       --reasoning-mode {off,on}, default off (ruling 3,
                          logged as deviation D3 in DEVIATIONS.md)
  4. ablation split       block D runs on the test pool in this unlock
                          (ruling 4); --blocks can drop it only under an
                          explicit split-the-unlock acknowledgement

The runner prints a banner whenever the seed count differs from the ruling and
records both in the report; the seed block is a superset by construction, so
topping S=2 up to S=3 later re-uses every cached cell and pays only for the
new seed (and is itself a second unlock, which must say so).

Discipline this runner enforces:

- Sealed split. The test scenarios are loaded through exactly one call to
  `splits.load_scenarios(split="test", unlock_reason=...)`, the only mechanism
  that appends to the ledger. There is no other route to test data in this
  file, in mock or in real mode. The single-unlock latch is the ledger itself,
  not this process and not the report file: before unlocking, the runner counts
  the unlock lines already at the resolved ledger path under an exclusive file
  lock held across the whole read-count-append, and refuses if there are any
  unless --i-understand-this-is-a-second-unlock is passed. A different --tag, a
  different --report path or a fresh process cannot launder a second unlock
  past the latch.
- The ledger is the pre-registered appendix. --ledger-path is refused in real
  mode: the appendix is results/test_set_ledger.md and nowhere else. Every
  unlock reason is prefixed with the mode (MOCK REHEARSAL: / REAL:) so a
  rehearsal line can NEVER be read later as the real unlock.
- Manifest first. Every path, every theta and every cross-reference is
  validated before the unlock, so an incomplete manifest can never be the
  reason the seal was broken.
- Environment identity. Before the unlock, the run's negotiator model, round
  cap, fragment set version, debtor policy version and weights version are
  cross-checked against every manifest report's recorded provenance, and a
  mismatch is refused by name. Scoring a tuned policy in a different
  environment from the one it was tuned in is not an evaluation of it.
- Its own cache. Records land in results/test_eval_cache, never in the tuning
  caches, which are refused by resolved ancestry, so a nested path under a
  tuning cache is refused too and not just a matching directory name.
- Mock first. The default mode runs the whole grid against the deterministic
  mock at zero tokens and zero cost, ledger path included.
- Failure is recorded. If a spend cap trips or the run-level violation alarm
  fires after the unlock, an `aborted` report is written before the exception
  is re-raised: the seal is broken either way, and a silent exit would leave
  the ledger line unexplained.

The manifest (JSON, --manifest):

    {
      "conditions": {
        "staller": {
          "policies": [
            {"label": "bo-r1", "arm": "bo",
             "report": "results/step1_staller_20260804_real_report.json"},
            {"label": "cma-r1", "arm": "cmaes",
             "report": "results/baseline_cmaes_staller_20260804_real_report.json"}
          ],
          "designated_frozen_creditor":
              "results/step1_staller_20260805_real_report.json",
          "br_debtors": [
            {"label": "br-r1",
             "report": "results/step2_staller_20260904_real_report.json"}
          ]
        },
        "distressed": { ... }
      }
    }

  `designated_frozen_creditor` MUST also appear in that condition's
  `policies` list (that is what makes the block C vs-fixed row a cache hit on
  a block A cell) and MUST be a BO run report (2026-08-03 ruling 2). Each
  best-response debtor report MUST name that same creditor as the policy it
  best-responded to; a debtor tuned against a different creditor would make
  the paired gap meaningless, so it is refused rather than averaged in.

Usage:
    # mock, zero cost, the whole grid, temporary ledger
    python scripts/run_test_evaluation.py --manifest manifest.json \\
        --unlock-test-set --unlock-reason "mock rehearsal, no test data read" \\
        --ledger-path /tmp/ledger.md --max-scenarios-per-condition 2 --seeds 1

    # the real evaluation: spends money and breaks the seal, once
    python scripts/run_test_evaluation.py --real \\
        --i-understand-this-spends-money --manifest manifest.json \\
        --unlock-test-set --unlock-reason "final test-set evaluation, Plan A" \\
        --seeds 1,2 --run-cap 45 --phase-a-cap 500
"""

from __future__ import annotations

import argparse
import dataclasses
import fcntl
import importlib.util
import json
import os
import statistics
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from dotenv import load_dotenv  # noqa: E402

from negotiation import splits as _splits  # noqa: E402
from negotiation.batch_exec import MockWaveBackend  # noqa: E402
from negotiation.br_objective import (  # noqa: E402
    FrozenCreditor,
    br_candidate_setup,
    evaluate_debtor_policies_batched,
    load_frozen_creditor,
)
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights  # noqa: E402
from negotiation.cost import CostLogger, SpendCapExceeded  # noqa: E402
from negotiation.debtor_encoding import N_PARAMS as N_DEBTOR_PARAMS  # noqa: E402
from negotiation.debtor_encoding import fixed_debtor_v2_theta  # noqa: E402
from negotiation.debtor_encoding import theta_in_box as _debtor_in_box  # noqa: E402
from negotiation.encoding import N_PARAMS as N_CREDITOR_PARAMS  # noqa: E402
from negotiation.encoding import N_STATES as N_CREDITOR_STATES  # noqa: E402
from negotiation.encoding import opener_to_theta  # noqa: E402
from negotiation.encoding import theta_in_box as _creditor_in_box  # noqa: E402
from negotiation.frontier_policies import FRONTIER_POLICIES  # noqa: E402
from negotiation.mock_client import MockClient  # noqa: E402
from negotiation.objective import TierPlan, evaluate_policies_batched  # noqa: E402
from negotiation.orchestrator import OrchestrationConfig  # noqa: E402
from negotiation.policy import FIXED_DEBTOR_V2_VERSION  # noqa: E402
from negotiation.policy import matrix_to_logits  # noqa: E402


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: The two tuned conditions. Cooperative is descriptive only (optional row).
CONDITIONS: tuple[str, ...] = ("staller", "distressed")
COOPERATIVE = "cooperative"
ARMS: tuple[str, ...] = ("bo", "cmaes", "random")
#: A, B, C are the tuned-policy blocks; D is the RQ3 ablation, which the
#: 2026-08-03 ruling 4 put on the test pool inside this same unlock. All four
#: are in the default grid.
BLOCKS: tuple[str, ...] = ("A", "B", "C", "D")

#: Measured batch-adjusted unit cost (COMMS_LOG 2026-08-03: 0.0317 against the
#: 0.0264 forecast). Overridable so the arithmetic can be re-checked.
UNIT_COST_FORECAST_USD = 0.0317
#: The default grid at the authoritative split sizes (COMMS_LOG 2026-08-04):
#: blocks A+B+C = 354 cells, so S=2 is 708 negotiations = 22.44 USD and S=3 is
#: 1,062 = 33.67 USD; block D adds 66 cells, 132 negotiations = 4.18 at S=2 and
#: 198 = 6.28 at S=3. The cap of 45 therefore covers the planned S=2 run with
#: block D (840 negotiations = 26.63) and a full S=3 run with block D (1,260 =
#: 39.94), the seed top-up named in ruling 1. It does not cover S=3 plus the
#: optional cooperative row, about 49.6, which must raise --run-cap
#: deliberately.
DEFAULT_RUN_CAP_USD = 45.0
#: The Phase A ceiling after the 2026-08-02 budget correction.
DEFAULT_PHASE_A_CAP_USD = 500.0

#: Default seed block: S=2, the planned figure adopted by the 2026-08-03 ruling
#: 1 (the third seed is the first call on any surviving margin, added later
#: from the cache as a superset).
DEFAULT_TEST_SEEDS: tuple[int, ...] = (1, 2)
RULED_TEST_SEED_COUNT = 2

#: Cache roots this runner must NEVER write into or under. Test records live
#: apart from tuning records so no analysis can confuse a selected-on cell with
#: a held-out one, and so the test cache can be archived as its own artefact.
#: Matching is by resolved ancestry rather than basename, so a nested path such
#: as results/step1_cache/nested/test_eval_cache is refused too.
FORBIDDEN_CACHE_ROOTS: tuple[str, ...] = (
    "cache",
    "step1_cache",
    "step2_cache",
    "differential_cache",
    "f2_rerun",
    "c6",
    "calibration",
    "c6_frozen_prefixes",
)
DEFAULT_CACHE_DIRNAME = "test_eval_cache"

#: The pre-registered appendix. PREREGISTRATION Section 4 names one ledger, so
#: --ledger-path is refused in real mode and the real unlock is recorded here.
#: Module-level so the tests can redirect it and never risk writing the real
#: appendix.
REAL_LEDGER_PATH = _REPO / "results" / "test_set_ledger.md"
#: The line shape splits.py appends; counting these is the single-unlock latch.
LEDGER_UNLOCK_MARKER = "test-set unlock:"

#: Symbols that would indicate examiner.py has grown a full evidence-quoting
#: mode. Phase9 Section 5 item 8 asks for one; at the time of writing
#: examiner.py implements brief mode only, both judges returning the bare
#: 1-to-5 level per E4 Section 6. If one of these ever appears a real run
#: refuses, rather than continuing silently in the weaker mode under an API it
#: does not know.
_EXAMINER_FULL_MODE_SYMBOLS: tuple[str, ...] = (
    "GeminiRelationshipDamageExaminerFull",
    "FullModeRelationshipDamageExaminer",
    "FULL_MODE_RUBRIC",
    "score_transcript_full",
)


# ---------------------------------------------------------------------------
# Shared guards, imported from the BO driver rather than duplicated
# ---------------------------------------------------------------------------

_SHARED_MODULE_NAME = "_step1_driver_shared"


def _load_bo_driver():
    """Import `scripts/run_step1_condition.py` by path.

    scripts/ is not a package, so this is the same explicit path import
    `run_baseline_condition.py` and `run_step2_condition.py` use, under the
    same `sys.modules` name, so the BO driver is executed at most once however
    many of the four callers import it. The reward-coverage pre-flight, the
    orchestration base, the real backend and examiner builders and the ledger
    counter are imported, never copied: the test evaluation must score the
    policies in the environment they were tuned in, and a drifted copy of the
    wiring would quietly stop meaning that.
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

NEGOTIATOR_MODEL = _BO.NEGOTIATOR_MODEL
ROUND_CAP = _BO.ROUND_CAP
unmapped_reward_keys = _BO.unmapped_reward_keys
_build_real_backend = _BO._build_real_backend
_build_real_examiner = _BO._build_real_examiner
_count_negotiations = _BO._count_negotiations


def orchestration_base(
    *, model_id: str, examiner_model_id: str, reasoning_mode: str
) -> OrchestrationConfig:
    """The BO driver's orchestration base, with the reasoning mode applied.

    Built from `_BO._orch_base` rather than beside it, so the round cap, the
    fragment set, the prompt versions and the debtor policy tag are the tuning
    run's own values by construction. `reasoning_mode` is the single field a
    design ruling can move here, and it is part of `config_hash`, so a run with
    reasoning on lands in its own cache namespace and can never be mixed with
    records made with it off.
    """
    base = _BO._orch_base(model_id, examiner_model_id)
    if reasoning_mode == base.reasoning_mode:
        return base
    return dataclasses.replace(base, reasoning_mode=reasoning_mode)


#: The fragment set the tuning runs used, read off the BO driver's own
#: orchestration base rather than restated, so it cannot drift from it. The
#: model ids passed here are placeholders: the fragment set does not depend on
#: them.
FRAGMENT_SET_VERSION = _BO._orch_base("probe", "probe").fragment_set_version
#: Likewise the tuning environment's reasoning mode, for the D3 banner.
TUNED_REASONING_MODE = _BO._orch_base("probe", "probe").reasoning_mode


# ---------------------------------------------------------------------------
# Block D: the RQ3 ablation policies, imported from the differential probe
# ---------------------------------------------------------------------------

_ABLATION_MODULE_NAME = "_differential_probe_policies"


def _load_differential_probe():
    """Import `scripts/run_differential_probe.py` by path for its policies.

    The ablation contrast is the same pair of hand-set, untuned four-state
    creditor policies the H3 differential probe used (COOP: cooperative, opens
    S2; ESC: escalation-heavy, opens S3), and they are imported rather than
    retyped: a transcription slip in a matrix would silently make the ablation
    a different experiment from the one already reported on the train pool.
    The probe module only defines constants at import time; its own main() is
    behind the usual __main__ guard and is never run from here.
    """
    existing = sys.modules.get(_ABLATION_MODULE_NAME)
    if existing is not None:
        return existing
    path = _REPO / "scripts" / "run_differential_probe.py"
    spec = importlib.util.spec_from_file_location(_ABLATION_MODULE_NAME, path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot import the differential probe from {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_ABLATION_MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


_PROBE = _load_differential_probe()


def ablation_theta(
    matrix: Sequence[Sequence[float]], opener: Sequence[float]
) -> list[float]:
    """A hand-set (matrix, opener) pair as a 14-vector in the tuning encoding.

    Deliberately not `encoding.pack`. Both ablation
    policies contain hard zeros (COOP puts zero mass on S5; both openers are
    degenerate), and a zero probability has no finite logit: `pack` refuses
    such a matrix because it cannot be a valid warm start or search point.
    These policies are not search points. They are fixed opponents that must
    be evaluated exactly as the differential probe ran them, so the free
    logits are taken straight from `policy.matrix_to_logits`, which floors a
    zero at 1e-9 and therefore lands at about -20.7, outside the [-4, +4]
    design box by construction and correctly so. The recovered policy
    reproduces the source matrix to well inside three decimals, the design's
    identifiability criterion, with the former zeros carrying about 1e-9 of
    mass instead of exactly zero.

    The layout must match `encoding`'s: row-major, diagonal skipped, opener
    last. That identity is asserted by test rather than assumed here.
    """
    logits = matrix_to_logits([list(row) for row in matrix])
    transition = [
        logits[i][j]
        for i in range(N_CREDITOR_STATES)
        for j in range(N_CREDITOR_STATES)
        if j != i
    ]
    return transition + list(opener_to_theta(list(opener)))


#: (label, theta) for each fixed ablation policy, in the probe's own order.
ABLATION_POLICIES: tuple[tuple[str, tuple[float, ...]], ...] = tuple(
    (label, tuple(ablation_theta(matrix, opener)))
    for label, (matrix, opener) in _PROBE.POLICIES.items()
)
N_ABLATION_POLICIES = len(ABLATION_POLICIES)


# ---------------------------------------------------------------------------
# Block F: the Phase B fixed-policy frontier (opt-in, --include-frontier)
# ---------------------------------------------------------------------------

#: (label, theta) for each pre-committed frontier policy, imported and never
#: retyped from src/negotiation/frontier_policies.py, which is the
#: pre-commitment PREREGISTRATION_PHASE_B.md section 3.1 and A4.3 require and
#: which self-checks its matrices at import time. The conversion is the
#: mechanism block D uses for COOP and ESC: the frontier matrices carry no zero
#: transition entries and the shared COOP opener's hard zeros land at the 1e-9
#: logit floor, so `ablation_theta` applies unchanged and the theta sits outside
#: the [-4, +4] design box, correctly, these being fixed opponents rather than
#: search points.
FRONTIER_POLICY_THETAS: tuple[tuple[str, tuple[float, ...]], ...] = tuple(
    (label, tuple(ablation_theta(matrix, opener)))
    for label, (matrix, opener) in FRONTIER_POLICIES.items()
)
N_FRONTIER_POLICIES = len(FRONTIER_POLICY_THETAS)

#: The A4.3 disclosure, carried wherever the frontier is reported. Fixed
#: wording; it may not be softened after the numbers are seen.
FRONTIER_DISCLOSURE = (
    "The frontier is a one-dimensional slice through the taxonomy anchored at "
    "COOP, with the opener held at COOP's S2 for all three policies. ESC "
    "differs from COOP in three respects at once: its S5 mass, its S2/S3/S4 "
    "shape, and its opener; this family varies only the S5 mass, so ESC does "
    "not lie on the line these three points trace. The frontier may not be "
    "reported as a path from COOP to ESC, and the COOP-to-ESC gap is not "
    "fully spanned by it (PREREGISTRATION_PHASE_B.md A4.3)."
)


# ---------------------------------------------------------------------------
# Block R: the Phase B robustness transfer matrix (opt-in, --include-robustness)
# ---------------------------------------------------------------------------

#: The common adversaries, fixed by PREREGISTRATION_PHASE_B.md A1.3 as the
#: strongest best-responding debtor per condition by test-split debtor utility,
#: which pins them to these manifest labels. The choice was made before any
#: Phase B result and may not be revised, so a manifest that cannot supply
#: these exact labels is refused rather than substituted around.
COMMON_ADVERSARY_LABELS: dict[str, str] = {
    "staller": "br_s1",
    "distressed": "br_d1",
}

#: The A4.5 disclosure, carried wherever the robustness matrix appears.
ROBUSTNESS_UPWARD_BIAS_DISCLOSURE = (
    "The common adversary in each condition is the strongest best-responding "
    "debtor by test-split debtor utility, which at N=2 per condition is the "
    "maximum of two noisy estimates and systematically overstates adversary "
    "strength. Absolute losses to the common adversary are therefore "
    "upward-biased by the selection rule; the bias is common to every cell, "
    "since all creditors face the same adversary, so it cancels in the "
    "comparison the matrix exists for, and only the ORDERING across creditors "
    "is interpreted (PREREGISTRATION_PHASE_B.md A4.5)."
)

#: The A3.5 disclosure. The designated creditor's cell in each condition is
#: additionally marked dedicated_adversary=true.
ROBUSTNESS_DEDICATED_ADVERSARY_DISCLOSURE = (
    "The common adversary in each condition was tuned against ONE specific "
    "creditor, the designated median of that condition. Applied to the other "
    "creditors it is a genuine held-out adversary; applied to the designated "
    "creditor itself it is a dedicated one, so the comparison is biased "
    "against the designated creditor within each triple. That creditor's cell "
    "is marked dedicated_adversary=true wherever this matrix appears "
    "(PREREGISTRATION_PHASE_B.md A3.5)."
)


# ---------------------------------------------------------------------------
# The sealed-split unlock
# ---------------------------------------------------------------------------

class TestSetUnlockRefused(RuntimeError):
    """The runner declined to open the sealed test split."""


#: The environment variable splits.py requires. Held for the duration of one
#: call and no longer; see `test_split_unlock`.
_UNLOCK_ENV = "UNLOCK_TEST_SET"


#: Unlocks performed by this process. A weak second line of defence: the latch
#: that matters is the ledger (see `count_ledger_unlocks`), because a second
#: unlock normally arrives as a second process. Tests reset it directly, and
#: there is deliberately no public reset, the production gates being the CLI
#: flag, the environment variable and the ledger.
_UNLOCK_COUNT = 0

#: Mode prefixes on every ledger reason. A rehearsal line and a real line must
#: be distinguishable in the appendix forever, without reference to anything
#: outside the ledger file.
LEDGER_MODE_PREFIX = {"mock": "MOCK REHEARSAL: ", "real": "REAL: "}


def count_ledger_unlocks(path: Path) -> int:
    """How many unlock lines the ledger at `path` already holds.

    Counts the marker splits.py writes, so a hand-written note or a heading in
    the appendix is not miscounted as an unlock. Rehearsal lines count too: a
    rehearsal pointed at the real appendix is exactly the situation an operator
    should have to acknowledge rather than have tolerated silently, rehearsals
    belonging on --ledger-path, which real mode refuses.
    """
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text().splitlines() if LEDGER_UNLOCK_MARKER in line)


@contextmanager
def _ledger_lock(ledger_path: Path) -> Iterator[None]:
    """Hold an exclusive lock across the whole read-count-append.

    The count and the append must be one atomic step or the latch is a race:
    two processes could each count zero prior unlocks and each append one.
    splits.py does the appending, so the lock is taken here, on a sidecar file,
    and held around its call. Same fcntl pattern as the cost logger's
    cross-process total (COMMS_LOG 2026-08-04), for the same reason.
    """
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_name(ledger_path.name + ".lock")
    with open(lock_path, "w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


@contextmanager
def test_split_unlock(
    *,
    unlock: bool,
    reason: Optional[str],
    mode: str,
    ledger_path: Optional[Path] = None,
    second_unlock: bool = False,
) -> Iterator[list[dict]]:
    """Yield the sealed test scenarios, through splits.py, exactly once.

    Four gates, in this order:

    1. `--unlock-test-set` must be set and `--unlock-reason` non-empty. This
       is the operator's explicit intent and it is what reaches the ledger.
    2. The ledger latch: under an exclusive lock, the unlock lines already at
       the resolved ledger path are counted, and any prior line refuses the
       unlock unless `second_unlock` is passed. This is the real single-unlock
       rule. A report-file check cannot enforce it, because a second invocation
       only has to pass a different --tag or --report to get a fresh report
       path; the ledger is the one artefact every unlock must touch.
    3. The in-process count, which catches a second unlock inside one run.
    4. `splits.load_scenarios(split="test", unlock_reason=...)` is the only
       call that reads test data anywhere in this runner. It appends the
       ledger line itself, inside the lock; nothing here writes the ledger by
       hand.

    Every reason is prefixed with the run mode, so rehearsal lines and real
    lines stay distinguishable in the pre-registered appendix forever.

    The UNLOCK_TEST_SET environment variable is set for the duration of that one
    call and restored afterwards, including its prior absence. splits.py
    requires it, and holding it for the whole process would leave a second,
    silent load possible later in the same run; setting it around the single
    call keeps the seal closed everywhere else.
    """
    global _UNLOCK_COUNT
    if not unlock:
        raise TestSetUnlockRefused(
            "the test split is SEALED. Pass --unlock-test-set together with "
            "--unlock-reason to open it. Every access is appended to the "
            "test-set ledger and reported as an appendix (PREREGISTRATION "
            "Section 4)."
        )
    if not (reason and reason.strip()):
        raise TestSetUnlockRefused(
            "--unlock-test-set requires a non-empty --unlock-reason; the "
            "reason is what the ledger records, and an unexplained unlock is "
            "not auditable."
        )
    if mode not in LEDGER_MODE_PREFIX:
        raise TestSetUnlockRefused(f"unknown run mode {mode!r} for the ledger line")
    resolved = resolved_ledger_path(ledger_path)
    with _ledger_lock(resolved):
        prior = count_ledger_unlocks(resolved)
        if prior and not second_unlock:
            raise TestSetUnlockRefused(
                f"the ledger at {resolved} already records {prior} unlock(s) of "
                "the sealed test split. The pre-registered discipline is ONE "
                "unlock, in ONE batch (PREREGISTRATION Section 4), and the "
                "LEDGER is the latch: a different --tag, --report or process "
                "does not make this the first unlock. Pass "
                "--i-understand-this-is-a-second-unlock if a second unlock is "
                "genuinely intended; it will be ledgered as one. If these "
                "lines are MOCK REHEARSAL lines, point rehearsals at a "
                "throwaway --ledger-path instead."
            )
        if _UNLOCK_COUNT and not second_unlock:
            raise TestSetUnlockRefused(
                f"the test split has already been unlocked {_UNLOCK_COUNT} "
                "time(s) in this process. The pre-registered discipline is ONE "
                "unlock, in ONE batch. Pass "
                "--i-understand-this-is-a-second-unlock if a second unlock is "
                "genuinely intended; it will be ledgered as one."
            )
        text = reason.strip()
        if second_unlock:
            text = f"SECOND UNLOCK (explicitly authorised): {text}"
        text = f"{LEDGER_MODE_PREFIX[mode]}{text}"
        saved = os.environ.get(_UNLOCK_ENV)
        os.environ[_UNLOCK_ENV] = "1"
        try:
            scenarios = _splits.load_scenarios(
                "test", unlock_reason=text, ledger_path=resolved
            )
        finally:
            if saved is None:
                os.environ.pop(_UNLOCK_ENV, None)
            else:
                os.environ[_UNLOCK_ENV] = saved
        _UNLOCK_COUNT += 1
    yield scenarios


def resolved_ledger_path(ledger_path: Optional[Path]) -> Path:
    """Where splits.py will append. Mirrors its own default resolution."""
    return Path(ledger_path) if ledger_path else REAL_LEDGER_PATH


def last_ledger_line(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    lines = [ln for ln in path.read_text().splitlines() if ln.strip()]
    return lines[-1] if lines else None


def test_scenario_counts_by_type(
    *, splits_path: Optional[Path] = None, benchmark_path: Optional[Path] = None
) -> dict[str, int]:
    """How many test scenarios each debtor type has. Counts only, no content.

    A thin delegation to `splits.test_split_composition`, which owns the join
    and carries the audit note explaining why counting is not an access. The
    join is deliberately not performed here against a private helper of the
    sealed module: reaching into its internals is the shape of access that
    ought to be impossible to write by accident.

    The budget forecast and the real-mode spend refusals need the grid's shape
    before anything is generated, and it would be perverse to break the seal
    only to discover the run cannot be afforded.
    """
    return _splits.test_split_composition(
        splits_path=splits_path, benchmark_path=benchmark_path
    )


def forbidden_cache_ancestor(cache_dir: Path) -> Optional[Path]:
    """The tuning-cache root `cache_dir` sits in or under, if any.

    Ancestry, not basename. `results/step1_cache/nested` is inside a tuning
    cache and writing test records there would put held-out cells among
    selected-on ones just as surely as writing to the root would; the earlier
    basename check waved it through. Resolution is symlink-resolved first so
    that a symlinked path cannot dodge the check either.
    """
    resolved = Path(cache_dir).resolve()
    for candidate in (resolved, *resolved.parents):
        if candidate.name in FORBIDDEN_CACHE_ROOTS:
            return candidate
    return None


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

class ManifestError(ValueError):
    """The manifest is malformed, incomplete, or internally inconsistent."""


@dataclass(frozen=True)
class CreditorPolicy:
    label: str
    arm: str
    condition: str
    report_path: Path
    theta: tuple[float, ...]
    provenance: dict

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "arm": self.arm,
            "condition": self.condition,
            "report": str(self.report_path),
            "mode": self.provenance.get("mode"),
            "tag": self.provenance.get("tag"),
            "confirmed_score": self.provenance.get("winner_score"),
        }


@dataclass(frozen=True)
class BestResponseDebtor:
    label: str
    condition: str
    report_path: Path
    theta: tuple[float, ...]
    provenance: dict

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "condition": self.condition,
            "report": str(self.report_path),
            "mode": self.provenance.get("mode"),
            "tag": self.provenance.get("tag"),
            "br_debtor_utility": self.provenance.get("winner_score"),
            "best_responded_to": self.provenance.get("frozen_creditor_report"),
        }


@dataclass(frozen=True)
class ConditionManifest:
    condition: str
    policies: tuple[CreditorPolicy, ...]
    designated: CreditorPolicy
    frozen: FrozenCreditor
    br_debtors: tuple[BestResponseDebtor, ...]

    @property
    def bo_policies(self) -> tuple[CreditorPolicy, ...]:
        return tuple(p for p in self.policies if p.arm == "bo")


@dataclass(frozen=True)
class EvaluationManifest:
    path: Path
    conditions: dict[str, ConditionManifest]

    def to_dict(self) -> dict:
        return {
            "manifest_path": str(self.path),
            "conditions": {
                name: {
                    "policies": [p.to_dict() for p in cm.policies],
                    "designated_frozen_creditor": cm.designated.to_dict(),
                    "br_debtors": [d.to_dict() for d in cm.br_debtors],
                }
                for name, cm in self.conditions.items()
            },
        }


def _read_report(path: Path, *, what: str) -> dict:
    if not path.exists():
        raise ManifestError(f"{what}: no such report file: {path}")
    try:
        report = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise ManifestError(f"{what}: {path} is not valid JSON ({exc})") from exc
    if not isinstance(report, dict):
        raise ManifestError(f"{what}: {path} is not a report object")
    if "mode" not in report:
        raise ManifestError(
            f'{what}: {path} has no "mode" field, so real and mock cannot be '
            "told apart; refusing rather than treating an unconfirmed report "
            "as either"
        )
    return report


def _winner_theta(report: dict, path: Path, *, what: str) -> list[float]:
    confirm = report.get("confirm")
    if not isinstance(confirm, dict) or "winner_theta" not in confirm:
        raise ManifestError(
            f"{what}: {path} has no confirm.winner_theta; the test evaluation "
            "scores the CONFIRM-tier winner of a run, never a screen-tier "
            "argmax"
        )
    theta = confirm["winner_theta"]
    if not isinstance(theta, list) or not all(
        isinstance(v, (int, float)) for v in theta
    ):
        raise ManifestError(f"{what}: {path} confirm.winner_theta is not a numeric vector")
    return [float(v) for v in theta]


def _load_creditor_policy(
    entry: dict, *, condition: str, seen_labels: set[str]
) -> CreditorPolicy:
    what = f"condition {condition!r} policy entry"
    if not isinstance(entry, dict):
        raise ManifestError(f"{what}: each policy must be an object")
    for key in ("label", "arm", "report"):
        if not entry.get(key):
            raise ManifestError(f'{what}: missing required field "{key}"')
    label = str(entry["label"])
    if label in seen_labels:
        raise ManifestError(
            f"{what}: duplicate policy label {label!r}; labels index the "
            "report rows and must be unique across the whole manifest"
        )
    arm = str(entry["arm"])
    if arm not in ARMS:
        raise ManifestError(
            f"{what} {label!r}: arm {arm!r} is not one of {list(ARMS)}"
        )
    path = _resolve(entry["report"])
    report = _read_report(path, what=f"{what} {label!r}")
    theta = _winner_theta(report, path, what=f"{what} {label!r}")
    if len(theta) != N_CREDITOR_PARAMS:
        raise ManifestError(
            f"{what} {label!r}: expected a {N_CREDITOR_PARAMS}-dimensional "
            f"creditor theta, got {len(theta)}. A {N_DEBTOR_PARAMS}-vector is a "
            "best-response DEBTOR and belongs in br_debtors."
        )
    if not _creditor_in_box(theta, tol=1e-6):
        raise ManifestError(
            f"{what} {label!r}: theta escapes the design box [-4, +4]: {theta}"
        )
    # The arm label decides block B membership (BO policies only), so a
    # mislabelled arm would quietly change the grid. Cross-check it against
    # the report's own shape: the BO driver writes bo_config, the baseline
    # driver writes optimiser_config.
    has_bo = isinstance(report.get("bo_config"), dict)
    has_baseline = isinstance(report.get("optimiser_config"), dict)
    if arm == "bo" and not has_bo:
        raise ManifestError(
            f"{what} {label!r}: declared arm 'bo' but {path} carries no "
            "bo_config block, so it is not a BO run report. Block B is "
            "BO-only; a mislabelled arm silently changes the grid."
        )
    if arm != "bo" and has_bo and not has_baseline:
        raise ManifestError(
            f"{what} {label!r}: declared arm {arm!r} but {path} carries a "
            "bo_config block and no optimiser_config block, so it looks like "
            "a BO run report."
        )
    # The field is required, not merely uncontradicted: a report that never
    # recorded which condition it was tuned on could otherwise be filed under
    # either one and scored on the wrong pool.
    declared_condition = report.get("debtor_type")
    if not declared_condition:
        raise ManifestError(
            f"{what} {label!r}: {path} records no \"debtor_type\", so the "
            "condition it was tuned on cannot be confirmed. Block A evaluates "
            "each policy on its OWN condition; a report that cannot say which "
            "that is, is refused rather than filed under the manifest's word."
        )
    if declared_condition != condition:
        raise ManifestError(
            f"{what} {label!r}: the run was tuned on debtor_type "
            f"{declared_condition!r} but is listed under {condition!r}. "
            "Block A evaluates each policy on its OWN condition."
        )
    seen_labels.add(label)
    provenance = {
        "report_path": str(path),
        "tag": report.get("tag"),
        "mode": report.get("mode"),
        "run_id": report.get("run_id"),
        "rng_seed": report.get("rng_seed"),
        "condition": declared_condition,
        "negotiator_model": report.get("negotiator_model"),
        "examiner_model": report.get("examiner_model"),
        "round_cap": report.get("round_cap"),
        # Step 1 and the baseline driver write `debtor_policy_version`; the
        # Step 2 driver writes `debtor_policy_version_tag` for the same value.
        "debtor_policy_version": (
            report.get("debtor_policy_version")
            or report.get("debtor_policy_version_tag")
        ),
        "fragment_set_version": report.get("fragment_set_version"),
        "weights_version": report.get("weights_version"),
        "winner_score": (report.get("confirm") or {}).get("winner_score"),
    }
    return CreditorPolicy(
        label=label,
        arm=arm,
        condition=condition,
        report_path=path,
        theta=tuple(theta),
        provenance=provenance,
    )


def _load_br_debtor(
    entry: dict,
    *,
    condition: str,
    designated_path: Path,
    seen_labels: set[str],
) -> BestResponseDebtor:
    what = f"condition {condition!r} br_debtors entry"
    if not isinstance(entry, dict):
        raise ManifestError(f"{what}: each best-response debtor must be an object")
    for key in ("label", "report"):
        if not entry.get(key):
            raise ManifestError(f'{what}: missing required field "{key}"')
    label = str(entry["label"])
    if label in seen_labels:
        raise ManifestError(f"{what}: duplicate label {label!r}")
    path = _resolve(entry["report"])
    report = _read_report(path, what=f"{what} {label!r}")
    if report.get("step") != "step2_best_response":
        raise ManifestError(
            f'{what} {label!r}: {path} is not a Step 2 report (step='
            f"{report.get('step')!r}); block C needs the tuned DEBTOR."
        )
    theta = _winner_theta(report, path, what=f"{what} {label!r}")
    if len(theta) != N_DEBTOR_PARAMS:
        raise ManifestError(
            f"{what} {label!r}: expected a {N_DEBTOR_PARAMS}-dimensional debtor "
            f"theta, got {len(theta)}"
        )
    if not _debtor_in_box(theta, tol=1e-6):
        raise ManifestError(
            f"{what} {label!r}: theta escapes the design box [-4, +4]: {theta}"
        )
    # As for creditors: the condition must be stated, not merely not
    # contradicted. `debtor_type` is accepted as the synonym the Step 2 driver
    # writes alongside `condition`.
    declared_condition = report.get("condition") or report.get("debtor_type")
    if not declared_condition:
        raise ManifestError(
            f"{what} {label!r}: {path} records neither \"condition\" nor "
            "\"debtor_type\", so the condition it best-responded on cannot be "
            "confirmed; refusing rather than trusting the manifest's placement."
        )
    if declared_condition != condition:
        raise ManifestError(
            f"{what} {label!r}: best-responded on condition "
            f"{declared_condition!r} but is listed under {condition!r}"
        )
    frozen_block = report.get("frozen_creditor")
    if not isinstance(frozen_block, dict) or not frozen_block.get("report_path"):
        raise ManifestError(
            f"{what} {label!r}: {path} does not record which creditor it "
            "best-responded to (frozen_creditor.report_path); the paired gap "
            "cannot be attributed and is refused"
        )
    responded_to = _resolve(frozen_block["report_path"])
    if responded_to != designated_path:
        raise ManifestError(
            f"{what} {label!r}: best-responded to {responded_to}, but the "
            f"designated frozen creditor for {condition!r} is {designated_path}. "
            "The exploitability gap is only meaningful when the adversary was "
            "trained against the creditor it is measured against."
        )
    seen_labels.add(label)
    provenance = {
        "report_path": str(path),
        "tag": report.get("tag"),
        "mode": report.get("mode"),
        "run_id": report.get("run_id"),
        "rng_seed": report.get("rng_seed"),
        "condition": declared_condition,
        "warm_start": report.get("warm_start"),
        "negotiator_model": report.get("negotiator_model"),
        "examiner_model": report.get("examiner_model"),
        "round_cap": report.get("round_cap"),
        "debtor_policy_version": (
            report.get("debtor_policy_version")
            or report.get("debtor_policy_version_tag")
        ),
        "fragment_set_version": report.get("fragment_set_version"),
        "weights_version": report.get("weights_version"),
        "winner_score": (report.get("confirm") or {}).get("winner_score"),
        "frozen_creditor_report": str(responded_to),
    }
    return BestResponseDebtor(
        label=label,
        condition=condition,
        report_path=path,
        theta=tuple(theta),
        provenance=provenance,
    )


def _resolve(raw: str | Path) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = _REPO / path
    return path.resolve()


def load_manifest(path: str | Path) -> EvaluationManifest:
    """Read and fully validate the evaluation manifest.

    Everything that can be checked without test data is checked here, because
    this runs before the unlock: paths exist, reports parse, thetas are the
    right dimension and inside the design box, arms match the report shape, the
    designated creditor is a BO run and one of the listed policies, and every
    best-response debtor names that same creditor. An incomplete manifest is
    refused; there is no partial grid.
    """
    manifest_path = _resolve(path)
    if not manifest_path.exists():
        raise ManifestError(f"no such manifest: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text())
    except json.JSONDecodeError as exc:
        raise ManifestError(f"{manifest_path} is not valid JSON ({exc})") from exc
    conditions_raw = data.get("conditions")
    if not isinstance(conditions_raw, dict) or not conditions_raw:
        raise ManifestError(
            'manifest must carry a non-empty "conditions" object keyed by '
            f"condition name, one of {list(CONDITIONS)}"
        )
    unknown = sorted(set(conditions_raw) - set(CONDITIONS))
    if unknown:
        raise ManifestError(
            f"unknown condition(s) {unknown} in the manifest; the tuned "
            f"conditions are {list(CONDITIONS)} (cooperative is the optional "
            "descriptive row and takes no policies of its own)"
        )
    seen_labels: set[str] = set()
    conditions: dict[str, ConditionManifest] = {}
    for name in CONDITIONS:
        if name not in conditions_raw:
            continue
        block = conditions_raw[name]
        if not isinstance(block, dict):
            raise ManifestError(f"condition {name!r}: expected an object")
        raw_policies = block.get("policies")
        if not isinstance(raw_policies, list) or not raw_policies:
            raise ManifestError(
                f"condition {name!r}: needs a non-empty \"policies\" list "
                "(block A evaluates every tuned creditor on its own condition)"
            )
        policies = tuple(
            _load_creditor_policy(entry, condition=name, seen_labels=seen_labels)
            for entry in raw_policies
        )
        designated_raw = block.get("designated_frozen_creditor")
        if not designated_raw:
            raise ManifestError(
                f"condition {name!r}: missing \"designated_frozen_creditor\". "
                "Block C measures exploitability against ONE designated "
                "creditor per condition (2026-08-03 ruling 2); it must be "
                "named explicitly by report path, never inferred here."
            )
        designated_path = _resolve(designated_raw)
        matches = [p for p in policies if p.report_path == designated_path]
        if not matches:
            raise ManifestError(
                f"condition {name!r}: the designated frozen creditor "
                f"{designated_path} is not among that condition's policies. It "
                "must be, because block C's vs-FIXED row IS a block A cell; "
                "listing a creditor outside block A would pay for those cells "
                "twice and break the paired comparison."
            )
        designated = matches[0]
        if designated.arm != "bo":
            raise ManifestError(
                f"condition {name!r}: the designated frozen creditor is arm "
                f"{designated.arm!r}. DESIGN designates the BO median run "
                "(2026-08-03 ruling 2), never a baseline arm."
            )
        try:
            frozen = load_frozen_creditor(designated_path)
        except (FileNotFoundError, ValueError) as exc:
            raise ManifestError(
                f"condition {name!r}: designated frozen creditor rejected: {exc}"
            ) from exc
        raw_debtors = block.get("br_debtors")
        if not isinstance(raw_debtors, list) or not raw_debtors:
            raise ManifestError(
                f"condition {name!r}: needs a non-empty \"br_debtors\" list; "
                "block C is the primary RQ4 metric and there is no test "
                "evaluation without it"
            )
        br_debtors = tuple(
            _load_br_debtor(
                entry,
                condition=name,
                designated_path=designated_path,
                seen_labels=seen_labels,
            )
            for entry in raw_debtors
        )
        conditions[name] = ConditionManifest(
            condition=name,
            policies=policies,
            designated=designated,
            frozen=frozen,
            br_debtors=br_debtors,
        )
    if not conditions:
        raise ManifestError("manifest lists no known condition")
    return EvaluationManifest(path=manifest_path, conditions=conditions)


def mock_mode_policies(manifest: EvaluationManifest) -> list[str]:
    """Labels whose source report was produced in mock mode."""
    bad: list[str] = []
    for cm in manifest.conditions.values():
        for p in cm.policies:
            if p.provenance.get("mode") != "real":
                bad.append(f"{p.label} ({p.provenance.get('mode')!r})")
        for d in cm.br_debtors:
            if d.provenance.get("mode") != "real":
                bad.append(f"{d.label} ({d.provenance.get('mode')!r})")
    return bad


def robustness_common_adversaries(
    manifest: EvaluationManifest,
) -> dict[str, BestResponseDebtor]:
    """The A1.3 common adversaries, one per condition, or a refusal by name.

    A1.3 fixes the yardstick as `br_s1` for staller and `br_d1` for
    distressed, before any Phase B result was seen. The labels are looked up,
    never inferred: a manifest missing either label, or missing either
    condition, is refused by name rather than silently narrowed, because a
    matrix built against a substitute adversary would not be the registered
    experiment.
    """
    missing_conditions = sorted(
        set(COMMON_ADVERSARY_LABELS) - set(manifest.conditions)
    )
    if missing_conditions:
        raise ManifestError(
            "robustness matrix (A1.3): the manifest lacks condition(s) "
            f"{missing_conditions}. The matrix pits every tuned BO creditor "
            "against BOTH conditions' common adversaries, so both conditions "
            "must be present."
        )
    adversaries: dict[str, BestResponseDebtor] = {}
    for condition, label in COMMON_ADVERSARY_LABELS.items():
        cm = manifest.conditions[condition]
        matches = [d for d in cm.br_debtors if d.label == label]
        if not matches:
            raise ManifestError(
                f"robustness matrix (A1.3): condition {condition!r} has no "
                f"best-response debtor labelled {label!r} (found "
                f"{[d.label for d in cm.br_debtors]}). A1.3 FIXES the common "
                "adversary as the strongest best-responding debtor per "
                "condition, committed before any Phase B result; it may not "
                "be substituted, so the run is refused rather than narrowed."
            )
        adversaries[condition] = matches[0]
    return adversaries


def load_coop_cross_policies(
    paths: Sequence[str | Path],
) -> tuple[CreditorPolicy, ...]:
    """The section 3.3 cooperative-tuned policies, fully validated.

    Each path is a cooperative-tuned Step 1 run report; the confirmed winner
    is read through the same machinery as every manifest creditor
    (`_load_creditor_policy`, hence `_read_report` and `_winner_theta`): the
    report must parse, record a mode, carry a bo_config block, declare
    debtor_type "cooperative" (any other condition is refused), and its
    confirm winner must be a 14-vector inside the design box.

    Labels are coop_<rng_seed>, deterministic from report content and never
    from argument order; the returned tuple is sorted by label and a duplicate
    rng seed is refused rather than disambiguated.
    """
    if not paths:
        raise ManifestError(
            "--include-coop-cross requires at least one --coop-cross-report"
        )
    seen_labels: set[str] = set()
    policies: list[CreditorPolicy] = []
    for raw in paths:
        path = _resolve(raw)
        report = _read_report(path, what="cooperative cross-evaluation report")
        rng_seed = report.get("rng_seed")
        if rng_seed is None:
            raise ManifestError(
                f"cooperative cross-evaluation report {path} records no "
                '"rng_seed", so its row cannot carry the deterministic '
                "coop_<rng_seed> label; refusing rather than labelling by "
                "argument order"
            )
        label = f"coop_{rng_seed}"
        if label in seen_labels:
            raise ManifestError(
                f"two --coop-cross-report files share rng_seed {rng_seed}, so "
                f"their rows would collide on the label {label!r}; the same "
                "run listed twice adds no information and a genuinely "
                "different run must carry a different seed"
            )
        # The manifest loader's own machinery: condition "cooperative" makes
        # the debtor_type check the required refusal, and arm "bo" makes the
        # bo_config shape check fire for a baseline-shaped report.
        policies.append(
            _load_creditor_policy(
                {"label": label, "arm": "bo", "report": str(path)},
                condition=COOPERATIVE,
                seen_labels=seen_labels,
            )
        )
    return tuple(sorted(policies, key=lambda p: p.label))


def baseline_cells_cached(
    *,
    cache: NegotiationCache,
    frozen: FrozenCreditor,
    orch_config_base: OrchestrationConfig,
    examiner_model_id: str,
    is_mock: bool,
    cells: Sequence[tuple[str, int]],
) -> bool:
    """Whether every (creditor vs fixed-debtor-v2) baseline cell is cached.

    The block R paired fall is only reported where the baseline cells already
    exist in this run's cache, blocks A and B having written them in this
    invocation or an earlier one sharing the cache directory. This probe decides
    that without generating anything: the cache key is built by the identical
    `br_candidate_setup` construction the evaluator uses, so a hit here is a hit
    there, and a miss drops the pair (`paired: false`) rather than paying for it
    outside the plan.
    """
    setup = br_candidate_setup(
        debtor_theta=fixed_debtor_v2_theta(),
        frozen_creditor=frozen,
        orch_config_base=orch_config_base,
        examiner_model_id=examiner_model_id,
        is_mock=is_mock,
    )
    return all(
        cache.exists(setup.config_hash, setup.policy_hash, scenario_id, seed)
        for scenario_id, seed in cells
    )


#: Provenance fields every run report is expected to record, and which must
#: match this run's environment exactly. `fragment_set_version` is checked too
#: but is handled separately: no driver writes it (see
#: `environment_cross_check`).
CROSS_CHECKED_FIELDS: tuple[str, ...] = (
    "negotiator_model",
    "round_cap",
    "debtor_policy_version",
    "weights_version",
)


def environment_cross_check(
    manifest: EvaluationManifest,
    *,
    negotiator_model: str,
    round_cap: int,
    fragment_set_version: str,
    debtor_policy_version: str,
    weights_version: str,
    allow_mock_negotiator: bool = False,
    extra_entries: Sequence[tuple[str, str, dict]] = (),
) -> tuple[list[str], list[str]]:
    """Compare every manifest report's environment against this run's.

    `extra_entries` are additional (name, report_path, provenance) triples
    checked under exactly the same rules: the section 3.3 cooperative
    cross-evaluation reports are not manifest entries but their policies are
    scored in this run's environment all the same, so the same silent-failure
    argument applies to them. Absent (the default), behaviour is unchanged.

    Returns (problems, unverifiable). A non-empty `problems` list must refuse
    the run before the unlock: a tuned policy scored in a different environment
    from the one it was tuned in is not an evaluation of that policy, and the
    failure is silent, since every cell still runs and every number still looks
    like a number. The four fields in CROSS_CHECKED_FIELDS must be recorded as
    well as equal, because an absent field is an unchecked field.

    `fragment_set_version` is the exception, and the reason is recorded rather
    than hidden: none of the three tuning drivers writes it into its report, so
    it cannot be compared against anything and is returned as unverifiable. It
    is not unprotected: this runner's orchestration base is built from the BO
    driver's own `_orch_base` by import, so the fragment set is the tuning
    run's value by construction and could only differ if the driver itself had
    been edited between the tuning runs and this one.

    `allow_mock_negotiator` exists for mock rehearsals against mock-mode source
    reports, whose recorded negotiator model is the string "mock". It is never
    passed in real mode.
    """
    expected = {
        "negotiator_model": negotiator_model,
        "round_cap": round_cap,
        "debtor_policy_version": debtor_policy_version,
        "weights_version": weights_version,
    }
    problems: list[str] = []
    unverifiable: list[str] = []
    entries: list[tuple[str, str, dict]] = []
    for cond, cm in manifest.conditions.items():
        for p in cm.policies:
            entries.append((f"{cond}/{p.label}", str(p.report_path), p.provenance))
        for d in cm.br_debtors:
            entries.append((f"{cond}/{d.label}", str(d.report_path), d.provenance))
    entries.extend(extra_entries)
    for name, report_path, provenance in entries:
        for field, want in expected.items():
            got = provenance.get(field)
            if got is None:
                problems.append(
                    f"{name}: {report_path} records no {field!r}; the run "
                    "environment cannot be confirmed against it"
                )
                continue
            if field == "negotiator_model" and allow_mock_negotiator and got == "mock":
                unverifiable.append(
                    f"{name}: negotiator_model is 'mock' (a mock-mode source "
                    "report); accepted in a mock rehearsal only"
                )
                continue
            if got != want:
                problems.append(
                    f"{name}: {field} is {got!r} in {report_path} but this run "
                    f"uses {want!r}"
                )
        recorded_fragment = provenance.get("fragment_set_version")
        if recorded_fragment is None:
            unverifiable.append(
                f"{name}: fragment_set_version is not recorded in {report_path} "
                f"(no tuning driver writes it); this run uses "
                f"{fragment_set_version!r}, taken from the BO driver's own "
                "orchestration base by import"
            )
        elif recorded_fragment != fragment_set_version:
            problems.append(
                f"{name}: fragment_set_version is {recorded_fragment!r} in "
                f"{report_path} but this run uses {fragment_set_version!r}"
            )
    return problems, unverifiable


# ---------------------------------------------------------------------------
# Budget arithmetic (pure; CLI-overridable sizes)
# ---------------------------------------------------------------------------

def grid_cells(
    *,
    policies_by_condition: dict[str, int],
    bo_policies_by_condition: dict[str, int],
    br_debtors_by_condition: dict[str, int],
    scenarios_by_condition: dict[str, int],
    blocks: Sequence[str] = BLOCKS,
    include_cooperative_row: bool = False,
    cooperative_scenarios: int = 0,
    ablation_policies: int = N_ABLATION_POLICIES,
    include_frontier: bool = False,
    frontier_policies: int = N_FRONTIER_POLICIES,
    include_robustness: bool = False,
    include_coop_cross: bool = False,
    coop_cross_policies: int = 0,
) -> dict[str, dict[str, int]]:
    """Cells (policy rows x scenarios) per block and condition, before seeds.

    Block A: every tuned creditor on its own condition.
    Block B: the BO policies of the other condition, on this one.
    Block C: the best-response debtors of this condition. The vs-fixed row is
             deliberately not counted: it is a block A cell under an identical
             (config_hash, policy_hash, scenario, seed), so the cache serves it
             and the paired gap costs nothing extra. Counting it would
             over-forecast by one row per condition.
    Block D: the RQ3 ablation, `ablation_policies` fixed untuned policies on
             every condition's test scenarios. Nothing here is shared with
             blocks A to C: COOP and ESC are hand-set policies that no run
             produced, so every cell is new.
    Optional cooperative row: every BO policy from both conditions, on the
             cooperative test scenarios; descriptive only.
    Block F (opt-in): `frontier_policies` fixed untuned frontier creditors on
             all three conditions' scenarios, cooperative included. Every cell
             is new, hand-set policies sharing no cell with a tuned one.
    Block R (opt-in): every BO creditor from both conditions against that
             condition's common adversary. Counted gross, deliberately: the
             designated creditor's own-condition cells duplicate block C
             cells, so when C runs first (same invocation or same cache
             directory) they are cache hits at execution. The pre-flight
             gross figure is therefore conservative by exactly those cells,
             and the net forecast (gross minus `cached_cell_credit`) recovers
             the truth whenever the cache already holds them.
    Coop cross (opt-in): `coop_cross_policies` cooperative-tuned Step 1
             winners on all three conditions' scenarios, cooperative
             included, the block F shape (section 3.3). Every cell is new: a
             cooperative-tuned winner shares no cell with any manifest policy
             unless the thetas are numerically identical.
    """
    conditions = [c for c in CONDITIONS if c in scenarios_by_condition]
    cells: dict[str, dict[str, int]] = {}
    if "A" in blocks:
        cells["A"] = {
            c: policies_by_condition.get(c, 0) * scenarios_by_condition[c]
            for c in conditions
        }
    if "B" in blocks:
        cells["B"] = {}
        for c in conditions:
            others = sum(
                bo_policies_by_condition.get(o, 0) for o in conditions if o != c
            )
            cells["B"][c] = others * scenarios_by_condition[c]
    if "C" in blocks:
        cells["C"] = {
            c: br_debtors_by_condition.get(c, 0) * scenarios_by_condition[c]
            for c in conditions
        }
    if "D" in blocks:
        cells["D"] = {
            c: ablation_policies * scenarios_by_condition[c] for c in conditions
        }
    if include_frontier:
        cells["frontier"] = {
            c: frontier_policies * scenarios_by_condition[c] for c in conditions
        }
        cells["frontier"][COOPERATIVE] = frontier_policies * cooperative_scenarios
    if include_robustness:
        total_bo = sum(bo_policies_by_condition.get(c, 0) for c in conditions)
        cells["robustness"] = {
            c: total_bo * scenarios_by_condition[c] for c in conditions
        }
    if include_coop_cross:
        cells["cooperative_cross"] = {
            c: coop_cross_policies * scenarios_by_condition[c]
            for c in conditions
        }
        cells["cooperative_cross"][COOPERATIVE] = (
            coop_cross_policies * cooperative_scenarios
        )
    if include_cooperative_row:
        total_bo = sum(bo_policies_by_condition.get(c, 0) for c in conditions)
        cells["optional_cooperative"] = {
            COOPERATIVE: total_bo * cooperative_scenarios
        }
    return cells


def budget_forecast(
    cells: dict[str, dict[str, int]],
    *,
    seeds_by_condition: dict[str, int],
    unit_cost_usd: float = UNIT_COST_FORECAST_USD,
    seed_overrides_by_block: Optional[dict[str, int]] = None,
) -> dict:
    """Negotiations and USD for a cell grid, at per-condition seed counts.

    Seeds are per condition so the distressed seed top-up (the optional row
    priced in the costed grid) is arithmetic, not a special case: raising
    `seeds_by_condition["distressed"]` adds exactly (extra seeds) x (every
    distressed cell in every block).

    `seed_overrides_by_block` pins a whole block to one seed count regardless
    of condition. The Phase B blocks F and R run at the base --seeds block on
    every condition by decision, so their negotiations must not inherit a
    per-condition top-up the blocks do not run; every other block is untouched.
    """
    per_block: dict[str, dict[str, Any]] = {}
    total_cells = 0
    total_negotiations = 0
    for block, by_condition in cells.items():
        override = (seed_overrides_by_block or {}).get(block)
        block_cells = sum(by_condition.values())
        block_negotiations = sum(
            n * (override if override is not None else seeds_by_condition.get(cond, 1))
            for cond, n in by_condition.items()
        )
        per_block[block] = {
            "cells_by_condition": dict(by_condition),
            "cells": block_cells,
            "negotiations": block_negotiations,
        }
        total_cells += block_cells
        total_negotiations += block_negotiations
    out = {
        "per_block": per_block,
        "total_cells": total_cells,
        "total_negotiations": total_negotiations,
        "seeds_by_condition": dict(seeds_by_condition),
        "unit_cost_usd": unit_cost_usd,
        "forecast_cost_usd": round(total_negotiations * unit_cost_usd, 2),
    }
    if seed_overrides_by_block:
        out["seed_overrides_by_block"] = dict(seed_overrides_by_block)
    return out


def cached_cell_credit(cache_dir: Path, seeds: set[int]) -> int:
    """Count cached records the planned grid re-uses rather than pays for.

    The cache guarantee (invariant 5: every negotiation cached, never paid
    twice) makes the run's true marginal cost knowable before the unlock: a
    cell whose record file already exists costs nothing. The spend gates
    therefore compare the caps against the net forecast (planned negotiations
    minus this credit) rather than the gross one; gating on gross made every
    crash-resume of a part-complete run refuse once accrued spend pushed the
    remaining headroom below the gross figure, even though the resume's real
    marginal cost was a fraction of it (observed 2026-08-17 to 2026-08-19:
    257 refused resumes of the rulings A and B top-up). Counting record files
    reads nothing but the run's own cache directory, so the seal on the test
    split is untouched, and the hard per-call cap enforcement in CostLogger
    is unchanged either way.
    """
    if not cache_dir.is_dir():
        return 0
    credit = 0
    for record in cache_dir.glob("*/*/*_seed*.json"):
        try:
            seed = int(record.stem.rsplit("_seed", 1)[1])
        except (IndexError, ValueError):
            continue
        if seed in seeds:
            credit += 1
    return credit


# ---------------------------------------------------------------------------
# Cell plans
# ---------------------------------------------------------------------------

def block_plan(
    *, block: str, condition: str, scenario_ids: Sequence[str], seeds: Sequence[int]
) -> TierPlan:
    """A flat TierPlan over the test cells of one (block, condition).

    There are no fidelity tiers at test time: the whole pool is evaluated, so
    screen and confirm are the same cell set and every call uses the confirm
    tier. The `debtor_type` field is used as the evaluation id label rather
    than as a type: it is what `objective._negotiation_id` interpolates, so
    every cost-ledger line for this run names its block, e.g.
    `bo-testA-staller-<policy8>-<scenario>-seed1`. It never reaches the cache
    key, so a cell shared between blocks A and C is still one cached record.
    """
    ids = tuple(sorted(scenario_ids))
    if not ids:
        raise ValueError(f"block {block} {condition}: no test scenarios")
    seed_block = tuple(seeds)
    if not seed_block:
        raise ValueError(f"block {block} {condition}: no seeds")
    return TierPlan(
        debtor_type=f"test{block}-{condition}",
        screen_scenario_ids=ids,
        confirm_scenario_ids=ids,
        screen_seeds=seed_block,
        confirm_seeds=seed_block,
    )


# ---------------------------------------------------------------------------
# Exploitability
# ---------------------------------------------------------------------------

def paired_gap(fixed_row: Any, br_row: Any) -> dict:
    """The exploitability gap between two block C rows, paired cell by cell.

    PREREGISTRATION Section 3 makes the creditor-side fall the primary metric:
    "the paired fall in creditor reward when the frozen tuned creditor faces
    its own best-responding debtor instead of the fixed opponent". The
    debtor-side gain (delta_d, the Step 2 objective) comes free from the same
    records and is reported beside it.

    Pairing is over the intersection of the two rows' surviving cells. Both rows
    run the same (scenario, seed) schedule, but a protocol violation is excluded
    per row, so the surviving sets can differ by a cell or two, and differencing
    means over unequal cell sets would change the estimator. Dropped cells are
    counted and reported, never hidden.

    No IQM and no bootstrap here: those are analysis-stage operations over the
    persisted records (PREREGISTRATION Section 3), not this runner's job.

    This function returns one replicate's gap. How the per-condition headline is
    estimated from the several best-response replicates remains an OPEN QUESTION
    for the design layer, and this runner does not decide it: the maximum is the
    tightest lower bound but is optimistically biased by the winner's-curse
    argument that chose the median creditor in ruling 2, while the median is the
    conservative reading. The caller therefore reports both, plus every
    replicate, labelled by what they literally are, and nominates no headline.
    """
    fixed_ids = [tuple(cid) for cid in fixed_row.per_cell_ids]
    br_ids = [tuple(cid) for cid in br_row.per_cell_ids]
    fixed_creditor = dict(zip(fixed_ids, fixed_row.per_cell_creditor_rewards))
    fixed_debtor = dict(zip(fixed_ids, fixed_row.per_cell_debtor_utilities))
    br_creditor = dict(zip(br_ids, br_row.per_cell_creditor_rewards))
    br_debtor = dict(zip(br_ids, br_row.per_cell_debtor_utilities))
    shared = [cid for cid in br_ids if cid in fixed_creditor]
    if not shared:
        raise RuntimeError(
            "paired_gap: the vs-fixed and vs-best-response rows share no "
            "surviving cell; the gap cannot be paired"
        )
    creditor_diffs = [fixed_creditor[c] - br_creditor[c] for c in shared]
    debtor_diffs = [br_debtor[c] - fixed_debtor[c] for c in shared]
    n = len(shared)
    return {
        "creditor_gap": sum(creditor_diffs) / n,
        "debtor_gain_delta_d": sum(debtor_diffs) / n,
        "mean_creditor_vs_fixed": sum(fixed_creditor[c] for c in shared) / n,
        "mean_creditor_vs_br": sum(br_creditor[c] for c in shared) / n,
        "mean_debtor_vs_fixed": sum(fixed_debtor[c] for c in shared) / n,
        "mean_debtor_vs_br": sum(br_debtor[c] for c in shared) / n,
        "n_paired_cells": n,
        "n_dropped_fixed_only": len([c for c in fixed_ids if c not in br_creditor]),
        "n_dropped_br_only": len([c for c in br_ids if c not in fixed_creditor]),
        "paired_cell_ids": [[c[0], c[1]] for c in shared],
    }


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
    p.add_argument("--manifest", required=True, help="evaluation manifest JSON")
    p.add_argument(
        "--allow-mock-policies",
        action="store_true",
        help="permit MOCK-mode source reports in a REAL evaluation",
    )

    # The seal.
    p.add_argument(
        "--unlock-test-set",
        action="store_true",
        help="open the sealed 50-scenario test split (ledgered)",
    )
    p.add_argument(
        "--unlock-reason",
        default=None,
        help="required with --unlock-test-set; recorded verbatim in the ledger",
    )
    p.add_argument(
        "--i-understand-this-is-a-second-unlock",
        dest="second_unlock",
        action="store_true",
        help=(
            "required to unlock again once a completed report exists; the "
            "ledger records both unlocks"
        ),
    )
    p.add_argument(
        "--ledger-path",
        default=None,
        help=(
            "MOCK ONLY: redirect the unlock ledger for a rehearsal. Refused "
            f"with --real, where the appendix is {REAL_LEDGER_PATH}"
        ),
    )
    p.add_argument(
        "--i-understand-this-splits-the-unlock",
        dest="split_unlock",
        action="store_true",
        help=(
            "required to run a --blocks SUBSET in real mode; the missing "
            "blocks can then only be completed by a second unlock"
        ),
    )

    # The four parameterised decisions.
    p.add_argument(
        "--seeds",
        default=",".join(str(s) for s in DEFAULT_TEST_SEEDS),
        help=(
            "evaluation seeds per cell; default 1,2 because the 2026-08-03 "
            "DESIGN ANSWER ruling 1 RULES S=2 as the planned figure"
        ),
    )
    p.add_argument(
        "--seeds-distressed",
        default=None,
        help="optional distressed seed top-up; default: same as --seeds",
    )
    p.add_argument(
        "--seeds-cooperative",
        default=None,
        help=(
            "optional seed block for the descriptive cooperative row; default: "
            "same as --seeds. The 2026-08-16 DESIGN ANSWER ruling B authorises "
            "the row at S=2, so a grid running at S=3 pins this to 1,2"
        ),
    )
    p.add_argument(
        "--reasoning-mode",
        default="off",
        choices=["off", "on"],
        help=(
            "tuning ran at 'off' and DESIGN ruled test evaluation at 'off' too "
            "(deviation D3, DEVIATIONS.md); part of config_hash, so 'on' is a "
            "fresh cache namespace"
        ),
    )
    p.add_argument(
        "--include-cooperative-row",
        action="store_true",
        help="optional descriptive row: BO policies on cooperative test scenarios",
    )
    p.add_argument(
        "--include-frontier",
        action="store_true",
        help=(
            "PHASE B block F: the three pre-committed fixed-policy frontier "
            "creditors (F10/F20/F30, src/negotiation/frontier_policies.py) vs "
            "the fixed debtor on all three conditions, at the base --seeds "
            "block (PREREGISTRATION_PHASE_B.md 3.1, A4.3)"
        ),
    )
    p.add_argument(
        "--include-robustness",
        action="store_true",
        help=(
            "PHASE B block R: the robustness transfer matrix, every tuned BO "
            "creditor vs the fixed common adversary of each condition (br_s1 "
            "staller, br_d1 distressed) on that condition's scenarios, at the "
            "base --seeds block (PREREGISTRATION_PHASE_B.md A1.3, A3.5, A4.5)"
        ),
    )
    p.add_argument(
        "--include-coop-cross",
        action="store_true",
        help=(
            "PHASE B section 3.3 cross-evaluation: each --coop-cross-report's "
            "confirmed winner vs the fixed debtor on all three conditions, at "
            "the base --seeds block (PREREGISTRATION_PHASE_B.md section 3.3; "
            "the straddle quantity of section 5 and Amendment 5 is stored, "
            "never adjudicated here)"
        ),
    )
    p.add_argument(
        "--coop-cross-report",
        action="append",
        default=None,
        metavar="PATH",
        help=(
            "a cooperative-tuned Step 1 run report (repeatable); requires "
            "--include-coop-cross. The report must record debtor_type "
            "cooperative; rows are labelled coop_<rng_seed>"
        ),
    )
    p.add_argument(
        "--blocks",
        default=",".join(BLOCKS),
        help=(
            "which blocks to run; default A,B,C,D (D is the RQ3 ablation, "
            "which ruling 4 places inside this unlock)"
        ),
    )

    # Sizing (smoke tests only).
    p.add_argument(
        "--max-scenarios-per-condition",
        type=int,
        default=None,
        help="truncate each condition's test pool; MOCK ONLY, refused with --real",
    )

    # Batch execution.
    p.add_argument("--max-concurrent", type=int, default=None)
    p.add_argument("--poll-interval", type=float, default=30.0)
    p.add_argument("--max-item-retries", type=int, default=2)
    p.add_argument("--model", default=NEGOTIATOR_MODEL)

    # Budget.
    p.add_argument("--run-cap", type=float, default=DEFAULT_RUN_CAP_USD)
    p.add_argument(
        "--phase-a-cap",
        type=float,
        default=None,
        help="default: PHASE_A_BUDGET_CAP env or 500 USD",
    )
    p.add_argument("--unit-cost", type=float, default=UNIT_COST_FORECAST_USD)

    # Paths.
    p.add_argument("--weights", default=None)
    p.add_argument("--out-dir", default="results")
    p.add_argument("--tag", default=None, help="default test_eval_<mode>")
    p.add_argument(
        "--cache-dir",
        default=None,
        help=f"default <out-dir>/{DEFAULT_CACHE_DIRNAME}; never a tuning cache",
    )
    p.add_argument("--report", default=None, help="default <out-dir>/<tag>_report.json")

    # Examiner (real mode only).
    p.add_argument("--vertex-project", default=None)
    p.add_argument("--vertex-location", default=None)
    p.add_argument("--examiner-ledger", default=None)
    return p


def _seeds(raw: str) -> tuple[int, ...]:
    return tuple(int(s) for s in raw.split(",") if s.strip())


def examiner_full_mode_symbol() -> Optional[str]:
    """The name of a full evidence-quoting examiner, if one exists yet."""
    from negotiation import examiner as examiner_mod

    for name in _EXAMINER_FULL_MODE_SYMBOLS:
        if hasattr(examiner_mod, name):
            return name
    return None


# ---------------------------------------------------------------------------
# Run bookkeeping
# ---------------------------------------------------------------------------

class _RunStats:
    """Cells, cache hits and violations across the whole evaluation.

    The run-level 2 percent protocol-violation alarm is the other drivers'
    alarm, applied to the whole test evaluation rather than per block: a run
    degrading in block C is just as invalid as one degrading in block A.
    """

    def __init__(self) -> None:
        self.rows = 0
        self.cells = 0
        self.cache_hits = 0
        self.violations = 0

    def absorb(self, results: Sequence[Any]) -> Sequence[Any]:
        self.rows += len(results)
        self.cells += sum(r.cells_evaluated for r in results)
        self.cache_hits += sum(r.cache_hits for r in results)
        self.violations += sum(len(r.excluded_violation_ids) for r in results)
        rate = self.violations / self.cells if self.cells else 0.0
        # Binomial lower-bound alarm (deviation D6, 2026-08-04). This was the
        # first of the four call sites to move off the raw 2 percent rule: a
        # small-sample trip here would halt the single unlock mid-batch, and
        # this run cannot be restarted without a second ledgered unlock.
        if _BO.violation_alarm_should_trip(self.violations, self.cells):
            raise RuntimeError(
                f"run-level protocol-violation alarm: {self.violations} of "
                f"{self.cells} cells ({rate:.1%}) exceed the 2 percent "
                "threshold; halting the test evaluation for investigation"
            )
        return results

    def to_dict(self) -> dict:
        return {
            "rows_scored": self.rows,
            "cells_requested": self.cells,
            "cache_hits": self.cache_hits,
            "cache_hit_fraction": (
                round(self.cache_hits / self.cells, 4) if self.cells else 0.0
            ),
            "new_cells": self.cells - self.cache_hits,
            "protocol_violations_excluded": self.violations,
            "protocol_violation_rate": (
                round(self.violations / self.cells, 4) if self.cells else 0.0
            ),
        }


def _creditor_row(policy: CreditorPolicy, result: Any) -> dict:
    return {
        **policy.to_dict(),
        "mean_creditor_reward": result.mean_creditor_reward,
        "n_cells": result.cells_evaluated,
        "cache_hits": result.cache_hits,
        "new_cells": result.cells_evaluated - result.cache_hits,
        "n_violations_excluded": len(result.excluded_violation_ids),
        "policy_hash": result.policy_hash[:12],
        "config_hash": result.config_hash[:12],
        "per_cell_ids": [[sid, seed] for sid, seed in result.per_cell_ids],
        "per_cell_creditor_rewards": list(result.per_cell_rewards),
    }


def _ablation_row(label: str, result: Any) -> dict:
    """One block D row: a fixed, untuned policy against the fixed debtor.

    Deliberately not `_creditor_row`: an ablation policy has no run report, no
    arm and no confirmed score, and giving it those fields would let an
    analysis mistake it for a tuned policy.
    """
    return {
        "label": label,
        "kind": "fixed_untuned_ablation",
        "source": "scripts/run_differential_probe.py POLICIES",
        "mean_creditor_reward": result.mean_creditor_reward,
        "n_cells": result.cells_evaluated,
        "cache_hits": result.cache_hits,
        "new_cells": result.cells_evaluated - result.cache_hits,
        "n_violations_excluded": len(result.excluded_violation_ids),
        "policy_hash": result.policy_hash[:12],
        "config_hash": result.config_hash[:12],
        "per_cell_ids": [[sid, seed] for sid, seed in result.per_cell_ids],
        "per_cell_creditor_rewards": list(result.per_cell_rewards),
    }


def _frontier_row(label: str, result: Any) -> dict:
    """One block F row: a fixed, untuned frontier policy against the fixed debtor.

    In the style of `_ablation_row`, and for the same reason not
    `_creditor_row`: a frontier policy has no run report, no arm and no
    confirmed score, and giving it those fields would let an analysis mistake
    it for a tuned policy.
    """
    return {
        "label": label,
        "kind": "fixed_untuned_frontier",
        "source": "src/negotiation/frontier_policies.py",
        "mean_creditor_reward": result.mean_creditor_reward,
        "n_cells": result.cells_evaluated,
        "cache_hits": result.cache_hits,
        "new_cells": result.cells_evaluated - result.cache_hits,
        "n_violations_excluded": len(result.excluded_violation_ids),
        "policy_hash": result.policy_hash[:12],
        "config_hash": result.config_hash[:12],
        "per_cell_ids": [[sid, seed] for sid, seed in result.per_cell_ids],
        "per_cell_creditor_rewards": list(result.per_cell_rewards),
    }


def _coop_cross_row(policy: CreditorPolicy, result: Any) -> dict:
    """One section 3.3 row: a cooperative-tuned creditor against the fixed debtor.

    The block F row style, but kind "cooperative_tuned_cross" with the source
    report path and rng seed recorded: unlike a frontier policy this one has a
    run report, and the A5.2 rule needs to know which replicate each row came
    from.
    """
    return {
        "label": policy.label,
        "kind": "cooperative_tuned_cross",
        "source_report": str(policy.report_path),
        "source_tag": policy.provenance.get("tag"),
        "rng_seed": policy.provenance.get("rng_seed"),
        "tuned_condition": COOPERATIVE,
        "confirmed_score": policy.provenance.get("winner_score"),
        "mean_creditor_reward": result.mean_creditor_reward,
        "n_cells": result.cells_evaluated,
        "cache_hits": result.cache_hits,
        "new_cells": result.cells_evaluated - result.cache_hits,
        "n_violations_excluded": len(result.excluded_violation_ids),
        "policy_hash": result.policy_hash[:12],
        "config_hash": result.config_hash[:12],
        "per_cell_ids": [[sid, seed] for sid, seed in result.per_cell_ids],
        "per_cell_creditor_rewards": list(result.per_cell_rewards),
    }


def _debtor_row(label: str, kind: str, result: Any) -> dict:
    return {
        "label": label,
        "kind": kind,
        "mean_creditor_reward": result.mean_creditor_reward,
        "mean_debtor_utility": result.mean_debtor_utility,
        "n_cells": result.cells_evaluated,
        "cache_hits": result.cache_hits,
        "new_cells": result.cells_evaluated - result.cache_hits,
        "n_violations_excluded": len(result.excluded_violation_ids),
        "policy_hash": result.policy_hash[:12],
        "config_hash": result.config_hash[:12],
        "per_cell_ids": [[sid, seed] for sid, seed in result.per_cell_ids],
        "per_cell_creditor_rewards": list(result.per_cell_creditor_rewards),
        "per_cell_debtor_utilities": list(result.per_cell_debtor_utilities),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv(_REPO / ".env")

    mode = "mock" if args.mock else "real"
    if not args.mock and args.ledger_path:
        print(
            "REFUSED: --ledger-path is a MOCK rehearsal control. The real "
            "unlock is recorded in the pre-registered appendix and nowhere "
            f"else ({REAL_LEDGER_PATH}; PREREGISTRATION Section 4: every "
            "access is recorded in a ledger reported as an appendix). "
            "Redirecting it would produce a real unlock that the appendix "
            "never mentions, and would defeat the single-unlock latch, which "
            "counts the lines at the resolved path."
        )
        return 2
    if args.tag is None:
        args.tag = f"test_eval_{mode}"
    if args.mock and not args.ledger_path:
        # A mock rehearsal must NEVER default onto the pre-registered appendix:
        # a rehearsal line there would make the genuine first real evaluation
        # count as a second unlock and mislabel it permanently. Mock defaults to
        # a run-scoped rehearsal ledger; only --real touches the appendix.
        args.ledger_path = str(Path(args.out_dir) / f"{args.tag}_mock_rehearsal_ledger.md")
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = _REPO / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    report_path = (
        Path(args.report) if args.report else out_dir / f"{args.tag}_report.json"
    )
    if not report_path.is_absolute():
        report_path = _REPO / report_path
    cache_dir = (
        Path(args.cache_dir) if args.cache_dir else out_dir / DEFAULT_CACHE_DIRNAME
    )
    if not cache_dir.is_absolute():
        cache_dir = _REPO / cache_dir
    tuning_root = forbidden_cache_ancestor(cache_dir)
    if tuning_root is not None:
        print(
            f"REFUSED: --cache-dir {cache_dir} is inside the TUNING cache "
            f"{tuning_root}. Test records live in their own cache so no "
            "analysis can confuse a selected-on cell with a held-out one, and "
            "so the test cache can be archived as its own artefact. Use "
            f"<out-dir>/{DEFAULT_CACHE_DIRNAME}."
        )
        return 2

    blocks = tuple(b.strip().upper() for b in args.blocks.split(",") if b.strip())
    unknown_blocks = [b for b in blocks if b not in BLOCKS]
    if unknown_blocks or not blocks:
        print(f"REFUSED: --blocks {args.blocks!r} must be a subset of {list(BLOCKS)}")
        return 2
    missing_blocks = [b for b in BLOCKS if b not in blocks]
    if missing_blocks and not args.mock and not args.split_unlock:
        print(
            f"REFUSED: --blocks {args.blocks!r} omits {missing_blocks} in REAL "
            "mode. The pre-registered discipline is ONE unlock covering the "
            "whole grid, block D (the RQ3 ablation) included per the "
            "2026-08-03 DESIGN ANSWER ruling 4. Running a subset means the "
            "rest can only ever be completed by a SECOND unlock. If that is "
            "genuinely intended, pass --i-understand-this-splits-the-unlock."
        )
        return 2
    if missing_blocks and args.split_unlock and not args.mock:
        print(
            f"WARNING: SPLITTING THE UNLOCK. Blocks {missing_blocks} are NOT "
            "being run. Completing them later is a SECOND unlock of the sealed "
            "test split: it will need --i-understand-this-is-a-second-unlock, "
            "it will append a second line to the appendix, and the split must "
            "be disclosed in the report."
        )

    try:
        base_seeds = _seeds(args.seeds)
        distressed_seeds = (
            _seeds(args.seeds_distressed) if args.seeds_distressed else base_seeds
        )
        cooperative_seeds = (
            _seeds(args.seeds_cooperative) if args.seeds_cooperative else base_seeds
        )
    except ValueError:
        print("REFUSED: --seeds must be a comma-separated list of integers")
        return 2
    if not base_seeds or not distressed_seeds or not cooperative_seeds:
        print("REFUSED: at least one evaluation seed is required")
        return 2
    # A repeated seed is not a bigger sample. It would inflate every forecast,
    # double-count each duplicated cell in the means (the cache returns the
    # same record twice) and silently mis-state S in the report.
    for flag, block in (
        ("--seeds", base_seeds),
        ("--seeds-distressed", distressed_seeds),
        ("--seeds-cooperative", cooperative_seeds),
    ):
        duplicates = sorted({s for s in block if list(block).count(s) > 1})
        if duplicates:
            print(
                f"REFUSED: {flag} repeats seed(s) {duplicates}. Evaluating the "
                "same (scenario, seed) cell twice adds no information: the "
                "second copy is a cache hit on the first, but it would inflate "
                "the forecast and double-weight that cell in every mean."
            )
            return 2
    if set(base_seeds) - set(distressed_seeds):
        print(
            "REFUSED: --seeds-distressed must be a SUPERSET of --seeds; the "
            "top-up row adds seeds to the distressed condition, it does not "
            "replace them (a non-superset would un-pair the cross-condition "
            "comparison)."
        )
        return 2
    # The cooperative row is descriptive only, so unlike --seeds-distressed it
    # may run a subset of the grid seeds (ruling B pins it at S=2 while ruling A
    # takes the grid to S=3). A seed outside the grid block would break the CRN
    # convention, so supersets of --seeds are still refused.
    if set(cooperative_seeds) - set(base_seeds):
        print(
            "REFUSED: --seeds-cooperative must be a subset of --seeds; the "
            "descriptive row shares the grid's common-random-number schedule "
            "and cannot introduce seeds the grid does not run."
        )
        return 2
    seeds_by_condition = {
        "staller": base_seeds,
        "distressed": distressed_seeds,
        COOPERATIVE: cooperative_seeds,
    }

    # --- 1. Manifest, fully validated before anything is unlocked. ---
    try:
        manifest = load_manifest(args.manifest)
    except ManifestError as exc:
        print(f"REFUSED: manifest invalid: {exc}")
        return 2
    if not args.mock and not args.allow_mock_policies:
        mock_sources = mock_mode_policies(manifest)
        if mock_sources:
            print(
                "REFUSED: these manifest entries come from MOCK-mode reports, "
                "or their mode could not be confirmed real: "
                f"{mock_sources}. Spending real money evaluating mock-tuned "
                "policies is almost certainly a mistake; pass "
                "--allow-mock-policies if it is deliberate."
            )
            return 2

    # --- 1a. Phase B robustness matrix: validated before the unlock. ---
    # The A1.3 common adversaries are looked up by their fixed labels and every
    # BO creditor is frozen here through block C's own loader, so an unservable
    # matrix can never be the reason the seal was broken.
    common_adversaries: Optional[dict[str, BestResponseDebtor]] = None
    robustness_frozen: Optional[dict[str, FrozenCreditor]] = None
    if args.include_robustness:
        try:
            common_adversaries = robustness_common_adversaries(manifest)
        except ManifestError as exc:
            print(f"REFUSED: {exc}")
            return 2
        robustness_frozen = {}
        for cm in manifest.conditions.values():
            for policy in cm.bo_policies:
                try:
                    robustness_frozen[policy.label] = load_frozen_creditor(
                        policy.report_path
                    )
                except (FileNotFoundError, ValueError) as exc:
                    print(
                        f"REFUSED: robustness matrix: creditor {policy.label!r} "
                        f"cannot be frozen from {policy.report_path}: {exc}"
                    )
                    return 2
        if not robustness_frozen:
            print(
                "REFUSED: robustness matrix: the manifest lists no BO "
                "creditors, so there is no matrix to evaluate."
            )
            return 2

    # --- 1b. Phase B section 3.3 cooperative cross-evaluation: validated
    # before the unlock, exactly as blocks F and R are. ---
    coop_cross: tuple[CreditorPolicy, ...] = ()
    if args.coop_cross_report and not args.include_coop_cross:
        print(
            "REFUSED: --coop-cross-report was given without "
            "--include-coop-cross. The cross-evaluation is opt-in; a report "
            "path alone would be silently ignored, which is worse than a "
            "refusal."
        )
        return 2
    if args.include_coop_cross:
        try:
            coop_cross = load_coop_cross_policies(args.coop_cross_report or [])
        except ManifestError as exc:
            print(f"REFUSED: cooperative cross-evaluation: {exc}")
            return 2
        if not args.mock and not args.allow_mock_policies:
            coop_mock = [
                f"{p.label} ({p.provenance.get('mode')!r})"
                for p in coop_cross
                if p.provenance.get("mode") != "real"
            ]
            if coop_mock:
                print(
                    "REFUSED: these --coop-cross-report entries come from "
                    "MOCK-mode reports, or their mode could not be confirmed "
                    f"real: {coop_mock}. Spending real money evaluating "
                    "mock-tuned policies is almost certainly a mistake; pass "
                    "--allow-mock-policies if it is deliberate."
                )
                return 2

    # --- 1c. Environment cross-check, still before the unlock. ---
    # A tuned policy scored in a different environment from the one it was tuned
    # in is not an evaluation of that policy, and nothing about the run would
    # look wrong: every cell still runs and every mean still prints.
    weights_path = (
        Path(args.weights) if args.weights else _REPO / "config" / "weights.json"
    )
    try:
        weights = load_weights(weights_path)
    except (OSError, ValueError) as exc:
        print(f"REFUSED: cannot load weights from {weights_path}: {exc}")
        return 2
    env_problems, env_unverifiable = environment_cross_check(
        manifest,
        negotiator_model=args.model,
        round_cap=ROUND_CAP,
        fragment_set_version=FRAGMENT_SET_VERSION,
        debtor_policy_version=FIXED_DEBTOR_V2_VERSION,
        weights_version=weights.weights_version,
        # A mock-mode source report records its negotiator model as "mock", so a
        # mock rehearsal against mock-tuned policies would otherwise be
        # unrunnable. In real mode the same relaxation rides on the existing
        # escape hatch (--allow-mock-policies) and never on its own; without
        # that flag a mock-sourced policy is refused twice over.
        allow_mock_negotiator=bool(args.mock or args.allow_mock_policies),
        extra_entries=[
            (f"cooperative_cross/{p.label}", str(p.report_path), p.provenance)
            for p in coop_cross
        ],
    )
    if env_problems:
        print(
            "REFUSED: the run environment does not match the environment the "
            "manifest's policies were tuned in. Scoring a policy outside the "
            "environment it was optimised for confounds every comparison in "
            "the report, and it fails silently. Mismatches:"
        )
        for problem in env_problems:
            print(f"  {problem}")
        return 2
    for note in env_unverifiable:
        print(f"NOTE: environment field not verifiable: {note}")

    # --- 2. Second-unlock check, still before the unlock. ---
    existing_report = None
    if report_path.exists():
        try:
            existing_report = json.loads(report_path.read_text())
        except json.JSONDecodeError:
            existing_report = None
    prior_status = (existing_report or {}).get("status")
    # An aborted report counts too: the seal was already broken and the run died
    # afterwards, so finishing the job is a second unlock. The ledger latch would
    # refuse it anyway; this is the earlier, clearer word.
    completed = prior_status in ("complete", "aborted")
    if completed and not args.second_unlock:
        print(
            f"REFUSED: {report_path} is a {prior_status.upper()} test "
            f"evaluation (written {existing_report.get('generated_utc')}). The test set "
            "is unlocked exactly once, in a single batch (PREREGISTRATION "
            "Section 4). Running again is a SECOND unlock and must say so: "
            "pass --i-understand-this-is-a-second-unlock, which the ledger "
            "will record, and write to a new --report path so the first "
            "result is not overwritten."
        )
        return 2
    if completed and args.second_unlock:
        print(
            "WARNING: this is a SECOND unlock of the sealed test split and it "
            f"will overwrite {report_path}. Both unlocks are ledgered."
        )

    # --- 3. Grid and forecast, from split metadata only (no test data read). ---
    counts = test_scenario_counts_by_type()
    scenarios_by_condition = {
        c: counts.get(c, 0) for c in CONDITIONS if c in manifest.conditions
    }
    if args.max_scenarios_per_condition is not None:
        if not args.mock:
            print(
                "REFUSED: --max-scenarios-per-condition is a mock smoke-test "
                "control. The real evaluation runs the FULL test pool; a "
                "truncated pool would be a different, unregistered sample."
            )
            return 2
        scenarios_by_condition = {
            c: min(n, args.max_scenarios_per_condition)
            for c, n in scenarios_by_condition.items()
        }
    missing = [c for c, n in scenarios_by_condition.items() if n == 0]
    if missing:
        print(f"REFUSED: no test scenarios for condition(s) {missing}")
        return 2
    n_cooperative = counts.get(COOPERATIVE, 0)
    if args.max_scenarios_per_condition is not None:
        n_cooperative = min(n_cooperative, args.max_scenarios_per_condition)

    cells = grid_cells(
        policies_by_condition={
            c: len(cm.policies) for c, cm in manifest.conditions.items()
        },
        bo_policies_by_condition={
            c: len(cm.bo_policies) for c, cm in manifest.conditions.items()
        },
        br_debtors_by_condition={
            c: len(cm.br_debtors) for c, cm in manifest.conditions.items()
        },
        scenarios_by_condition=scenarios_by_condition,
        blocks=blocks,
        include_cooperative_row=args.include_cooperative_row,
        cooperative_scenarios=n_cooperative,
        include_frontier=args.include_frontier,
        include_robustness=args.include_robustness,
        include_coop_cross=args.include_coop_cross,
        coop_cross_policies=len(coop_cross),
    )
    # Blocks F, R and the coop cross run at the base --seeds block on every
    # condition (Phase B decision), so their forecast must not inherit a
    # per-condition top-up.
    seed_overrides_by_block: dict[str, int] = {}
    if args.include_frontier:
        seed_overrides_by_block["frontier"] = len(base_seeds)
    if args.include_robustness:
        seed_overrides_by_block["robustness"] = len(base_seeds)
    if args.include_coop_cross:
        seed_overrides_by_block["cooperative_cross"] = len(base_seeds)
    forecast = budget_forecast(
        cells,
        seeds_by_condition={c: len(s) for c, s in seeds_by_condition.items()},
        unit_cost_usd=args.unit_cost,
        seed_overrides_by_block=seed_overrides_by_block or None,
    )
    forecast_usd = forecast["forecast_cost_usd"]
    cache_credit = cached_cell_credit(
        cache_dir, {s for block in seeds_by_condition.values() for s in block}
    )
    net_negotiations = max(0, forecast["total_negotiations"] - cache_credit)
    net_forecast_usd = round(net_negotiations * args.unit_cost, 2)
    forecast["cached_cell_credit"] = cache_credit
    forecast["net_negotiations"] = net_negotiations
    forecast["net_forecast_cost_usd"] = net_forecast_usd

    phase_a_cap = args.phase_a_cap
    cap_source = "--phase-a-cap"
    if phase_a_cap is None:
        env_cap = os.environ.get("PHASE_A_BUDGET_CAP")
        if env_cap is not None:
            phase_a_cap = float(env_cap)
            cap_source = "PHASE_A_BUDGET_CAP env"
        else:
            phase_a_cap = DEFAULT_PHASE_A_CAP_USD
            cap_source = "default"
    phase_a_cap_warning = None
    if phase_a_cap > DEFAULT_PHASE_A_CAP_USD:
        phase_a_cap_warning = (
            f"WARNING: the Phase A cap in force is {phase_a_cap:.0f} USD, "
            f"above the {DEFAULT_PHASE_A_CAP_USD:.0f} USD ceiling that "
            f"replaced it on 2026-08-02. It came from {cap_source}. Pass "
            "--phase-a-cap 500 explicitly."
        )

    run_id = f"{args.tag}-{int(time.time())}"
    cost_logger = CostLogger(
        ledger_path=out_dir / f"{args.tag}_cost_log.jsonl",
        totals_path=out_dir / "spend_totals.json",
        run_cap_usd=args.run_cap,
        phase_a_cap_usd=phase_a_cap,
    )

    ledger_path = resolved_ledger_path(
        Path(args.ledger_path) if args.ledger_path else None
    )
    full_mode_symbol = examiner_full_mode_symbol()

    # --- 4. Pre-flight. ---
    print("=" * 72)
    print(f"FINAL TEST-SET EVALUATION  [{mode.upper()}]  tag={args.tag}")
    print("=" * 72)
    print(f"  manifest           : {manifest.path}")
    for name, cm in manifest.conditions.items():
        print(
            f"  {name:<18}: {len(cm.policies)} policies "
            f"({len(cm.bo_policies)} BO), {len(cm.br_debtors)} BR debtors, "
            f"{scenarios_by_condition[name]} test scenarios x "
            f"{len(seeds_by_condition[name])} seeds"
        )
        print(f"  {'':18}  designated frozen creditor: {cm.designated.label}")
    print(f"  blocks             : {','.join(blocks)}"
          f"{' + cooperative row' if args.include_cooperative_row else ''}")
    print(f"  seeds              : {args.seeds}"
          f"{' (distressed ' + args.seeds_distressed + ')' if args.seeds_distressed else ''}"
          f"{' (cooperative ' + args.seeds_cooperative + ')' if args.seeds_cooperative else ''}")
    print(
        f"  reasoning mode     : {args.reasoning_mode} "
        "(DESIGN ruling 3, deviation D3)"
    )
    print(f"  negotiator model   : {args.model if not args.mock else 'mock'}")
    print(f"  round cap          : {ROUND_CAP}")
    print(
        f"  fragment set       : {FRAGMENT_SET_VERSION}   "
        f"debtor: {FIXED_DEBTOR_V2_VERSION}   weights: {weights.weights_version}"
    )
    if "D" in blocks:
        print(
            f"  block D ablation   : {[label for label, _ in ABLATION_POLICIES]} "
            "(fixed, untuned; imported from run_differential_probe.py)"
        )
    if args.include_frontier:
        print(
            f"  block F frontier   : {[label for label, _ in FRONTIER_POLICY_THETAS]} "
            "(fixed, untuned; imported from src/negotiation/frontier_policies.py; "
            "all three conditions at the base --seeds block)"
        )
    if args.include_robustness:
        print(
            f"  block R robustness : {len(robustness_frozen)} BO creditors vs "
            "common adversaries "
            + ", ".join(
                f"{a.label} ({c})" for c, a in common_adversaries.items()
            )
            + " (A1.3; base --seeds block)"
        )
    if args.include_coop_cross:
        print(
            f"  coop cross (3.3)   : {[p.label for p in coop_cross]} vs the "
            "fixed debtor on all three conditions (base --seeds block; "
            "A5.2 straddle quantity stored, not adjudicated)"
        )
    for block, info in forecast["per_block"].items():
        print(
            f"  block {block:<12}: {info['cells']} cells -> "
            f"{info['negotiations']} negotiations {info['cells_by_condition']}"
        )
    print(
        f"  total              : {forecast['total_cells']} cells -> "
        f"{forecast['total_negotiations']} negotiations"
    )
    print(
        f"  forecast cost      : {forecast_usd:.2f} USD gross at "
        f"{args.unit_cost:.4f} USD/negotiation (batch-adjusted); "
        f"{cache_credit} cells already cached, net "
        f"{net_forecast_usd:.2f} USD for {net_negotiations} new negotiations"
    )
    print(f"  run cap            : {args.run_cap:.2f} USD")
    print(
        f"  Phase A cap        : {phase_a_cap:.2f} USD "
        f"(spent so far {cost_logger.phase_a_total_usd:.2f})"
    )
    print(f"  test cache         : {cache_dir}")
    print(f"  unlock ledger      : {ledger_path}")
    print(f"  report             : {report_path}")
    print("=" * 72)
    if phase_a_cap_warning:
        print(phase_a_cap_warning)
    if len(base_seeds) != RULED_TEST_SEED_COUNT:
        print(
            f"NOTE: running {len(base_seeds)} evaluation seeds against a RULING "
            f"of S={RULED_TEST_SEED_COUNT}. The 2026-08-03 DESIGN ANSWER ruling "
            "1 RULES S=2 as the planned figure; the third seed is the first "
            "call on any surviving margin, not a free choice at run time. Seed "
            "blocks are supersets, so a later top-up re-uses every cached cell "
            "and pays only for the new seed (and is itself a second unlock)."
        )
    if args.reasoning_mode != TUNED_REASONING_MODE:
        print(
            f"NOTE: reasoning is {args.reasoning_mode.upper()}. The policies "
            f"were tuned at reasoning {TUNED_REASONING_MODE.upper()}; the "
            "2026-08-03 DESIGN ANSWER ruling 3 fixed test evaluation at OFF on "
            "validity grounds, logged as DEVIATION D3 in DEVIATIONS.md (which "
            "supersedes the Phase9 Section 5 item 8 instruction to evaluate "
            "with reasoning on). This run lands in its own cache namespace and "
            "is NOT comparable with the tuning records."
        )

    # --- 5. Spend gates, before the seal is broken. ---
    if args.mock:
        print("MOCK MODE: deterministic clients, zero tokens, zero cost.")
    else:
        if not args.confirm_spend:
            print(
                "REFUSED: --real requires --i-understand-this-spends-money.\n"
                f"This evaluation is forecast to spend about "
                f"{net_forecast_usd:.2f} USD ({forecast_usd:.2f} gross before "
                "cache credit)."
            )
            return 2
        if net_forecast_usd > args.run_cap:
            print(
                f"REFUSED: net forecast {net_forecast_usd:.2f} USD (gross "
                f"{forecast_usd:.2f} minus {cache_credit} cached cells) "
                f"exceeds the run cap {args.run_cap:.2f} USD. Raise --run-cap "
                "deliberately, or reduce the grid."
            )
            return 2
        headroom = cost_logger.headroom_usd()
        if headroom is not None and headroom < net_forecast_usd:
            print(
                f"REFUSED: net forecast {net_forecast_usd:.2f} USD (gross "
                f"{forecast_usd:.2f} minus {cache_credit} cached cells) "
                f"exceeds the remaining Phase A headroom {headroom:.2f} USD."
            )
            return 2
        if full_mode_symbol is not None:
            print(
                f"REFUSED: examiner.py now exposes {full_mode_symbol!r}, which "
                "looks like the FULL evidence-quoting mode Phase9 Section 5 "
                "item 8 asks for at final evaluation. This runner is wired to "
                "the BRIEF-mode Gemini judge only. Wire the full-mode examiner "
                "here deliberately before spending; continuing in brief would "
                "silently evaluate in the weaker instrument."
            )
            return 2
        print(
            "NOTE: the examiner runs in BRIEF mode. examiner.py implements no "
            "FULL evidence-quoting mode (both judges return the bare 1-to-5 "
            "level, E4 Section 6), so the Phase9 Section 5 item 8 instruction "
            "to evaluate 'with the examiner in full mode' cannot be honoured "
            "as written. Recorded in the report as examiner.full_mode_available."
        )

    # --- 6. The unlock. One call, ledgered, then the seal closes again. ---
    unlocked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        with test_split_unlock(
            unlock=args.unlock_test_set,
            reason=args.unlock_reason,
            mode=mode,
            ledger_path=ledger_path,
            second_unlock=args.second_unlock,
        ) as test_scenarios:
            ledger_line = last_ledger_line(ledger_path)
            print(f"TEST SET UNLOCKED: {ledger_line}")
            try:
                return _evaluate(
                    args=args,
                    manifest=manifest,
                    weights=weights,
                    test_scenarios=test_scenarios,
                    seeds_by_condition=seeds_by_condition,
                    scenarios_by_condition=scenarios_by_condition,
                    blocks=blocks,
                    cells=cells,
                    forecast=forecast,
                    mode=mode,
                    run_id=run_id,
                    cost_logger=cost_logger,
                    cache_dir=cache_dir,
                    out_dir=out_dir,
                    report_path=report_path,
                    ledger_path=ledger_path,
                    ledger_line=ledger_line,
                    unlocked_at=unlocked_at,
                    phase_a_cap=phase_a_cap,
                    full_mode_symbol=full_mode_symbol,
                    env_unverifiable=env_unverifiable,
                    common_adversaries=common_adversaries,
                    robustness_frozen=robustness_frozen,
                    coop_cross=coop_cross,
                )
            except (SpendCapExceeded, RuntimeError) as exc:
                # The seal is broken either way, so a spend cap trip or the
                # run-level alarm must leave a record of the run that broke it:
                # a bare traceback would leave the ledger line unexplained and
                # the next invocation would look like a first unlock to a
                # report-based latch. The exception is re-raised untouched;
                # this only writes the evidence first.
                _write_aborted_report(
                    args=args,
                    manifest=manifest,
                    exc=exc,
                    mode=mode,
                    run_id=run_id,
                    report_path=report_path,
                    ledger_path=ledger_path,
                    ledger_line=ledger_line,
                    unlocked_at=unlocked_at,
                    seeds_by_condition=seeds_by_condition,
                    blocks=blocks,
                    forecast=forecast,
                    cost_logger=cost_logger,
                )
                print(
                    f"ABORTED after the unlock: {type(exc).__name__}: {exc}\n"
                    f"An 'aborted' report was written to {report_path}. The "
                    "test split HAS been unlocked and the ledger line stands; "
                    "completing this evaluation is a SECOND unlock."
                )
                raise
    except TestSetUnlockRefused as exc:
        print(f"REFUSED: {exc}")
        return 2


def _write_aborted_report(
    *,
    args,
    manifest: EvaluationManifest,
    exc: BaseException,
    mode: str,
    run_id: str,
    report_path: Path,
    ledger_path: Path,
    ledger_line: Optional[str],
    unlocked_at: str,
    seeds_by_condition: dict[str, tuple[int, ...]],
    blocks: Sequence[str],
    forecast: dict,
    cost_logger: CostLogger,
) -> None:
    """Persist the fact that an unlocked run died, before re-raising."""
    report = {
        "tag": args.tag,
        "mode": mode,
        "stage": "final_test_evaluation",
        "status": "aborted",
        "run_id": run_id,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "aborted": {
            "error_type": type(exc).__name__,
            "error": str(exc),
            "note": (
                "the sealed test split WAS unlocked before this failure; the "
                "ledger line stands and any completion run is a second unlock"
            ),
        },
        "unlock": {
            "reason": args.unlock_reason,
            "second_unlock": bool(args.second_unlock),
            "ledger_path": str(ledger_path),
            "ledger_line": ledger_line,
            "unlocked_at": unlocked_at,
            "unlocks_this_process": _UNLOCK_COUNT,
        },
        "decisions": {
            "seeds_by_condition": {c: list(s) for c, s in seeds_by_condition.items()},
            "ruled_seed_count": RULED_TEST_SEED_COUNT,
            "reasoning_mode": args.reasoning_mode,
            "blocks": list(blocks),
        },
        "manifest": manifest.to_dict(),
        "budget_forecast": forecast,
        "measured": {
            "total_cost_usd": round(cost_logger.run_total_usd, 4),
        },
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2))


def _evaluate(
    *,
    args,
    manifest: EvaluationManifest,
    weights,
    test_scenarios: list[dict],
    seeds_by_condition: dict[str, tuple[int, ...]],
    scenarios_by_condition: dict[str, int],
    blocks: Sequence[str],
    cells: dict[str, dict[str, int]],
    forecast: dict,
    mode: str,
    run_id: str,
    cost_logger: CostLogger,
    cache_dir: Path,
    out_dir: Path,
    report_path: Path,
    ledger_path: Path,
    ledger_line: Optional[str],
    unlocked_at: str,
    phase_a_cap: float,
    full_mode_symbol: Optional[str],
    env_unverifiable: Sequence[str] = (),
    common_adversaries: Optional[dict[str, BestResponseDebtor]] = None,
    robustness_frozen: Optional[dict[str, FrozenCreditor]] = None,
    coop_cross: Sequence[CreditorPolicy] = (),
) -> int:
    """Everything downstream of the single unlock."""
    started = time.time()
    scenarios_by_id = {r["scenario_id"]: r for r in test_scenarios}
    ids_by_type: dict[str, list[str]] = {}
    for row in sorted(test_scenarios, key=lambda r: r["scenario_id"]):
        ids_by_type.setdefault(row["debtor_type"], []).append(row["scenario_id"])
    if args.max_scenarios_per_condition is not None:
        ids_by_type = {
            t: ids[: args.max_scenarios_per_condition] for t, ids in ids_by_type.items()
        }
    for cond, expected in scenarios_by_condition.items():
        actual = len(ids_by_type.get(cond, []))
        if actual != expected:
            print(
                f"REFUSED: the unlocked test split holds {actual} {cond} "
                f"scenarios but the forecast was built on {expected}. The "
                "split assignment moved under the run; refusing rather than "
                "evaluating a grid that was never costed."
            )
            return 2

    # `weights` is loaded and cross-checked against every manifest report before
    # the unlock (see main), so it arrives here already validated.

    # Reward-coverage pre-flight over the actual cells, as the other drivers do
    # over theirs. It can only run after the unlock, since it needs the scenario
    # rows, but it still runs before a single negotiation is generated.
    evaluated_ids = sorted(
        {sid for cond in scenarios_by_condition for sid in ids_by_type.get(cond, [])}
        | (
            set(ids_by_type.get(COOPERATIVE, []))
            # Blocks F and the section 3.3 cross-evaluation score cooperative
            # cells too, so their runs pre-flight those scenarios as well.
            if (
                args.include_cooperative_row
                or args.include_frontier
                or args.include_coop_cross
            )
            else set()
        )
    )
    unmapped = unmapped_reward_keys(
        [scenarios_by_id[sid] for sid in evaluated_ids], weights
    )
    if unmapped:
        print("REWARD COVERAGE GAP: the weights table cannot score every test cell")
        for field, values in unmapped.items():
            print(f"  {field}: missing {values}")
        if not args.mock:
            print("REFUSED: not spending money on cells that cannot be scored.")
            return 2
        print("  Continuing anyway: mock mode is free.")

    if args.mock:
        examiner = None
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

    orch_base = orchestration_base(
        model_id=args.model if not args.mock else "mock",
        examiner_model_id=examiner_model_id,
        reasoning_mode=args.reasoning_mode,
    )
    cache = NegotiationCache(cache_dir)
    stats = _RunStats()

    def creditor_cohort(
        *,
        block: str,
        condition: str,
        scenario_ids: Sequence[str],
        thetas: list[list[float]],
        seeds: Optional[Sequence[int]] = None,
    ) -> list:
        """One block's creditor-vs-fixed-debtor cohort, in one executor pass.

        Cache-first is inside `evaluate_policies_batched`: hits are consumed
        before anything is batched, so a cell already generated by an earlier
        block is never regenerated and never re-billed. `seeds` defaults to
        the condition's own block; block F passes the base --seeds block
        explicitly (Phase B decision: the frontier runs at --seeds on all
        three conditions and takes no per-condition top-up).
        """
        if not thetas:
            return []
        plan = block_plan(
            block=block,
            condition=condition,
            scenario_ids=scenario_ids,
            seeds=seeds if seeds is not None else seeds_by_condition[condition],
        )
        results = evaluate_policies_batched(
            thetas=thetas,
            tier="confirm",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch_base,
            backend=backend,
            examiner=examiner,
            max_concurrent=args.max_concurrent,
        )
        return list(stats.absorb(results))

    def debtor_cohort(
        *,
        condition: str,
        scenario_ids: Sequence[str],
        frozen: FrozenCreditor,
        thetas: list[list[float]],
        block: str = "C",
        seeds: Optional[Sequence[int]] = None,
    ) -> list:
        # `block` reaches only the cost-attribution label, never the cache
        # key, so block R re-uses block C's machinery unchanged and any cell
        # the two blocks share is one cached record. `seeds` as in
        # `creditor_cohort`: block R passes the base --seeds block.
        plan = block_plan(
            block=block,
            condition=condition,
            scenario_ids=scenario_ids,
            seeds=seeds if seeds is not None else seeds_by_condition[condition],
        )
        results = evaluate_debtor_policies_batched(
            thetas=thetas,
            frozen_creditor=frozen,
            tier="confirm",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=orch_base,
            backend=backend,
            examiner=examiner,
            max_concurrent=args.max_concurrent,
        )
        return list(stats.absorb(results))

    report_blocks: dict[str, Any] = {}

    # --- Block A: every tuned creditor against the fixed debtor, own condition. ---
    if "A" in blocks:
        block_a: dict[str, Any] = {}
        for cond, cm in manifest.conditions.items():
            results = creditor_cohort(
                block="A",
                condition=cond,
                scenario_ids=ids_by_type[cond],
                thetas=[list(p.theta) for p in cm.policies],
            )
            block_a[cond] = {
                "scenario_ids": list(ids_by_type[cond]),
                "seeds": list(seeds_by_condition[cond]),
                "policies": [
                    _creditor_row(p, r) for p, r in zip(cm.policies, results)
                ],
            }
            print(f"block A [{cond}]: {len(results)} policies scored")
        report_blocks["A"] = block_a

    # --- Block B: BO policies cross-evaluated on the other condition. ---
    if "B" in blocks:
        block_b: dict[str, Any] = {}
        for cond in manifest.conditions:
            cross = [
                p
                for other, cm in manifest.conditions.items()
                if other != cond
                for p in cm.bo_policies
            ]
            results = creditor_cohort(
                block="B",
                condition=cond,
                scenario_ids=ids_by_type[cond],
                thetas=[list(p.theta) for p in cross],
            )
            block_b[cond] = {
                "scenario_ids": list(ids_by_type[cond]),
                "seeds": list(seeds_by_condition[cond]),
                "policies": [_creditor_row(p, r) for p, r in zip(cross, results)],
            }
            print(f"block B [{cond}]: {len(results)} cross-condition policies scored")
        report_blocks["B"] = block_b

    # --- Block C: designated creditor against its best-response debtors. ---
    exploitability: dict[str, Any] = {}
    if "C" in blocks:
        block_c: dict[str, Any] = {}
        for cond, cm in manifest.conditions.items():
            # The fixed-debtor row is the last theta so that, when block A ran
            # first, it is served entirely from cache: same creditor logits,
            # same fixed-debtor-v2 logits, same opener, therefore the same
            # policy_hash, and the same config_hash and cells. That identity is
            # what makes the paired gap free, and it is asserted below.
            thetas = [list(d.theta) for d in cm.br_debtors] + [fixed_debtor_v2_theta()]
            labels = [d.label for d in cm.br_debtors] + ["fixed-debtor-v2"]
            kinds = ["best_response"] * len(cm.br_debtors) + ["fixed"]
            results = debtor_cohort(
                condition=cond,
                scenario_ids=ids_by_type[cond],
                frozen=cm.frozen,
                thetas=thetas,
            )
            fixed_result = results[-1]
            rows = [
                _debtor_row(label, kind, r)
                for label, kind, r in zip(labels, kinds, results)
            ]
            gaps = []
            for debtor, br_result in zip(cm.br_debtors, results[:-1]):
                gap = paired_gap(fixed_result, br_result)
                gap["br_debtor_label"] = debtor.label
                gaps.append(gap)
            # Which replicate is the registered estimator remains an open
            # question for the design layer, and this runner does not answer it.
            # The maximum is the tightest lower bound on exploitability but is
            # optimistically biased by the winner's-curse argument that made
            # ruling 2 pick the median creditor; the median over replicates is
            # the conservative counterpart. Both are computed and named for what
            # they literally are, every replicate is kept, and neither is called
            # "the" gap.
            widest = max(gaps, key=lambda g: g["creditor_gap"])
            strongest = max(gaps, key=lambda g: g["mean_debtor_vs_br"])
            block_c[cond] = {
                "scenario_ids": list(ids_by_type[cond]),
                "seeds": list(seeds_by_condition[cond]),
                "frozen_creditor": cm.designated.to_dict(),
                "rows": rows,
            }
            exploitability[cond] = {
                "rule": (
                    "paired difference on shared surviving cells, per "
                    "best-response replicate. The per-condition summary "
                    "reports BOTH the maximum and the median over replicates: "
                    "which one is the registered estimator is an OPEN QUESTION "
                    "for DESIGN (the maximum is the tightest lower bound but "
                    "is optimistically biased; the median is the conservative "
                    "reading, consistent with ruling 2's winner's-curse "
                    "argument). All replicates are reported."
                ),
                "n_replicates": len(gaps),
                "creditor_gap_max_replicate": widest["creditor_gap"],
                "creditor_gap_median_replicate": statistics.median(
                    g["creditor_gap"] for g in gaps
                ),
                "debtor_gain_delta_d_max_replicate": max(
                    g["debtor_gain_delta_d"] for g in gaps
                ),
                "debtor_gain_delta_d_median_replicate": statistics.median(
                    g["debtor_gain_delta_d"] for g in gaps
                ),
                "from_br_debtor_widest_creditor_gap": widest["br_debtor_label"],
                "strongest_adversary_by_debtor_utility": {
                    "label": strongest["br_debtor_label"],
                    "creditor_gap": strongest["creditor_gap"],
                    "debtor_gain_delta_d": strongest["debtor_gain_delta_d"],
                    "mean_debtor_vs_br": strongest["mean_debtor_vs_br"],
                },
                "n_paired_cells": widest["n_paired_cells"],
                "replicates": gaps,
            }
            print(
                f"block C [{cond}]: creditor gap max "
                f"{exploitability[cond]['creditor_gap_max_replicate']:.4f} / "
                f"median "
                f"{exploitability[cond]['creditor_gap_median_replicate']:.4f} "
                f"over {len(gaps)} replicate(s) on "
                f"{widest['n_paired_cells']} paired cells "
                f"(vs-fixed row: {fixed_result.cache_hits}/"
                f"{fixed_result.cells_evaluated} cache hits)"
            )
        report_blocks["C"] = block_c

    # --- Block D: the RQ3 ablation, fixed untuned COOP and ESC policies. ---
    ablation: dict[str, Any] = {}
    if "D" in blocks:
        block_d: dict[str, Any] = {}
        for cond in manifest.conditions:
            results = creditor_cohort(
                block="D",
                condition=cond,
                scenario_ids=ids_by_type[cond],
                thetas=[list(theta) for _, theta in ABLATION_POLICIES],
            )
            rows = [
                _ablation_row(label, r)
                for (label, _), r in zip(ABLATION_POLICIES, results)
            ]
            block_d[cond] = {
                "scenario_ids": list(ids_by_type[cond]),
                "seeds": list(seeds_by_condition[cond]),
                "policies": rows,
            }
            means = {row["label"]: row["mean_creditor_reward"] for row in rows}
            ablation[cond] = {
                "mean_creditor_reward_by_policy": means,
                "coop_minus_esc": (
                    means["COOP"] - means["ESC"]
                    if {"COOP", "ESC"} <= set(means)
                    else None
                ),
                "n_cells_by_policy": {
                    row["label"]: row["n_cells"] for row in rows
                },
            }
            print(
                f"block D [{cond}]: ablation means "
                + ", ".join(f"{k} {v:.4f}" for k, v in means.items())
            )
        report_blocks["D"] = block_d

    # The Phase B blocks run at the base --seeds block on every condition
    # (decision recorded in the Phase B release), never at a per-condition
    # top-up, so the base block is re-parsed here rather than read off
    # `seeds_by_condition`, whose distressed and cooperative entries may
    # legitimately differ from it.
    phase_b_seeds = _seeds(args.seeds)

    # --- Block F: the Phase B fixed-policy frontier (opt-in). ---
    frontier_section: dict[str, Any] = {}
    if args.include_frontier:
        frontier_conditions = [
            c for c in CONDITIONS if c in manifest.conditions
        ] + [COOPERATIVE]
        frontier_by_condition: dict[str, Any] = {}
        for cond in frontier_conditions:
            results = creditor_cohort(
                block="F",
                condition=cond,
                scenario_ids=ids_by_type.get(cond, []),
                thetas=[list(theta) for _, theta in FRONTIER_POLICY_THETAS],
                seeds=phase_b_seeds,
            )
            rows = [
                _frontier_row(label, r)
                for (label, _), r in zip(FRONTIER_POLICY_THETAS, results)
            ]
            frontier_by_condition[cond] = {
                "scenario_ids": list(ids_by_type.get(cond, [])),
                "seeds": list(phase_b_seeds),
                "policies": rows,
            }
            print(
                f"block F [{cond}]: frontier means "
                + ", ".join(
                    f"{row['label']} {row['mean_creditor_reward']:.4f}"
                    for row in rows
                )
            )
        frontier_section = {
            "disclosure": FRONTIER_DISCLOSURE,
            "policy_labels": [label for label, _ in FRONTIER_POLICY_THETAS],
            "kind": "fixed_untuned_frontier",
            "source": "src/negotiation/frontier_policies.py",
            "conditions": frontier_by_condition,
        }

    # --- Block R: the Phase B robustness transfer matrix (opt-in). ---
    robustness_section: dict[str, Any] = {}
    if args.include_robustness:
        if common_adversaries is None or robustness_frozen is None:
            # main() validates both before the unlock; reaching here without
            # them is a programming error, not an operator one.
            raise RuntimeError(
                "block R: --include-robustness reached _evaluate without the "
                "validated common adversaries and frozen creditors"
            )
        all_bo = [
            policy
            for cm in manifest.conditions.values()
            for policy in cm.bo_policies
        ]
        robustness_conditions: dict[str, Any] = {}
        for adv_cond, adversary in common_adversaries.items():
            probe_plan = block_plan(
                block="R",
                condition=adv_cond,
                scenario_ids=ids_by_type[adv_cond],
                seeds=phase_b_seeds,
            )
            probe_cells = probe_plan.cells_for("confirm")
            matrix_cells: list[dict] = []
            for policy in all_bo:
                frozen = robustness_frozen[policy.label]
                # The pair is reported only where every baseline cell is already
                # in this run's cache, blocks A and B having written them.
                # Nothing is generated just to complete a pair, so the probe
                # decides membership before anything is batched.
                paired = baseline_cells_cached(
                    cache=cache,
                    frozen=frozen,
                    orch_config_base=orch_base,
                    examiner_model_id=examiner_model_id,
                    is_mock=args.mock,
                    cells=probe_cells,
                )
                thetas = [list(adversary.theta)]
                if paired:
                    # The fixed-debtor row reproduces the block A/B cells'
                    # cache keys exactly (the same identity block C's shared
                    # row rests on), so it is served entirely from cache.
                    thetas.append(fixed_debtor_v2_theta())
                results = debtor_cohort(
                    condition=adv_cond,
                    scenario_ids=ids_by_type[adv_cond],
                    frozen=frozen,
                    thetas=thetas,
                    block="R",
                    seeds=phase_b_seeds,
                )
                adv_result = results[0]
                cell = {
                    "creditor_label": policy.label,
                    "creditor_condition": policy.condition,
                    "creditor_arm": policy.arm,
                    "adversary_label": adversary.label,
                    "adversary_condition": adv_cond,
                    "dedicated_adversary": (
                        policy.label
                        == manifest.conditions[adv_cond].designated.label
                    ),
                    "mean_creditor_reward": adv_result.mean_creditor_reward,
                    "mean_debtor_utility": adv_result.mean_debtor_utility,
                    "n_cells": adv_result.cells_evaluated,
                    "cache_hits": adv_result.cache_hits,
                    "new_cells": (
                        adv_result.cells_evaluated - adv_result.cache_hits
                    ),
                    "n_violations_excluded": len(
                        adv_result.excluded_violation_ids
                    ),
                    "policy_hash": adv_result.policy_hash[:12],
                    "config_hash": adv_result.config_hash[:12],
                    "per_cell_ids": [
                        [sid, seed] for sid, seed in adv_result.per_cell_ids
                    ],
                    "per_cell_creditor_rewards": list(
                        adv_result.per_cell_creditor_rewards
                    ),
                    "paired": paired,
                    "paired_fall": None,
                }
                if paired:
                    fixed_result = results[1]
                    cell["paired_fall"] = paired_gap(fixed_result, adv_result)
                if cell["dedicated_adversary"]:
                    cell["dedicated_adversary_note"] = (
                        "the common adversary was tuned against this creditor "
                        "(the designated median), so this cell's comparison "
                        "is biased against it (A3.5)"
                    )
                matrix_cells.append(cell)
                fall = (
                    f"paired fall {cell['paired_fall']['creditor_gap']:+.4f}"
                    if paired
                    else "UNPAIRED (baseline cells not in this run's cache)"
                )
                print(
                    f"block R [{adv_cond}]: {policy.label} vs "
                    f"{adversary.label}: mean creditor reward "
                    f"{adv_result.mean_creditor_reward:.4f}, {fall}"
                    + (" [dedicated adversary]" if cell["dedicated_adversary"] else "")
                )
            robustness_conditions[adv_cond] = {
                "adversary": adversary.to_dict(),
                "scenario_ids": list(ids_by_type[adv_cond]),
                "seeds": list(phase_b_seeds),
                "cells": matrix_cells,
            }
        robustness_section = {
            "rule": (
                "loss to the common adversary is the PAIRED fall in creditor "
                "reward relative to the same creditor against fixed-debtor-v2 "
                "on identical (scenario, seed) cells, computed exactly as the "
                "block C paired gap is (intersection of surviving cells); "
                "where the baseline cells are not in this run's cache the "
                "cell is reported unpaired rather than generated (A1.3)"
            ),
            "upward_bias_disclosure": ROBUSTNESS_UPWARD_BIAS_DISCLOSURE,
            "dedicated_adversary_disclosure": (
                ROBUSTNESS_DEDICATED_ADVERSARY_DISCLOSURE
            ),
            "common_adversaries": {
                c: a.label for c, a in common_adversaries.items()
            },
            "conditions": robustness_conditions,
        }

    # --- Section 3.3: the cooperative-tuned cross-evaluation (opt-in). ---
    coop_cross_section: dict[str, Any] = {}
    if args.include_coop_cross:
        if not coop_cross:
            # main() validates the reports before the unlock; reaching here
            # without them is a programming error, not an operator one.
            raise RuntimeError(
                "cooperative cross-evaluation: --include-coop-cross reached "
                "_evaluate without the validated policies"
            )
        cross_conditions = [
            c for c in CONDITIONS if c in manifest.conditions
        ] + [COOPERATIVE]
        coop_by_condition: dict[str, Any] = {}
        coop_results_by_condition: dict[str, list] = {}
        for cond in cross_conditions:
            results = creditor_cohort(
                block="X",
                condition=cond,
                scenario_ids=ids_by_type.get(cond, []),
                thetas=[list(p.theta) for p in coop_cross],
                seeds=phase_b_seeds,
            )
            rows = [
                _coop_cross_row(p, r) for p, r in zip(coop_cross, results)
            ]
            coop_by_condition[cond] = {
                "scenario_ids": list(ids_by_type.get(cond, [])),
                "seeds": list(phase_b_seeds),
                "policies": rows,
            }
            coop_results_by_condition[cond] = list(results)
            print(
                f"coop cross [{cond}]: "
                + ", ".join(
                    f"{row['label']} {row['mean_creditor_reward']:.4f}"
                    for row in rows
                )
            )
        # The A5.2 straddle quantity, per policy, per the 2026-08-22 ruling: the
        # unweighted mean of the two condition means, staller and distressed
        # with cooperative excluded, under the standing
        # G3G4I2_Reporting_and_Heldouts item 10 rule that every cross-stratum
        # aggregate is unweighted primary. The cell-pooled figure is stored
        # alongside as a labelled diagnostic, cell-count pooling being an
        # artefact weighting by the split's scenario counts. The straddle
        # verdict itself is applied at the design layer, never by this runner.
        tuned_conditions = [c for c in CONDITIONS if c in manifest.conditions]
        out_of_condition_mean: dict[str, float] = {}
        out_of_condition_pooled: dict[str, float] = {}
        out_of_condition_n_cells: dict[str, int] = {}
        for i, policy in enumerate(coop_cross):
            pooled: list[float] = []
            condition_means: list[float] = []
            for cond in tuned_conditions:
                cells = coop_results_by_condition[cond][i].per_cell_rewards
                pooled.extend(cells)
                condition_means.append(sum(cells) / len(cells))
            out_of_condition_mean[policy.label] = sum(condition_means) / len(
                condition_means
            )
            out_of_condition_pooled[policy.label] = sum(pooled) / len(pooled)
            out_of_condition_n_cells[policy.label] = len(pooled)
            print(
                f"coop cross out-of-condition mean [{policy.label}]: "
                f"unweighted {out_of_condition_mean[policy.label]:.4f} "
                f"(A5.2 primary), cell-pooled "
                f"{out_of_condition_pooled[policy.label]:.4f} (diagnostic), "
                f"{len(pooled)} cells (staller + distressed only)"
            )
        coop_cross_section = {
            "kind": "cooperative_tuned_cross",
            "authority": (
                "PREREGISTRATION_PHASE_B.md section 3.3; the out-of-condition "
                "quantity feeds the section 5 / Amendment 5 (A5.2) straddle "
                "test"
            ),
            "policies": [
                {
                    "label": p.label,
                    "source_report": str(p.report_path),
                    "source_tag": p.provenance.get("tag"),
                    "rng_seed": p.provenance.get("rng_seed"),
                    "mode": p.provenance.get("mode"),
                    "confirmed_score": p.provenance.get("winner_score"),
                }
                for p in coop_cross
            ],
            "conditions": coop_by_condition,
            "out_of_condition_mean_by_policy": out_of_condition_mean,
            "out_of_condition_cell_pooled_by_policy": out_of_condition_pooled,
            "out_of_condition_n_cells_by_policy": out_of_condition_n_cells,
            "out_of_condition_rule": (
                "per policy, the A5.2 primary is the UNWEIGHTED mean of the "
                "staller and distressed condition means on surviving cells at "
                "the base --seeds block, per the 2026-08-22 DESIGN ANSWER "
                "applying G3G4I2 item 10 (cross-stratum aggregates are "
                "unweighted primary); cooperative cells are excluded. The "
                "cell-pooled mean is stored alongside as a diagnostic only "
                "and does not enter the verdict. Per-condition means and "
                "per-cell rewards are recorded in the rows, so any other "
                "aggregation can be re-derived from this report without "
                "re-evaluation"
            ),
            "note": (
                "The A5.2 rule (straddle vs below, deciding cooperative run 3 "
                "and the NashConv condition set) is applied by the design/code "
                "layer from these rows together with the existing "
                "staller-tuned figures, NOT by this runner. This section "
                "computes and stores the quantity only and issues no verdict."
            ),
        }

    # --- Optional cooperative descriptive row. ---
    if args.include_cooperative_row:
        cross = [p for cm in manifest.conditions.values() for p in cm.bo_policies]
        # Label "Opt", not "D": D is now the RQ3 ablation block, and the label
        # is what every cost-ledger line for the row is named after.
        results = creditor_cohort(
            block="Opt",
            condition=COOPERATIVE,
            scenario_ids=ids_by_type.get(COOPERATIVE, []),
            thetas=[list(p.theta) for p in cross],
        )
        report_blocks["optional_cooperative"] = {
            COOPERATIVE: {
                "scenario_ids": list(ids_by_type.get(COOPERATIVE, [])),
                "seeds": list(seeds_by_condition[COOPERATIVE]),
                "descriptive_only": True,
                "policies": [_creditor_row(p, r) for p, r in zip(cross, results)],
            }
        }
        print(f"optional cooperative row: {len(results)} policies scored")

    # --- Report. ---
    cost_ledger = out_dir / f"{args.tag}_cost_log.jsonl"
    n_paid = _count_negotiations(cost_ledger, run_id)
    total_cost = cost_logger.run_total_usd
    report = {
        "tag": args.tag,
        "mode": mode,
        "stage": "final_test_evaluation",
        "status": "complete",
        "run_id": run_id,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "wall_clock_s": round(time.time() - started, 1),
        "unlock": {
            "reason": args.unlock_reason,
            "second_unlock": bool(args.second_unlock),
            "ledger_path": str(ledger_path),
            "ledger_line": ledger_line,
            "unlocked_at": unlocked_at,
            "unlocks_this_process": _UNLOCK_COUNT,
        },
        "decisions": {
            "seeds_by_condition": {
                c: list(s) for c, s in seeds_by_condition.items()
            },
            "ruled_seed_count": RULED_TEST_SEED_COUNT,
            "reasoning_mode": args.reasoning_mode,
            "reasoning_mode_note": (
                "DESIGN ruling 3 of 2026-08-03 fixed the final evaluation at "
                "reasoning OFF, matching the tuning environment; logged as "
                "DEVIATION D3 in DEVIATIONS.md, superseding Phase9 Section 5 "
                "item 8"
            ),
            "blocks": list(blocks),
            "blocks_omitted": [b for b in BLOCKS if b not in blocks],
            "unlock_split_acknowledged": bool(getattr(args, "split_unlock", False)),
            "include_cooperative_row": bool(args.include_cooperative_row),
            "include_frontier": bool(args.include_frontier),
            "include_robustness": bool(args.include_robustness),
            "include_coop_cross": bool(args.include_coop_cross),
            "coop_cross_reports": [
                str(p.report_path) for p in coop_cross
            ],
            "designated_frozen_creditor": {
                c: cm.designated.to_dict() for c, cm in manifest.conditions.items()
            },
            "ablation_policies": [label for label, _ in ABLATION_POLICIES],
        },
        "manifest": manifest.to_dict(),
        "test_split": {
            "counts_by_condition": {
                t: len(ids) for t, ids in sorted(ids_by_type.items())
            },
            "scenario_ids_by_condition": {
                t: list(ids) for t, ids in sorted(ids_by_type.items())
            },
            "max_scenarios_per_condition": args.max_scenarios_per_condition,
        },
        "environment": {
            "negotiator_model": args.model if not args.mock else "mock",
            "examiner_model": examiner_model_id,
            "round_cap": ROUND_CAP,
            "reasoning_mode": args.reasoning_mode,
            "fragment_set_version": FRAGMENT_SET_VERSION,
            "debtor_policy_version": FIXED_DEBTOR_V2_VERSION,
            "weights_version": weights.weights_version,
            "cache_dir": str(cache_dir),
            "cross_checked_against_manifest_reports": list(CROSS_CHECKED_FIELDS),
            "cross_check_unverifiable": list(env_unverifiable),
        },
        "examiner": {
            "model": examiner_model_id,
            "mode": "brief",
            "full_mode_available": full_mode_symbol is not None,
            "full_mode_symbol": full_mode_symbol,
            "note": (
                "examiner.py implements BRIEF mode only (E4 Section 6): both "
                "judges return the bare 1-to-5 level with no evidence quote. "
                "Phase9 Section 5 item 8 asks for FULL evidence-quoting mode "
                "at final evaluation; that mode does not exist in the "
                "codebase, so this evaluation is BRIEF and the gap is "
                "recorded rather than papered over."
            ),
        },
        "budget_forecast": forecast,
        "measured": {
            "total_cost_usd": round(total_cost, 4),
            "negotiations_paid": n_paid,
            "unit_cost_usd": (
                round(total_cost / n_paid, 6) if n_paid else None
            ),
            **stats.to_dict(),
            "waves_resolved": getattr(backend, "waves_resolved", None),
            "wave_sizes": getattr(backend, "wave_sizes", None),
            "prompt_cache_hit_rate": round(cost_logger.cache_hit_rate, 4),
            "phase_a_total_usd": round(cost_logger.phase_a_total_usd, 4),
            "phase_a_cap_usd": phase_a_cap,
        },
        "blocks": report_blocks,
        "exploitability": exploitability,
        "ablation": ablation,
        "ablation_note": (
            "Block D is the RQ3 ablation: the FIXED, untuned COOP and ESC "
            "four-state policies imported from scripts/run_differential_probe.py, "
            "run against the fixed debtor on both conditions' test scenarios at "
            "this run's seed block (2026-08-03 DESIGN ANSWER ruling 4 put it on "
            "the TEST pool inside this single unlock). These policies were never "
            "selected on anything, so there is no optimism to guard against. "
            "Their thetas sit outside the [-4, +4] design box by construction: "
            "hard zeros in the matrices and degenerate openers have no finite "
            "logit, so they are represented at the 1e-9 floor."
        ),
        "analysis_note": (
            "Means here are plain cell means. The reported statistics are "
            "interquartile means with stratified bootstrap intervals over the "
            "PERSISTED records (PREREGISTRATION Section 3); that is an "
            "analysis stage over this run's cache, not this runner's output."
        ),
    }
    if args.include_frontier:
        report["frontier"] = frontier_section
    if args.include_robustness:
        report["robustness"] = robustness_section
    if args.include_coop_cross:
        report["cooperative_cross"] = coop_cross_section
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["measured"], indent=2))
    for cond, gap in exploitability.items():
        print(
            f"exploitability [{cond}]: creditor gap max "
            f"{gap['creditor_gap_max_replicate']:.4f} (from "
            f"{gap['from_br_debtor_widest_creditor_gap']}), median "
            f"{gap['creditor_gap_median_replicate']:.4f}; delta_d max "
            f"{gap['debtor_gain_delta_d_max_replicate']:.4f}, median "
            f"{gap['debtor_gain_delta_d_median_replicate']:.4f}; "
            f"{gap['n_paired_cells']} paired cells. Which is the registered "
            "estimator is an OPEN QUESTION for DESIGN."
        )
    for cond, row in ablation.items():
        print(
            f"ablation [{cond}]: "
            + ", ".join(
                f"{k} {v:.4f}" for k, v in row["mean_creditor_reward_by_policy"].items()
            )
            + (
                f", COOP - ESC {row['coop_minus_esc']:+.4f}"
                if row["coop_minus_esc"] is not None
                else ""
            )
        )
    print(f"report written: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
