"""Tests against two REAL Haiku replies recorded on 7 Dec 2026 by scripts/probe_anthropic.py."""
import json
from pathlib import Path

from agent_core.provider_anthropic import AnthropicModel, parse_response, to_anthropic_messages

FIXTURES = Path(__file__).parent / "fixtures" / "anthropic"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def new_id():
    return "call_x"


def test_recorded_tool_call_turn_parses():
    reply = parse_response(load("turn1_tool_call.json"), new_id)
    assert [c.name for c in reply.tool_calls] == ["submit_intake"]
    assert reply.tool_calls[0].args == {"business_unit": "Kestrel Sales",
                                        "idea_summary": "A weekly churn report."}
    assert reply.tool_calls[0].id.startswith("toolu_")
    assert (reply.input_tokens, reply.output_tokens) == (450, 91)


def test_recorded_text_turn_parses():
    reply = parse_response(load("turn2_text.json"), new_id)
    assert reply.tool_calls == []
    assert "Kestrel Sales" in reply.text
    assert (reply.input_tokens, reply.output_tokens) == (558, 77)


def test_recorded_reply_survives_a_round_trip_back_to_the_api_format():
    """The tool call id from the real reply must come back unchanged in the tool_result."""
    call = parse_response(load("turn1_tool_call.json"), new_id).tool_calls[0]
    _, messages = to_anthropic_messages([
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": call.id, "name": call.name, "args": call.args}]},
        {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": "saved"}])
    assert messages[0]["content"][0]["id"] == call.id
    assert messages[1]["content"][0]["tool_use_id"] == call.id


def test_recorded_cost_uses_the_haiku_prices():
    class Client:
        messages = None

        def create(self, **kw):
            return load("turn1_tool_call.json")
    c = Client()
    c.messages = c
    model = AnthropicModel("claude-haiku-5-5", client=c,
                           price_input_per_million=0.10, price_output_per_million=0.50)
    reply = model.complete([{"role": "user", "content": "x"}], [])
    assert reply.cost_usd == (450 * 0.10 + 91 * 0.50) / 1_000_000
