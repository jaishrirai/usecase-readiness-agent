import json

from pydantic import BaseModel

from agent_core import (Limits, ModelReply, ScriptedModel, Session, Tool, ToolCall,
                        ToolRegistry, Tracer, run_turn)


class AddArgs(BaseModel):
    a: int
    b: int


def make_registry():
    return ToolRegistry([Tool("add", "Add two ints", AddArgs, lambda a, b: {"sum": a + b})])


def call(name="add", args=None, id="c1", cost=0.0):
    return ModelReply(tool_calls=[ToolCall(id, name, args if args is not None else {"a": 1, "b": 2})], cost_usd=cost)


def final(text="done", cost=0.0):
    return ModelReply(text=text, cost_usd=cost)


def test_tool_then_final_answer():
    s, tr = Session(), Tracer()
    r = run_turn(s, "hi", ScriptedModel([call(), final("3")]), make_registry(), tr)
    assert (r.stop_reason, r.text, r.steps) == ("final_answer", "3", 2)
    assert json.loads(s.messages[2]["content"]) == {"sum": 3}
    assert [e["event"] for e in tr.events] == ["turn_start", "model_reply", "tool_result", "model_reply", "turn_end"]


def test_step_cap_per_turn():
    s = Session(Limits(max_steps_per_turn=3))
    r = run_turn(s, "hi", ScriptedModel([call(id=str(i)) for i in range(10)]), make_registry())
    assert r.stop_reason == "max_steps_per_turn" and r.steps == 3 and s.stopped is None


def test_total_step_cap_carries_across_turns():
    s = Session(Limits(max_steps_per_turn=8, max_steps_total=4))
    m = ScriptedModel([call(id=str(i)) for i in range(20)])
    r1 = run_turn(s, "one", m, make_registry())  # uses 4 steps then hits the session cap
    assert r1.stop_reason == "max_steps_total"
    r2 = run_turn(s, "two", m, make_registry())
    assert r2.stop_reason == "max_steps_total" and r2.steps == 0 and m.calls == 4


def test_per_turn_cap_does_not_reset_the_budget():
    s = Session(Limits(max_steps_per_turn=2, max_steps_total=4))
    m = ScriptedModel([call(id=str(i)) for i in range(20)])
    run_turn(s, "a", m, make_registry())
    run_turn(s, "b", m, make_registry())
    assert s.steps_total == 4
    assert run_turn(s, "c", m, make_registry()).stop_reason == "max_steps_total"


def test_cost_cap():
    s = Session(Limits(max_cost_usd=0.10))
    m = ScriptedModel([call(cost=0.06, id="1"), call(cost=0.06, id="2"), final()])
    r = run_turn(s, "hi", m, make_registry())
    assert r.stop_reason == "max_cost" and m.calls == 2


def test_turn_cap():
    s = Session(Limits(max_turns=2))
    m = ScriptedModel([final(), final(), final()])
    run_turn(s, "1", m, make_registry())
    run_turn(s, "2", m, make_registry())
    r = run_turn(s, "3", m, make_registry())
    assert r.stop_reason == "max_turns" and m.calls == 2


def test_unknown_tool_is_rejected_and_fed_back():
    s, tr = Session(), Tracer()
    r = run_turn(s, "hi", ScriptedModel([call(name="delete_everything"), final("ok")]), make_registry(), tr)
    res = tr.of("tool_result")[0]
    assert res["ok"] is False and res["error_kind"] == "unknown_tool"
    assert r.stop_reason == "final_answer"


def test_invalid_args_are_rejected():
    tr = Tracer()
    run_turn(Session(), "hi", ScriptedModel([call(args={"a": "x"}), final()]), make_registry(), tr)
    assert tr.of("tool_result")[0]["error_kind"] == "invalid_args"


def test_tool_exception_does_not_crash_the_loop():
    reg = ToolRegistry([Tool("add", "x", AddArgs, lambda a, b: 1 / 0)])
    tr = Tracer()
    r = run_turn(Session(), "hi", ScriptedModel([call(), final()]), reg, tr)
    assert tr.of("tool_result")[0]["error_kind"] == "tool_error" and r.stop_reason == "final_answer"


def test_long_tool_output_is_truncated():
    reg = ToolRegistry([Tool("add", "x", AddArgs, lambda a, b: "z" * 9000)])
    tr = Tracer()
    run_turn(Session(Limits(max_tool_result_chars=100)), "hi", ScriptedModel([call(), final()]), reg, tr)
    assert tr.of("tool_result")[0]["content"].endswith("[truncated]")


def test_trace_file_is_written_as_jsonl(tmp_path):
    p = tmp_path / "run.jsonl"
    run_turn(Session(), "hi", ScriptedModel([final()]), make_registry(), Tracer(p))
    lines = [json.loads(x) for x in p.read_text().splitlines()]
    assert lines[0]["event"] == "turn_start" and lines[-1]["event"] == "turn_end"


def test_duplicate_tool_name_rejected():
    reg = make_registry()
    try:
        reg.register(Tool("add", "x", AddArgs, lambda a, b: 0))
        assert False
    except ValueError:
        pass
