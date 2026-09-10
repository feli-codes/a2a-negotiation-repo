"""The pre-registered matched-cell rule, factored out as a reusable function.

Layout note: the 2026-09-02 brief names this `negotiation.analysis.matching`,
but `negotiation.analysis` is a single module rather than a package, so the
rule lives in this sibling module instead of converting analysis.py into a
package. Only its location differs from the brief.

The rule. Both arms of a paired comparison ran the identical (scenario, seed)
schedule under common random numbers. Where a protocol violation removed a cell
on one side, that cell is dropped from both sides before either is scored, so a
violation on one arm cannot shift the other arm's seed average. That is
`drop_rule="both_sides"`, the default and the only rule the pre-registration
sanctions, and the same computation
`scripts/run_test_side_analysis.py::_paired_unit` performs inline, made
explicit and testable here.

The variant. `drop_rule="keep_clean_side"` keeps the clean counterpart of a
violated cell and scores each side over its own surviving cells, unmatched. It
is not a sanctioned convention: it exists so the 2026-09-02 exclusion review
can set a disputed figure side by side under both conventions for the design
layer to rule on. No headline figure may be computed with it.

Neither rule classifies a record. Both read
`derived_outcomes.resolution == "protocol_violation"` as written at negotiation
time by the orchestrator's creditor and debtor nodes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Optional

#: One evaluated cell: (scenario_id, evaluation seed). Structurally identical
#: to `test_eval_loader.Cell` and to the key `analysis.rescore_records` uses.
Cell = tuple[str, int]

DropRule = Literal["both_sides", "keep_clean_side"]

#: The pre-registered rule. Stated as a constant so a caller can name it
#: rather than repeat the string.
PREREGISTERED_DROP_RULE: DropRule = "both_sides"

DROP_RULES: tuple[DropRule, ...] = ("both_sides", "keep_clean_side")

_VIOLATION = "protocol_violation"


class MatchingError(ValueError):
    """Raised loudly rather than returning a silently narrowed cell set."""


# ---------------------------------------------------------------------------
# Record access: CachedRecord objects and raw dicts both work
# ---------------------------------------------------------------------------

def _derived_outcomes(record: Any) -> Any:
    do = getattr(record, "derived_outcomes", None)
    if do is not None:
        return do
    if isinstance(record, Mapping) and "derived_outcomes" in record:
        return record["derived_outcomes"]
    raise MatchingError(
        f"matched_cells: record {record!r} carries no derived_outcomes; a "
        "protocol-violation flag can only be read from a cached record"
    )


def _field(obj: Any, name: str) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name)
    return getattr(obj, name, None)


def is_violation(record: Any) -> bool:
    """True when the cached record was aborted as a protocol violation.

    Reads the flag stored in the record at negotiation time; nothing here
    re-derives it.
    """
    resolution = _field(_derived_outcomes(record), "resolution")
    value = getattr(resolution, "value", resolution)
    return str(value) == _VIOLATION


def violation_reason(record: Any) -> Optional[str]:
    """The stored `protocol_violation_reason`, or None on a clean record."""
    if not is_violation(record):
        return None
    reason = _field(_derived_outcomes(record), "protocol_violation_reason")
    return str(reason) if reason is not None else None


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MatchedCells:
    """The outcome of applying a drop rule to two sides of a paired comparison.

    `kept_a` and `kept_b` are the cell sets each side is scored over. Under the
    pre-registered `both_sides` rule they are identical and `kept` is that same
    set. Under `keep_clean_side` they differ and `kept` is the cells common to
    both, so a caller needing a genuinely paired quantity cannot pick one up by
    accident from an unmatched result.

    `dropped` carries one entry per cell removed from at least one side:
    `cell`, `dropped_because` (one of "missing_on_a", "missing_on_b",
    "violation_on_a", "violation_on_b"), `dropped_from` ("both", "a" or "b")
    and `violation_reason`, the stored reason or None for a missing cell.
    """

    drop_rule: DropRule
    kept: tuple[Cell, ...]
    kept_a: tuple[Cell, ...]
    kept_b: tuple[Cell, ...]
    dropped: tuple[dict, ...]

    @property
    def n_kept(self) -> int:
        return len(self.kept)

    @property
    def n_dropped(self) -> int:
        return len(self.dropped)

    def dropped_because(self, reason: str) -> tuple[Cell, ...]:
        return tuple(d["cell"] for d in self.dropped if d["dropped_because"] == reason)

    def to_dict(self) -> dict:
        return {
            "drop_rule": self.drop_rule,
            "n_kept": self.n_kept,
            "n_kept_a": len(self.kept_a),
            "n_kept_b": len(self.kept_b),
            "kept": [list(c) for c in self.kept],
            "kept_a": [list(c) for c in self.kept_a],
            "kept_b": [list(c) for c in self.kept_b],
            "n_dropped": self.n_dropped,
            "dropped": [
                {
                    "cell": list(d["cell"]),
                    "dropped_because": d["dropped_because"],
                    "dropped_from": d["dropped_from"],
                    "violation_reason": d["violation_reason"],
                }
                for d in self.dropped
            ],
        }


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------

def matched_cells(
    records_a: Mapping[Cell, Any],
    records_b: Mapping[Cell, Any],
    *,
    drop_rule: DropRule = PREREGISTERED_DROP_RULE,
) -> MatchedCells:
    """Apply a drop rule to the two sides of a paired comparison.

    `records_a` and `records_b` map (scenario_id, seed) to a cached record,
    the shape `test_eval_loader.TestEvalRow.records` returns and
    `analysis.rescore_records` consumes. Either pydantic `CachedRecord`s or
    the raw dicts read off disk are accepted.

    drop_rule="both_sides" is the default and the pre-registered rule: a cell
    is kept only when it is present on both sides and a violation on neither.
    Every headline figure uses it.

    drop_rule="keep_clean_side" drops a violated cell from its own side only,
    keeps the clean counterpart and scores each side over its own surviving
    cells. It is unsanctioned, and exists only to reproduce the disputed
    figures of the 2026-09-02 exclusion review under the convention the ad hoc
    pipeline used. NEVER use it for a reported figure.

    Cells missing from one side are dropped from both under either rule, since
    the paired design needs a common (scenario, seed) schedule.

    Output is deterministic: every returned sequence is sorted, and a cell that
    fails more than one test takes the first applicable reason in the order
    missing_on_a, missing_on_b, violation_on_a, violation_on_b.

    Raises MatchingError on an unknown rule and when no cell survives on both
    sides.
    """
    if drop_rule not in DROP_RULES:
        raise MatchingError(
            f"matched_cells: unknown drop_rule {drop_rule!r}; expected one of "
            f"{list(DROP_RULES)}"
        )

    keys_a = {(str(s), int(n)) for s, n in records_a}
    keys_b = {(str(s), int(n)) for s, n in records_b}
    if not keys_a and not keys_b:
        raise MatchingError("matched_cells: both sides are empty")

    def _get(records: Mapping[Cell, Any], cell: Cell) -> Any:
        try:
            return records[cell]
        except KeyError:  # tolerate str/int key drift in the caller's mapping
            for k, v in records.items():
                if (str(k[0]), int(k[1])) == cell:
                    return v
            raise

    kept_a: list[Cell] = []
    kept_b: list[Cell] = []
    dropped: list[dict] = []

    for cell in sorted(keys_a | keys_b):
        in_a = cell in keys_a
        in_b = cell in keys_b
        viol_a = in_a and is_violation(_get(records_a, cell))
        viol_b = in_b and is_violation(_get(records_b, cell))

        if not in_a:
            dropped.append(
                {
                    "cell": cell,
                    "dropped_because": "missing_on_a",
                    "dropped_from": "both",
                    "violation_reason": None,
                }
            )
            continue
        if not in_b:
            dropped.append(
                {
                    "cell": cell,
                    "dropped_because": "missing_on_b",
                    "dropped_from": "both",
                    "violation_reason": None,
                }
            )
            continue
        if viol_a or viol_b:
            because = "violation_on_a" if viol_a else "violation_on_b"
            reason = (
                violation_reason(_get(records_a, cell))
                if viol_a
                else violation_reason(_get(records_b, cell))
            )
            if drop_rule == "both_sides":
                dropped_from = "both"
            elif viol_a and viol_b:
                dropped_from = "both"
            else:
                dropped_from = "a" if viol_a else "b"
                # Under keep_clean_side the untouched side keeps its record.
                if viol_a:
                    kept_b.append(cell)
                else:
                    kept_a.append(cell)
            dropped.append(
                {
                    "cell": cell,
                    "dropped_because": because,
                    "dropped_from": dropped_from,
                    "violation_reason": reason,
                }
            )
            continue

        kept_a.append(cell)
        kept_b.append(cell)

    kept = tuple(sorted(set(kept_a) & set(kept_b)))
    if not kept:
        raise MatchingError(
            "matched_cells: the two sides share no cell that survives on both "
            f"under drop_rule={drop_rule!r} "
            f"({len(keys_a)} cell(s) on side a, {len(keys_b)} on side b, "
            f"{len(keys_a & keys_b)} shared before the violation exclusion); "
            "refusing to return an empty paired comparison"
        )

    return MatchedCells(
        drop_rule=drop_rule,
        kept=kept,
        kept_a=tuple(sorted(kept_a)),
        kept_b=tuple(sorted(kept_b)),
        dropped=tuple(dropped),
    )


__all__ = [
    "Cell",
    "DropRule",
    "DROP_RULES",
    "PREREGISTERED_DROP_RULE",
    "MatchingError",
    "MatchedCells",
    "matched_cells",
    "is_violation",
    "violation_reason",
]
