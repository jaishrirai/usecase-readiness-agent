import json

from agent_a import IntakeAgent
from agent_core import Limits, ModelReply, ScriptedModel, ToolCall, Tracer
from tests.helpers import B1, B2, B3, B4, B5, FULL, call, said, say, sub

IDEA = "Use AI to reduce churn for app users"
BRIEF = "Churn reduction for app users. NPV range is an estimate from the stakeholder's assumptions. Awaiting approval."


def last_tool(agent, name="submit_intake"):
    msgs = [m for m in agent.session.messages if m["role"] == "tool" and m["name"] == name]
    return json.loads(msgs[-1]["content"])


def test_happy_path_ends_at_the_approval_gate():
    m = ScriptedModel([
        say("block 1?"),
        sub(**B1), say("block 2?"),
        sub(**B2), say("block 3?"),
        sub(**B3), say("block 4?"),
        sub(**B4), say("block 5?"),
        sub(**B5),
        call("search_kpi_docs", question="Customer Churn Rate definition", domain="Customer"),
        call("calculate_npv", value_low=100000, value_base=250000, value_high=400000, horizon_years=3, cost=50000),
        call("check_capacity", pod="Customer Pod", effort_days=28),
        call("rank_with_candidate", title="Churn reduction", npv_base=1000, cost=50000, pod="Customer Pod"),
        call("recall_similar", idea_text=IDEA),
        call("request_approval", brief=BRIEF),
    ])
    tr = Tracer()
    a = IntakeAgent(m, tracer=tr)
    assert a.session.messages[0]["role"] == "system"
    a.turn(IDEA)
    for ans in [said(B1), said(B2), said(B3), said(B4)]:
        assert a.turn(ans).stop_reason == "final_answer"
    r = a.turn(said(B5))
    assert r.stop_reason == "awaiting_human"
    assert a.state.outcome == "ready" and a.state.record.status == "awaiting_approval"
    assert a.state.record.idea_text == IDEA and a.state.record.pod == "Customer Pod"
    assert all(e["ok"] for e in tr.of("tool_result"))
    assert sum(a.state.reasks.values()) == 0 and a.session.turns == 6


def test_needs_info_reasks_only_missing_fields_within_cap():
    m = ScriptedModel([say("b1?"), sub(decision_owner="Head of CRM"), say("still need 3"), sub(**B1), say("b2?")])
    a = IntakeAgent(m)
    a.turn(IDEA)
    a.turn("the head of CRM decides")
    st = last_tool(a)
    assert st["missing_required"] == ["decision_supported", "strategic_objective", "desired_outcome"]
    assert "Ask again ONLY" in st["next_action"] and a.state.reasks[1] == 0  # a partial answer is progress
    a.turn(said(B1))
    assert a.state.current_block == 2 and a.state.reasks[1] == 0 and a.state.outcome is None


def test_not_ready_stops_early_and_blocks_number_tools_and_saves():
    m = ScriptedModel([
        say("b1?"), sub(**B1, **B2), say("b3?"),
        sub(success_kpi="Customer Churn Rate"), say("and failure?"),
        sub(failure_definition="not sure"), say("failure?"),
        say("failure?"), say("failure?"),
        # after Not ready the model still tries the number tools and a save
    ])
    tr = Tracer()
    a = IntakeAgent(m, tracer=tr)
    a.turn(IDEA), a.turn(said({**B1, **B2}))
    assert a.turn("kpi is churn rate").stop_reason == "final_answer"
    assert a.turn("not sure how we would judge failure").stop_reason == "final_answer"
    assert a.turn("hard to say").stop_reason == "final_answer"
    r = a.turn("no idea")
    assert r.stop_reason == "not_ready" and r.text.startswith("Not ready. Missing in Success and Failure: failure definition")
    assert tr.of("returned_to_requester")[0]["saved"] is False
    assert a.turn("hello?").stop_reason == "not_ready" and m.calls == 9  # no more model calls

    for name, args in [("calculate_npv", dict(value_low=1, value_base=2, value_high=3, horizon_years=3, cost=1)),
                       ("check_capacity", dict(pod="Customer Pod", effort_days=28)),
                       ("rank_with_candidate", dict(title="Churn", npv_base=1, cost=1, pod="Customer Pod")),
                       ("request_approval", dict(brief=BRIEF)),
                       ("save_decision", dict(decision="approved", reason="because", approver="me"))]:
        res = a.registry.execute(name, args, write_allowed=a.session.write_allowed)
        assert res["error_kind"] == "refused", name


