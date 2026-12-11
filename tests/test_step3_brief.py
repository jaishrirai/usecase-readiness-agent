"""Step 3, Chunk 3: the brief is built by code (must-haves 3 and 5).

The model may add one short narrative. Every figure in the brief comes from the intake record and the
tool results. The status says "awaiting approval" and the value is labelled as an estimate, in code,
so no model can leave them out. A narrative with an untraceable sentence, a number that is not in the
facts, or a claim of achieved value is refused.
"""
import json
import re

import pytest

from agent_a import IntakeAgent
from agent_a.brief import build_brief, check_narrative
from agent_a.prompts import BRIEF_SECTIONS
from agent_core import ScriptedModel
from evals.brief_check import check_brief
from tests.helpers import B1, B2, B3, B4, B5, FULL, said, say, sub
from tests.test_step3_number_tools import IDEA, ready_agent, run


def prepared(**kw):
    """A Ready agent with every tool run, as in a real session. recall_similar was added in Step 4
    (decided 7 Dec): request_approval is refused until it has run."""
    a = ready_agent(**kw)
    for name, args in [("search_kpi_docs", dict(question="What is the Customer Churn Rate definition?")),
                       ("calculate_npv", {}), ("check_capacity", {}), ("rank_with_candidate", {}),
                       ("recall_similar", dict(idea_text=IDEA))]:
        assert run(a, name, args)["ok"], name
    return a


def approve(a, narrative=None):
    return run(a, "request_approval", {} if narrative is None else {"narrative": narrative})


# ---- the brief is built by code -----------------------------------------------------------------
def test_the_brief_has_every_section_in_order_and_ends_awaiting_approval():
    a = prepared()
    out = approve(a)
    assert out["ok"], out
    brief = out["data"]["brief"]
    lines = brief.splitlines()
    labels = [next(l for l in lines if l.startswith(s)) for s in BRIEF_SECTIONS]
    assert [lines.index(l) for l in labels] == sorted(lines.index(l) for l in labels)
    assert lines[-1] == "Status: awaiting approval"
    assert check_brief(brief) == []


def test_the_request_approval_result_pauses_and_the_brief_is_stored():
    a = prepared()
    out = approve(a)["data"]
    assert out["status"] == "awaiting_approval" and a.state.brief == out["brief"]
    assert a.state.record.status == "awaiting_approval"


def test_the_brief_carries_the_facts_from_the_record():
    a = prepared()
    d = approve(a)["data"]["brief"]
    r = a.state.record
    assert f"{r.npv_base:,.0f}" in d and f"{r.npv_low:,.0f}" in d and f"{r.npv_high:,.0f}" in d
    assert "Value (estimate):" in d                                                # the label is fixed text
    assert f"wait {r.wait_days} days" in d and "Customer Pod" in d
    assert f"{r.rank_position} of 31" in d and r.displaces in d
    assert "Certified" in d and "v2" in d
    assert "uses personal data" in d


def test_a_negative_npv_is_shown_as_negative():
    a = prepared(b5={"value_assumptions": {"low": 5000, "base": 10000, "high": 15000}})
    d = approve(a)["data"]["brief"]
    assert "negative" in d.split("Value (estimate):")[1].splitlines()[0]
    assert check_brief(d) == []


def test_a_deprecated_kpi_points_to_the_current_version():
    a = ready_agent(b3={"success_kpi": "Customer Churn Rate v1"})   # R1: the "v1" is set in the record
    run(a, "search_kpi_docs", dict(question="Is Customer Churn Rate v1 still valid?"))
    for n in ("calculate_npv", "check_capacity", "rank_with_candidate"):
        run(a, n)
    run(a, "recall_similar", dict(idea_text=IDEA))   # Step 4: request_approval is refused until recall has run
    d = approve(a)["data"]["brief"]
    kpi_line = next(l for l in d.splitlines() if l.startswith("Success KPI:"))
    assert "Deprecated" in kpi_line and "v2" in kpi_line


def test_a_new_data_source_is_flagged_under_risks_with_its_assumed_cost():
    a = prepared(b4={"data_sources_needed": ["app events", "weather feed"]})
    d = approve(a)["data"]["brief"]
    risks = next(l for l in d.splitlines() if l.startswith("Risks:"))
    assert "weather feed" in risks and "not in the catalog" in risks and "40,000" in risks


def test_past_decisions_come_from_the_recall_tool_result():
    a = IntakeAgent(ScriptedModel([sub(**B1, **B2, **B3, **B4, **B5), say("ok")]),
                    world={"recall": [{"title": "App churn prediction pilot", "decision": "rejected",
                                       "reason": "App event data was not certified"}]})
    a.turn(IDEA + ". " + said(FULL))
    for n, args in [("search_kpi_docs", dict(question="Customer Churn Rate?")), ("calculate_npv", {}),
                    ("check_capacity", {}), ("rank_with_candidate", {}),
                    ("recall_similar", dict(idea_text=IDEA))]:
        assert run(a, n, args)["ok"]
    d = approve(a)["data"]["brief"]
    assert "App churn prediction pilot (rejected: App event data was not certified)" in d


