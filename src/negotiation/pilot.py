"""Two-case real-API pilot.

A deterministic scenario picker plus a 20-negotiation runner reporting the H3
deliverable named in the 2026-07-23 DESIGN ANSWER on Q2: raw per-negotiation
cost at immediate Messages API prices, the batch-adjusted forecast, the
observed cache-hit rate, mean turns per negotiation, and the parse rate and
guard-retry count against the 98 percent threshold.

It also emits one full transcript excerpt for the design layer's sanity read of
tone and statutory content, per the answer on Q4.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Callable, Optional

from .cache import NegotiationCache
from .cost import CostLogger
from .harness import summarise
from .llm_client import LLMClient
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import (
    FIXED_DEBTOR_V1_VERSION,
    default_creditor_prior_logits,
    fixed_debtor_v1_logits,
)
from .prompts import ROLE_PROMPT_VERSIONS
from .schemas import CachedRecord
from .splits import load_scenarios


PILOT_TYPES: tuple[str, ...] = ("staller", "distressed")
PILOT_SEEDS: tuple[int, ...] = (1, 2, 3, 4, 5)
PILOT_PER_TYPE: int = 2


def pick_pilot_scenarios(
    pool: list[dict],
    *,
    types: tuple[str, ...] = PILOT_TYPES,
    per_type: int = PILOT_PER_TYPE,
) -> list[dict]:
    """Deterministic picker with invoice_size_band diversity per type.

    Per the 2026-07-23 DESIGN ANSWER on edge 6: walk the sorted train split,
    take the first eligible scenario in each invoice_size_band and keep the
    first `per_type` distinct bands in first-encountered order. Deterministic,
    and the band diversity means the pilot exercises the persona templating
    across cell values rather than whatever sits at the alphabetic head.
    """
    by_type_band: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in sorted(pool, key=lambda r: r["scenario_id"]):
        if row["debtor_type"] not in types:
            continue
        t = row["debtor_type"]
        b = row["invoice_size_band"]
        if b not in by_type_band[t]:
            by_type_band[t][b] = row
    picked: list[dict] = []
    for t in types:
        # dict preserves insertion order; take first `per_type` bands.
        first_bands = list(by_type_band[t].values())[:per_type]
        picked.extend(first_bands)
    return picked


def default_pilot_scenarios() -> list[dict]:
    return pick_pilot_scenarios(load_scenarios("train"))


def build_pilot_config(
    *,
    negotiator_model_id: str = "claude-haiku-4-5-20251001",
    max_rounds: int = 6,
) -> OrchestrationConfig:
    """Pilot config: reasoning off, examiner off, fixed-debtor-v1."""
    return OrchestrationConfig(
        max_rounds=max_rounds,
        examiner_enabled=False,  # Q4: the examiner is off for the pilot
        negotiator_model_id=negotiator_model_id,
        examiner_model_id=negotiator_model_id,  # unused when the examiner is off
        reasoning_mode="off",
        prompt_versions=dict(ROLE_PROMPT_VERSIONS),
        debtor_policy_version=FIXED_DEBTOR_V1_VERSION,
    )


def run_pilot(
    *,
    creditor_client_factory: Callable[[], LLMClient],
    debtor_client_factory: Callable[[], LLMClient],
    scenarios: Optional[list[dict]] = None,
    seeds: tuple[int, ...] = PILOT_SEEDS,
    config: Optional[OrchestrationConfig] = None,
    cache: Optional[NegotiationCache] = None,
    cost_logger: Optional[CostLogger] = None,
) -> tuple[list[CachedRecord], dict]:
    """Run the 20-negotiation pilot end to end and return (records, report)."""
    scenarios = scenarios if scenarios is not None else default_pilot_scenarios()
    cfg = config if config is not None else build_pilot_config()

    creditor_logits = default_creditor_prior_logits()
    debtor_logits = fixed_debtor_v1_logits()

    records: list[CachedRecord] = []
    for scenario in scenarios:
        for seed in seeds:
            record = run_negotiation(
                scenario=scenario,
                seed=seed,
                creditor_client=creditor_client_factory(),
                debtor_client=debtor_client_factory(),
                creditor_logits=creditor_logits,
                debtor_logits=debtor_logits,
                config=cfg,
                cost_logger=cost_logger,
            )
            if cache is not None:
                cache.write(record)
            records.append(record)

    report = build_report(records, cost_logger=cost_logger)
    return records, report


def build_report(
    records: list[CachedRecord],
    *,
    cost_logger: Optional[CostLogger] = None,
) -> dict:
    """Aggregate the pilot metrics for the COMMS_LOG milestone entry."""
    total_turns = sum(len(r.transcript) for r in records)
    total_retries = sum(r.derived_outcomes.guard_retries for r in records)
    total_stripped = sum(r.derived_outcomes.stripped_field_count for r in records)
    attempts = total_turns + total_retries
    parse_rate = (total_turns / attempts) if attempts else 1.0
    mean_turns = (total_turns / len(records)) if records else 0.0

    # Retries by tactical state: the re-pilot check for state-correlated parse
    # failures, per the 2026-07-23 DESIGN ANSWER.
    retries_by_state: Counter[str] = Counter()
    for r in records:
        for st in r.derived_outcomes.retry_states:
            retries_by_state[st] += 1

    summary = summarise(records)

    if cost_logger is not None:
        total_cost = cost_logger.run_total_usd
        cache_hit_rate = cost_logger.cache_hit_rate
    else:
        total_cost = 0.0
        cache_hit_rate = 0.0

    per_neg_raw = (total_cost / len(records)) if records else 0.0
    per_neg_batch_adjusted = per_neg_raw / 2.0  # the immediate API is 2x batch

    return {
        "n_negotiations": len(records),
        "n_turns": total_turns,
        "mean_turns_per_negotiation": mean_turns,
        "n_guard_retries": total_retries,
        "n_stripped_fields": total_stripped,
        "n_turn_attempts": attempts,
        "parse_rate": parse_rate,
        "retries_by_state": dict(retries_by_state),
        "resolutions": summary["resolutions"],
        "escalations": summary["escalations"],
        "protocol_violation_rate": summary["protocol_violation_rate"],
        "total_cost_usd": total_cost,
        "per_negotiation_cost_raw_usd": per_neg_raw,
        "per_negotiation_cost_batch_adjusted_usd": per_neg_batch_adjusted,
        "cache_hit_rate": cache_hit_rate,
    }


def excerpt_for_review(record: CachedRecord) -> str:
    """One human-readable transcript excerpt for the design layer's review."""
    lines = [
        f"=== {record.scenario_id} seed={record.seed} ===",
        f"resolution={record.derived_outcomes.resolution.value} "
        f"legal_escalation={record.derived_outcomes.legal_escalation.value} "
        f"agreed_days={record.derived_outcomes.agreed_days} "
        f"conceded_fraction={record.derived_outcomes.conceded_fraction:.2f}",
    ]
    for turn in record.transcript:
        action = turn.action
        action_str = action.type.value
        if action.proposed_days is not None:
            action_str += f" days={action.proposed_days}"
        if action.statutory_concession is not None:
            action_str += f" concession={action.statutory_concession.value}"
        lines.append(f"[{turn.role}:{turn.state}] {turn.message}  <{action_str}>")
    return "\n".join(lines)
