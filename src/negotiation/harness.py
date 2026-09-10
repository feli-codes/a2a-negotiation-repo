"""Stratified 100-scenario draw and 200-negotiation vertical-slice harness.

Per the 2026-07-23 DESIGN ANSWER on Q2: draw 100 of the 120 train scenarios,
stratified across the nine (debtor_type, invoice_size_band) cells by
largest-remainder allocation, and run 2 seeds per scenario.
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from typing import Iterable, Optional

from .cache import NegotiationCache
from .llm_client import LLMClient
from .mock_client import MockClient
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import default_creditor_prior_logits, uniform_debtor_logits
from .schemas import CachedRecord


def stratified_draw(
    scenarios: list[dict],
    n: int,
    *,
    seed: int,
    strata_keys: tuple[str, ...] = ("debtor_type", "invoice_size_band"),
) -> list[dict]:
    """Draw `n` scenarios stratified by `strata_keys` with largest-remainder allocation.

    Deterministic on `seed`; the returned list is sorted by scenario_id so
    downstream iteration order is stable.
    """
    if n > len(scenarios):
        raise ValueError(f"harness: cannot draw {n} from a pool of {len(scenarios)}")
    cells: dict[tuple, list[dict]] = defaultdict(list)
    for row in scenarios:
        key = tuple(row[k] for k in strata_keys)
        cells[key].append(row)

    total = len(scenarios)
    exact = {k: n * len(v) / total for k, v in cells.items()}
    quota = {k: math.floor(e) for k, e in exact.items()}
    short = n - sum(quota.values())
    if short > 0:
        rema = sorted(
            ((exact[k] - quota[k], k) for k in cells), key=lambda t: (-t[0], t[1])
        )
        for _, k in rema[:short]:
            quota[k] += 1

    rng = random.Random(seed)
    picked: list[dict] = []
    for k in sorted(cells):
        pool = sorted(cells[k], key=lambda r: r["scenario_id"])
        rng.shuffle(pool)
        picked.extend(pool[: quota[k]])
    picked.sort(key=lambda r: r["scenario_id"])
    return picked


def run_vertical_slice(
    scenarios: list[dict],
    seeds: Iterable[int],
    *,
    cache: Optional[NegotiationCache] = None,
    config: Optional[OrchestrationConfig] = None,
    creditor_client_factory=MockClient,
    debtor_client_factory=MockClient,
) -> list[CachedRecord]:
    """Run one negotiation per (scenario, seed), optionally caching each one.

    Returns the records in scenario by seed order. The mock debtor uses uniform
    logits and the mock creditor the C5 default prior.
    """
    cfg = config or OrchestrationConfig()
    creditor_logits = default_creditor_prior_logits()
    debtor_logits = uniform_debtor_logits()
    records: list[CachedRecord] = []
    for scenario in scenarios:
        for seed in seeds:
            cred: LLMClient = creditor_client_factory()  # type: ignore[assignment]
            debt: LLMClient = debtor_client_factory()  # type: ignore[assignment]
            record = run_negotiation(
                scenario=scenario,
                seed=seed,
                creditor_client=cred,
                debtor_client=debt,
                creditor_logits=creditor_logits,
                debtor_logits=debtor_logits,
                config=cfg,
            )
            if cache is not None:
                cache.write(record)
            records.append(record)
    return records


def summarise(records: list[CachedRecord]) -> dict:
    """Roll up counts by resolution, legal_escalation and guard-retry usage.

    Used by the DoD test to assert clean traces, and by the operator to monitor
    batches against the 2 percent protocol-violation alarm from Q1.
    """
    total = len(records)
    resolutions = Counter(r.derived_outcomes.resolution for r in records)
    escalations = Counter(r.derived_outcomes.legal_escalation for r in records)
    guard_retries_total = sum(r.derived_outcomes.guard_retries for r in records)
    pv = resolutions.get("protocol_violation", 0)
    return {
        "total": total,
        "resolutions": {str(k): v for k, v in resolutions.items()},
        "escalations": {str(k): v for k, v in escalations.items()},
        "guard_retries_total": guard_retries_total,
        "protocol_violation_rate": (pv / total) if total else 0.0,
    }
