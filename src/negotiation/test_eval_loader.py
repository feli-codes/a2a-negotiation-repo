"""Typed row abstraction over the sealed-test evaluation report families.

Pure reading. This module never calls an API, never writes to a cache, never
runs a negotiation and NEVER unlocks the test split.

`analysis.RunReport` parses a tuning-run report, needing `tier_plan` and
`confirm.winner_theta` and rebuilding the winner's cache identity through
`objective._candidate_setup`. Test-evaluation reports have a different shape:
they carry no tier plan and no winner theta, and every evaluated policy is a
row that already states its own `policy_hash`, `config_hash` and
`per_cell_ids`. Reading the cache identity off the row rather than
reconstructing it makes it impossible to score a different policy from the one
the paid run evaluated.

The seal. `splits.load_scenarios(split="test")` appends a line to
results/test_set_ledger.md on every call, which is right for an access to the
test scenarios but wrong here: this analysis reads cached records, each
carrying its own scenario, and needs only the scenario-to-stratum map the
pre-registered bootstrap resamples within. `test_scenario_strata` therefore
joins data/splits.json against data/benchmark.json directly and never enters
the ledgered path, because a ledger line for an access that is not happening
would corrupt the audit trail the whole held-out design rests on.

Report families understood here:

    blocks.A                    tuned creditors on their own condition
    blocks.B                    tuned creditors cross-evaluated
    blocks.C                    frozen creditor against best-response debtors
                                and against fixed-debtor-v2
    blocks.D                    the fixed untuned COOP and ESC ablation policies
    blocks.optional_cooperative the six BO creditors on cooperative scenarios
    frontier                    F10, F20 and F30, the escalation-mass slice
    robustness                  tuned creditors against the common held-out
                                adversary
    cooperative_cross           the cooperative-tuned winners on all three
                                conditions

Each reduces to one `TestEvalRow`: a label, an evaluation condition, a seed
block, a scenario list, a cache identity and the surviving cell list the runner
recorded. `records()` returns the mapping `analysis.rescore_records` expects.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

from .cache import NegotiationCache
from .schemas import CachedRecord
from .splits import load_split_assignment

#: scenario_id -> (invoice_size_band, days_overdue_band). Kept structurally
#: identical to `analysis.Stratum` so the bootstrap machinery is reusable
#: without adaptation.
Stratum = tuple[str, str]

#: One evaluated cell: (scenario_id, evaluation seed).
Cell = tuple[str, int]

#: Every test-evaluation report family shares one cache namespace.
DEFAULT_TEST_EVAL_CACHE = "test_eval_cache"

#: The report families this loader knows how to parse.
FAMILIES: tuple[str, ...] = (
    "A",
    "B",
    "C",
    "D",
    "optional_cooperative",
    "frontier",
    "robustness",
    "cooperative_cross",
)


class TestEvalLoaderError(RuntimeError):
    """Raised loudly rather than degrading to a partial or silent answer."""


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


# ===========================================================================
# Strata, without touching the seal
# ===========================================================================

def _benchmark_rows(benchmark_path: str | Path | None = None) -> list[dict]:
    path = Path(benchmark_path) if benchmark_path else _repo_root() / "data" / "benchmark.json"
    rows = json.loads(path.read_text())
    for r in rows:
        # The embedded `split` column is deprecated (2026-07-22 DESIGN CHANGE)
        # and data/splits.json is authoritative, so strip it rather than let
        # anything below depend on it.
        r.pop("split", None)
    return rows


def test_scenario_strata(
    *,
    benchmark_path: str | Path | None = None,
    splits_path: str | Path | None = None,
) -> dict[str, Stratum]:
    """scenario_id -> (invoice_size_band, days_overdue_band) for the test split.

    No ledger line is written. This deliberately avoids
    `splits.load_scenarios(split="test")`, which would append an unlock line to
    results/test_set_ledger.md for an access that is not an access to the
    held-out scenarios: the analysis scores cached records and needs only the
    stratification the pre-registered bootstrap resamples within.
    """
    assignment = load_split_assignment(splits_path)
    out: dict[str, Stratum] = {}
    for r in _benchmark_rows(benchmark_path):
        sid = r["scenario_id"]
        if assignment.get(sid) == "test":
            out[sid] = (str(r["invoice_size_band"]), str(r["days_overdue_band"]))
    if not out:
        raise TestEvalLoaderError(
            "test_scenario_strata: the split assignment named no test scenarios"
        )
    return out


def test_scenario_debtor_types(
    *,
    benchmark_path: str | Path | None = None,
    splits_path: str | Path | None = None,
) -> dict[str, str]:
    """scenario_id -> debtor_type for the test split. No ledger line either."""
    assignment = load_split_assignment(splits_path)
    return {
        r["scenario_id"]: str(r["debtor_type"])
        for r in _benchmark_rows(benchmark_path)
        if assignment.get(r["scenario_id"]) == "test"
    }


# ===========================================================================
# Rows
# ===========================================================================

def _as_cells(seq: Iterable) -> tuple[Cell, ...]:
    return tuple((str(a), int(b)) for a, b in seq)


@dataclass(frozen=True)
class TestEvalRow:
    """One evaluated policy (or policy pairing) inside a test-evaluation report.

    `per_cell_ids` is the surviving cell list the runner recorded, the grid
    minus the protocol violations; the full grid is `grid_cells`. This loader
    reads the full grid from the cache and lets `rescore_records` drop the
    violations itself, so the exclusion is recomputed rather than inherited and
    `per_cell_ids` is a cross-check on that recomputation, not an input to it.
    """

    label: str
    family: str
    condition: str
    seeds: tuple[int, ...]
    scenario_ids: tuple[str, ...]
    policy_hash: str
    config_hash: str
    per_cell_ids: tuple[Cell, ...]
    cache_root: Path
    source_report: str
    arm: str = ""
    kind: str = ""
    mean_creditor_reward_reported: Optional[float] = None
    mean_debtor_utility_reported: Optional[float] = None
    n_violations_excluded_reported: Optional[int] = None
    adversary_label: str = ""
    dedicated_adversary: Optional[bool] = None
    raw: Optional[dict] = None

    # -- identity ----------------------------------------------------------

    @property
    def key(self) -> str:
        """Stable identity of this row across a whole analysis run."""
        return f"{self.source_report}:{self.family}:{self.condition}:{self.label}"

    @property
    def seed_set_label(self) -> str:
        return f"S{len(self.seeds)}"

    @property
    def grid_cells(self) -> tuple[Cell, ...]:
        return tuple(
            (sid, int(seed)) for sid in self.scenario_ids for seed in self.seeds
        )

    def surviving_cells_reported(self) -> tuple[Cell, ...]:
        """The runner's own surviving-cell list, for cross-checking only."""
        return self.per_cell_ids

    # -- seed restriction --------------------------------------------------

    def restrict_seeds(self, seeds: Sequence[int]) -> "TestEvalRow":
        """A copy of this row narrowed to `seeds`.

        This is how the S=2 column is taken from a three-seed row. Seeds are
        averaged inside the score and are never replicates (PREREGISTRATION
        Section 3), so narrowing the seed block changes only the precision of
        each scenario's value.
        """
        wanted = tuple(int(s) for s in seeds)
        missing = [s for s in wanted if s not in self.seeds]
        if missing:
            raise TestEvalLoaderError(
                f"{self.key}: cannot restrict to seeds {list(wanted)}; this row "
                f"only ran seeds {list(self.seeds)} (missing {missing})"
            )
        keep = set(wanted)
        return replace(
            self,
            seeds=wanted,
            per_cell_ids=tuple(c for c in self.per_cell_ids if c[1] in keep),
        )

    # -- records -----------------------------------------------------------

    def records(
        self, *, cells: Optional[Sequence[Cell]] = None
    ) -> dict[Cell, CachedRecord]:
        """Read this row's cached records, keyed the way `rescore_records` wants.

        Defaults to the full grid so protocol violations are re-derived from the
        records. A cell the report names and the cache does not hold is a hard
        error: an incomplete block scored on whichever cells happen to be
        present is the failure mode the cache key exists to prevent.
        """
        cache = NegotiationCache(self.cache_root)
        wanted = _as_cells(cells) if cells is not None else self.grid_cells
        out: dict[Cell, CachedRecord] = {}
        missing: list[Cell] = []
        for sid, seed in wanted:
            record = cache.read(self.config_hash, self.policy_hash, sid, int(seed))
            if record is None:
                missing.append((sid, int(seed)))
                continue
            out[(sid, int(seed))] = record
        if missing:
            raise TestEvalLoaderError(
                f"{self.key}: {len(missing)} cell(s) named by the report are "
                f"missing from {self.cache_root} under policy "
                f"{self.policy_hash} / config {self.config_hash}: "
                f"{missing[:8]}{' ...' if len(missing) > 8 else ''}. Refusing to "
                "analyse an incomplete block."
            )
        return out

    def to_provenance(self) -> dict:
        return {
            "label": self.label,
            "family": self.family,
            "condition": self.condition,
            "seeds": list(self.seeds),
            "seed_set": self.seed_set_label,
            "n_scenarios": len(self.scenario_ids),
            "policy_hash": self.policy_hash,
            "config_hash": self.config_hash,
            "source_report": self.source_report,
            "arm": self.arm,
            "kind": self.kind,
            "adversary_label": self.adversary_label,
            "dedicated_adversary": self.dedicated_adversary,
            "mean_creditor_reward_reported": self.mean_creditor_reward_reported,
            "mean_debtor_utility_reported": self.mean_debtor_utility_reported,
            "n_cells_grid": len(self.grid_cells),
            "n_cells_surviving_reported": len(self.per_cell_ids),
            "n_violations_excluded_reported": self.n_violations_excluded_reported,
        }


