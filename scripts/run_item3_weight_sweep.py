"""Item 3 (fixed debtor vs best-responding debtor) across the relationship-weight sweep.

Zero cost, no API call. Pure re-scoring of negotiation records the sealed test
evaluation already paid for. Runs no negotiation, writes to no cache and NEVER
unlocks the test split: nothing here calls
`splits.load_scenarios(split="test")`, which would append a line to
results/test_set_ledger.md for an access that is not happening. The only split
read available to this module is the pure `splits.load_split_assignment`, and
the analysis does not need even that, since every record carries its own
scenario snapshot.

Why it exists. In the item 3 analysis at w_rel = 0.30, br_s1's reward
conditional on settlement fell by 0.0116 against a creditor policy that did not
change. Such a fall can only come from the terms of the deals that were struck
or from the examiner's relationship score, and the examiner is the suspect: the
same creditor conduct, narrated against a resisting debtor, was scored as more
damaged (mean relationship damage 1.80 against br_s1 versus 1.67 against
fixed-debtor-v2).

The partner-or-adversary reading rests instead on the closing channel: an
adaptive debtor changes how often a deal closes at all, and a lost deal costs
the creditor the full settlement-minus-BATNA gap. Re-running item 3 at w_rel in
{0.0, 0.15, 0.30, 0.60} shows that. At w_rel = 0 the relationship score enters
the creditor's reward with coefficient zero, so whatever survives there is not
an examiner artefact.

The decomposition. Each side's overall mean reward decomposes as

    U = r * U_set + (1 - r) * U_uns

with r the settlement rate over that side's cells, U_set the mean reward on its
settled cells and U_uns the mean on its unsettled ones. The paired difference
(fixed minus best-responding) then splits exactly, and symmetrically about the
pair midpoint, into

    dU = dr * mean_pair(U_set - U_uns)          the closing channel
         + mean_pair(r) * dU_set
         + mean_pair(1 - r) * dU_uns            the terms channel

and closing share = closing / dU. The identity is algebraic, not approximate;
`decompose` proves it to machine precision and the unit test pins that.

Two cautions on the decomposition, both carried into the output labels:

  1. The identity is exact only on pooled cells, because a mean of ratios is
     not a ratio of means: seed-averaging within a scenario and then averaging
     over scenarios, the pre-registered convention, does not commute with the
     r * U_set split. So the decomposition block is computed cell-pooled and
     labelled descriptive, and the headline paired delta is reported under both
     conventions side by side. Nothing selects on the cell-pooled figure.

  2. dU_set in the identity is the difference of each side's own settled mean,
     over two different cell sets. That is not the reward difference on the
     jointly settled cells, which is a genuinely paired conditional and is what
     the ad hoc output printed as "d U|both settled". Both are computed and
     both are labelled.

Register variants and the exclusion ruling.
results/matched_cells_register.json pins 2,294 records and 5 protocol
violations, and its `disputed_cells` section defines the conventions that were
in contention for the one violated cell that lands inside item 3:
(ukb2b_103, seed 2) on br_s1, staller.

  variant 1, "matched and dropped", pre-registered: the violated cell is
      dropped from both sides before either is scored, making br_s1 a 53-cell
      comparison. This is the convention of record here, for every row, and the
      design layer ruled it final on 2026-09-02 (DEVIATIONS.md D7): the flagged
      record is a machinery fault, an unparseable negotiate_turn tool call that
      aborted the negotiation in round 4 of 8, so it never reached the round
      cap and is not an outcome.

  variant 3, "reclassify as timeout": the violated record is scored as it
      stands down the breakdown/BATNA path and kept on both sides, a 54-cell
      comparison, which is the convention the ad hoc item 3 output used. The
      ruling superseded it. Its rows are retained on br_s1 only, labelled a
      superseded sensitivity so the record shows what the discarded convention
      would have produced; nothing selects or reports on them.

  variant 2, "keep clean side", is unsanctioned and is not computed here.

br_s2, br_d1 and br_d2 carry no violation, so variants 1 and 3 coincide for
them and only one set of rows exists. No figure in this output moved with the
ruling: every variant 1 row was already the figure of record.

Writes:
    results/item3_weight_sweep.json          the machine-readable sweep
    results/item3_weight_sweep_summary.md    the same numbers as tables

Usage:
    python scripts/run_item3_weight_sweep.py
    python scripts/run_item3_weight_sweep.py --out-dir /tmp/x --quiet
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import rescore_records  # noqa: E402
from negotiation.config import Weights, load_weights, with_w_rel  # noqa: E402
from negotiation.matching import (  # noqa: E402
    PREREGISTERED_DROP_RULE,
    Cell,
    matched_cells,
)
from negotiation.reward import score as reward_score  # noqa: E402
from negotiation.schemas import CachedRecord, Resolution  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    TestEvalReport,
    load_test_eval_report,
)

# ===========================================================================
# Fixed parameters of this analysis
# ===========================================================================

#: The relationship-weight sweep the design layer asked for. Identical to
#: `analysis.W_REL_SWEEP`; restated so the sweep is legible at the top of the
#: file that reports it.
W_REL_VALUES: tuple[float, ...] = (0.0, 0.15, 0.30, 0.60)

#: The tuned central weight, the one every headline figure elsewhere uses.
W_REL_CENTRAL: float = 0.30

#: The seed block of the block C evaluation.
SEEDS: tuple[int, ...] = (1, 2, 3)

REPORT_FILE = "test_eval_real_s3_report.json"
REGISTER_FILE = "matched_cells_register.json"

FIXED_LABEL = "fixed-debtor-v2"

#: condition -> (frozen creditor label, best-response adversary labels).
CONDITIONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "staller": ("bo_s2", ("br_s1", "br_s2")),
    "distressed": ("bo_d2", ("br_d1", "br_d2")),
}

#: The adversary whose comparison the exclusion ruling touched, and the
#: register comparison key that documents it. The ruling (2026-09-02, variant 1
#: final, DEVIATIONS.md D7) left every figure where it stood.
DISPUTED_ADVERSARY = "br_s1"
DISPUTED_CONDITION = "staller"
DISPUTED_REGISTER_KEY = "rq4_staller_br_s1_creditor_gap"

#: Below this absolute paired delta the closing SHARE is a ratio to a
#: near-zero denominator and is not reported. The brief fixes the threshold at
#: 0.02 and anchors it on br_s1; it is applied to every row so that no row can
#: quietly report a share the rule would have suppressed.
CLOSING_SHARE_MIN_DENOMINATOR: float = 0.02
CLOSING_SHARE_MASK = "not reported (denominator near zero)"

#: Tolerance for the invariance self-checks the brief demands. Both quantities
#: are invariant EXACTLY (settlement is an outcome flag, and debtor utility has
#: no relationship term at all), so this is a float-noise tolerance and not a
#: judgement about how much drift is acceptable.
INVARIANCE_TOL: float = 1e-12

#: Tolerance for the algebraic decomposition identity.
IDENTITY_TOL: float = 1e-12

REGISTER_VARIANT_1 = "1_matched_and_dropped_PREREGISTERED"
REGISTER_VARIANT_3 = "3_reclassify_as_timeout"

VARIANT_LABELS: dict[str, str] = {
    "variant_1": REGISTER_VARIANT_1,
    "variant_3": REGISTER_VARIANT_3,
}

# ---------------------------------------------------------------------------
# The expectations, recorded BEFORE the numbers
# ---------------------------------------------------------------------------

#: Copied verbatim from the commissioning brief. They are written into both
#: output files ahead of any figure, and adjudicated afterwards.
EXPECTATIONS: tuple[dict[str, str], ...] = (
    {
        "id": "E1",
        "text": (
            "delta settlement and delta debtor utility do not move across "
            "weights"
        ),
    },
    {
        "id": "E2",
        "text": (
            "the creditor sign for br_s2 (creditor gains) and br_d1, br_d2 "
            "(creditor loses) holds at every weight"
        ),
    },
    {
        "id": "E3",
        "text": (
            "the br_s1 creditor gap moves toward zero or below as the weight "
            "falls, because its conditional drop was relationship damage"
        ),
    },
    {
        "id": "E4",
        "text": (
            "the br_d1 loss should NOT shrink materially at w_rel 0 (about 97 "
            "per cent of it is closing), and if it does, say by how much"
        ),
    },
)

#: E4 has no sharp threshold in the brief. This is the one it is adjudicated
#: against, stated up front so the criterion is not chosen after the fact.
E4_RETENTION_FLOOR: float = 0.90


class Item3Error(RuntimeError):
    """Raised loudly rather than degrading to a partial or silent answer."""


# ===========================================================================
# (1) The decomposition: pure arithmetic, no records, no I/O
# ===========================================================================

#: The three exact ways to split the paired difference. All are algebraic
#: identities; they differ only in where the cross term is charged.
#:
#:   symmetric  the pair midpoint, dr * mean_pair(U_set - U_uns); promoted.
#:   endpoint_a the fixed side's own gap, dr * (U_set_a - U_uns_a).
#:   endpoint_b the best-responding side's own gap, dr * (U_set_b - U_uns_b).
WEIGHTINGS: tuple[str, ...] = ("symmetric", "endpoint_a", "endpoint_b")
PROMOTED_WEIGHTING = "symmetric"


@dataclass(frozen=True)
class Decomposition:
    """One exact split of a paired mean-reward difference into two channels.

    `total` is the paired difference itself (side a minus side b), `closing`
    the settlement-rate channel, `terms` the two conditional-mean channels
    taken together. `residual` is `total - closing - terms` and is zero to
    machine precision by construction; it is carried so that a caller which
    trusts the identity can also verify it.
    """

    weighting: str
    total: float
    closing: float
    terms: float
    terms_settled: float
    terms_unsettled: float
    residual: float
    delta_settlement_rate: float
    value_of_a_lost_deal: float

    @property
    def closing_share(self) -> float:
        return self.closing / self.total

    @property
    def terms_share(self) -> float:
        return self.terms / self.total

    def to_dict(self) -> dict:
        return {
            "weighting": self.weighting,
            "total": self.total,
            "closing": self.closing,
            "terms": self.terms,
            "terms_settled_component": self.terms_settled,
            "terms_unsettled_component": self.terms_unsettled,
            "residual": self.residual,
            "delta_settlement_rate": self.delta_settlement_rate,
            "value_of_a_lost_deal": self.value_of_a_lost_deal,
        }


def decompose(
    *,
    r_a: float,
    u_set_a: Optional[float],
    u_uns_a: Optional[float],
    r_b: float,
    u_set_b: Optional[float],
    u_uns_b: Optional[float],
    weighting: str = PROMOTED_WEIGHTING,
) -> Decomposition:
    """Split `U_a - U_b` into a closing channel and a terms channel, exactly.

    Each side is summarised by three numbers: its settlement rate `r`, its mean
    reward on its own settled cells `u_set` and its mean reward on its own
    unsettled cells `u_uns`. `U = r * u_set + (1 - r) * u_uns`.

    The split is an algebraic identity, so `residual` is zero to machine
    precision for every `weighting`. `symmetric` charges the cross term to the
    pair midpoint and is the promoted form; `endpoint_a` and `endpoint_b`
    charge it to one side or the other.

    A conditional mean may be None only where its weight is exactly zero: a
    side with no settled cells needs no `u_set`, a side with no unsettled cells
    needs no `u_uns`, and the closing channel needs the missing one only when
    the settlement rates actually differ. Anything else raises rather than
    quietly propagating a NaN into a reported share.
    """
    if weighting not in WEIGHTINGS:
        raise Item3Error(
            f"decompose: unknown weighting {weighting!r}; expected one of "
            f"{list(WEIGHTINGS)}"
        )
    for name, value in (("r_a", r_a), ("r_b", r_b)):
        if not 0.0 <= float(value) <= 1.0:
            raise Item3Error(f"decompose: {name}={value!r} is not a rate in [0, 1]")

    dr = r_a - r_b
    r_bar = (r_a + r_b) / 2.0

    # Which conditional means the chosen split actually multiplies by a
    # non-zero coefficient. Anything with a zero coefficient may be absent.
    if weighting == "symmetric":
        set_weight, uns_weight = r_bar, 1.0 - r_bar
        gap_needs = ("a", "b")
    elif weighting == "endpoint_a":
        set_weight, uns_weight = r_b, 1.0 - r_b
        gap_needs = ("a",)
    else:
        set_weight, uns_weight = r_a, 1.0 - r_a
        gap_needs = ("b",)

    def _need(value: Optional[float], why: str) -> float:
        if value is None:
            raise Item3Error(
                "decompose: the "
                f"{why} conditional mean is undefined (the side has no such "
                "cell) but its coefficient in this split is non-zero, so the "
                "decomposition does not exist for this pair"
            )
        return float(value)

    set_a = float(u_set_a) if u_set_a is not None else 0.0
    set_b = float(u_set_b) if u_set_b is not None else 0.0
    uns_a = float(u_uns_a) if u_uns_a is not None else 0.0
    uns_b = float(u_uns_b) if u_uns_b is not None else 0.0

    if r_a > 0.0:
        set_a = _need(u_set_a, "side a settled")
    if r_b > 0.0:
        set_b = _need(u_set_b, "side b settled")
    if r_a < 1.0:
        uns_a = _need(u_uns_a, "side a unsettled")
    if r_b < 1.0:
        uns_b = _need(u_uns_b, "side b unsettled")
    if abs(dr) > 0.0:
        if "a" in gap_needs:
            set_a = _need(u_set_a, "side a settled")
            uns_a = _need(u_uns_a, "side a unsettled")
        if "b" in gap_needs:
            set_b = _need(u_set_b, "side b settled")
            uns_b = _need(u_uns_b, "side b unsettled")
    if set_weight != 0.0:
        set_a = _need(u_set_a, "side a settled")
        set_b = _need(u_set_b, "side b settled")
    if uns_weight != 0.0:
        uns_a = _need(u_uns_a, "side a unsettled")
        uns_b = _need(u_uns_b, "side b unsettled")

    u_a = r_a * set_a + (1.0 - r_a) * uns_a
    u_b = r_b * set_b + (1.0 - r_b) * uns_b
    total = u_a - u_b

    if weighting == "symmetric":
        gap = (set_a + set_b) / 2.0 - (uns_a + uns_b) / 2.0
    elif weighting == "endpoint_a":
        gap = set_a - uns_a
    else:
        gap = set_b - uns_b

    closing = dr * gap
    terms_settled = set_weight * (set_a - set_b)
    terms_unsettled = uns_weight * (uns_a - uns_b)
    terms = terms_settled + terms_unsettled

    return Decomposition(
        weighting=weighting,
        total=total,
        closing=closing,
        terms=terms,
        terms_settled=terms_settled,
        terms_unsettled=terms_unsettled,
        residual=total - closing - terms,
        delta_settlement_rate=dr,
        value_of_a_lost_deal=(set_a + set_b) / 2.0 - (uns_a + uns_b) / 2.0,
    )


def closing_share_reported(total: float, closing: float) -> float | str:
    """The closing share, or the masking string when the denominator is small.

    A share is a ratio to the total paired difference. Where that difference is
    inside plus or minus `CLOSING_SHARE_MIN_DENOMINATOR` the ratio is dominated
    by the denominator and says nothing about the mechanism, so it is not
    reported as a number at all.
    """
    if abs(total) < CLOSING_SHARE_MIN_DENOMINATOR:
        return CLOSING_SHARE_MASK
    return closing / total


# ===========================================================================
# (2) Cell-level scoring
# ===========================================================================

@dataclass(frozen=True)
class CellScore:
    """One scored cell of one side, at one w_rel."""

    creditor: float
    debtor: float
    settled: bool
    resolution: str
    agreed_days: Optional[float]
    relationship_damage: Optional[int]


def score_cells(
    records: Mapping[Cell, CachedRecord],
    cells: Sequence[Cell],
    *,
    weights: Weights,
    w_rel: float,
) -> dict[Cell, CellScore]:
    """Score exactly `cells`, with no exclusion of its own.

    `analysis.rescore_records` is the pre-registered scorer and it drops
    protocol violations, which is right for a headline figure and wrong for the
    variant 3 sensitivity block, whose whole content is the violated record
    scored down the breakdown path. So the cell set is decided by the caller,
    by the matching rule for variant 1 and by the full grid for variant 3, and
    this function scores whatever it is given, through the same `reward.score`
    and `config.with_w_rel` pair that `rescore_records` uses internally.
    `cross_check_against_rescore_records` then proves the two agree wherever
    both are defined.
    """
    scoring_weights = with_w_rel(weights, float(w_rel))
    out: dict[Cell, CellScore] = {}
    for cell in sorted(cells):
        record = records[cell]
        s = reward_score(record, scoring_weights)
        outcomes = record.derived_outcomes
        out[cell] = CellScore(
            creditor=s.creditor,
            debtor=s.debtor,
            settled=(outcomes.resolution == Resolution.SETTLED),
            resolution=str(getattr(outcomes.resolution, "value", outcomes.resolution)),
            agreed_days=(
                float(outcomes.agreed_days) if outcomes.agreed_days is not None else None
            ),
            relationship_damage=record.examiner.relationship_damage,
        )
    return out


def cross_check_against_rescore_records(
    records: Mapping[Cell, CachedRecord],
    cells: Sequence[Cell],
    scored: Mapping[Cell, CellScore],
    *,
    weights: Weights,
    w_rel: float,
) -> dict:
    """Prove `score_cells` agrees with the pre-registered scorer on clean cells.

    Meaningful only where the cell set holds no protocol violation, which is
    where `rescore_records` excludes nothing and the two paths must return
    identical numbers.
    """
    subset = {c: records[c] for c in cells}
    if any(
        r.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION
        for r in subset.values()
    ):
        return {"applicable": False, "reason": "cell set contains a violation"}
    ref = rescore_records(subset, weights=weights, w_rel=float(w_rel))
    worst = 0.0
    for cell in cells:
        worst = max(worst, abs(ref.per_cell_creditor[cell] - scored[cell].creditor))
        worst = max(worst, abs(ref.per_cell_debtor[cell] - scored[cell].debtor))
    if worst > IDENTITY_TOL:
        raise Item3Error(
            "score_cells disagrees with analysis.rescore_records by "
            f"{worst:.3e} at w_rel={w_rel}; the two scoring paths must be "
            "identical on violation-free cells"
        )
    return {"applicable": True, "max_abs_difference": worst}


# ===========================================================================
# (3) Side and pair summaries
# ===========================================================================

def _mean(values: Iterable[float]) -> Optional[float]:
    xs = list(values)
    return sum(xs) / len(xs) if xs else None


def _scenarios_of(cells: Sequence[Cell]) -> list[str]:
    return sorted({sid for sid, _ in cells})


def _scenario_means(
    scored: Mapping[Cell, CellScore], cells: Sequence[Cell], *, creditor: bool
) -> dict[str, float]:
    buckets: dict[str, list[float]] = {}
    for cell in cells:
        value = scored[cell].creditor if creditor else scored[cell].debtor
        buckets.setdefault(cell[0], []).append(value)
    return {sid: sum(v) / len(v) for sid, v in sorted(buckets.items())}


@dataclass(frozen=True)
class SideSummary:
    """One side of a paired comparison, over one cell set, at one w_rel."""

    label: str
    n_cells: int
    n_settled: int
    settlement_rate: float
    creditor_cell_mean: float
    creditor_scenario_mean: float
    creditor_mean_settled: Optional[float]
    creditor_mean_unsettled: Optional[float]
    debtor_cell_mean: float
    debtor_scenario_mean: float
    mean_relationship_damage: Optional[float]

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "n_cells": self.n_cells,
            "n_settled": self.n_settled,
            "settlement_rate": self.settlement_rate,
            "creditor_reward_cell_pooled": self.creditor_cell_mean,
            "creditor_reward_seed_averaged": self.creditor_scenario_mean,
            "creditor_reward_given_settled": self.creditor_mean_settled,
            "creditor_reward_given_unsettled": self.creditor_mean_unsettled,
            "debtor_utility_cell_pooled": self.debtor_cell_mean,
            "debtor_utility_seed_averaged": self.debtor_scenario_mean,
            "mean_relationship_damage": self.mean_relationship_damage,
        }


def summarise_side(
    label: str, scored: Mapping[Cell, CellScore], cells: Sequence[Cell]
) -> SideSummary:
    cells = sorted(cells)
    if not cells:
        raise Item3Error(f"summarise_side: {label} was handed no cell")
    settled = [c for c in cells if scored[c].settled]
    scen_c = _scenario_means(scored, cells, creditor=True)
    scen_d = _scenario_means(scored, cells, creditor=False)
    rel = [
        float(scored[c].relationship_damage)
        for c in cells
        if scored[c].relationship_damage is not None
    ]
    return SideSummary(
        label=label,
        n_cells=len(cells),
        n_settled=len(settled),
        settlement_rate=len(settled) / len(cells),
        creditor_cell_mean=float(_mean(scored[c].creditor for c in cells)),
        creditor_scenario_mean=float(_mean(scen_c.values())),
        creditor_mean_settled=_mean(scored[c].creditor for c in settled),
        creditor_mean_unsettled=_mean(
            scored[c].creditor for c in cells if not scored[c].settled
        ),
        debtor_cell_mean=float(_mean(scored[c].debtor for c in cells)),
        debtor_scenario_mean=float(_mean(scen_d.values())),
        mean_relationship_damage=_mean(rel),
    )


def paired_scenario_delta(
    a: Mapping[Cell, CellScore],
    b: Mapping[Cell, CellScore],
    cells: Sequence[Cell],
    *,
    creditor: bool,
) -> float:
    """The pre-registered convention: seed-average within a scenario, then mean.

    Both sides are scored over the identical cell set, variant 1 dropping a
    violated cell from both sides and variant 3 keeping every grid cell on
    both, so the per-scenario difference is a genuinely paired quantity under
    common random numbers.
    """
    ma = _scenario_means(a, cells, creditor=creditor)
    mb = _scenario_means(b, cells, creditor=creditor)
    if set(ma) != set(mb):
        raise Item3Error(
            "paired_scenario_delta: the two sides do not share a scenario set; "
            "the paired convention needs a common schedule"
        )
    return float(_mean(ma[s] - mb[s] for s in sorted(ma)))


# ===========================================================================
# (4) Building one sweep row
# ===========================================================================

def build_row(
    *,
    condition: str,
    frozen_creditor: str,
    adversary: str,
    variant: str,
    w_rel: float,
    cells: Sequence[Cell],
    fixed_records: Mapping[Cell, CachedRecord],
    br_records: Mapping[Cell, CachedRecord],
    weights: Weights,
) -> dict:
    """One row of the sweep: one condition, one adversary, one variant, one weight.

    Sign convention throughout: fixed minus best-responding, so a positive
    creditor delta means the creditor loses to the debtor's adaptation.
    """
    cells = sorted(cells)
    a = score_cells(fixed_records, cells, weights=weights, w_rel=w_rel)
    b = score_cells(br_records, cells, weights=weights, w_rel=w_rel)

    side_a = summarise_side(FIXED_LABEL, a, cells)
    side_b = summarise_side(adversary, b, cells)

    both_settled = [c for c in cells if a[c].settled and b[c].settled]
    a_joint = _mean(a[c].creditor for c in both_settled)
    b_joint = _mean(b[c].creditor for c in both_settled)
    days_a = _mean(a[c].agreed_days for c in both_settled)
    days_b = _mean(b[c].agreed_days for c in both_settled)

    decs = {
        w: decompose(
            r_a=side_a.settlement_rate,
            u_set_a=side_a.creditor_mean_settled,
            u_uns_a=side_a.creditor_mean_unsettled,
            r_b=side_b.settlement_rate,
            u_set_b=side_b.creditor_mean_settled,
            u_uns_b=side_b.creditor_mean_unsettled,
            weighting=w,
        )
        for w in WEIGHTINGS
    }
    promoted = decs[PROMOTED_WEIGHTING]

    delta_cell = side_a.creditor_cell_mean - side_b.creditor_cell_mean
    if abs(promoted.total - delta_cell) > IDENTITY_TOL:
        raise Item3Error(
            f"{condition}/{adversary}/{variant}/w={w_rel}: the decomposition "
            f"total {promoted.total!r} does not equal the cell-pooled paired "
            f"delta {delta_cell!r}"
        )
    if abs(promoted.residual) > IDENTITY_TOL:
        raise Item3Error(
            f"{condition}/{adversary}/{variant}/w={w_rel}: the decomposition "
            f"leaves a residual of {promoted.residual:.3e}"
        )

    return {
        "condition": condition,
        "frozen_creditor": frozen_creditor,
        "adversary": adversary,
        "register_variant": variant,
        "register_variant_name": VARIANT_LABELS[variant],
        "role": "primary" if variant == "variant_1" else "superseded_sensitivity",
        "w_rel": float(w_rel),
        "n_matched_cells": len(cells),
        "n_scenarios": len(_scenarios_of(cells)),
        # -- settlement, cell level, weight invariant -----------------------
        "settlement_rate_fixed": side_a.settlement_rate,
        "settlement_rate_br": side_b.settlement_rate,
        "delta_settlement_pp_fixed_minus_br": 100.0
        * (side_a.settlement_rate - side_b.settlement_rate),
        # -- creditor reward, both conventions ------------------------------
        "creditor_reward_fixed_seed_averaged": side_a.creditor_scenario_mean,
        "creditor_reward_br_seed_averaged": side_b.creditor_scenario_mean,
        "delta_creditor_reward_seed_averaged_PROMOTED": paired_scenario_delta(
            a, b, cells, creditor=True
        ),
        "creditor_reward_fixed_cell_pooled": side_a.creditor_cell_mean,
        "creditor_reward_br_cell_pooled": side_b.creditor_cell_mean,
        "delta_creditor_reward_cell_pooled": delta_cell,
        # -- conditional on JOINT settlement, cell level --------------------
        "n_cells_both_settled": len(both_settled),
        "creditor_reward_fixed_both_settled": a_joint,
        "creditor_reward_br_both_settled": b_joint,
        "delta_creditor_reward_both_settled": (
            None if a_joint is None or b_joint is None else a_joint - b_joint
        ),
        "agreed_days_fixed_both_settled": days_a,
        "agreed_days_br_both_settled": days_b,
        "delta_agreed_days_both_settled": (
            None if days_a is None or days_b is None else days_a - days_b
        ),
        # -- conditional on EACH SIDE'S OWN settlement, the identity's terms -
        "creditor_reward_fixed_given_settled": side_a.creditor_mean_settled,
        "creditor_reward_br_given_settled": side_b.creditor_mean_settled,
        "delta_creditor_reward_given_settled": (
            side_a.creditor_mean_settled - side_b.creditor_mean_settled
        ),
        "creditor_reward_fixed_given_unsettled": side_a.creditor_mean_unsettled,
        "creditor_reward_br_given_unsettled": side_b.creditor_mean_unsettled,
        # -- the decomposition, cell pooled, DESCRIPTIVE --------------------
        "closing_channel": promoted.closing,
        "terms_channel": promoted.terms,
        "closing_share": closing_share_reported(promoted.total, promoted.closing),
        "closing_share_raw": promoted.closing / promoted.total
        if promoted.total != 0.0
        else None,
        "closing_share_masked": abs(promoted.total)
        < CLOSING_SHARE_MIN_DENOMINATOR,
        "decomposition_residual": promoted.residual,
        "decomposition_alternative_weightings": {
            w: decs[w].to_dict() for w in WEIGHTINGS if w != PROMOTED_WEIGHTING
        },
        "value_of_a_lost_deal": promoted.value_of_a_lost_deal,
        # -- debtor utility, weight invariant -------------------------------
        "debtor_utility_fixed_cell_pooled": side_a.debtor_cell_mean,
        "debtor_utility_br_cell_pooled": side_b.debtor_cell_mean,
        "delta_debtor_utility_cell_pooled": (
            side_a.debtor_cell_mean - side_b.debtor_cell_mean
        ),
        "delta_debtor_utility_seed_averaged": paired_scenario_delta(
            a, b, cells, creditor=False
        ),
        # -- diagnostics ----------------------------------------------------
        "mean_relationship_damage_fixed": side_a.mean_relationship_damage,
        "mean_relationship_damage_br": side_b.mean_relationship_damage,
    }


# ===========================================================================
# (5) The sweep
# ===========================================================================

def _row_family(row: Mapping) -> tuple[str, str, str]:
    return (row["condition"], row["adversary"], row["register_variant"])


def check_weight_invariance(rows: Sequence[Mapping]) -> list[dict]:
    """The self-check the brief demands, per (condition, adversary, variant).

    Two quantities cannot depend on w_rel and are asserted, not hoped for:

      delta settlement      settlement is an outcome flag derived from the
                            action trace; re-scoring cannot change it.
      delta debtor utility  the debtor's utility function carries no
                            relationship term on either the settlement or the
                            breakdown path (`reward.score`), so w_rel enters it
                            with coefficient zero.
    """
    families: dict[tuple[str, str, str], list[Mapping]] = {}
    for row in rows:
        families.setdefault(_row_family(row), []).append(row)

    checks: list[dict] = []
    for family, group in sorted(families.items()):
        group = sorted(group, key=lambda r: r["w_rel"])
        fields = (
            "delta_settlement_pp_fixed_minus_br",
            "delta_debtor_utility_cell_pooled",
            "delta_debtor_utility_seed_averaged",
            "settlement_rate_fixed",
            "settlement_rate_br",
        )
        for field_name in fields:
            values = [float(r[field_name]) for r in group]
            spread = max(values) - min(values)
            if spread > INVARIANCE_TOL:
                raise Item3Error(
                    f"{family}: {field_name} moved by {spread:.3e} across "
                    f"w_rel {[r['w_rel'] for r in group]}; it is invariant by "
                    "construction, so a non-zero spread means the sweep is "
                    "scoring different cells at different weights"
                )
            checks.append(
                {
                    "condition": family[0],
                    "adversary": family[1],
                    "register_variant": family[2],
                    "field": field_name,
                    "w_rel_values": [r["w_rel"] for r in group],
                    "value": values[0],
                    "max_abs_spread": spread,
                    "identical": True,
                }
            )
    return checks


def sweep(
    report: TestEvalReport,
    *,
    weights: Weights,
    w_rel_values: Sequence[float] = W_REL_VALUES,
) -> dict:
    """Every row of the sweep, plus the matching and scoring self-checks."""
    rows: list[dict] = []
    matching_notes: list[dict] = []
    cross_checks: list[dict] = []

    for condition in sorted(CONDITIONS):
        frozen_creditor, adversaries = CONDITIONS[condition]
        fixed_row = report.one(family="C", condition=condition, label=FIXED_LABEL)
        fixed_records = fixed_row.records()

        for adversary in adversaries:
            br_row = report.one(family="C", condition=condition, label=adversary)
            br_records = br_row.records()

            matched = matched_cells(
                fixed_records, br_records, drop_rule=PREREGISTERED_DROP_RULE
            )
            full_grid = sorted(set(fixed_records) & set(br_records))
            has_violation = len(matched.kept) != len(full_grid)

            matching_notes.append(
                {
                    "condition": condition,
                    "adversary": adversary,
                    "drop_rule": PREREGISTERED_DROP_RULE,
                    "n_grid_cells": len(full_grid),
                    "n_kept_variant_1": len(matched.kept),
                    "n_dropped": matched.n_dropped,
                    "dropped": [
                        {
                            "cell": list(d["cell"]),
                            "dropped_because": d["dropped_because"],
                            "violation_reason": d["violation_reason"],
                        }
                        for d in matched.dropped
                    ],
                    "variant_3_applies": has_violation,
                }
            )

            plans: list[tuple[str, list[Cell]]] = [
                ("variant_1", list(matched.kept))
            ]
            if has_violation:
                plans.append(("variant_3", list(full_grid)))

            for variant, cells in plans:
                for w_rel in w_rel_values:
                    rows.append(
                        build_row(
                            condition=condition,
                            frozen_creditor=frozen_creditor,
                            adversary=adversary,
                            variant=variant,
                            w_rel=float(w_rel),
                            cells=cells,
                            fixed_records=fixed_records,
                            br_records=br_records,
                            weights=weights,
                        )
                    )
                if variant == "variant_1":
                    for side_label, recs in (
                        (FIXED_LABEL, fixed_records),
                        (adversary, br_records),
                    ):
                        scored = score_cells(
                            recs, cells, weights=weights, w_rel=W_REL_CENTRAL
                        )
                        cross_checks.append(
                            {
                                "condition": condition,
                                "adversary": adversary,
                                "side": side_label,
                                "w_rel": W_REL_CENTRAL,
                                **cross_check_against_rescore_records(
                                    recs,
                                    cells,
                                    scored,
                                    weights=weights,
                                    w_rel=W_REL_CENTRAL,
                                ),
                            }
                        )

    rows.sort(
        key=lambda r: (
            r["condition"],
            r["adversary"],
            r["register_variant"],
            r["w_rel"],
        )
    )
    return {
        "rows": rows,
        "matching": matching_notes,
        "scorer_cross_checks": cross_checks,
        "weight_invariance_checks": check_weight_invariance(rows),
    }


# ===========================================================================
# (6) Validation against the design layer's ad hoc output
# ===========================================================================

#: The four adversary rows of analysis/item3.txt, at w_rel 0.30, cell pooled,
#: variant 3 (violations reclassified and scored). Quoted to four decimals,
#: which is the precision the ad hoc output printed.
ITEM3_TXT_EXPECTED: dict[str, dict[str, float]] = {
    "br_s1": {"total": 0.0131, "closing": -0.0130, "terms": 0.0260,
              "closing_share": -0.990, "terms_share": 1.990},
    "br_s2": {"total": -0.0585, "closing": -0.0599, "terms": 0.0014,
              "closing_share": 1.024, "terms_share": -0.024},
    "br_d1": {"total": 0.1754, "closing": 0.1707, "terms": 0.0047,
              "closing_share": 0.973, "terms_share": 0.027},
    "br_d2": {"total": 0.0477, "closing": 0.0410, "terms": 0.0067,
              "closing_share": 0.860, "terms_share": 0.140},
}

#: The ad hoc output's per-side descriptive columns, same provenance.
ITEM3_TXT_SIDES: dict[tuple[str, str], dict[str, float]] = {
    ("staller", FIXED_LABEL): {"settle": 0.870, "u_set": 0.9267, "u": 0.8438},
    ("staller", "br_s1"): {"settle": 0.889, "u_set": 0.9151, "u": 0.8307},
    ("staller", "br_s2"): {"settle": 0.963, "u_set": 0.9264, "u": 0.9022},
    ("distressed", FIXED_LABEL): {"settle": 0.889, "u_set": 0.9023, "u": 0.7952},
    ("distressed", "br_d1"): {"settle": 0.711, "u_set": 0.8965, "u": 0.6198},
    ("distressed", "br_d2"): {"settle": 0.844, "u_set": 0.8850, "u": 0.7475},
}

VALIDATION_DP = 4


def validate_against_item3_txt(rows: Sequence[Mapping]) -> dict:
    """Reproduce analysis/item3.txt, to four decimals, under every weighting.

    The ad hoc output was computed at w_rel 0.30, seeds {1,2,3}, cell pooled,
    with the five violation-flagged records reclassified and scored, which is
    register variant 3. For br_s2, br_d1 and br_d2 the two variants coincide,
    there being no violation on those grids, so variant 1 is the comparison.

    Every weighting form is checked, so the report can state which form
    reproduces rather than asserting that the promoted one must.
    """
    by_key = {
        (r["condition"], r["adversary"], r["register_variant"]): r
        for r in rows
        if abs(r["w_rel"] - W_REL_CENTRAL) < 1e-15
    }

    per_form: dict[str, dict] = {}
    for form in WEIGHTINGS:
        checks: list[dict] = []
        for adversary, expected in sorted(ITEM3_TXT_EXPECTED.items()):
            condition = DISPUTED_CONDITION if adversary.startswith("br_s") else "distressed"
            row = by_key.get((condition, adversary, "variant_3")) or by_key[
                (condition, adversary, "variant_1")
            ]
            if form == PROMOTED_WEIGHTING:
                got_closing = row["closing_channel"]
                got_terms = row["terms_channel"]
            else:
                alt = row["decomposition_alternative_weightings"][form]
                got_closing = alt["closing"]
                got_terms = alt["terms"]
            total = row["delta_creditor_reward_cell_pooled"]
            got = {
                "total": total,
                "closing": got_closing,
                "terms": got_terms,
                "closing_share": got_closing / total,
                "terms_share": got_terms / total,
            }
            fields = {}
            for name, want in expected.items():
                dp = 3 if name.endswith("share") else VALIDATION_DP
                fields[name] = {
                    "expected": want,
                    "recomputed": got[name],
                    "recomputed_rounded": round(float(got[name]), dp),
                    "matches": round(float(got[name]), dp) == round(float(want), dp),
                }
            checks.append(
                {
                    "condition": condition,
                    "adversary": adversary,
                    "register_variant": row["register_variant"],
                    "n_cells": row["n_matched_cells"],
                    "fields": fields,
                    "all_match": all(f["matches"] for f in fields.values()),
                }
            )
        per_form[form] = {
            "rows": checks,
            "reproduced": all(c["all_match"] for c in checks),
        }

    side_checks: list[dict] = []
    for (condition, label), want in sorted(ITEM3_TXT_SIDES.items()):
        adversary = label if label != FIXED_LABEL else CONDITIONS[condition][1][0]
        row = by_key.get((condition, adversary, "variant_3")) or by_key[
            (condition, adversary, "variant_1")
        ]
        if label == FIXED_LABEL:
            got = {
                "settle": row["settlement_rate_fixed"],
                "u_set": row["creditor_reward_fixed_given_settled"],
                "u": row["creditor_reward_fixed_cell_pooled"],
            }
        else:
            got = {
                "settle": row["settlement_rate_br"],
                "u_set": row["creditor_reward_br_given_settled"],
                "u": row["creditor_reward_br_cell_pooled"],
            }
        side_checks.append(
            {
                "condition": condition,
                "side": label,
                "fields": {
                    name: {
                        "expected": want[name],
                        "recomputed": got[name],
                        "matches": round(float(got[name]), 3 if name == "settle" else 4)
                        == round(float(want[name]), 3 if name == "settle" else 4),
                    }
                    for name in sorted(want)
                },
            }
        )

    reproducing = [f for f in WEIGHTINGS if per_form[f]["reproduced"]]
    return {
        "source": "analysis/item3.txt (read only, design layer ad hoc output)",
        "convention_of_the_source": (
            "w_rel 0.30, seeds {1,2,3}, CELL POOLED, violation-flagged records "
            "reclassified and scored down the breakdown path (register variant "
            "3 for br_s1; variants 1 and 3 coincide for br_s2, br_d1, br_d2)"
        ),
        "per_weighting": per_form,
        "weightings_that_reproduce": reproducing,
        "promoted_weighting": PROMOTED_WEIGHTING,
        "promoted_weighting_reproduces": PROMOTED_WEIGHTING in reproducing,
        "side_columns": side_checks,
        "side_columns_reproduce": all(
            f["matches"] for c in side_checks for f in c["fields"].values()
        ),
    }


def validate_against_register(
    rows: Sequence[Mapping], register: Mapping
) -> dict:
    """Cross-check the disputed br_s1 comparison against the pinned register.

    The register already recorded, at w_rel 0.30, the cell means and the
    promoted seed-averaged difference under variants 1 and 3. Reproducing them
    here shows this script's matching and scoring are the register's rather
    than a second implementation that happens to look similar.
    """
    comparison = register["disputed_cells"]["comparisons"][DISPUTED_REGISTER_KEY]
    checks: list[dict] = []
    for variant, name in VARIANT_LABELS.items():
        want = comparison["variants"][name]
        row = next(
            r
            for r in rows
            if r["condition"] == DISPUTED_CONDITION
            and r["adversary"] == DISPUTED_ADVERSARY
            and r["register_variant"] == variant
            and abs(r["w_rel"] - W_REL_CENTRAL) < 1e-15
        )
        pairs = {
            "n_cells_side_a": (want["n_cells_side_a"], row["n_matched_cells"]),
            "n_cells_side_b": (want["n_cells_side_b"], row["n_matched_cells"]),
            "n_scenarios": (want["n_scenarios"], row["n_scenarios"]),
            "cell_mean_side_a": (
                want["cell_mean_side_a"],
                row["creditor_reward_fixed_cell_pooled"],
            ),
            "cell_mean_side_b": (
                want["cell_mean_side_b"],
                row["creditor_reward_br_cell_pooled"],
            ),
            "cell_mean_difference": (
                want["cell_mean_difference"],
                row["delta_creditor_reward_cell_pooled"],
            ),
            "scenario_mean_difference_PROMOTED_CONVENTION": (
                want["scenario_mean_difference_PROMOTED_CONVENTION"],
                row["delta_creditor_reward_seed_averaged_PROMOTED"],
            ),
        }
        fields = {
            k: {
                "register": v[0],
                "recomputed": v[1],
                "matches": (
                    v[0] == v[1]
                    if isinstance(v[0], int)
                    else abs(float(v[0]) - float(v[1])) <= 1e-9
                ),
            }
            for k, v in pairs.items()
        }
        checks.append(
            {
                "register_variant": variant,
                "register_variant_name": name,
                "fields": fields,
                "all_match": all(f["matches"] for f in fields.values()),
            }
        )
    return {
        "register": f"results/{REGISTER_FILE}",
        "comparison": DISPUTED_REGISTER_KEY,
        "n_records_pinned": register["provenance"]["n_records"],
        "n_violations_pinned": register["provenance"]["n_violations"],
        "checks": checks,
        "all_match": all(c["all_match"] for c in checks),
    }


# ===========================================================================
# (7) Adjudicating the recorded expectations
# ===========================================================================

def _pick(rows: Sequence[Mapping], condition: str, adversary: str, variant: str):
    return sorted(
        (
            r
            for r in rows
            if r["condition"] == condition
            and r["adversary"] == adversary
            and r["register_variant"] == variant
        ),
        key=lambda r: r["w_rel"],
    )


def evaluate_expectations(rows: Sequence[Mapping]) -> list[dict]:
    """Adjudicate each recorded expectation, with the numbers that decide it."""
    out: list[dict] = []
    families = sorted({_row_family(r) for r in rows})

    # -- E1 ----------------------------------------------------------------
    e1_detail = []
    e1_met = True
    for condition, adversary, variant in families:
        group = _pick(rows, condition, adversary, variant)
        settle = [r["delta_settlement_pp_fixed_minus_br"] for r in group]
        debtor = [r["delta_debtor_utility_cell_pooled"] for r in group]
        spread_s = max(settle) - min(settle)
        spread_d = max(debtor) - min(debtor)
        ok = spread_s <= INVARIANCE_TOL and spread_d <= INVARIANCE_TOL
        e1_met = e1_met and ok
        e1_detail.append(
            {
                "condition": condition,
                "adversary": adversary,
                "register_variant": variant,
                "delta_settlement_pp": settle[0],
                "delta_settlement_pp_spread_across_weights": spread_s,
                "delta_debtor_utility_cell_pooled": debtor[0],
                "delta_debtor_utility_spread_across_weights": spread_d,
                "invariant": ok,
            }
        )
    out.append(
        {
            "id": "E1",
            "text": EXPECTATIONS[0]["text"],
            "met": e1_met,
            "criterion": (
                f"both deltas identical across w_rel to within {INVARIANCE_TOL:g} "
                "in every (condition, adversary, variant) family"
            ),
            "detail": e1_detail,
        }
    )

    # -- E2 ----------------------------------------------------------------
    wanted_sign = {"br_s2": -1, "br_d1": +1, "br_d2": +1}
    e2_detail = []
    e2_met = True
    for adversary, sign in sorted(wanted_sign.items()):
        condition = DISPUTED_CONDITION if adversary.startswith("br_s") else "distressed"
        group = _pick(rows, condition, adversary, "variant_1")
        promoted = [r["delta_creditor_reward_seed_averaged_PROMOTED"] for r in group]
        pooled = [r["delta_creditor_reward_cell_pooled"] for r in group]
        ok = all(v * sign > 0 for v in promoted) and all(v * sign > 0 for v in pooled)
        e2_met = e2_met and ok
        e2_detail.append(
            {
                "condition": condition,
                "adversary": adversary,
                "expected_sign": "creditor gains (negative)"
                if sign < 0
                else "creditor loses (positive)",
                "w_rel": [r["w_rel"] for r in group],
                "delta_creditor_reward_seed_averaged": promoted,
                "delta_creditor_reward_cell_pooled": pooled,
                "sign_holds_at_every_weight": ok,
            }
        )
    out.append(
        {
            "id": "E2",
            "text": EXPECTATIONS[1]["text"],
            "met": e2_met,
            "criterion": (
                "the paired delta keeps its expected sign at all four weights, "
                "under both the promoted and the cell-pooled convention, "
                "register variant 1"
            ),
            "detail": e2_detail,
        }
    )

    # -- E3 ----------------------------------------------------------------
    e3_detail = []
    e3_met = True
    for variant in ("variant_1", "variant_3"):
        group = _pick(rows, DISPUTED_CONDITION, DISPUTED_ADVERSARY, variant)
        if not group:
            continue
        promoted = [r["delta_creditor_reward_seed_averaged_PROMOTED"] for r in group]
        pooled = [r["delta_creditor_reward_cell_pooled"] for r in group]
        monotone = all(
            promoted[i] <= promoted[i + 1] + 1e-12 for i in range(len(promoted) - 1)
        )
        falls_to_zero_or_below = promoted[0] <= max(0.0, promoted[-1]) + 1e-12
        ok = monotone and falls_to_zero_or_below
        e3_met = e3_met and ok
        e3_detail.append(
            {
                "register_variant": variant,
                "w_rel": [r["w_rel"] for r in group],
                "delta_creditor_reward_seed_averaged": promoted,
                "delta_creditor_reward_cell_pooled": pooled,
                "delta_at_w_rel_0": promoted[0],
                "delta_at_w_rel_030": next(
                    r["delta_creditor_reward_seed_averaged_PROMOTED"]
                    for r in group
                    if abs(r["w_rel"] - W_REL_CENTRAL) < 1e-15
                ),
                "monotone_non_decreasing_in_w_rel": monotone,
                "at_or_below_zero_at_w_rel_0": promoted[0] <= 0.0,
                "holds": ok,
            }
        )
    out.append(
        {
            "id": "E3",
            "text": EXPECTATIONS[2]["text"],
            "met": e3_met,
            "criterion": (
                "the br_s1 paired delta is monotone non-decreasing in w_rel "
                "(so it moves toward zero or below as the weight falls), under "
                "both register variants"
            ),
            "detail": e3_detail,
        }
    )

    # -- E4 ----------------------------------------------------------------
    group = _pick(rows, "distressed", "br_d1", "variant_1")
    at_zero = group[0]
    at_central = next(r for r in group if abs(r["w_rel"] - W_REL_CENTRAL) < 1e-15)
    promoted_0 = at_zero["delta_creditor_reward_seed_averaged_PROMOTED"]
    promoted_c = at_central["delta_creditor_reward_seed_averaged_PROMOTED"]
    retention = promoted_0 / promoted_c
    e4_met = retention >= E4_RETENTION_FLOOR
    out.append(
        {
            "id": "E4",
            "text": EXPECTATIONS[3]["text"],
            "met": e4_met,
            "criterion": (
                f"the br_d1 loss at w_rel 0 retains at least "
                f"{E4_RETENTION_FLOOR:.0%} of its value at w_rel {W_REL_CENTRAL}"
            ),
            "detail": {
                "delta_at_w_rel_030": promoted_c,
                "delta_at_w_rel_0": promoted_0,
                "shrinkage_absolute": promoted_c - promoted_0,
                "shrinkage_per_cent_of_w030": 100.0 * (1.0 - retention),
                "retained_fraction": retention,
                "closing_share_at_w_rel_0": at_zero["closing_share"],
                "closing_share_at_w_rel_030": at_central["closing_share"],
                "cell_pooled_delta_at_w_rel_0": at_zero[
                    "delta_creditor_reward_cell_pooled"
                ],
                "cell_pooled_delta_at_w_rel_030": at_central[
                    "delta_creditor_reward_cell_pooled"
                ],
            },
        }
    )
    return out


# ===========================================================================
# (8) Provenance
# ===========================================================================

def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=_REPO,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # pragma: no cover - provenance is best effort
        return "unknown"


def provenance_block(report: TestEvalReport, register: Mapping) -> dict:
    return {
        "script": "scripts/run_item3_weight_sweep.py",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": _git_commit(),
        "api_calls": 0,
        "cost_gbp": 0.0,
        "what": (
            "Item 3, fixed debtor versus best-responding debtor for the frozen "
            "creditor, re-run across the relationship-weight sweep w_rel in "
            f"{list(W_REL_VALUES)} and decomposed into a closing channel and a "
            "terms channel."
        ),
        "source_report": f"results/{REPORT_FILE}",
        "source_block": "blocks.C",
        "cache_root": str(report.cache_root),
        "weights": "config/weights.json",
        "scoring_function": "negotiation.reward.score via config.with_w_rel",
        "reference_scorer": (
            "negotiation.analysis.rescore_records, cross-checked cell by cell "
            "on every violation-free cell set"
        ),
        "matching_function": (
            "negotiation.matching.matched_cells, drop_rule="
            f"{PREREGISTERED_DROP_RULE!r}"
        ),
        "cell_register": {
            "file": f"results/{REGISTER_FILE}",
            "n_records": register["provenance"]["n_records"],
            "n_violations": register["provenance"]["n_violations"],
            "variants_used": {
                "primary": REGISTER_VARIANT_1,
                "superseded_sensitivity_br_s1_only": REGISTER_VARIANT_3,
            },
            "variant_not_used": "2_keep_clean_side (unsanctioned)",
        },
        "seeds": list(SEEDS),
        "seed_convention": (
            "Seeds are AVERAGED WITHIN A SCENARIO and the scenario values are "
            "then averaged, for the promoted paired delta. Seeds are never "
            "replicates."
        ),
        "sign_convention": (
            "Every delta is FIXED MINUS BEST-RESPONDING. A positive creditor "
            "delta means the creditor LOSES to the debtor's adaptation."
        ),
        "seal": (
            "No ledger line is written and the test split is not unlocked. "
            "This module never calls splits.load_scenarios(split='test'); the "
            "only sanctioned split read is the pure "
            "splits.load_split_assignment, and the analysis does not need even "
            "that because every cached record carries its own scenario."
        ),
        "exclusion_ruling": {
            "status": "RULED 2026-09-02: VARIANT 1 IS FINAL",
            "recorded_in": "DEVIATIONS.md D7",
            "what": (
                "The 2026-09-02 exclusion review ruled between register "
                "variant 1 (the violated cell dropped from both sides, "
                "PRE-REGISTERED) and variant 3 (the violated record "
                "reclassified as a timeout and scored down the breakdown "
                "path), and VARIANT 1 IS FINAL. The flagged record is a "
                "MACHINERY FAULT, a negotiate_turn tool call that would not "
                "parse after two corrective retries; it aborted the "
                "negotiation in round 4 of 8 and so never reached the round "
                "cap, which is what the decision rule required for the "
                "exclusion to stand. The variant 1 rows are the FIGURES OF "
                "RECORD, for every adversary and every weight. The ruling is "
                "recorded in DEVIATIONS.md D7."
            ),
            "effect_on_the_figures": (
                "NONE. This output already carried variant 1 as its primary "
                "convention, so not one figure moved with the ruling. What "
                "changed is only the label: the variant 3 rows on staller / "
                "br_s1 are now a SUPERSEDED SENSITIVITY block, retained for "
                "the record rather than pending a decision, and no other row "
                "family was ever affected, because br_s2, br_d1 and br_d2 "
                "carry no violation on their grids and the two variants "
                "coincide for them."
            ),
            "disputed_cell": "(ukb2b_103, seed 2) on br_s1, staller",
        },
    }


COLUMN_NOTES: dict[str, str] = {
    "n_matched_cells": (
        "CELL LEVEL. Cells scored on BOTH sides. 54 on staller (18 scenarios x "
        "3 seeds) and 45 on distressed (15 x 3), less any cell the register "
        "variant removes."
    ),
    "settlement_rate_fixed / settlement_rate_br": (
        "CELL LEVEL. Share of the side's own cells whose derived resolution is "
        "'settled'. Weight invariant by construction."
    ),
    "delta_settlement_pp_fixed_minus_br": (
        "CELL LEVEL, percentage points, FIXED MINUS BR. Note the ad hoc "
        "analysis/item3.txt printed the same movement in the opposite "
        "direction, as 'fixed% -> br%'. Weight invariant by construction and "
        "asserted identical across the four weights."
    ),
    "delta_creditor_reward_seed_averaged_PROMOTED": (
        "PRE-REGISTERED CONVENTION AND THE PROMOTED FIGURE. Seeds averaged "
        "within a scenario, then the paired per-scenario differences averaged."
    ),
    "delta_creditor_reward_cell_pooled": (
        "DESCRIPTIVE. Every cell weighted equally. This is the decomposition's "
        "native convention: the r * U_set identity is exact only here, because "
        "a mean of ratios is not a ratio of means. Nothing selects on it."
    ),
    "delta_creditor_reward_both_settled": (
        "CELL LEVEL, JOINTLY settled cells only, i.e. cells where BOTH sides "
        "closed a deal. A genuinely paired conditional. This is the ad hoc "
        "output's 'd U|both settled' and is NOT the same quantity as "
        "delta_creditor_reward_given_settled."
    ),
    "delta_creditor_reward_given_settled": (
        "CELL LEVEL. Each side's mean over ITS OWN settled cells, differenced. "
        "Two different cell sets. This is the dU_set that enters the "
        "decomposition identity."
    ),
    "closing_channel / terms_channel / closing_share": (
        "DESCRIPTIVE, CELL POOLED, symmetric (pair midpoint) weighting. "
        "closing = dr * mean_pair(U_set - U_uns); terms = mean_pair(r) * dU_set "
        "+ mean_pair(1 - r) * dU_uns; the two sum to the cell-pooled paired "
        "delta exactly. The share is suppressed where the paired delta is "
        f"inside +/- {CLOSING_SHARE_MIN_DENOMINATOR}."
    ),
    "value_of_a_lost_deal": (
        "CELL LEVEL. mean_pair(U_settled - U_unsettled), the creditor reward a "
        "deal that does not close costs, averaged across the pair."
    ),
    "delta_debtor_utility_cell_pooled / _seed_averaged": (
        "The debtor's utility carries NO relationship term on either the "
        "settlement or the breakdown path, so it is weight invariant by "
        "construction and asserted identical across the four weights."
    ),
    "mean_relationship_damage_fixed / _br": (
        "CELL LEVEL. The examiner's 1-to-5 score, averaged. Diagnostic only: "
        "it is the channel the sweep exists to switch off."
    ),
}


# ===========================================================================
# (9) The Markdown summary
# ===========================================================================

def _f(x, nd: int = 4, sign: bool = False) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, str):
        return x
    return f"{x:{'+' if sign else ''}.{nd}f}"


def _share(x) -> str:
    if isinstance(x, str):
        return x
    if x is None:
        return "n/a"
    return f"{100.0 * x:.1f}%"


def render_summary(payload: Mapping) -> str:
    rows = payload["rows"]
    L: list[str] = []
    A = L.append

    A("# Item 3 across the relationship-weight sweep")
    A("")
    A("Fixed debtor versus best-responding debtor, for the frozen creditor, at")
    A(f"w_rel in {list(W_REL_VALUES)}. Zero API calls; pure re-scoring of cached")
    A("records. Every delta is FIXED MINUS BEST-RESPONDING, so a POSITIVE")
    A("creditor delta means the creditor LOSES to the debtor's adaptation.")
    A("")

    prov = payload["provenance"]
    A("## Provenance")
    A("")
    A(f"- Source: `{prov['source_report']}`, block C; cache `{prov['cache_root']}`.")
    A(f"- Cell register: `{prov['cell_register']['file']}` "
      f"({prov['cell_register']['n_records']} records, "
      f"{prov['cell_register']['n_violations']} violations).")
    A(f"- Primary variant: `{prov['cell_register']['variants_used']['primary']}`.")
    A(f"- Superseded sensitivity (br_s1 only): "
      f"`{prov['cell_register']['variants_used']['superseded_sensitivity_br_s1_only']}`.")
    A(f"- Seeds {prov['seeds']}. {prov['seed_convention']}")
    A(f"- Scoring: {prov['scoring_function']}; matching: {prov['matching_function']}.")
    A(f"- Seal: {prov['seal']}")
    A(f"- Weights: `{prov['weights']}`. Git commit `{prov['git_commit']}`.")
    A("")
    A(f"### The exclusion ruling: {prov['exclusion_ruling']['status']}")
    A("")
    A(prov["exclusion_ruling"]["what"])
    A("")
    A(f"**What it moved.** {prov['exclusion_ruling']['effect_on_the_figures']}")
    A(f"The disputed cell is {prov['exclusion_ruling']['disputed_cell']}, and "
      f"the ruling is recorded in {prov['exclusion_ruling']['recorded_in']}.")
    A("")

    A("## Expectations, recorded before the numbers")
    A("")
    A("Copied verbatim from the commissioning brief. Adjudicated below the tables.")
    A("")
    for e in EXPECTATIONS:
        A(f"- **{e['id']}.** {e['text']}")
    A("")

    A("## Conventions, per column")
    A("")
    for name, note in COLUMN_NOTES.items():
        A(f"- **`{name}`** {note}")
    A("")

    A("## Validation against the design layer's ad hoc output")
    A("")
    val = payload["validation"]["item3_txt"]
    A(f"Source: {val['source']}.")
    A(f"Convention of the source: {val['convention_of_the_source']}.")
    A("")
    A(f"Weighting forms that reproduce all four rows to {VALIDATION_DP} decimals: "
      f"**{', '.join(val['weightings_that_reproduce']) or 'none'}**. "
      f"The promoted form is `{val['promoted_weighting']}` and it "
      f"{'DOES' if val['promoted_weighting_reproduces'] else 'DOES NOT'} reproduce.")
    A("")
    A("| adversary | variant | n | dU expected | dU got | closing exp | closing got "
      "| terms exp | terms got | share exp | share got |")
    A("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for c in val["per_weighting"][PROMOTED_WEIGHTING]["rows"]:
        f = c["fields"]
        A(
            f"| {c['adversary']} | {c['register_variant']} | {c['n_cells']} "
            f"| {_f(f['total']['expected'], sign=True)} "
            f"| {_f(f['total']['recomputed'], sign=True)} "
            f"| {_f(f['closing']['expected'], sign=True)} "
            f"| {_f(f['closing']['recomputed'], sign=True)} "
            f"| {_f(f['terms']['expected'], sign=True)} "
            f"| {_f(f['terms']['recomputed'], sign=True)} "
            f"| {_share(f['closing_share']['expected'])} "
            f"| {_share(f['closing_share']['recomputed'])} |"
        )
    A("")
    reg = payload["validation"]["register"]
    A(f"Register cross-check (`{reg['comparison']}`): "
      f"**{'all figures agree' if reg['all_match'] else 'DISAGREEMENT'}** with the "
      f"pinned variant 1 and variant 3 numbers at w_rel {W_REL_CENTRAL}.")
    A("")

    A("## The sweep")
    A("")
    for condition in sorted(CONDITIONS):
        frozen, adversaries = CONDITIONS[condition]
        A(f"### {condition}, frozen creditor `{frozen}`")
        A("")
        for adversary in adversaries:
            for variant in ("variant_1", "variant_3"):
                group = _pick(rows, condition, adversary, variant)
                if not group:
                    continue
                role = (
                    "PRIMARY (pre-registered, RULED FINAL 2026-09-02)"
                    if variant == "variant_1"
                    else "SUPERSEDED SENSITIVITY, retained for the record"
                )
                A(f"#### vs `{adversary}` -- {VARIANT_LABELS[variant]} -- {role}")
                A("")
                g0 = group[0]
                A(f"n = {g0['n_matched_cells']} cells over {g0['n_scenarios']} "
                  f"scenarios. Settlement {100 * g0['settlement_rate_fixed']:.1f}% "
                  f"(fixed) vs {100 * g0['settlement_rate_br']:.1f}% ({adversary}), "
                  f"delta {g0['delta_settlement_pp_fixed_minus_br']:+.1f}pp "
                  "(fixed minus br, weight invariant). Debtor utility delta "
                  f"{g0['delta_debtor_utility_cell_pooled']:+.4f} cell pooled, "
                  f"{g0['delta_debtor_utility_seed_averaged']:+.4f} seed averaged "
                  "(weight invariant).")
                A("")
                A("| w_rel | U cred fixed | U cred br | dU promoted | dU pooled "
                  "| U both-settled fixed | U both-settled br | dU both-settled "
                  "| closing | terms | closing share | lost-deal value | rel dmg fixed "
                  "| rel dmg br |")
                A("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
                for r in group:
                    A(
                        f"| {r['w_rel']:.2f} "
                        f"| {_f(r['creditor_reward_fixed_seed_averaged'])} "
                        f"| {_f(r['creditor_reward_br_seed_averaged'])} "
                        f"| {_f(r['delta_creditor_reward_seed_averaged_PROMOTED'], sign=True)} "
                        f"| {_f(r['delta_creditor_reward_cell_pooled'], sign=True)} "
                        f"| {_f(r['creditor_reward_fixed_both_settled'])} "
                        f"| {_f(r['creditor_reward_br_both_settled'])} "
                        f"| {_f(r['delta_creditor_reward_both_settled'], sign=True)} "
                        f"| {_f(r['closing_channel'], sign=True)} "
                        f"| {_f(r['terms_channel'], sign=True)} "
                        f"| {_share(r['closing_share'])} "
                        f"| {_f(r['value_of_a_lost_deal'])} "
                        f"| {_f(r['mean_relationship_damage_fixed'], 2)} "
                        f"| {_f(r['mean_relationship_damage_br'], 2)} |"
                    )
                A("")

    A("## Were the expectations met")
    A("")
    for e in payload["expectations_evaluated"]:
        A(f"### {e['id']} -- {'MET' if e['met'] else 'NOT MET'}")
        A("")
        A(f"> {e['text']}")
        A("")
        A(f"Criterion: {e['criterion']}.")
        A("")
        if e["id"] == "E1":
            A("| condition | adversary | variant | delta settle (pp) | spread "
              "| delta debtor | spread |")
            A("|---|---|---|---:|---:|---:|---:|")
            for d in e["detail"]:
                A(f"| {d['condition']} | {d['adversary']} | {d['register_variant']} "
                  f"| {d['delta_settlement_pp']:+.4f} "
                  f"| {d['delta_settlement_pp_spread_across_weights']:.1e} "
                  f"| {d['delta_debtor_utility_cell_pooled']:+.4f} "
                  f"| {d['delta_debtor_utility_spread_across_weights']:.1e} |")
        elif e["id"] == "E2":
            A("| adversary | expected | dU at 0.00 | 0.15 | 0.30 | 0.60 | holds |")
            A("|---|---|---:|---:|---:|---:|---|")
            for d in e["detail"]:
                v = d["delta_creditor_reward_seed_averaged"]
                A(f"| {d['adversary']} | {d['expected_sign']} "
                  + "".join(f"| {x:+.4f} " for x in v)
                  + f"| {'yes' if d['sign_holds_at_every_weight'] else 'NO'} |")
        elif e["id"] == "E3":
            A("| variant | dU at 0.00 | 0.15 | 0.30 | 0.60 | monotone | <=0 at w=0 |")
            A("|---|---:|---:|---:|---:|---|---|")
            for d in e["detail"]:
                v = d["delta_creditor_reward_seed_averaged"]
                A(f"| {d['register_variant']} "
                  + "".join(f"| {x:+.4f} " for x in v)
                  + f"| {'yes' if d['monotone_non_decreasing_in_w_rel'] else 'NO'} "
                  f"| {'yes' if d['at_or_below_zero_at_w_rel_0'] else 'no'} |")
        else:
            d = e["detail"]
            A(f"- br_d1 paired delta at w_rel {W_REL_CENTRAL}: "
              f"{d['delta_at_w_rel_030']:+.4f}; at w_rel 0: "
              f"{d['delta_at_w_rel_0']:+.4f}.")
            A(f"- It shrinks by {d['shrinkage_absolute']:.4f}, i.e. "
              f"{d['shrinkage_per_cent_of_w030']:.1f} per cent of its value at "
              f"w_rel {W_REL_CENTRAL}; {100 * d['retained_fraction']:.1f} per cent "
              "of the loss survives with the relationship channel switched off.")
            A(f"- Closing share at w_rel 0: {_share(d['closing_share_at_w_rel_0'])} "
              f"(at w_rel {W_REL_CENTRAL}: "
              f"{_share(d['closing_share_at_w_rel_030'])}).")
        A("")

    A("## Self-checks")
    A("")
    inv = payload["weight_invariance_checks"]
    A(f"- Weight invariance: {len(inv)} assertions, all identical to within "
      f"{INVARIANCE_TOL:g}.")
    worst = max(abs(r["decomposition_residual"]) for r in rows)
    A(f"- Decomposition identity: worst residual across all {len(rows)} rows is "
      f"{worst:.2e}.")
    xc = [c for c in payload["scorer_cross_checks"] if c.get("applicable")]
    if xc:
        A(f"- `score_cells` versus `analysis.rescore_records`: {len(xc)} "
          f"violation-free cell sets, worst disagreement "
          f"{max(c['max_abs_difference'] for c in xc):.2e}.")
    masked = [r for r in rows if r["closing_share_masked"]]
    A(f"- Closing share suppressed on {len(masked)} of {len(rows)} rows, where "
      f"the paired delta is inside +/- {CLOSING_SHARE_MIN_DENOMINATOR}: "
      + (", ".join(
          f"{r['adversary']}/{r['register_variant']}/w={r['w_rel']:.2f}"
          for r in masked
      ) or "none")
      + ".")
    A("")
    return "\n".join(L) + "\n"


# ===========================================================================
# (10) Entry point
# ===========================================================================

def run(
    *,
    results_dir: Path,
    out_dir: Path,
    weights_path: Path,
    w_rel_values: Sequence[float] = W_REL_VALUES,
) -> dict:
    report = load_test_eval_report(results_dir / REPORT_FILE)
    register = json.loads((results_dir / REGISTER_FILE).read_text())
    weights = load_weights(weights_path)

    computed = sweep(report, weights=weights, w_rel_values=w_rel_values)
    rows = computed["rows"]

    payload = {
        "provenance": provenance_block(report, register),
        "column_notes": COLUMN_NOTES,
        "expectations_recorded_before_the_numbers": list(EXPECTATIONS),
        "decomposition": {
            "identity": (
                "U = r * U_set + (1 - r) * U_uns per side; "
                "dU = dr * mean_pair(U_set - U_uns) + mean_pair(r) * dU_set + "
                "mean_pair(1 - r) * dU_uns"
            ),
            "closing_channel": "the first term",
            "terms_channel": "the remaining two",
            "weighting_promoted": PROMOTED_WEIGHTING,
            "weightings_available": list(WEIGHTINGS),
            "convention": (
                "CELL POOLED and DESCRIPTIVE: the identity is exact only over "
                "pooled cells, so the decomposition is never the promoted "
                "figure for a paired delta."
            ),
            "closing_share_mask": {
                "threshold": CLOSING_SHARE_MIN_DENOMINATOR,
                "text": CLOSING_SHARE_MASK,
            },
        },
        "validation": {
            "item3_txt": validate_against_item3_txt(rows),
            "register": validate_against_register(rows, register),
        },
        "matching": computed["matching"],
        "scorer_cross_checks": computed["scorer_cross_checks"],
        "weight_invariance_checks": computed["weight_invariance_checks"],
        "rows": rows,
    }
    payload["expectations_evaluated"] = evaluate_expectations(rows)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "item3_weight_sweep.json").write_text(
        json.dumps(payload, indent=2, sort_keys=False) + "\n"
    )
    (out_dir / "item3_weight_sweep_summary.md").write_text(render_summary(payload))
    return payload


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Item 3 (fixed vs best-responding debtor) across the "
            "relationship-weight sweep. Zero API calls."
        )
    )
    parser.add_argument("--results-dir", default=str(_REPO / "results"))
    parser.add_argument("--out-dir", default=str(_REPO / "results"))
    parser.add_argument("--weights", default=str(_REPO / "config" / "weights.json"))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    payload = run(
        results_dir=Path(args.results_dir),
        out_dir=Path(args.out_dir),
        weights_path=Path(args.weights),
    )

    if not args.quiet:
        val = payload["validation"]["item3_txt"]
        print(
            "item3.txt reproduction: "
            f"{'OK' if val['promoted_weighting_reproduces'] else 'FAILED'} "
            f"(forms that reproduce: {val['weightings_that_reproduce']})"
        )
        print(
            "register cross-check: "
            f"{'OK' if payload['validation']['register']['all_match'] else 'FAILED'}"
        )
        for e in payload["expectations_evaluated"]:
            print(f"{e['id']}: {'MET' if e['met'] else 'NOT MET'}")
        print(f"rows: {len(payload['rows'])}")
        print(f"wrote {Path(args.out_dir) / 'item3_weight_sweep.json'}")
        print(f"wrote {Path(args.out_dir) / 'item3_weight_sweep_summary.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
