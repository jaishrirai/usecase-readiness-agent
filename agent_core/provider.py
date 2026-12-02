"""Gemini adapter. Translates the loop's messages and tool specs to the Gemini API and back.

Only this file knows the provider's format. The loop and the tools never see it.
The API key is read from the .env file (GEMINI_API_KEY). It is never printed or logged.

Three facts this file depends on (checked against the probe on 18 Nov 2026):
1. A reply holds parts. A function call is a part with name and args.
2. A tool result goes back as a user turn with a functionResponse part.
3. Token counts come back in usageMetadata.

Gemini 3 models also return a thoughtSignature with each function call, and reject
the next request if it is missing. The adapter keeps each signature and sends it back.

Rate limits: the free tier allows 15 requests a minute. Calls are spaced at least
PACE_SECONDS apart (13 a minute), so per-minute 429 errors are rare. A 429 that still
happens is retried twice, with a short wait. A 503 (UNAVAILABLE, high demand) is retried the same
way, with a longer wait, because the service needs time to recover.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable

from .model import ModelReply, ToolCall

RETRY_ATTEMPTS = 2        # retries after the first attempt, for rate limit (429) and 503 errors only
RETRY_WAIT_SECONDS = 2.0  # wait grows by this amount on each retry
TRANSIENT_WAIT_SECONDS = 10.0  # wait before a 503 retry; grows by this amount on each retry
PACE_SECONDS = 4.5        # minimum gap between calls: 13 a minute, under the 15 RPM limit
TEMPERATURE = 0.0         # same answers on reruns, where the API allows it

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


# ---------- pure translation (no network, testable offline) ----------

def to_gemini_contents(messages: list[dict[str, Any]],
                       signatures: dict[str, str]) -> tuple[str | None, list[dict[str, Any]]]:
    """Loop messages -> (system instruction, Gemini contents)."""
    system_texts: list[str] = []
    contents: list[dict[str, Any]] = []
    previous_was_tool = False

    for m in messages:
        role = m.get("role")
        if role == "system":
            system_texts.append(m.get("content", ""))
            previous_was_tool = False
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": m.get("content", "")}]})
            previous_was_tool = False
        elif role == "assistant":
            parts: list[dict[str, Any]] = []
            if m.get("content"):
                parts.append({"text": m["content"]})
            for call in m.get("tool_calls") or []:
                part: dict[str, Any] = {"functionCall": {"name": call["name"],
                                                          "args": call.get("args") or {}}}
                signature = signatures.get(call["id"])
                if signature:
                    part["thoughtSignature"] = signature
                parts.append(part)
            if parts:  # an empty model turn is refused by the API, so it is skipped
                contents.append({"role": "model", "parts": parts})
            previous_was_tool = False
        elif role == "tool":
            part = {"functionResponse": {"name": m["name"],
                                         "response": {"result": m.get("content", "")}}}
            # Results for one model turn go together in one user turn.
            if previous_was_tool:
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
            previous_was_tool = True
        else:
            raise ValueError(f"unknown message role: {role!r}")

    system = "\n".join(system_texts) if system_texts else None
    return system, contents


def to_gemini_tools(specs: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Tool specs (name, description, JSON schema) -> Gemini function declarations."""
    if not specs:
        return None
    declarations = [{
        "name": s["name"],
        "description": s["description"],
        # The full JSON schema is passed as is, so nested models and optional fields survive.
        "parametersJsonSchema": s["parameters"],
    } for s in specs]
    return [{"functionDeclarations": declarations}]


def _field(d: dict[str, Any], camel: str, snake: str) -> Any:
    return d.get(camel, d.get(snake))