# ===========================================================================
# Report parsing
# ===========================================================================

def _require(block: Mapping, key: str, where: str):
    if key not in block:
        raise TestEvalLoaderError(f"{where}: missing required key {key!r}")
    return block[key]


def _make_row(
    raw_row: Mapping,
    *,
    family: str,
    condition: str,
    seeds: Sequence[int],
    scenario_ids: Sequence[str],
    cache_root: Path,
    source_report: str,
    label: str,
    where: str,
) -> TestEvalRow:
    return TestEvalRow(
        label=label,
        family=family,
        condition=condition,
        seeds=tuple(int(s) for s in seeds),
        scenario_ids=tuple(str(s) for s in scenario_ids),
        policy_hash=str(_require(raw_row, "policy_hash", where)),
        config_hash=str(_require(raw_row, "config_hash", where)),
        per_cell_ids=_as_cells(_require(raw_row, "per_cell_ids", where)),
        cache_root=cache_root,
        source_report=source_report,
        arm=str(raw_row.get("arm", "")),
        kind=str(raw_row.get("kind", "")),
        mean_creditor_reward_reported=(
            float(raw_row["mean_creditor_reward"])
            if raw_row.get("mean_creditor_reward") is not None
            else None
        ),
        mean_debtor_utility_reported=(
            float(raw_row["mean_debtor_utility"])
            if raw_row.get("mean_debtor_utility") is not None
            else None
        ),
        n_violations_excluded_reported=(
            int(raw_row["n_violations_excluded"])
            if raw_row.get("n_violations_excluded") is not None
            else None
        ),
        adversary_label=str(raw_row.get("adversary_label", "")),
        dedicated_adversary=raw_row.get("dedicated_adversary"),
        raw=dict(raw_row),
    )


