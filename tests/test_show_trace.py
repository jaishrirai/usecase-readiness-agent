"""Offline test for the readable trace view. Reads a small made-up trace; no model is called."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "show_trace.py"
spec = importlib.util.spec_from_file_location("show_trace", SCRIPT)
show_trace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(show_trace)


def test_model_call_and_result_are_shown_in_order(tmp_path, capsys):
    trace = tmp_path / "01.jsonl"
    events = [
        {"event": "turn_start", "turn": 1, "user": "We want to cut churn."},
        {"event": "model_reply", "step": 1, "text": "", "input_tokens": 84, "output_tokens": 48,
         "latency_ms": 900.0, "tool_calls": [{"id": "c1", "name": "submit_intake",
                                             "args": {"business_unit": "Sales"}}]},
        {"event": "tool_result", "step": 1, "name": "submit_intake", "ok": True,
         "error_kind": None, "content": "{\"saved\": 1}"},
        {"event": "turn_end", "reason": "final_answer", "steps": 1},
    ]
    trace.write_text("\n".join(__import__("json").dumps(e) for e in events), encoding="utf-8")

    show_trace.main(str(trace))
    out = capsys.readouterr().out

    assert "TURN 1" in out
    assert 'asks: submit_intake({"business_unit": "Sales"})' in out
    assert "tool submit_intake: ok" in out
    assert out.index("asks:") < out.index("tool submit_intake:") < out.index("turn ends")
