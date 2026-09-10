"""Real Anthropic client implementing the LLMClient protocol.

Uses tool_use for structured output, so the model must call the negotiate_turn
tool and its arguments parse directly into a Turn. Prompt caching is enabled on
the byte-stable role-prompt system block (Phase9 Section 2.5). The state
fragment is delivered as the last thing the model sees before generating, a
trailing user block after the dialogue (2026-07-27 DESIGN CHANGE), so its
salience does not decay as the history grows; it changes every turn and is
deliberately not cached.

Transport retries, meaning rate limits and transient 5xx, are handled by the
Anthropic SDK; guard retries for schema and protocol violations are handled by
the orchestrator. Malformed tool calls surface as GuardViolation so the
orchestrator's retry-with-corrective-note logic can address them.
"""

from __future__ import annotations

from typing import Any, Optional

import anthropic

from .errors import GuardViolation
from .prompts import (
    get_fragment,
    render_creditor_role_prompt,
    render_debtor_role_prompt,
)
from .schemas import Action, ActionType, StatutoryConcession, Turn


NEGOTIATE_TOOL_SCHEMA: dict[str, Any] = {
    "name": "negotiate_turn",
    "description": (
        "Submit your message to the other side and your structured tactical "
        "action for this turn. This is the ONLY way to respond; every turn "
        "must be a single call to this tool.\n"
        "\n"
        "action.type semantics: 'offer' makes or revises a concrete proposal "
        "(proposed_days required); 'hold' declines to move without a new "
        "proposal; 'ask' requests information without a new proposal; "
        "'accept' agrees to the offer currently on the table; 'walk_away' "
        "ends the negotiation with no deal.\n"
        "\n"
        "Rules: 'accept' and 'walk_away' are only valid once an offer is on "
        "the table. You may open or continue with any action, including a "
        "'hold' or 'ask' that states your position without naming a date. If "
        "no offer is ever made, the negotiation simply runs out of rounds.\n"
        "\n"
        "Example of an opening offer:\n"
        '{"message": "We would like the outstanding invoice settled '
        'within thirty days.", "action": {"type": "offer", "proposed_days": '
        '30, "statutory_concession": "none"}}'
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "description": "What you say to the other side this turn.",
            },
            "action": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": ["offer", "hold", "ask", "accept", "walk_away"],
                    },
                    "proposed_days": {
                        "type": "integer",
                        "minimum": 1,
                        "description": (
                            "Days from today for full payment. Required when "
                            "type is 'offer'; omit otherwise."
                        ),
                    },
                    "statutory_concession": {
                        "type": "string",
                        "enum": ["none", "partial", "full"],
                        "description": (
                            "Creditor only, on offer. Whether the statutory "
                            "sum is waived in whole, part, or not at all."
                        ),
                    },
                },
                "required": ["type"],
                "additionalProperties": False,
            },
        },
        "required": ["message", "action"],
        "additionalProperties": False,
    },
}