def _rows_from_condition_map(
    conditions: Mapping,
    *,
    family: str,
    rows_key: str,
    label_key: str,
    cache_root: Path,
    source_report: str,
) -> list[TestEvalRow]:
    out: list[TestEvalRow] = []
    for condition in sorted(conditions):
        block = conditions[condition]
        if not isinstance(block, Mapping):
            continue
        where = f"{source_report}:{family}:{condition}"
        seeds = _require(block, "seeds", where)
        scenario_ids = _require(block, "scenario_ids", where)
        for raw_row in block.get(rows_key, ()):
            label = str(_require(raw_row, label_key, where))
            if family == "robustness":
                label = f"{raw_row['creditor_label']}_vs_{raw_row['adversary_label']}"
            out.append(
                _make_row(
                    raw_row,
                    family=family,
                    condition=condition,
                    seeds=seeds,
                    scenario_ids=scenario_ids,
                    cache_root=cache_root,
                    source_report=source_report,
                    label=label,
                    where=where,
                )
            )
    return out


@dataclass(frozen=True)
class TestEvalReport:
    """One test-evaluation report file, parsed into rows."""

    path: Path
    name: str
    tag: str
    generated_utc: str
    cache_root: Path
    rows: tuple[TestEvalRow, ...]
    raw: dict

    def select(
        self,
        *,
        family: Optional[str] = None,
        condition: Optional[str] = None,
        label: Optional[str] = None,
        labels: Optional[Sequence[str]] = None,
    ) -> list[TestEvalRow]:
        wanted = set(labels) if labels is not None else None
        out = []
        for r in self.rows:
            if family is not None and r.family != family:
                continue
            if condition is not None and r.condition != condition:
                continue
            if label is not None and r.label != label:
                continue
            if wanted is not None and r.label not in wanted:
                continue
            out.append(r)
        if labels is not None:
            order = {lab: i for i, lab in enumerate(labels)}
            out.sort(key=lambda r: order[r.label])
        return out

    def one(self, *, family: str, condition: str, label: str) -> TestEvalRow:
        found = self.select(family=family, condition=condition, label=label)
        if len(found) != 1:
            raise TestEvalLoaderError(
                f"{self.name}: expected exactly one row for "
                f"({family}, {condition}, {label}), found {len(found)}"
            )
        return found[0]

    def has(self, *, family: str, condition: str, label: str) -> bool:
        return bool(self.select(family=family, condition=condition, label=label))

    def block(self, family: str, condition: str) -> dict:
        """The raw condition block, for scenario_ids, seeds and side metadata."""
        if family in ("A", "B", "C", "D", "optional_cooperative"):
            return self.raw["blocks"][family][condition]
        if family == "frontier":
            return self.raw["frontier"]["conditions"][condition]
        if family == "robustness":
            return self.raw["robustness"]["conditions"][condition]
        if family == "cooperative_cross":
            return self.raw["cooperative_cross"]["conditions"][condition]
        raise TestEvalLoaderError(f"{self.name}: unknown family {family!r}")


