"""The agent loop for ONE user turn. Budgets live on the Session."""
from __future__ import annotations

import time
from dataclasses import dataclass

from .model import Model
from .registry import ToolRegistry
from .session import Session
from .tracer import Tracer

# stop reasons that end the turn only: final_answer, awaiting_human, max_steps_per_turn,
#   invalid_tool_input, model_error
# stop reasons that end the session: max_steps_total, max_cost, max_turns


@dataclass
class TurnResult:
    text: str
    stop_reason: str
    steps: int


def run_turn(session: Session, user_message: str, model: Model,
             registry: ToolRegistry, tracer: Tracer | None = None) -> TurnResult:
    tracer = tracer or Tracer()
    if tracer.run_id is None:
        tracer.run_id = session.run_id
    lim = session.limits

    if session.stopped:
        return TurnResult(f"Session ended ({session.stopped}).", session.stopped, 0)
    if session.turns >= lim.max_turns:
        session.stopped = "max_turns"
        tracer.log("stop", reason="max_turns")
        return TurnResult("Turn limit reached.", "max_turns", 0)

    session.turns += 1
    session.messages.append({"role": "user", "content": user_message})
    tracer.log("turn_start", turn=session.turns, user=user_message)

    steps = 0
    invalid_inputs = 0

    def end(text: str, reason: str) -> TurnResult:
        tracer.log("turn_end", reason=reason, steps=steps, steps_total=session.steps_total,
                   cost_total=round(session.cost_usd, 6))
        return TurnResult(text, reason, steps)

    while True:
        hit = session.session_cap_hit()
        if hit:
            session.stopped = hit
            tracer.log("stop", reason=hit)
            return end(f"Stopped ({hit}).", hit)
        if steps >= lim.max_steps_per_turn:
            return end("Stopped (step limit for this turn).", "max_steps_per_turn")

        t0 = time.perf_counter()
        try:
            reply = model.complete(session.messages, registry.specs())
        except Exception as e:  # a provider failure must not lose the session
            tracer.log("model_error", error=f"{type(e).__name__}: {e}")
            return end("The model call failed. Please try again.", "model_error")
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)

        steps += 1
        session.steps_total += 1
        session.cost_usd += reply.cost_usd
        session.input_tokens += reply.input_tokens
        session.output_tokens += reply.output_tokens
        calls = [{"id": c.id, "name": c.name, "args": c.args} for c in reply.tool_calls]
        tracer.log("model_reply", step=steps, text=reply.text, tool_calls=calls,
                   cost_usd=reply.cost_usd, input_tokens=reply.input_tokens,
                   output_tokens=reply.output_tokens, latency_ms=latency_ms)
        session.messages.append({"role": "assistant", "content": reply.text, "tool_calls": calls})

        if not reply.tool_calls:
            return end(reply.text, "final_answer")

        paused = False
        for i, call in enumerate(reply.tool_calls):
            t0 = time.perf_counter()
            if i >= lim.max_tool_calls_per_step:
                res = {"ok": False, "error_kind": "too_many_calls",
                       "content": f"Too many tool calls in one step (limit {lim.max_tool_calls_per_step})."}
            else:
                res = registry.execute(call.name, call.args, lim.max_tool_result_chars,
                                       write_allowed=session.write_allowed)
            tracer.log("tool_result", step=steps, name=call.name, args=call.args, ok=res["ok"],
                       error_kind=res["error_kind"], content=res["content"],
                       latency_ms=round((time.perf_counter() - t0) * 1000, 1))
            session.messages.append({"role": "tool", "tool_call_id": call.id,
                                     "name": call.name, "content": res["content"]})
            if res["error_kind"] == "invalid_args":
                invalid_inputs += 1
            tool = registry.get(call.name)
            if res["ok"] and tool is not None and tool.pauses:
                paused = True

        if paused:
            return end(reply.text or "Waiting for a human decision.", "awaiting_human")
        if invalid_inputs >= lim.max_invalid_tool_inputs_per_turn:
            return end("Stopped (repeated invalid tool input).", "invalid_tool_input")
