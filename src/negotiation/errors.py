"""Shared exception types for the orchestrator and client layer.

Split into its own module so the AnthropicClient can raise GuardViolation on a
malformed tool call without importing the orchestrator, which would be
circular.
"""

from __future__ import annotations


class GuardViolation(Exception):
    """Raised when an action or a tool call breaks a protocol rule.

    Caught by the orchestrator's _drive_turn, which re-prompts the same node
    with a corrective note, up to N=2 retries per the 2026-07-23 DESIGN ANSWER
    on Q1.
    """

    def __init__(self, rule: str):
        super().__init__(rule)
        self.rule = rule