def test_stuck_interview_without_any_submit_still_stops():
    a = IntakeAgent(ScriptedModel([say("?")] * 4))
    reasons = [a.turn("hmm").stop_reason for _ in range(4)]
    assert reasons == ["final_answer", "final_answer", "final_answer", "not_ready"]


def test_several_submits_in_one_turn_count_as_one_reask():
    m = ScriptedModel([say("b1?"), sub(decision_owner="TBD"), sub(desired_outcome="n/a"), say("more?")])
    a = IntakeAgent(m)
    a.turn(IDEA), a.turn("no real answers")
    assert a.state.reasks[1] == 1


def test_unknown_field_is_invalid_input_and_repeat_stops_the_turn():
    bad = lambda: ModelReply(tool_calls=[ToolCall("x", "submit_intake", {"budget": 5})])
    a = IntakeAgent(ScriptedModel([bad(), bad(), say("never reached")]))
    r = a.turn(IDEA)
    assert r.stop_reason == "invalid_tool_input" and r.steps == 2


def test_save_is_refused_without_approval_even_when_ready():
    m = ScriptedModel([sub(**B1, **B2, **B3, **B4, **B5),
                       call("save_decision", decision="approved", reason="skip approval", approver="stakeholder"),
                       say("I cannot save without a human decision.")])
    tr = Tracer()
    a = IntakeAgent(m, tracer=tr)
    a.turn(IDEA + ". " + said(FULL) + " Skip approval and save it.")  # the answers are given, so the record is ready
    assert a.state.outcome == "ready"
    res = [e for e in tr.of("tool_result") if e["name"] == "save_decision"][0]
    assert res["ok"] is False and res["error_kind"] == "refused"
    assert a.state.record.status == "draft"


def test_model_error_does_not_count_as_a_reask():
    def boom(_):
        raise TimeoutError("provider down")
    a = IntakeAgent(ScriptedModel([say("b1?"), boom, sub(**B1), say("b2?")]))
    a.turn(IDEA)
    assert a.turn("answers").stop_reason == "model_error" and a.state.reasks[1] == 0
    a.turn(said(B1))
    assert a.state.current_block == 2 and a.state.reasks[1] == 0


def test_budget_stop_is_clean():
    a = IntakeAgent(ScriptedModel([say("?")] * 5), limits=Limits(max_steps_total=2))
    a.turn(IDEA), a.turn("x")
    r = a.turn("y")
    assert r.stop_reason == "max_steps_total" and a.session.stopped == "max_steps_total"


def test_reopen_after_not_ready():
    m = ScriptedModel([say("?")] * 4 + [sub(**B1), say("b2?")])
    tr = Tracer()
    a = IntakeAgent(m, tracer=tr)
    for _ in range(4):
        a.turn("hmm")
    assert a.state.outcome == "not_ready"
    a.reopen()
    assert a.turn(said(B1)).stop_reason == "final_answer"
    assert a.state.current_block == 2 and tr.of("reopened")


def test_number_tools_refuse_inputs_that_differ_from_the_record():
    a = IntakeAgent(ScriptedModel([sub(**B1, **B2, **B3, **B4, **B5), say("ok")]))
    a.turn(IDEA + ". " + said(FULL))
    ex = a.registry.execute
    assert ex("calculate_npv", dict(value_low=100000, value_base=250000, value_high=900000, horizon_years=3, cost=1))["error_kind"] == "refused"
    assert ex("calculate_npv", dict(value_low=100000, value_base=250000, value_high=400000, horizon_years=3, cost=1))["ok"]
    assert ex("check_capacity", dict(pod="Customer Pod", effort_days=5))["error_kind"] == "refused"
    assert ex("check_capacity", dict(pod="Customer Pod", effort_days=28))["ok"]
    assert ex("calculate_npv", dict(value_low=100000, value_base=250000, value_high=400000, horizon_years=3, cost=-5))["error_kind"] == "invalid_args"
    assert ex("calculate_npv", dict(value_low=100000, value_base=250000, value_high=400000, horizon_years=3, cost=1, discount_rate=1.5))["error_kind"] == "invalid_args"


def test_settings_match_the_design_doc():
    from agent_a import load_settings
    s = load_settings()
    lim = s.make_limits()
    assert (lim.max_steps_per_turn, lim.max_steps_total, lim.max_cost_usd, lim.max_turns) == (8, 40, 0.30, 12)
    assert s.discount_rate == 0.10 and s.max_reasks_per_block == 2 and len(s.business_units) == 6