def load_test_eval_report(
    path: str | Path, *, cache_root: str | Path | None = None
) -> TestEvalReport:
    """Parse one test-evaluation report into `TestEvalRow`s.

    `cache_root` defaults to `<report's directory>/test_eval_cache`, which is
    the single namespace every one of these report families writes into.
    """
    p = Path(path)
    raw = json.loads(p.read_text())
    root = Path(cache_root) if cache_root else p.parent / DEFAULT_TEST_EVAL_CACHE
    name = p.name
    rows: list[TestEvalRow] = []

    blocks = raw.get("blocks") or {}
    for family in ("A", "B", "D", "optional_cooperative"):
        if family in blocks:
            rows += _rows_from_condition_map(
                blocks[family],
                family=family,
                rows_key="policies",
                label_key="label",
                cache_root=root,
                source_report=name,
            )
    if "C" in blocks:
        rows += _rows_from_condition_map(
            blocks["C"],
            family="C",
            rows_key="rows",
            label_key="label",
            cache_root=root,
            source_report=name,
        )
    if isinstance(raw.get("frontier"), Mapping):
        rows += _rows_from_condition_map(
            raw["frontier"]["conditions"],
            family="frontier",
            rows_key="policies",
            label_key="label",
            cache_root=root,
            source_report=name,
        )
    if isinstance(raw.get("robustness"), Mapping):
        rows += _rows_from_condition_map(
            raw["robustness"]["conditions"],
            family="robustness",
            rows_key="cells",
            label_key="creditor_label",
            cache_root=root,
            source_report=name,
        )
    if isinstance(raw.get("cooperative_cross"), Mapping):
        rows += _rows_from_condition_map(
            raw["cooperative_cross"]["conditions"],
            family="cooperative_cross",
            rows_key="policies",
            label_key="label",
            cache_root=root,
            source_report=name,
        )

    return TestEvalReport(
        path=p,
        name=name,
        tag=str(raw.get("tag", p.stem)),
        generated_utc=str(raw.get("generated_utc", "")),
        cache_root=root,
        rows=tuple(rows),
        raw=raw,
    )


def frozen_creditor_of(report: TestEvalReport, condition: str) -> dict:
    """The designated frozen creditor recorded in a report's block C."""
    block = report.raw["blocks"]["C"][condition]
    return dict(block["frozen_creditor"])


__all__ = [
    "Cell",
    "Stratum",
    "FAMILIES",
    "DEFAULT_TEST_EVAL_CACHE",
    "TestEvalLoaderError",
    "TestEvalRow",
    "TestEvalReport",
    "load_test_eval_report",
    "test_scenario_strata",
    "test_scenario_debtor_types",
    "frozen_creditor_of",
]