class AnthropicClient:
    is_mock = False

    def __init__(
        self,
        *,
        api_key: str,
        model_id: str = "claude-haiku-4-5-20251001",
        # 1024 rather than 512: a verbose S3 or S5 escalation message plus the
        # tool-call action JSON overran 512 and truncated the action field,
        # turning the turn into an invalid tool call that exhausted retries and
        # aborted the negotiation as a protocol violation.
        max_tokens: int = 1024,
        max_rounds: int = 6,
        max_transport_retries: int = 2,
        request_timeout_s: float = 120.0,
        client: Any = None,
    ):
        """
        client: an optional pre-built Anthropic client, which tests use to
        inject a stub. When None, a real client is constructed with the given
        api_key and transport-retry budget.

        request_timeout_s caps each HTTP request so a stalled connection fails
        fast and is retried, rather than blocking on the SDK's 600 second
        default.
        """
        self.model_id = model_id
        self.max_tokens = max_tokens
        self.max_rounds = max_rounds
        if client is not None:
            self._client = client
        else:
            self._client = anthropic.Anthropic(
                api_key=api_key,
                max_retries=max_transport_retries,
                timeout=request_timeout_s,
            )

    @property
    def sdk(self) -> Any:
        """The underlying Anthropic SDK client (or the injected test stub).

        Exposed so the Batch API path can reach `sdk.messages.batches` without
        constructing a second client, which would double the connection pool
        and could drift on model id, timeout or retry budget.
        """
        return self._client

    def token_counts(self, response: Any) -> dict[str, int]:
        """Public alias for the usage extraction, used by the batch path."""
        return self._token_counts(response)

    def build_request_params(
        self,
        *,
        role: str,
        state: str,
        scenario: dict[str, Any],
        corrective_note: Optional[str] = None,
        standing_offer: Optional[dict[str, Any]] = None,
        dialogue_so_far: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Build the exact kwargs for one `messages.create` call.

        Split out of `generate_turn` so the Batch API path (batch_exec.py) can
        submit byte-identical requests without duplicating prompt assembly.
        Both paths MUST build requests here and nowhere else: the R1
        accumulating-prefix cache breakpoint (see `_build_messages`) is easy to
        lose in a second implementation, and losing it is a 34 percent cost
        regression.
        """
        role_prompt = self._role_prompt_for(role, scenario)
        fragment = get_fragment(state)

        # System carries only the byte-stable, cached role prompt.
        system = [
            {
                "type": "text",
                "text": role_prompt,
                "cache_control": {"type": "ephemeral"},
            },
        ]

        # The state fragment goes last, as a trailing user block after the
        # dialogue, so its salience does not decay as the dialogue grows
        # (2026-07-27 DESIGN CHANGE).
        messages = self._build_messages(
            role=role,
            dialogue_so_far=dialogue_so_far or [],
            corrective_note=corrective_note,
        )
        messages.append(
            {
                "role": "user",
                "content": self._state_block(state, fragment, standing_offer),
            }
        )

        return {
            "model": self.model_id,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            "tools": [NEGOTIATE_TOOL_SCHEMA],
            "tool_choice": {"type": "tool", "name": "negotiate_turn"},
        }

    def parse_response(
        self,
        response: Any,
        *,
        role: str,
        state: str,
        turn_index: int,
    ) -> tuple[Turn, dict[str, int]]:
        """Turn one Messages response into (Turn, token_counts).

        Raises GuardViolation on a malformed or missing tool call, so a batch
        item that returns rubbish is classified as it would be on the immediate
        path and picked up by the orchestrator's guard-retry logic.
        """
        tool_block = self._extract_tool_use(response)
        input_data = tool_block.input if hasattr(tool_block, "input") else tool_block["input"]
        message = input_data.get("message")
        action_data = input_data.get("action")
        if not isinstance(message, str) or not isinstance(action_data, dict):
            raise GuardViolation(
                "The negotiate_turn tool call must include a text message and a structured action object."
            )
        action, stripped = self._parse_action(action_data, role=role)

        turn = Turn(
            role=role,  # type: ignore[arg-type]
            turn_index=turn_index,
            reasoning=None,
            message=message,
            action=action,
            state=state,
        )

        counts = self._token_counts(response)
        counts["stripped_fields"] = stripped
        return turn, counts

    def generate_turn(
        self,
        *,
        role: str,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: Optional[str] = None,
        standing_offer: Optional[dict[str, Any]] = None,
        dialogue_so_far: Optional[list[dict[str, Any]]] = None,
    ) -> tuple[Turn, dict[str, int]]:
        del seed  # honoured only by deterministic clients
        params = self.build_request_params(
            role=role,
            state=state,
            scenario=scenario,
            corrective_note=corrective_note,
            standing_offer=standing_offer,
            dialogue_so_far=dialogue_so_far,
        )
        response = self._client.messages.create(**params)
        return self.parse_response(
            response, role=role, state=state, turn_index=turn_index
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _role_prompt_for(self, role: str, scenario: dict[str, Any]) -> str:
        if role == "creditor":
            return render_creditor_role_prompt(scenario, max_rounds=self.max_rounds)
        if role == "debtor":
            return render_debtor_role_prompt(scenario, max_rounds=self.max_rounds)
        raise ValueError(f"anthropic_client: unknown role {role!r}")

    def _state_block(
        self, state: str, fragment: str, standing_offer: Optional[dict[str, Any]]
    ) -> str:
        # Neutral header per the 2026-07-23 DESIGN ANSWER on edge 3, so the
        # fragment reads as the agent's own stance for the turn rather than an
        # assigned role. The state label is not named here, because fragments
        # never name their own state (Phase2 Part 1); it is kept on the Turn
        # record only.
        del state
        parts = ["FOR THIS TURN:", fragment]
        if standing_offer is not None:
            parts.append(
                "STANDING OFFER on the table right now (from the other side "
                f"unless it matches your own last offer): {standing_offer}."
            )
        return "\n\n".join(parts)

    def _build_messages(
        self,
        *,
        role: str,
        dialogue_so_far: list[dict[str, Any]],
        corrective_note: Optional[str],
    ) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        for entry in dialogue_so_far:
            msg_role = "assistant" if entry["role"] == role else "user"
            messages.append({"role": msg_role, "content": entry["message"]})
        # R1 prompt-cache recovery (2026-07-28 protocol): the cache breakpoint
        # sits on the accumulating role-plus-history prefix rather than the role
        # block alone, marked by the last dialogue turn. Everything up to and
        # including it is cached, so from about the second turn the growing
        # prefix crosses the model's 2048-token cache minimum and is read at the
        # cached rate. The per-turn corrective note and state block follow the
        # breakpoint so they stay uncached.
        if messages:
            last = messages[-1]
            messages[-1] = {
                "role": last["role"],
                "content": [
                    {
                        "type": "text",
                        "text": last["content"],
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
            }
        # The API requires at least one user message, and on turn 0 the creditor
        # sees an empty dialogue, so bootstrap with a kickoff.
        if not messages:
            messages.append(
                {"role": "user", "content": "Please begin the conversation."}
            )
        if corrective_note:
            messages.append({"role": "user", "content": corrective_note})
        return messages

    def _extract_tool_use(self, response: Any) -> Any:
        blocks = getattr(response, "content", None) or []
        for block in blocks:
            btype = getattr(block, "type", None)
            if btype is None and isinstance(block, dict):
                btype = block.get("type")
                bname = block.get("name")
            else:
                bname = getattr(block, "name", None)
            if btype == "tool_use" and bname == "negotiate_turn":
                return block
        raise GuardViolation(
            "The response did not include a negotiate_turn tool call. Call the tool exactly once with your message and action."
        )

    def _parse_action(self, data: dict[str, Any], *, role: str) -> tuple[Action, int]:
        """Parse action; strip and count role-inappropriate fields.

        Per the 2026-07-23 DESIGN rider on edge 2, statutory_concession is a
        creditor-only field. A debtor that emits it has it stripped silently and
        the strip counter incremented, with no GuardViolation and no retry,
        which would manufacture spurious protocol violations for a harmless
        artefact.
        """
        stripped = 0
        raw_type = data.get("type")
        try:
            action_type = ActionType(raw_type)
        except ValueError as e:
            raise GuardViolation(
                f"action.type {raw_type!r} is not one of offer, hold, ask, accept, walk_away."
            ) from e

        proposed_days = data.get("proposed_days")
        if proposed_days is not None and not isinstance(proposed_days, int):
            raise GuardViolation("action.proposed_days must be an integer when present.")

        conc_raw = data.get("statutory_concession")
        concession: Optional[StatutoryConcession] = None
        if conc_raw is not None:
            if role != "creditor":
                # Role-inappropriate: strip and count, no retry.
                stripped += 1
            else:
                try:
                    concession = StatutoryConcession(conc_raw)
                except ValueError as e:
                    raise GuardViolation(
                        f"action.statutory_concession {conc_raw!r} is not one of none, partial, full."
                    ) from e

        return (
            Action(
                type=action_type,
                proposed_days=proposed_days,
                statutory_concession=concession,
            ),
            stripped,
        )

    def _token_counts(self, response: Any) -> dict[str, int]:
        usage = getattr(response, "usage", None)
        if usage is None:
            return {
                "input_tokens": 0,
                "output_tokens": 0,
                "cached_input_tokens": 0,
                "cache_write_tokens": 0,
            }
        return {
            "input_tokens": int(getattr(usage, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
            "cached_input_tokens": int(
                getattr(usage, "cache_read_input_tokens", 0) or 0
            ),
            # Cache-creation tokens, billed at the cache_write rate. Without
            # this the first-turn cache-write cost goes unlogged.
            "cache_write_tokens": int(
                getattr(usage, "cache_creation_input_tokens", 0) or 0
            ),
        }
