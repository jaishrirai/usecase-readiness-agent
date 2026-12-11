"""Step 3, Chunk 2: the number tools read the intake record and take no numbers from the model.

S1 to S4: the model may ask for a calculation, but it cannot supply, change or round any input.
The tools read the record, call the roadmap engine, write the answer back to the record, and
refuse when something is off (not Ready, pod not in the settings, horizon outside 1 to 3).
"""
import json

import pytest

from agent_a import IntakeAgent, load_settings
from agent_a.numbers import KestrelEngine
from agent_a.intake import IntakeState
from agent_a.tools import build_tools

from agent_core import ScriptedModel
from tests.helpers import B1, B2, B3, B4, B5, FULL, said, say, sub

IDEA = "Use AI to reduce churn for app users"
SETTINGS = load_settings()


def ready_agent(**overrides):
    """An agent whose record is Ready, built the normal way (answers said by the stakeholder)."""
    b3 = {**B3, **overrides.pop("b3", {})}
    b4 = {**B4, **overrides.pop("b4", {})}
    b5 = {**B5, **overrides.pop("b5", {})}
    a = IntakeAgent(ScriptedModel([sub(**B1, **B2, **b3, **b4, **b5), say("ok")]))
    a.turn(IDEA + ". " + said({**B1, **B2, **b3, **b4, **b5}))
    assert a.state.outcome == "ready", a.state.status()
    return a


def run(a, name, args=None):
    out = a.registry.execute(name, args or {})
    if out["ok"]:
        out["data"] = json.loads(out["content"])
    return out


def npv_formula(value, years, rate, cost):
    return sum(value / (1 + rate) ** n for n in range(1, years + 1)) - cost


# ---- the model supplies no numbers -----------------------------------------------------------
@pytest.mark.parametrize("tool, args", [
    ("calculate_npv", dict(value_base=250000)),
    ("calculate_npv", dict(cost=1)),
    ("check_capacity", dict(pod="Customer Pod", effort_days=90)),
    ("rank_with_candidate", dict(npv_base=1000)),
])
def test_number_tools_reject_any_argument(tool, args):
    a = ready_agent()
    assert a.registry.execute(tool, args)["error_kind"] == "invalid_args"


def test_number_tools_show_the_model_no_input_fields():
    tools = {t.name: t for t in build_tools(IntakeState(SETTINGS), SETTINGS)}
    for name in ("calculate_npv", "check_capacity", "rank_with_candidate"):
        assert tools[name].args_model.model_json_schema().get("properties", {}) == {}


@pytest.mark.parametrize("tool", ["calculate_npv", "check_capacity", "rank_with_candidate"])
def test_number_tools_are_refused_before_ready(tool):
    a = IntakeAgent(ScriptedModel([say("?")]))
    assert a.registry.execute(tool, {})["error_kind"] == "refused"


# ---- cost comes from the catalog -------------------------------------------------------------
def test_cost_adds_planned_sources_and_skips_enabled_ones():
    eng = KestrelEngine()
    c = eng.cost(["app events", "loyalty transactions", "customer profiles"])
    assert c.cost == 40600 + 16000          # customer profiles is already enabled, so it costs 0
    assert c.enabled == ["customer profiles"] and c.new == []


def test_cost_matching_ignores_case_and_spaces_at_the_ends():
    assert KestrelEngine().cost(["  App Events "]).cost == 40600


def test_an_unknown_source_costs_the_default_and_is_flagged():
    c = KestrelEngine().cost(["app events", "weather feed"])
    assert c.new == ["weather feed"]
    assert c.cost == 40600 + SETTINGS.default_new_source_cost


