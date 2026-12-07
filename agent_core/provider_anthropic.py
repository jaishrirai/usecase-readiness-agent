"""Anthropic adapter (Claude Haiku). Translates the loop's messages and tool specs to the
Anthropic Messages API and back.

Only this file knows the provider's format. The loop and the tools never see it.
The API key is read from the .env file (ANTHROPIC_API_KEY). It is never printed or logged.

Facts this file depends on (from the Anthropic docs; confirmed by scripts/probe_anthropic.py):
1. The system prompt is a top-level field, not a message.
2. A reply holds content blocks. A tool call is a "tool_use" block with id, name and input.
3. A tool result goes back as a user message holding "tool_result" blocks, one per call.
4. Token counts come back in usage.input_tokens and usage.output_tokens.
5. Claude Haiku 5.5 rejects temperature other than 1, top_p, top_k. So none are sent, and
   reruns are not identical. This is one honest difference from the Gemini runs (temperature 0).
6. Thinking tokens count toward max_tokens, so MAX_TOKENS is generous.

Errors: 429 (rate limit), 529 (overloaded) and 5xx are retried twice with a short wait.
Anything else (a bad request, a wrong key) is raised at once.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable

from .model import ModelReply, ToolCall

RETRY_ATTEMPTS = 2        # retries after the first attempt, for rate limit and overloaded errors only
RETRY_WAIT_SECONDS = 2.0  # wait grows by this amount on each retry
TRANSIENT_WAIT_SECONDS = 10.0
MAX_TOKENS = 4096         # thinking tokens count toward this limit

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


# ---------- pure translation (no network, testable offline) ----------

def to_anthropic_messages(messages: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    """Loop messages -> (system prompt, Anthropic messages)."""
    system_texts: list[str] = []
    out: list[dict[str, Any]] = []
    previous_was_tool = False

    for m in messages:
        role = m.get("role")
        if role == "system":
            system_texts.append(m.get("content", ""))
            previous_was_tool = False
        elif role == "user":
            out.append({"role": "user", "content": m.get("content", "")})
            previous_was_tool = False
        elif role == "assistant":
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for call in m.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": call["id"], "name": call["name"],
                               "input": call.get("args") or {}})
            if blocks:  # an empty assistant turn is refused by the API, so it is skipped
                out.append({"role": "assistant", "content": blocks})
            previous_was_tool = False
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"],
                     "content": m.get("content", "")}
            # Results for one assistant turn go together in one user message.
            if previous_was_tool:
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
            previous_was_tool = True
        else:
            raise ValueError(f"unknown message role: {role!r}")

    system = "\n".join(system_texts) if system_texts else None
    return system, out


def to_anthropic_tools(specs: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Tool specs (name, description, JSON schema) -> Anthropic tool definitions."""
    if not specs:
        return None
    return [{"name": s["name"], "description": s["description"],
             "input_schema": s["parameters"]} for s in specs]


def parse_response(resp: dict[str, Any], new_id: Callable[[], str]) -> ModelReply:
    """Anthropic response (as a dict) -> ModelReply."""
    stop = resp.get("stop_reason")
    if stop == "refusal":
        raise RuntimeError("the model refused to answer (stop_reason refusal)")
    if stop == "max_tokens":
        raise RuntimeError("the reply was cut off (stop_reason max_tokens); raise MAX_TOKENS")

    text_parts: list[str] = []
    calls: list[ToolCall] = []
    for block in resp.get("content") or []:
        kind = block.get("type")
        if kind == "text":
            text_parts.append(block.get("text", ""))
        elif kind == "tool_use":
            calls.append(ToolCall(id=block.get("id") or new_id(), name=block["name"],
                                  args=block.get("input") or {}))
        # thinking and redacted_thinking blocks are not part of the answer

    usage = resp.get("usage") or {}
    return ModelReply(text="".join(text_parts), tool_calls=calls,
                      input_tokens=usage.get("input_tokens") or 0,
                      output_tokens=usage.get("output_tokens") or 0)


# ---------- error classification ----------

def is_rate_limit(error: Exception) -> bool:
    text = str(error)
    return getattr(error, "status_code", None) == 429 or "rate_limit_error" in text \
        or "Error code: 429" in text


def is_transient(error: Exception) -> bool:
    """Overloaded (529) or a server error (5xx). The service is failing, not the request."""
    text = str(error)
    code = getattr(error, "status_code", None)
    return (isinstance(code, int) and (code == 529 or 500 <= code < 600)) \
        or "overloaded_error" in text or bool(re.search(r"Error code: 5\d\d", text))


# ---------- the model ----------

def _to_dict(resp: Any) -> dict[str, Any]:
    if isinstance(resp, dict):
        return resp
    return resp.model_dump(mode="json", exclude_none=True)


class AnthropicModel:
    """Implements the Model interface (complete) for the Anthropic Messages API."""

    def __init__(self, model_id: str, client: Any = None,
                 price_input_per_million: float = 0.0, price_output_per_million: float = 0.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.model_id = model_id
        self._client = client
        self._price_in = price_input_per_million
        self._price_out = price_output_per_million
        self._sleep = sleep
        self._id_counter = 0

    def _new_id(self) -> str:
        self._id_counter += 1
        return f"call_{self._id_counter}"

    def _create(self, request: dict[str, Any]) -> dict[str, Any]:
        if self._client is None:
            self._client = make_client()
        attempt = 0
        while True:
            try:
                return _to_dict(self._client.messages.create(**request))
            except Exception as error:
                transient = is_transient(error)
                limited = is_rate_limit(error)
                if not (transient or limited) or attempt >= RETRY_ATTEMPTS:
                    raise
                attempt += 1
                self._sleep((TRANSIENT_WAIT_SECONDS if transient else RETRY_WAIT_SECONDS) * attempt)

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        system, converted = to_anthropic_messages(messages)
        request: dict[str, Any] = {"model": self.model_id, "max_tokens": MAX_TOKENS,
                                   "messages": converted}
        if system:
            request["system"] = system
        anthropic_tools = to_anthropic_tools(tools)
        if anthropic_tools:
            request["tools"] = anthropic_tools

        reply = parse_response(self._create(request), self._new_id)
        reply.cost_usd = (reply.input_tokens * self._price_in +
                          reply.output_tokens * self._price_out) / 1_000_000
        return reply


def make_client() -> Any:
    """Build the Anthropic client from .env. The key is never printed. The SDK's own retries are
    off, so the adapter's retry rule is the only one and the trace shows what really happened."""
    import os

    import anthropic
    from dotenv import load_dotenv

    load_dotenv(ENV_FILE)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to the .env file in the repo root.")
    return anthropic.Anthropic(max_retries=0)
