"""Offline tests for the Gemini adapter. No network, no key, no SDK call."""
import json
from pathlib import Path

import pytest

from agent_core.provider import (
    PACE_SECONDS,
    GeminiModel,
    is_daily_limit,
    is_rate_limit,
    parse_response,
    to_gemini_contents,
    to_gemini_tools,
)

FIXTURES = Path(__file__).parent / "fixtures" / "gemini"


class FakeError(Exception):
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


class FakeClient:
    """Stands in for google.genai.Client. Returns scripted responses or raises errors."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.models = self

    def generate_content(self, model, contents, config):
        self.requests.append({"model": model, "contents": contents, "config": config})
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeClock:
    """A clock that only moves when the code sleeps. Lets pacing tests run instantly."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def no_wait(_seconds):
    return None


def text_reply(text, prompt=10, candidates=5):
    return {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": prompt, "candidatesTokenCount": candidates,
                              "totalTokenCount": prompt + candidates}}


def call_reply(name, args, call_id=None, signature=None):
    fc = {"name": name, "args": args}
    if call_id:
        fc["id"] = call_id
    part = {"functionCall": fc}
    if signature:
        part["thoughtSignature"] = signature
    return {"candidates": [{"content": {"role": "model", "parts": [part]}}],
            "usageMetadata": {"promptTokenCount": 84, "candidatesTokenCount": 48}}


# ---------- translation: messages ----------

def test_user_and_system_messages_translate():
    system, contents = to_gemini_contents(
        [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}], {})
    assert system == "Be brief."
    assert contents == [{"role": "user", "parts": [{"text": "Hi"}]}]


def test_assistant_tool_call_becomes_model_turn_with_signature_echoed():
    signatures = {"c1": "SIG-1"}
    _, contents = to_gemini_contents(
        [{"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "name": "submit_intake", "args": {"business_unit": "Sales"}}]}],
        signatures)
    assert contents == [{"role": "model", "parts": [
        {"functionCall": {"name": "submit_intake", "args": {"business_unit": "Sales"}},
         "thoughtSignature": "SIG-1"}]}]


def test_consecutive_tool_results_share_one_user_turn():
    _, contents = to_gemini_contents(
        [{"role": "tool", "tool_call_id": "c1", "name": "a", "content": "ok-a"},
         {"role": "tool", "tool_call_id": "c2", "name": "b", "content": "ok-b"}], {})
    assert len(contents) == 1
    assert contents[0]["role"] == "user"
    assert [p["functionResponse"]["name"] for p in contents[0]["parts"]] == ["a", "b"]
    assert contents[0]["parts"][0]["functionResponse"]["response"] == {"result": "ok-a"}


def test_empty_assistant_turn_is_skipped():
    _, contents = to_gemini_contents([{"role": "assistant", "content": "", "tool_calls": []}], {})
    assert contents == []


def test_unknown_role_is_refused():
    with pytest.raises(ValueError):
        to_gemini_contents([{"role": "wizard", "content": "x"}], {})


def test_tools_use_full_json_schema():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "$defs": {}}
    tools = to_gemini_tools([{"name": "t", "description": "d", "parameters": schema}])
    decl = tools[0]["functionDeclarations"][0]
    assert decl["parametersJsonSchema"] is schema
    assert decl["name"] == "t"


def test_no_tools_gives_none():
    assert to_gemini_tools([]) is None


# ---------- parsing ----------

def test_text_reply_fills_tokens_and_skips_thought_parts():
    resp = {"candidates": [{"content": {"parts": [
        {"text": "thinking summary", "thought": True}, {"text": "Done."}]}}],
        "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3,
                          "thoughtsTokenCount": 2}}
    reply = parse_response(resp, {}, lambda: "x")
    assert reply.text == "Done."
    assert reply.tool_calls == []
    assert (reply.input_tokens, reply.output_tokens) == (7, 5)


def test_tool_call_gets_generated_id_when_api_gives_none():
    ids = iter(["call_1"])
    reply = parse_response(call_reply("submit_intake", {"x": 1}), {}, lambda: next(ids))
    assert reply.tool_calls[0].id == "call_1"
    assert reply.tool_calls[0].args == {"x": 1}


def test_signature_is_stored_under_the_call_id():
    signatures = {}
    parse_response(call_reply("n", {}, call_id="abc", signature="SIG-9"), signatures, lambda: "z")
    assert signatures == {"abc": "SIG-9"}


def test_response_without_candidates_is_an_error():
    with pytest.raises(RuntimeError):
        parse_response({"candidates": []}, {}, lambda: "x")


# ---------- the model: config, retries, cost ----------

def test_temperature_zero_and_cost_from_prices():
    client = FakeClient([text_reply("ok", prompt=1_000_000, candidates=0)])
    model = GeminiModel("m", client=client, price_input_per_million=0.5)
    reply = model.complete([{"role": "user", "content": "hi"}], [])
    assert client.requests[0]["config"]["temperature"] == 0.0
    assert reply.cost_usd == pytest.approx(0.5)


