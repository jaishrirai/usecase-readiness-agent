"""Record two real Gemini responses as offline test fixtures.

Run once from the repo root, with the .env key in place:
    python scripts/record_gemini_fixtures.py

It makes two real calls (turn 1: the model asks for submit_intake; turn 2: the tool result
goes back and the model answers). The raw responses are saved to tests/fixtures/gemini/.
Response IDs are removed. The script stops if the key appears anywhere in the output.
"""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from agent_core.provider import ENV_FILE, GeminiModel, _to_dict, make_client

MODEL_ID = "gemini-3.1-flash-lite"
OUT_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "gemini"
DROP_KEYS = {"responseId", "modelVersion"}

SUBMIT_INTAKE = {
    "name": "submit_intake",
    "description": "Save intake fields from the stakeholder.",
    "parameters": {
        "type": "object",
        "properties": {
            "business_unit": {"type": "string"},
            "idea_summary": {"type": "string"},
        },
        "required": ["business_unit", "idea_summary"],
    },
}


def scrub(value):
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in DROP_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


class RecordingClient:
    """Wraps the real client and keeps every raw response."""

    def __init__(self, real):
        self._real = real
        self.raw = []
        self.models = self

    def generate_content(self, **kwargs):
        resp = self._real.models.generate_content(**kwargs)
        self.raw.append(scrub(_to_dict(resp)))
        return resp


def main():
    load_dotenv(ENV_FILE)
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        sys.exit("GEMINI_API_KEY is not set in .env. Nothing was recorded.")

    recorder = RecordingClient(make_client())
    model = GeminiModel(MODEL_ID, client=recorder)
    messages = [{"role": "user",
                 "content": "Business unit: Sales. Idea: a win-back email to customers who stopped buying."}]

    first = model.complete(messages, [SUBMIT_INTAKE])
    if not first.tool_calls:
        sys.exit("Turn 1 returned no tool call. Nothing saved past this point. Paste this to Claude.")
    messages.append({"role": "assistant", "content": first.text,
                     "tool_calls": [{"id": c.id, "name": c.name, "args": c.args}
                                    for c in first.tool_calls]})
    messages.append({"role": "tool", "tool_call_id": first.tool_calls[0].id,
                     "name": first.tool_calls[0].name,
                     "content": json.dumps({"ok": True, "saved": ["business_unit", "idea_summary"]})})
    model.complete(messages, [SUBMIT_INTAKE])

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    names = ["turn1_tool_call.json", "turn2_after_result.json"]
    for name, raw in zip(names, recorder.raw):
        text = json.dumps(raw, indent=2)
        if key in text:  # belt and braces: the key must never reach a file
            sys.exit("The key appeared in a response. Nothing was saved. Stop and tell Claude.")
        (OUT_DIR / name).write_text(text + "\n", encoding="utf-8")
        print(f"saved {name}")

    print("tool call:", first.tool_calls[0].name, sorted(first.tool_calls[0].args))
    print("thought signature present:", "yes" if "thoughtSignature" in json.dumps(recorder.raw[0]) else "no")


if __name__ == "__main__":
    main()