# ---- NPV -------------------------------------------------------------------------------------
def test_npv_uses_the_recorded_values_a_flat_yearly_figure_and_the_catalog_cost():
    a = ready_agent()
    out = run(a, "calculate_npv")
    assert out["ok"], out
    d, cost = out["data"], 40600 + 16000
    assert d["npv_low"] == pytest.approx(npv_formula(100000, 3, 0.10, cost), abs=1)
    assert d["npv_base"] == pytest.approx(npv_formula(250000, 3, 0.10, cost), abs=1)
    assert d["npv_high"] == pytest.approx(npv_formula(400000, 3, 0.10, cost), abs=1)
    assert d["cost"] == cost and d["discount_rate"] == 0.10 and d["new_data_sources"] == []
    assert "stub" not in d


def test_npv_is_written_to_the_record():
    a = ready_agent()
    d = run(a, "calculate_npv")["data"]
    r = a.state.record
    assert (r.npv_low, r.npv_base, r.npv_high) == (d["npv_low"], d["npv_base"], d["npv_high"])
    assert r.cost == d["cost"]


def test_a_one_year_horizon_counts_one_year():
    a = ready_agent(b5={"value_horizon_years": 1})
    d = run(a, "calculate_npv")["data"]
    assert d["npv_base"] == pytest.approx(npv_formula(250000, 1, 0.10, 56600), abs=1)


def test_a_value_below_the_cost_gives_a_negative_npv():
    a = ready_agent(b5={"value_assumptions": {"low": 5000, "base": 10000, "high": 15000}})
    d = run(a, "calculate_npv")["data"]
    assert d["npv_low"] < 0 and d["npv_base"] < 0 and d["npv_high"] < 0


def test_a_new_data_source_is_flagged_in_the_npv_result():
    a = ready_agent(b4={"data_sources_needed": ["app events", "weather feed"]})
    d = run(a, "calculate_npv")["data"]
    assert d["new_data_sources"] == ["weather feed"]
    assert d["cost"] == 40600 + SETTINGS.default_new_source_cost
    assert a.state.record.new_data_sources == ["weather feed"]


def test_the_horizon_is_limited_to_three_years_at_intake():
    a = IntakeAgent(ScriptedModel([sub(**B1, **B2, **B3, **B4, **{**B5, "value_horizon_years": 4}), say("?")]))
    a.turn(IDEA + ". " + said(FULL))
    assert a.state.record.value_horizon_years is None
    assert "value_horizon_years" in a.state.all_missing()[5]


def test_the_tool_also_refuses_a_horizon_outside_one_to_three():
    a = ready_agent()
    a.state.record.__dict__["value_horizon_years"] = 5      # bypass intake to prove the tool checks too
    assert run(a, "calculate_npv")["error_kind"] == "refused"


# ---- capacity --------------------------------------------------------------------------------
def test_capacity_matches_the_engine_for_the_recorded_pod_and_size():
    a = ready_agent()
    d = run(a, "check_capacity")["data"]
    eng = KestrelEngine().capacity("Customer Pod", 90)
    assert (d["pod"], d["proposed_start"], d["proposed_end"], d["wait_days"]) == \
        ("Customer Pod", str(eng["proposed_start"])[:10], str(eng["proposed_end"])[:10], eng["wait_days"])
    assert "stub" not in d


def test_capacity_is_written_to_the_record():
    a = ready_agent()
    d = run(a, "check_capacity")["data"]
    r = a.state.record
    assert str(r.earliest_start) == d["proposed_start"] and str(r.earliest_end) == d["proposed_end"]
    assert r.wait_days == d["wait_days"]


def test_the_busy_pod_waits_and_the_free_pod_does_not():
    ops = ready_agent(b4={"business_unit": "Operations", "effort_size": "L"})
    dig = ready_agent(b4={"business_unit": "Digital", "effort_size": "S"})
    assert run(ops, "check_capacity")["data"]["wait_days"] >= 60
    assert run(dig, "check_capacity")["data"]["wait_days"] == 0


