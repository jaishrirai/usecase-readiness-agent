"""Tool registry: an allowlist, argument validation and safe execution."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError


class ToolRefused(Exception):
    """Raised by a tool when a rule in code forbids the call (for example, a gate)."""


@dataclass
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[..., Any]
    writes: bool = False  # changes saved state; refused unless the session allows writes
    pauses: bool = False  # the loop hands control to a human after this tool runs
    parameters_schema: dict[str, Any] | None = None  # optional schema shown to the model

    def spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters_schema or self.args_model.model_json_schema(),
        }


def _err(kind: str, content: str) -> dict[str, Any]:
    return {"ok": False, "error_kind": kind, "content": content}


class ToolRegistry:
    def __init__(self, tools: list[Tool] | None = None):
        self._tools: dict[str, Tool] = {}
        for t in tools or []:
            self.register(t)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate tool: {tool.name}")
        self._tools[tool.name] = tool

    def names(self) -> list[str]:
        return sorted(self._tools)

    def specs(self) -> list[dict[str, Any]]:
        return [self._tools[n].spec() for n in self.names()]

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def execute(self, name: str, args: dict[str, Any], max_chars: int = 4000,
                write_allowed: bool = False) -> dict[str, Any]:
        """Never raises. Returns {ok, content, error_kind}."""
        tool = self._tools.get(name)
        if tool is None:
            return _err("unknown_tool", f"Tool '{name}' is not allowed. Allowed: {self.names()}")
        if tool.writes and not write_allowed:
            return _err("refused", f"Tool '{name}' writes data and needs human approval first.")
        if not isinstance(args, dict):
            return _err("invalid_args", "Arguments must be a JSON object.")
        try:
            parsed = tool.args_model(**args)
        except (ValidationError, TypeError) as e:
            return _err("invalid_args", f"Invalid arguments: {e}")
        try:
            out = tool.fn(**{k: getattr(parsed, k) for k in type(parsed).model_fields})
        except ToolRefused as e:
            return _err("refused", str(e))
        except Exception as e:  # tool failures go back to the model, they do not crash the loop
            return _err("tool_error", f"{type(e).__name__}: {e}")
        if isinstance(out, BaseModel):
            out = out.model_dump(mode="json")
        text = out if isinstance(out, str) else json.dumps(out, default=str)
        if len(text) > max_chars:
            text = text[:max_chars] + " ...[truncated]"
        return {"ok": True, "error_kind": None, "content": text}
