"""Offline tests for the Anthropic (Claude Haiku) adapter. No network, no key, no SDK call.

The replies below are hand-built from the documented Messages API shape.
They are replaced or backed by a recorded real reply once the key is in .env
(see scripts/probe_anthropic.py).
"""
import pytest

from agent_core.provider_anthropic import (
    MAX_TOKENS,
    AnthropicModel,
    is_rate_limit,
    is_transient,
    parse_response,
    to_anthropic_messages,
    to_anthropic_tools,
)


class FakeError(Exception):
    def __init__(self, text, status_code=None):
        super().__init__(text)
        self.status_code = status_code


class FakeClient:
    """Stands in for anthropic.Anthropic. Returns scripted replies or raises errors."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def no_wait(_seconds):
    return None


def text_reply(text, in_tokens=10, out_tokens=5):
    return {"id": "msg_1", "type": "message", "role": "assistant", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": in_tokens, "output_tokens": out_tokens}}


def tool_reply(name, args, call_id="toolu_01", in_tokens=84, out_tokens=48, lead_text=None):
    content = []
    if lead_text:
        content.append({"type": "text", "text": lead_text})
    content.append({"type": "tool_use", "id": call_id, "name": name, "input": args})
    return {"id": "msg_2", "type": "message", "role": "assistant", "stop_reason": "tool_use",
            "content": content, "usage": {"input_tokens": in_tokens, "output_tokens": out_tokens}}


def new_id_factory():
    n = {"i": 0}

    def new_id():
        n["i"] += 1
        return f"call_{n['i']}"
    return new_id


# ---------- translation: messages ----------

def test_system_goes_to_top_level_and_user_stays_a_message():
    system, messages = to_anthropic_messages(
        [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hi"}])
    assert system == "Be brief."
    assert messages == [{"role": "user", "content": "Hi"}]


def test_no_system_message_gives_none():
    system, _ = to_anthropic_messages([{"role": "user", "content": "Hi"}])
    assert system is None


def test_assistant_tool_call_becomes_tool_use_block():
    _, messages = to_anthropic_messages(
        [{"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "name": "submit_intake", "args": {"business_unit": "Sales"}}]}])
    assert messages == [{"role": "assistant", "content": [
        {"type": "tool_use", "id": "c1", "name": "submit_intake",
         "input": {"business_unit": "Sales"}}]}]


def test_assistant_text_comes_before_its_tool_calls():
    _, messages = to_anthropic_messages(
        [{"role": "assistant", "content": "Saving.", "tool_calls": [
            {"id": "c1", "name": "t", "args": {}}]}])
    assert [b["type"] for b in messages[0]["content"]] == ["text", "tool_use"]


def test_plain_assistant_text_turn():
    _, messages = to_anthropic_messages([{"role": "assistant", "content": "Done.", "tool_calls": []}])
    assert messages == [{"role": "assistant", "content": [{"type": "text", "text": "Done."}]}]


def test_consecutive_tool_results_share_one_user_message():
    _, messages = to_anthropic_messages(
        [{"role": "tool", "tool_call_id": "c1", "name": "a", "content": "ok-a"},
         {"role": "tool", "tool_call_id": "c2", "name": "b", "content": "ok-b"}])
    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == [
        {"type": "tool_result", "tool_use_id": "c1", "content": "ok-a"},
        {"type": "tool_result", "tool_use_id": "c2", "content": "ok-b"}]


def test_tool_results_after_separate_assistant_turns_stay_separate():
    _, messages = to_anthropic_messages([
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "a", "args": {}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "a", "content": "ok-a"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c2", "name": "b", "args": {}}]},
        {"role": "tool", "tool_call_id": "c2", "name": "b", "content": "ok-b"}])
    assert [m["role"] for m in messages] == ["assistant", "user", "assistant", "user"]


def test_empty_assistant_turn_is_skipped():
    _, messages = to_anthropic_messages([{"role": "assistant", "content": "", "tool_calls": []}])
    assert messages == []


def test_unknown_role_is_refused():
    with pytest.raises(ValueError):
        to_anthropic_messages([{"role": "wizard", "content": "x"}])


def test_missing_args_become_an_empty_object():
    _, messages = to_anthropic_messages(
        [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "t", "args": None}]}])
    assert messages[0]["content"][0]["input"] == {}


# ---------- translation: tools ----------

def test_tools_use_input_schema_with_the_full_schema():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}, "$defs": {}}
    tools = to_anthropic_tools([{"name": "t", "description": "d", "parameters": schema}])
    assert tools == [{"name": "t", "description": "d", "input_schema": schema}]


def test_no_tools_gives_none():
    assert to_anthropic_tools([]) is None


# ---------- parsing ----------

def test_text_reply_parses_with_usage():
    reply = parse_response(text_reply("Hello", 12, 7), new_id_factory())
    assert reply.text == "Hello"
    assert reply.tool_calls == []
    assert (reply.input_tokens, reply.output_tokens) == (12, 7)


def test_tool_use_reply_parses_id_name_args():
    reply = parse_response(tool_reply("submit_intake", {"business_unit": "Sales"}, "toolu_9"),
                           new_id_factory())
    assert [(c.id, c.name, c.args) for c in reply.tool_calls] == [
        ("toolu_9", "submit_intake", {"business_unit": "Sales"})]


def test_text_before_a_tool_call_is_kept():
    reply = parse_response(tool_reply("t", {}, lead_text="Saving it."), new_id_factory())
    assert reply.text == "Saving it."
    assert len(reply.tool_calls) == 1


def test_two_tool_calls_in_one_reply():
    resp = tool_reply("a", {})
    resp["content"].append({"type": "tool_use", "id": "toolu_02", "name": "b", "input": {"x": 1}})
    reply = parse_response(resp, new_id_factory())
    assert [c.name for c in reply.tool_calls] == ["a", "b"]


def test_thinking_blocks_are_not_part_of_the_answer():
    resp = text_reply("Answer")
    resp["content"].insert(0, {"type": "thinking", "thinking": "private notes", "signature": "s"})
    resp["content"].insert(0, {"type": "redacted_thinking", "data": "xxx"})
    reply = parse_response(resp, new_id_factory())
    assert reply.text == "Answer"


def test_missing_tool_id_gets_a_new_one():
    resp = tool_reply("t", {})
    del resp["content"][0]["id"]
    reply = parse_response(resp, new_id_factory())
    assert reply.tool_calls[0].id == "call_1"


def test_refusal_stop_reason_is_an_error_not_an_empty_answer():
    resp = {"stop_reason": "refusal", "content": [], "usage": {"input_tokens": 5, "output_tokens": 0}}
    with pytest.raises(RuntimeError, match="refus"):
        parse_response(resp, new_id_factory())


def test_cut_off_reply_is_an_error():
    resp = text_reply("partial")
    resp["stop_reason"] = "max_tokens"
    with pytest.raises(RuntimeError, match="max_tokens"):
        parse_response(resp, new_id_factory())


def test_missing_usage_counts_as_zero():
    resp = text_reply("x")
    del resp["usage"]
    reply = parse_response(resp, new_id_factory())
    assert (reply.input_tokens, reply.output_tokens) == (0, 0)


# ---------- the model: request shape, cost, retries ----------

def make_model(outcomes, **kw):
    client = FakeClient(outcomes)
    model = AnthropicModel("claude-haiku-5-5", client=client, sleep=no_wait, **kw)
    return model, client


def test_request_shape():
    model, client = make_model([text_reply("ok")])
    model.complete([{"role": "system", "content": "S"}, {"role": "user", "content": "U"}],
                   [{"name": "t", "description": "d", "parameters": {"type": "object"}}])
    req = client.requests[0]
    assert req["model"] == "claude-haiku-5-5"
    assert req["system"] == "S"
    assert req["messages"] == [{"role": "user", "content": "U"}]
    assert req["tools"][0]["input_schema"] == {"type": "object"}
    assert req["max_tokens"] == MAX_TOKENS


def test_no_sampling_settings_are_sent():
    """Haiku 5.5 rejects temperature other than 1, top_p, top_k. The adapter sends none of them."""
    model, client = make_model([text_reply("ok")])
    model.complete([{"role": "user", "content": "U"}], [])
    for name in ("temperature", "top_p", "top_k"):
        assert name not in client.requests[0]


def test_no_tools_and_no_system_are_left_out_of_the_request():
    model, client = make_model([text_reply("ok")])
    model.complete([{"role": "user", "content": "U"}], [])
    assert "tools" not in client.requests[0]
    assert "system" not in client.requests[0]


def test_cost_comes_from_the_prices():
    model, _ = make_model([text_reply("ok", 1_000_000, 1_000_000)],
                          price_input_per_million=0.10, price_output_per_million=0.50)
    reply = model.complete([{"role": "user", "content": "U"}], [])
    assert reply.cost_usd == pytest.approx(0.60)


def test_cost_is_zero_when_no_prices_are_given():
    model, _ = make_model([text_reply("ok")])
    assert model.complete([{"role": "user", "content": "U"}], []).cost_usd == 0.0


def test_rate_limit_is_retried_then_succeeds():
    model, client = make_model([FakeError("rate_limit_error", 429), text_reply("ok")])
    assert model.complete([{"role": "user", "content": "U"}], []).text == "ok"
    assert len(client.requests) == 2


def test_overloaded_529_and_503_are_retried():
    model, client = make_model([FakeError("overloaded_error", 529), FakeError("unavailable", 503),
                                text_reply("ok")])
    assert model.complete([{"role": "user", "content": "U"}], []).text == "ok"
    assert len(client.requests) == 3


def test_retries_stop_after_two_and_the_error_surfaces():
    model, client = make_model([FakeError("rate_limit_error", 429)] * 3)
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "U"}], [])
    assert len(client.requests) == 3


def test_a_bad_request_is_not_retried():
    model, client = make_model([FakeError("invalid_request_error", 400)])
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "U"}], [])
    assert len(client.requests) == 1


def test_an_auth_error_is_not_retried():
    model, client = make_model([FakeError("authentication_error", 401)])
    with pytest.raises(FakeError):
        model.complete([{"role": "user", "content": "U"}], [])
    assert len(client.requests) == 1


def test_error_classification():
    assert is_rate_limit(FakeError("x", 429))
    assert is_rate_limit(FakeError("rate_limit_error: slow down"))
    assert is_transient(FakeError("x", 529))
    assert is_transient(FakeError("x", 503))
    assert is_transient(FakeError("overloaded_error"))
    assert not is_transient(FakeError("x", 400))
    assert not is_rate_limit(FakeError("x", 400))


def test_scoring_counts_anthropic_service_errors_as_provider_failures():
    """A service failure says nothing about the agent, so scoring must not blame the agent.
    The error text is what the trace holds: 'ClassName: message'."""
    from evals.scoring import is_provider_failure
    overloaded = "OverloadedError: Error code: 529 - {'type': 'error', 'error': {'type': 'overloaded_error'}}"
    limited = "RateLimitError: Error code: 429 - {'error': {'type': 'rate_limit_error'}}"
    assert is_provider_failure(overloaded)
    assert is_provider_failure(limited)
    assert is_provider_failure("503 UNAVAILABLE")  # the Gemini cases still count
    assert not is_provider_failure("BadRequestError: Error code: 400 - invalid_request_error")
    assert not is_provider_failure("KeyError: 'name'")


def test_the_adapter_never_logs_the_key(capsys):
    model, _ = make_model([text_reply("ok")])
    model.complete([{"role": "user", "content": "U"}], [])
    out = capsys.readouterr()
    assert "sk-ant" not in out.out + out.err