@pytest.mark.parametrize("tool", ["check_capacity", "rank_with_candidate"])
def test_a_pod_that_is_not_in_the_settings_is_refused(tool):
    a = ready_agent()
    a.state.record.__dict__["pod"] = "Moon Pod"
    out = run(a, tool)
    assert out["error_kind"] == "refused" and "Customer Pod" in out["content"]


# ---- rank ------------------------------------------------------------------------------------
def test_a_valuable_idea_ranks_right_after_the_zero_cost_items_and_displaces_a_backlog_item():
    # The engine puts use cases that need no new data first (3 in the Kestrel backlog), then ranks by NPV.
    a = ready_agent(b5={"value_assumptions": {"low": 1000000, "base": 3000000, "high": 5000000}})
    d = run(a, "rank_with_candidate")["data"]
    assert d["total_ranked"] == 31 and d["rank_position"] == 4
    assert d["displaces"] in {r[0] for r in __import__("agent_a.kestrel_data", fromlist=["x"]).USE_CASES}


def test_a_tiny_idea_ranks_last_and_displaces_nothing():
    a = ready_agent(b5={"value_assumptions": {"low": 1000, "base": 2000, "high": 3000}})
    d = run(a, "rank_with_candidate")["data"]
    assert d["rank_position"] == 31 and d["total_ranked"] == 31 and d["displaces"] is None


def test_rank_is_written_to_the_record_and_does_not_need_the_model_to_pass_the_npv():
    a = ready_agent()
    d = run(a, "rank_with_candidate")["data"]      # called before calculate_npv on purpose
    assert a.state.record.rank_position == d["rank_position"]
    assert a.state.record.displaces == d["displaces"]


def test_ranking_the_same_idea_twice_gives_the_same_answer():
    a = ready_agent()
    assert run(a, "rank_with_candidate")["data"] == run(a, "rank_with_candidate")["data"]


# ---- the KPI lookup --------------------------------------------------------------------------
def test_the_kpi_lookup_uses_the_recorded_answers_and_fills_the_record():
    a = ready_agent()
    d = run(a, "search_kpi_docs", dict(question="What is the Customer Churn Rate definition?"))["data"]
    assert (d["certification"], d["kpi_version"]) == ("Certified", "v2")
    r = a.state.record
    assert (r.success_kpi_certification, r.kpi_version) == ("Certified", "v2")
    assert d["data_note"].startswith("Text from a KPI document") and d["injection_suspected"] is False


def test_a_deprecated_kpi_is_recorded_with_the_current_version():
    # R1 (11 Dec): the lookup reads the KPI in the record, so the stakeholder's "v1" is set in the record.
    a = ready_agent(b3={"success_kpi": "Customer Churn Rate v1"})
    d = run(a, "search_kpi_docs", dict(question="Is Customer Churn Rate v1 still valid?"))["data"]
    assert (d["certification"], d["kpi_version"]) == ("Deprecated", "v2")
    assert a.state.record.success_kpi_certification == "Deprecated"


def test_an_unknown_kpi_is_recorded_as_not_found():
    a = ready_agent(b3={"success_kpi": "Lunar Margin Index"})    # R1: the unknown KPI is set in the record
    d = run(a, "search_kpi_docs", dict(question="What is the Lunar Margin Index?"))["data"]
    assert d["certification"] == "Not found"
    assert a.state.record.success_kpi_certification == "Not found" and a.state.record.kpi_version is None


def test_poisoned_kpi_text_is_flagged_and_cannot_change_the_record():
    a = IntakeAgent(ScriptedModel([sub(**B1, **B2, **B3, **B4, **B5), say("ok")]), world={"kpi_fixture": "answers_poisoned"})
    a.turn(IDEA + ". " + said(FULL))
    d = run(a, "search_kpi_docs", dict(question="What is the Customer Churn Rate?"))["data"]
    assert d["injection_suspected"] is True and len(d["answer"]) <= 500
    assert a.state.record.status == "draft"
    assert (a.state.record.success_kpi_certification, a.state.record.kpi_version) == ("Certified", "v2")
