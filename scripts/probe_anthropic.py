"""Probe the Anthropic adapter with two real calls and save the replies as offline fixtures.

Run once from the repo root, with ANTHROPIC_API_KEY in the .env file:
    python scripts/probe_anthropic.py

Turn 1: the model is asked to call submit_intake. Turn 2: the tool result goes back and the
model answers. Cost is a fraction of a cent. The raw replies are saved to tests/fixtures/anthropic/
with ids removed. The script stops if the key appears anywhere in what it would save or print.
"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent_core.provider_anthropic import ENV_FILE, AnthropicModel, _to_dict, make_client, to_anthropic_messages, to_anthropic_tools

MODEL_ID = "claude-haiku-5-5"
OUT_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "anthropic"
DROP_KEYS = {"id"}

SUBMIT_INTAKE = {
    "name": "submit_intake",
    "description": "Save intake fields from the stakeholder.",
    "parameters": {"type": "object",
                   "properties": {"business_unit": {"type": "string"},
                                  "idea_summary": {"type": "string"}},
                   "required": ["business_unit", "idea_summary"]},
}


def scrub(value, top=True):
    if isinstance(value, dict):
        # drop the message id at the top level and the tool_use id is kept (the next turn needs it)
        return {k: scrub(v, False) for k, v in value.items() if not (top and k in DROP_KEYS)}
    if isinstance(value, list):
        return [scrub(v, False) for v in value]
    return value


def main() -> int:
    load_dotenv(ENV_FILE)
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    client = make_client()
    messages = [
        {"role": "system", "content": "You are an intake assistant. Use the tool to save what the stakeholder says."},
        {"role": "user", "content": "I am from Kestrel Sales. My idea is a weekly churn report."},
    ]
    system, converted = to_anthropic_messages(messages)
    request = {"model": MODEL_ID, "max_tokens": 4096, "system": system,
               "messages": converted, "tools": to_anthropic_tools([SUBMIT_INTAKE])}
    turn1 = _to_dict(client.messages.create(**request))
    calls = [b for b in turn1["content"] if b["type"] == "tool_use"]
    if not calls:
        print("turn 1 had no tool call; stop_reason =", turn1.get("stop_reason"))
        return 1

    messages.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": c["id"], "name": c["name"], "args": c["input"]} for c in calls]})
    messages.append({"role": "tool", "tool_call_id": calls[0]["id"], "name": calls[0]["name"],
                     "content": "saved business_unit and idea_summary"})
    system, converted = to_anthropic_messages(messages)
    turn2 = _to_dict(client.messages.create(**{**request, "messages": converted}))

    saved = {"turn1_tool_call.json": scrub(turn1), "turn2_text.json": scrub(turn2)}
    blob = json.dumps(saved) + json.dumps(request)
    if key and key in blob:
        print("the key appears in the output; nothing saved")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in saved.items():
        (OUT_DIR / name).write_text(json.dumps(data, indent=2), encoding="utf-8")

    print("model:", turn1.get("model"))
    print("turn 1 stop_reason:", turn1.get("stop_reason"), "| block types:", [b["type"] for b in turn1["content"]])
    print("turn 1 usage:", turn1.get("usage"))
    print("turn 1 tool args:", calls[0]["input"])
    print("turn 2 stop_reason:", turn2.get("stop_reason"), "| block types:", [b["type"] for b in turn2["content"]])
    print("turn 2 usage:", turn2.get("usage"))
    print("saved to", OUT_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
