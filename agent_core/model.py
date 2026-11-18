"""The model interface. Any provider only has to implement `complete`."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0


class Model(Protocol):
    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply: ...


class ScriptedModel:
    """A fake model that replays prepared replies. Used for offline tests.

    A reply can also be a function of the messages, for tests that need to react.
    """

    def __init__(self, replies: list[Any]):
        self._replies = list(replies)
        self.calls = 0
        self.seen: list[list[dict[str, Any]]] = []

    def complete(self, messages, tools):
        self.calls += 1
        self.seen.append([dict(m) for m in messages])
        if not self._replies:
            raise RuntimeError("ScriptedModel ran out of replies")
        nxt = self._replies.pop(0)
        return nxt(messages) if callable(nxt) else nxt
