"""Split-aware scenario loader.

The authoritative train, dev and test assignment lives in data/splits.json
(2026-07-22 DESIGN CHANGE). The `split` column embedded in data/benchmark.json
is deprecated and must NEVER be read, so this module strips it on load.

The 50-scenario test split is sealed behind an explicit unlock flag and a
ledger append (results/test_set_ledger.md). Every access to the test split
must go through `load_scenarios(split="test", unlock_reason=...)`, which
appends a line to the ledger before returning.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

Split = Literal["train", "dev", "test"]


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_split_assignment(splits_path: str | Path | None = None) -> dict[str, str]:
    """Return the scenario_id -> split mapping from splits.json."""
    path = Path(splits_path) if splits_path else _repo_root() / "data" / "splits.json"
    data = json.loads(path.read_text())
    return dict(data["assignment"])


def _load_benchmark_stripped(
    benchmark_path: str | Path | None = None,
) -> list[dict]:
    """Load benchmark rows with the deprecated `split` field removed."""
    path = Path(benchmark_path) if benchmark_path else _repo_root() / "data" / "benchmark.json"
    rows = json.loads(path.read_text())
    for r in rows:
        r.pop("split", None)
    return rows


def _append_test_unlock_ledger(reason: str, ledger_path: Path) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    line = f"- {stamp} test-set unlock: {reason}\n"
    with ledger_path.open("a") as f:
        f.write(line)


def load_scenarios(
    split: Split,
    *,
    unlock_reason: str | None = None,
    benchmark_path: str | Path | None = None,
    splits_path: str | Path | None = None,
    ledger_path: str | Path | None = None,
) -> list[dict]:
    """Return the scenarios in `split`, filtered by data/splits.json.

    The test split is sealed: it requires a non-empty `unlock_reason` and the
    environment variable UNLOCK_TEST_SET=1. Every unlocked access appends a
    line to results/test_set_ledger.md.
    """
    assignment = load_split_assignment(splits_path)
    rows = _load_benchmark_stripped(benchmark_path)

    if split == "test":
        env_ok = os.environ.get("UNLOCK_TEST_SET") == "1"
        if not env_ok or not (unlock_reason and unlock_reason.strip()):
            raise PermissionError(
                "splits: test split is sealed. Set UNLOCK_TEST_SET=1 and pass "
                "a non-empty unlock_reason to load it. All accesses are "
                "appended to results/test_set_ledger.md."
            )
        ledger = (
            Path(ledger_path)
            if ledger_path
            else _repo_root() / "results" / "test_set_ledger.md"
        )
        _append_test_unlock_ledger(unlock_reason.strip(), ledger)

    picked = [r for r in rows if assignment.get(r["scenario_id"]) == split]
    picked.sort(key=lambda r: r["scenario_id"])
    return picked


def test_split_composition(
    *,
    splits_path: str | Path | None = None,
    benchmark_path: str | Path | None = None,
) -> dict[str, int]:
    """How many test scenarios each debtor type holds. Counts only.

    An audit note, since this reads the sealed split's assignment and must not
    be mistaken for an access to it. It joins the scenario-to-split map against
    the benchmark's `debtor_type` column and returns integers: no scenario, no
    scenario_id and no content leaves this function, so it is not an access to
    the test data and is deliberately not ledgered. The seal protects the
    held-out scenarios, not the size of the pool, and the composition is
    already recorded in COMMS_LOG.

    It exists so a runner can size, forecast and refuse an unaffordable or
    mis-shaped grid before breaking the seal. Callers must NEVER attempt to
    reconstruct membership from these counts.
    """
    assignment = load_split_assignment(splits_path)
    rows = _load_benchmark_stripped(benchmark_path)
    counts: dict[str, int] = {}
    for row in rows:
        if assignment.get(row["scenario_id"]) == "test":
            counts[row["debtor_type"]] = counts.get(row["debtor_type"], 0) + 1
    return counts


def split_counts(splits_path: str | Path | None = None) -> dict[str, int]:
    """Convenience: how many scenarios are in each split."""
    a = load_split_assignment(splits_path)
    counts: dict[str, int] = {}
    for v in a.values():
        counts[v] = counts.get(v, 0) + 1
    return counts