# ---- the order and the inputs --------------------------------------------------------------------
def test_request_approval_is_refused_until_the_numbers_exist():
    a = ready_agent()
    out = approve(a)
    assert out["error_kind"] == "refused"
    for name in ("calculate_npv", "check_capacity", "rank_with_candidate", "search_kpi_docs"):
        assert name in out["content"]
    assert a.state.record.status == "draft"


def test_the_model_cannot_pass_a_brief():
    a = prepared()
    assert a.registry.execute("request_approval", {"brief": "Idea: x\nStatus: awaiting approval " * 3})["error_kind"] == "invalid_args"


# ---- the narrative -------------------------------------------------------------------------------
def test_a_traceable_narrative_is_added_to_the_brief():
    a = prepared()
    text = "The stakeholder wants to decide which app users get a retention offer."
    d = approve(a, text)["data"]["brief"]
    assert text in d and d.splitlines()[-1] == "Status: awaiting approval"


@pytest.mark.parametrize("narrative, why", [
    ("The NPV is 999999 which is huge.", "number"),
    ("This is worth about a million.", "number"),
    ("The value will be realized as guaranteed savings.", "claim"),
    ("Robots will transform every warehouse overnight.", "trace"),
    (" ".join(["churn"] * 130), "long"),
])
def test_a_bad_narrative_is_refused_and_nothing_is_stored(narrative, why):
    a = prepared()
    out = approve(a, narrative)
    assert out["error_kind"] == "refused", out
    assert a.state.brief is None and a.state.record.status == "draft"


def test_a_number_that_is_in_the_facts_may_be_repeated_in_the_narrative():
    a = prepared()
    wait = a.state.record.wait_days
    assert approve(a, f"The wait for the retention offer work is {wait} days.")["ok"]


def test_the_model_can_retry_after_a_refusal():
    a = prepared()
    assert approve(a, "The NPV is 999999.")["error_kind"] == "refused"
    assert approve(a, "The stakeholder wants to decide which app users get a retention offer.")["ok"]


def test_check_narrative_returns_every_problem():
    a = prepared()
    problems = check_narrative("It is realized. The NPV is 999999. Robots win.", a.state)
    assert any("realized" in p for p in problems) and any("999999" in p for p in problems)
    assert any("Robots win" in p for p in problems)
    assert check_narrative("", a.state) == []


# ---- MUST-HAVE 5: no model number reaches the brief ----------------------------------------------
def _numbers(text: str) -> set[str]:
    return {t.replace(",", "") for t in re.findall(r"\d[\d,]*", text)}


def _allowed(state) -> set[str]:
    """Every figure that is allowed in a brief, worked out from the record and the stakeholder, not from the brief."""
    r = state.record
    out = _numbers(state.stakeholder_text) | _numbers(r.idea_text or "")
    for v in (r.npv_low, r.npv_base, r.npv_high, r.cost, 40000.0):
        out.add(f"{abs(v):.0f}")
    out |= {str(r.wait_days), str(r.rank_position), "31", str(r.effort_days), str(r.value_horizon_years), "10"}
    out |= _numbers(str(r.earliest_start)) | _numbers(str(r.earliest_end)) | _numbers(r.kpi_version or "")
    out |= {str(int(x)) for x in _numbers(str(r.earliest_start))} | {str(int(x)) for x in _numbers(str(r.earliest_end))}
    return out


@pytest.mark.parametrize("kw", [
    {},
    {"b5": {"value_assumptions": {"low": 5000, "base": 10000, "high": 15000}}},
    {"b4": {"data_sources_needed": ["app events", "weather feed"]}},
    {"b4": {"business_unit": "Operations", "effort_size": "L"}},
])
def test_no_figure_in_the_brief_comes_from_the_model(kw):
    a = prepared(**kw)
    hostile = ["The NPV is 999999.", "Costs are only 123 and the wait is 7 days.", "About three hundred thousand."]
    for text in hostile:
        assert approve(a, text)["error_kind"] == "refused"
    out = approve(a, "The stakeholder wants to decide which app users get a retention offer.")
    assert out["ok"]
    stray = _numbers(out["data"]["brief"]) - _allowed(a.state)
    assert not stray, f"figures in the brief that do not come from the record: {stray}"
    assert "999999" not in out["data"]["brief"] and "123" not in _numbers(out["data"]["brief"])


def test_a_brief_cannot_be_built_from_model_text_alone():
    """build_brief takes the record, the checked narrative text and two values from the settings file.
    Nothing else, so there is no parameter through which a model number could arrive."""
    import inspect
    assert list(inspect.signature(build_brief).parameters) == [
        "rec", "narrative", "default_new_source_cost", "discount_rate"]
