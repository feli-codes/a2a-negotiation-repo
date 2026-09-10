"""C6 scenario picker: 11 train scenarios (10 eval + 1 dev).

Per the 2026-07-24 DESIGN ANSWER on Q3: draw from the TRAIN split only,
stratify on debtor_type (3/3/4 across the ten eval scenarios) AND on
the days_overdue_band x invoice_size_band chip-value space. The
relationship-continuation criterion in C6 Section 1.2 was dropped as
ungrounded in the dataset (no field to stratify on; documented as a
protocol simplification).

Chip-value buckets (mapping C6's "short-small / mid / long-large" to
the actual benchmark bands):
- low: days_overdue_band = early AND invoice_size_band = small
- mid: days_overdue_band = mid (any size)
- high: days_overdue_band = severe OR invoice_size_band = large

Ten eval scenarios: 2 low, 4 mid, 4 high, type-balanced to hit
[3, 3, 4] over {cooperative, staller, distressed}. One dev-tuning
scenario from the mid bucket, distinct from the four mid-bucket eval
scenarios; it is excluded from every reported number per C6 Section 1.2.

The picker is deterministic on the seed and returns the full sorted
scenario_ids so the eleven are frozen once for the whole C6 run.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional

from .splits import load_scenarios


C6_SCENARIO_VERSION = "c6-scenarios-v1"
C6_SEED_DEFAULT = 20260724
CHIP_LOW_COUNT = 2
CHIP_MID_COUNT = 4
CHIP_HIGH_COUNT = 4
TYPE_TARGET = {"cooperative": 3, "staller": 3, "distressed": 4}


@dataclass
class C6ScenarioSet:
    """Frozen eleven-scenario set for the C6 manipulation-check run."""

    dev: dict
    eval: list[dict]
    version: str = C6_SCENARIO_VERSION

    def all_scenarios(self) -> list[dict]:
        return [self.dev] + list(self.eval)


def _chip_bucket(row: dict) -> str:
    days = row["days_overdue_band"]
    size = row["invoice_size_band"]
    if days == "early" and size == "small":
        return "low"
    if days == "mid":
        return "mid"
    if days == "severe" or size == "large":
        return "high"
    return "other"


def _type_deviation(picks: list[dict]) -> int:
    from collections import Counter

    c = Counter(r["debtor_type"] for r in picks)
    return sum(abs(c.get(t, 0) - TYPE_TARGET[t]) for t in TYPE_TARGET)


def pick_c6_scenarios(
    pool: Optional[list[dict]] = None,
    *,
    seed: int = C6_SEED_DEFAULT,
    max_tries: int = 5000,
) -> C6ScenarioSet:
    """Return the frozen eleven-scenario set.

    Sampling strategy: enumerate `max_tries` seeded random draws that
    satisfy the exact chip-bucket quota (2 low, 4 mid, 4 high, 1 dev
    from mid). Score each by the type-quota deviation from [3, 3, 4];
    take the deviation-0 draw with the lexicographically smallest
    scenario_ids for reproducibility. If no draw hits deviation 0,
    take the smallest deviation.
    """
    pool = pool if pool is not None else load_scenarios("train")
    by_bucket: dict[str, list[dict]] = {"low": [], "mid": [], "high": [], "other": []}
    for r in sorted(pool, key=lambda x: x["scenario_id"]):
        by_bucket[_chip_bucket(r)].append(r)

    if len(by_bucket["low"]) < CHIP_LOW_COUNT:
        raise ValueError(f"c6_scenarios: only {len(by_bucket['low'])} low-chip scenarios in train; need {CHIP_LOW_COUNT}")
    if len(by_bucket["mid"]) < CHIP_MID_COUNT + 1:  # +1 for dev
        raise ValueError(f"c6_scenarios: only {len(by_bucket['mid'])} mid-chip scenarios in train; need {CHIP_MID_COUNT + 1}")
    if len(by_bucket["high"]) < CHIP_HIGH_COUNT:
        raise ValueError(f"c6_scenarios: only {len(by_bucket['high'])} high-chip scenarios in train; need {CHIP_HIGH_COUNT}")

    rng = random.Random(seed)
    best: Optional[tuple[int, list[str], list[dict], dict]] = None

    for _ in range(max_tries):
        low = rng.sample(by_bucket["low"], CHIP_LOW_COUNT)
        high = rng.sample(by_bucket["high"], CHIP_HIGH_COUNT)
        mid_full = rng.sample(by_bucket["mid"], CHIP_MID_COUNT + 1)
        mid_eval = mid_full[:CHIP_MID_COUNT]
        dev = mid_full[-1]  # last in the shuffled slice is dev

        eval_set = sorted(low + mid_eval + high, key=lambda r: r["scenario_id"])
        dev_ok = dev["scenario_id"] not in {r["scenario_id"] for r in eval_set}
        if not dev_ok:
            continue

        dev_type = _type_deviation(eval_set)
        ids = [r["scenario_id"] for r in eval_set]
        candidate = (dev_type, ids, eval_set, dev)
        if best is None or (
            candidate[0] < best[0]
            or (candidate[0] == best[0] and candidate[1] < best[1])
        ):
            best = candidate
        if dev_type == 0 and candidate[1] < (best[1] if best else candidate[1]):
            pass  # keep searching for the lex-smallest at deviation 0

    if best is None:
        raise RuntimeError("c6_scenarios: no valid draw found after max_tries")

    _, _, eval_scenarios, dev_scenario = best
    return C6ScenarioSet(dev=dev_scenario, eval=eval_scenarios)
