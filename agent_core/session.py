"""Session: the state that lives across turns, including the budget."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Limits:
    max_steps_per_turn: int = 8
    max_steps_total: int = 40
    max_cost_usd: float = 0.30
    max_turns: int = 12
    max_total_tokens: int = 200_000  # S14: stops the session even when the adapter reports zero cost
    max_tool_result_chars: int = 4000
    max_tool_calls_per_step: int = 5
    max_invalid_tool_inputs_per_turn: int = 2  # the first bad input plus one retry


@dataclass
class Session:
    """Caps are counted here, not inside the loop, so they carry across turns."""

    limits: Limits = field(default_factory=Limits)
    messages: list[dict[str, Any]] = field(default_factory=list)
    turns: int = 0
    steps_total: int = 0
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    stopped: str | None = None  # set once a hard cap ends the whole session
    write_allowed: bool = False  # only the human approval gate may set this
    state: dict[str, Any] = field(default_factory=dict)  # agent specific data
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def session_cap_hit(self) -> str | None:
        if self.steps_total >= self.limits.max_steps_total:
            return "max_steps_total"
        if self.cost_usd >= self.limits.max_cost_usd:
            return "max_cost"
        if self.input_tokens + self.output_tokens >= self.limits.max_total_tokens:
            return "max_total_tokens"
        return None