def test_default_price_is_zero():
    model = GeminiModel("m", client=FakeClient([text_reply("ok")]))
    assert model.complete([{"role": "user", "content": "hi"}], []).cost_usd == 0.0


def test_pace_stays_under_the_free_tier_limit():
    assert PACE_SECONDS > 0
    assert 60 / PACE_SECONDS < 15  # the free tier allows 15 requests a minute


def test_calls_closer_than_the_pace_are_spaced():
    clock = FakeClock()
    client = FakeClient([text_reply("a"), text_reply("b")])
    model = GeminiModel("m", client=client, min_interval_seconds=4.5,
                        sleep=clock.sleep, clock=clock)
    model.complete([{"role": "user", "content": "1"}], [])
    model.complete([{"role": "user", "content": "2"}], [])
    assert clock.sleeps == [4.5]


def test_calls_already_far_apart_are_not_delayed():
    clock = FakeClock()
    client = FakeClient([text_reply("a"), text_reply("b")])
    model = GeminiModel("m", client=client, min_interval_seconds=4.5,
                        sleep=clock.sleep, clock=clock)
    model.complete([{"role": "user", "content": "1"}], [])
    clock.now += 10
    model.complete([{"role": "user", "content": "2"}], [])
    assert clock.sleeps == []


def test_first_call_is_never_delayed():
    clock = FakeClock()
    model = GeminiModel("m", client=FakeClient([text_reply("a")]), min_interval_seconds=4.5,
                        sleep=clock.sleep, clock=clock)
    model.complete([{"role": "user", "content": "1"}], [])
    assert clock.sleeps == []


def test_rate_limit_is_retried_then_succeeds():
    waits = []
    client = FakeClient([FakeError("429 RESOURCE_EXHAUSTED", code=429),
                         FakeError("429 RESOURCE_EXHAUSTED", code=429),
                         text_reply("finally")])
    model = GeminiModel("m", client=client, sleep=waits.append, min_interval_seconds=0.0)
    assert model.complete([{"role": "user", "content": "hi"}], []).text == "finally"
    assert len(client.requests) == 3
    assert waits == [2.0, 4.0]


def test_rate_limit_gives_up_after_two_retries():
    client = FakeClient([FakeError("429", code=429)] * 3)
    model = GeminiModel("m", client=client, sleep=no_wait)
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "hi"}], [])
    assert len(client.requests) == 3


def test_daily_quota_is_not_retried():
    client = FakeClient([FakeError("429 quota exceeded: requests per day", code=429),
                         text_reply("never reached")])
    model = GeminiModel("m", client=client, sleep=no_wait)
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "hi"}], [])
    assert len(client.requests) == 1


def test_other_errors_surface_at_once():
    client = FakeClient([FakeError("500 internal", code=500), text_reply("never reached")])
    model = GeminiModel("m", client=client, sleep=no_wait)
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "hi"}], [])
    assert len(client.requests) == 1


def test_error_classifiers():
    assert is_rate_limit(FakeError("x", code=429))
    assert not is_rate_limit(FakeError("x", code=500))
    assert is_daily_limit(FakeError("Requests per day exceeded"))
    assert not is_daily_limit(FakeError("Requests per minute exceeded"))


# ---------- recorded responses (replayed, not fetched) ----------

def _load(name):
    path = FIXTURES / name
    assert path.exists(), f"missing fixture {path}: run scripts/record_gemini_fixtures.py once"
    return json.loads(path.read_text(encoding="utf-8"))


def test_recorded_tool_call_turn_parses():
    reply = parse_response(_load("turn1_tool_call.json"), {}, lambda: "call_fallback")
    assert reply.tool_calls, "the recorded turn must contain a function call"
    assert reply.tool_calls[0].name == "submit_intake"
    assert reply.input_tokens > 0 and reply.output_tokens > 0


def test_recorded_second_turn_sends_signature_back():
    signatures = {}
    first = parse_response(_load("turn1_tool_call.json"), signatures, lambda: "call_fallback")
    assert signatures, "Gemini 3 must return a thought signature with the call; re-record"
    messages = [
        {"role": "user", "content": "Business unit: Sales. Idea: win-back email."},
        {"role": "assistant", "content": first.text,
         "tool_calls": [{"id": c.id, "name": c.name, "args": c.args} for c in first.tool_calls]},
        {"role": "tool", "tool_call_id": first.tool_calls[0].id,
         "name": first.tool_calls[0].name, "content": '{"ok": true}'},
    ]
    _, contents = to_gemini_contents(messages, signatures)
    model_turn = [c for c in contents if c["role"] == "model"][0]
    assert model_turn["parts"][-1]["thoughtSignature"] == signatures[first.tool_calls[0].id]
