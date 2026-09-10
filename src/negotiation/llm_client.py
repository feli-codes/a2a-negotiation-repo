"""Client protocol shared by the mock and the real Anthropic client.

Deliberately thin: a model id, a mock flag, and a per-turn generator returning
a schema-valid Turn plus its token counts.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .schemas import Turn


@runtime_checkable
class LLMClient(Protocol):
    model_id: str
    # True for the deterministic mock, False for a real API client. Threaded
    # into the cache key so a mock and a real run can never share a cached
    # record, independently of the model id the config declares.
    is_mock: bool

    def generate_turn(
        self,
        *,
        role: str,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: str | None = None,
        standing_offer: dict[str, Any] | None = None,
        dialogue_so_far: list[dict[str, Any]] | None = None,
    ) -> tuple[Turn, dict[str, int]]:
        """Return (turn, token_counts). Token counts follow the CostLogger keys.

        `state` names the current tactical fragment. `corrective_note` is
        populated only on guard-retry attempts and carries the rule the previous
        action violated. `standing_offer` summarises the latest offer on the
        table, or None if there is none. `dialogue_so_far` is the
        opponent-visible message history in chronological order as
        {role, message} pairs: the deterministic mock ignores it, the real
        client threads it into the message array.
        """
        ...
