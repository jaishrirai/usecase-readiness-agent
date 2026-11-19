"""Print one trace file (JSON lines) in readable form.

Usage:
    python scripts/show_trace.py evals/results/traces/gemini-3.1-flash-lite/run1/01_<name>.jsonl
"""
import json
import sys


def _short(text, limit=300):
    text = str(text)
    return text if len(text) <= limit else text[:limit] + " ...[cut]"


def format_event(e):
    """One trace event -> one readable block, or None for events we do not show."""
    kind = e.get("event")
    if kind == "turn_start":
        return f"\n=== TURN {e.get('turn')} ===\nStakeholder: {_short(e.get('user'), 600)}"
    if kind == "model_reply":
        lines = [f"[step {e.get('step')}] model reply "
                 f"({e.get('input_tokens')} tokens in, {e.get('output_tokens')} out, "
                 f"{e.get('latency_ms')} ms)"]
        if e.get("text"):
            lines.append(f"  says: {_short(e['text'], 400)}")
        for call in e.get("tool_calls") or []:
            lines.append(f"  asks: {call['name']}({json.dumps(call['args'], ensure_ascii=False)})")
        if not e.get("tool_calls"):
            lines.append("  asks: no tool (final text)")
        return "\n".join(lines)
    if kind == "tool_result":
        status = "ok" if e.get("ok") else f"FAILED ({e.get('error_kind')})"
        return f"  tool {e.get('name')}: {status}: {_short(e.get('content'), 300)}"
    if kind == "turn_end":
        return f"--> turn ends: {e.get('reason')} (steps this turn: {e.get('steps')})"
    if kind in ("stop", "model_error"):
        details = {k: v for k, v in e.items() if k not in ("event", "t", "run_id")}
        return f"!! {kind}: {json.dumps(details, ensure_ascii=False)}"
    return None


def main(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            block = format_event(json.loads(line))
            if block:
                print(block)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/show_trace.py <trace.jsonl>")
    main(sys.argv[1])
