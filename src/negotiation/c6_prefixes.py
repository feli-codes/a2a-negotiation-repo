"""Baseline prefix generator for the C6 back-mapping test.

Per C6 Section 1.3, eleven baseline negotiations, one per scenario, are
generated once and shared across all candidate models. Each is truncated at the
creditor's opening of rounds 1 to 5, giving up to five prefix positions per
scenario. The prefixes being frozen and model-independent is what stops the
candidate comparison confounding on a model's own conversation history.

A prefix at position P is the opponent-visible dialogue up to but not
including the creditor's Pth-round opening turn, so:
    position 1 -> empty prefix
    position 2 -> 2 turns (round 1)
    position 3 -> 4 turns (rounds 1-2)
    position 4 -> 6 turns (rounds 1-3)
    position 5 -> 8 turns (rounds 1-4)

Baseline generation uses the cheapest Haiku candidate. A baseline that
terminates before four rounds are complete leaves the later positions for that
scenario marked unavailable, and the coverage is reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

from .cache import NegotiationCache
from .hashing import config_hash as _config_hash
from .hashing import policy_hash as _policy_hash
from .llm_client import LLMClient
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import default_creditor_prior_logits, fixed_debtor_v1_logits
from .prompts import ROLE_PROMPT_VERSIONS
from .schemas import CachedRecord


C6_PREFIX_VERSION = "c6-prefixes-v1"
C6_PREFIX_MAX_ROUNDS = 5  # need up to round 5's opening = prefix of 8 turns
C6_POSITIONS: tuple[int, ...] = (1, 2, 3, 4, 5)


@dataclass
class BaselinePrefix:
    scenario_id: str
    position: int
    dialogue: list[dict]  # {role, message} pairs; length = 2*(position-1)
    source_config_hash: str
    source_policy_hash: str
    source_seed: int
    available: bool = True


@dataclass
class PrefixSet:
    """The frozen set of prefixes for the C6 run.

    prefixes[(scenario_id, position)] is a BaselinePrefix; unavailable
    positions (baseline terminated earlier) carry available=False.
    """

    prefixes: dict[tuple[str, int], BaselinePrefix] = field(default_factory=dict)
    version: str = C6_PREFIX_VERSION

    def get(self, scenario_id: str, position: int) -> Optional[BaselinePrefix]:
        entry = self.prefixes.get((scenario_id, position))
        if entry is None or not entry.available:
            return None
        return entry

    def coverage(self) -> dict[int, int]:
        by_position: dict[int, int] = {p: 0 for p in C6_POSITIONS}
        for (_, position), entry in self.prefixes.items():
            if entry.available:
                by_position[position] = by_position.get(position, 0) + 1
        return by_position


def _dialogue_up_to_position(transcript_dialogue: list[dict], position: int) -> Optional[list[dict]]:
    """Return the prefix ending just before the creditor's Pth opening.

    None if the baseline did not produce enough turns.
    """
    need = 2 * (position - 1)
    if len(transcript_dialogue) < need:
        return None
    return transcript_dialogue[:need]


def build_baseline_prefixes(
    scenarios: list[dict],
    *,
    client_factory: Callable[[], LLMClient],
    client_kind: str = "real",
    seed: int = 20260724,
    max_rounds: int = C6_PREFIX_MAX_ROUNDS,
    config: Optional[OrchestrationConfig] = None,
    cache: Optional[NegotiationCache] = None,
    cost_logger=None,
) -> PrefixSet:
    """Generate one baseline per scenario, extract all five position prefixes.

    Uses the same LangGraph orchestrator as a production run, with max_rounds
    set so the baseline can reach position 5's eight-turn prefix. A baseline
    that settles early leaves later positions marked unavailable rather than
    fabricated.
    """
    cfg = config or _default_baseline_config(max_rounds=max_rounds)
    creditor_logits = default_creditor_prior_logits()
    debtor_logits = fixed_debtor_v1_logits()

    # client_kind is passed in rather than derived by instantiating the factory,
    # which would call the model on the resume path. The caller must pass the
    # kind matching its factory, or the baseline cache key will not match what
    # run_negotiation writes and the 2026-07-28 contamination guard cannot see a
    # mock baseline being resumed by a real run.

    # Cache key for the baseline negotiation, computed the way
    # orchestrator._pack_record does, so a resumed run reads the identical
    # record instead of re-paying.
    ph = _policy_hash(creditor_logits + debtor_logits, cfg.fragment_set_version)
    ch = _config_hash(
        negotiator_model_id=cfg.negotiator_model_id,
        examiner_model_id=cfg.examiner_model_id,
        prompt_versions=cfg.prompt_versions,
        round_limit=cfg.max_rounds,
        reasoning_mode=cfg.reasoning_mode,
        debtor_policy_version=cfg.debtor_policy_version,
        client_kind=client_kind,
    )

    out = PrefixSet()
    for scenario in scenarios:
        record: Optional[CachedRecord] = None
        if cache is not None:
            record = cache.read(
                ch, ph, scenario["scenario_id"], seed,
                require_real=(client_kind == "real"),
            )
        if record is None:
            record = run_negotiation(
                scenario=scenario,
                seed=seed,
                creditor_client=client_factory(),
                debtor_client=client_factory(),
                creditor_logits=creditor_logits,
                debtor_logits=debtor_logits,
                config=cfg,
                cost_logger=cost_logger,
                negotiation_id=f"c6-baseline-{scenario['scenario_id']}",
            )
            if cache is not None:
                cache.write(record)

        dialogue = [{"role": t.role, "message": t.message} for t in record.transcript]
        for position in C6_POSITIONS:
            slice_ = _dialogue_up_to_position(dialogue, position)
            out.prefixes[(scenario["scenario_id"], position)] = BaselinePrefix(
                scenario_id=scenario["scenario_id"],
                position=position,
                dialogue=slice_ if slice_ is not None else [],
                source_config_hash=record.config_hash,
                source_policy_hash=record.policy_hash,
                source_seed=seed,
                available=slice_ is not None,
            )
    return out


def _default_baseline_config(*, max_rounds: int) -> OrchestrationConfig:
    return OrchestrationConfig(
        max_rounds=max_rounds,
        examiner_enabled=False,
        negotiator_model_id="claude-haiku-4-5-20251001",
        examiner_model_id="claude-haiku-4-5-20251001",
        reasoning_mode="off",
        prompt_versions={**ROLE_PROMPT_VERSIONS, "c6_baseline": C6_PREFIX_VERSION},
        debtor_policy_version="fixed-debtor-v1",
    )