def parse_response(resp: dict[str, Any], signatures: dict[str, str],
                   new_id: Callable[[], str]) -> ModelReply:
    """Gemini response (as a dict) -> ModelReply. Stores any thought signatures."""
    candidates = resp.get("candidates") or []
    if not candidates:
        raise RuntimeError("the model returned no candidates")
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []

    text_parts: list[str] = []
    calls: list[ToolCall] = []
    for part in parts:
        if part.get("thought"):  # reasoning summaries are not part of the answer
            continue
        if "functionCall" in part:
            fc = part["functionCall"]
            call_id = fc.get("id") or new_id()
            signature = _field(part, "thoughtSignature", "thought_signature")
            if signature:
                signatures[call_id] = signature
            calls.append(ToolCall(id=call_id, name=fc["name"], args=fc.get("args") or {}))
        elif "text" in part:
            text_parts.append(part["text"])

    usage = _field(resp, "usageMetadata", "usage_metadata") or {}
    input_tokens = _field(usage, "promptTokenCount", "prompt_token_count") or 0
    output_tokens = (_field(usage, "candidatesTokenCount", "candidates_token_count") or 0) + \
        (_field(usage, "thoughtsTokenCount", "thoughts_token_count") or 0)

    return ModelReply(text="".join(text_parts), tool_calls=calls,
                      input_tokens=input_tokens, output_tokens=output_tokens)


# ---------- error classification ----------

def is_rate_limit(error: Exception) -> bool:
    text = str(error)
    return getattr(error, "code", None) == 429 or "429" in text or "RESOURCE_EXHAUSTED" in text


def is_transient(error: Exception) -> bool:
    """A 503 UNAVAILABLE (high demand) is the service failing, not the request. Worth a retry."""
    text = str(error)
    return getattr(error, "code", None) == 503 or bool(re.search(r"\b503\b", text)) or "UNAVAILABLE" in text


def is_daily_limit(error: Exception) -> bool:
    """A daily quota does not reset within a few seconds, so retrying is pointless."""
    text = str(error).lower()
    return "per day" in text or "perday" in text


# ---------- the model ----------

def _to_dict(resp: Any) -> dict[str, Any]:
    if isinstance(resp, dict):
        return resp
    return resp.model_dump(mode="json", by_alias=True, exclude_none=True)


class GeminiModel:
    """Implements the Model interface (complete) for the Gemini API."""

    def __init__(self, model_id: str, client: Any = None,
                 price_input_per_million: float = 0.0, price_output_per_million: float = 0.0,
                 min_interval_seconds: float = PACE_SECONDS,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.model_id = model_id
        self._client = client
        self._price_in = price_input_per_million
        self._price_out = price_output_per_million
        self._min_interval = min_interval_seconds
        self._sleep = sleep
        self._clock = clock
        self._last_call: float | None = None
        self._signatures: dict[str, str] = {}
        self._id_counter = 0

    def _new_id(self) -> str:
        self._id_counter += 1
        return f"call_{self._id_counter}"

    def _pace(self) -> None:
        """Wait until at least min_interval seconds have passed since the last request."""
        if self._last_call is not None:
            wait = self._min_interval - (self._clock() - self._last_call)
            if wait > 0:
                self._sleep(wait)
        self._last_call = self._clock()

    def _generate(self, contents: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
        if self._client is None:
            self._client = make_client()
        attempt = 0
        while True:
            self._pace()
            try:
                resp = self._client.models.generate_content(
                    model=self.model_id, contents=contents, config=config)
                return _to_dict(resp)
            except Exception as error:
                transient = is_transient(error)
                rate_limited = is_rate_limit(error) and not is_daily_limit(error)
                if not (transient or rate_limited) or attempt >= RETRY_ATTEMPTS:
                    raise
                attempt += 1
                self._sleep((TRANSIENT_WAIT_SECONDS if transient else RETRY_WAIT_SECONDS) * attempt)

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ModelReply:
        system, contents = to_gemini_contents(messages, self._signatures)
        config: dict[str, Any] = {"temperature": TEMPERATURE}
        declarations = to_gemini_tools(tools)
        if declarations:
            config["tools"] = declarations
        if system:
            config["systemInstruction"] = {"parts": [{"text": system}]}

        resp = self._generate(contents, config)
        reply = parse_response(resp, self._signatures, self._new_id)
        reply.cost_usd = (reply.input_tokens * self._price_in +
                          reply.output_tokens * self._price_out) / 1_000_000
        return reply


def make_client() -> Any:
    """Build the Gemini client from .env. The key is never printed."""
    import os

    from dotenv import load_dotenv
    from google import genai

    load_dotenv(ENV_FILE)
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY is not set. Add it to the .env file in the repo root.")
    return genai.Client()
