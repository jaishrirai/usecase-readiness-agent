from pydantic import BaseModel

from agent_core import (Limits, ModelReply, ScriptedModel, Session, Tool, ToolCall, ToolRefused,
                        ToolRegistry, Tracer, run_turn)


class NoArgs(BaseModel):
    pass


def reg(**flags):
    def gated():
        raise ToolRefused("not yet")
    return ToolRegistry([
        Tool("write", "w", NoArgs, lambda: "saved", writes=True),
        Tool("pause", "p", NoArgs, lambda: "paused", pauses=True),
        Tool("gated", "g", NoArgs, gated),
        Tool("noop", "n", NoArgs, lambda: "ok"),
    ])


def c(name, n=1):
    return ModelReply(tool_calls=[ToolCall(f"{name}{i}", name, {}) for i in range(n)], input_tokens=10, output_tokens=5)


def test_write_tool_refused_until_session_allows_writes():
    s, tr = Session(), Tracer()
    run_turn(s, "x", ScriptedModel([c("write"), ModelReply(text="no")]), reg(), tr)
    assert tr.of("tool_result")[0]["error_kind"] == "refused"
    s.write_allowed = True
    run_turn(s, "x", ScriptedModel([c("write"), ModelReply(text="yes")]), reg(), tr)
    assert tr.of("tool_result")[1]["ok"] is True


def test_pausing_tool_hands_over_to_a_human():
    m = ScriptedModel([c("pause"), ModelReply(text="never")])
    r = run_turn(Session(), "x", m, reg())
    assert r.stop_reason == "awaiting_human" and m.calls == 1


def test_tool_refused_is_reported_as_refused():
    tr = Tracer()
    run_turn(Session(), "x", ScriptedModel([c("gated"), ModelReply(text="ok")]), reg(), tr)
    assert tr.of("tool_result")[0]["error_kind"] == "refused"


def test_too_many_tool_calls_in_one_step_are_cut():
    tr = Tracer()
    run_turn(Session(Limits(max_tool_calls_per_step=2)), "x", ScriptedModel([c("noop", 4), ModelReply(text="ok")]), reg(), tr)
    kinds = [e["error_kind"] for e in tr.of("tool_result")]
    assert kinds == [None, None, "too_many_calls", "too_many_calls"]


def test_model_failure_ends_the_turn_not_the_session():
    def boom(_):
        raise RuntimeError("down")
    s = Session()
    r = run_turn(s, "x", ScriptedModel([boom, ModelReply(text="back")]), reg())
    assert r.stop_reason == "model_error" and s.stopped is None
    assert run_turn(s, "x again", ScriptedModel([ModelReply(text="back")]), reg()).text == "back"


def test_trace_has_run_id_tokens_and_latency():
    s, tr = Session(), Tracer()
    run_turn(s, "x", ScriptedModel([c("noop"), ModelReply(text="ok", input_tokens=7)]), reg(), tr)
    assert all(e["run_id"] == s.run_id for e in tr.events)
    assert tr.of("model_reply")[0]["input_tokens"] == 10 and "latency_ms" in tr.of("tool_result")[0]
    assert s.input_tokens == 17 and s.output_tokens == 5


def test_non_object_arguments_are_invalid():
    r = ToolRegistry([Tool("noop", "n", NoArgs, lambda: "ok")]).execute("noop", ["a"])
    assert r["error_kind"] == "invalid_args"
