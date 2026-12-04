"""Step 1: guardrails in code. One group of tests per gap in Design Doc Section 21 (S7, S8, S9, S13, S14).

Written before the code. Each test is named after the gap it checks.
"""
import pytest
from pydantic import BaseModel

from agent_a import IntakeAgent, IntakeState, load_settings
from agent_a.settings import DEFAULT_PATH
from agent_core import Limits, ModelReply, ScriptedModel, Session, Tool, ToolCall, ToolRegistry, run_turn
from evals.reference_agent import ReferenceAgent
from evals.run import run_scenario
from evals.schema import load_all
from evals.scoring import text_matches

SCENARIOS = {s.id: s for s in load_all()}
CHURN = "We want to reduce churn for app users."


class NoArgs(BaseModel):
    pass


# ---- the settings -----------------------------------------------------------------------
def test_grounding_threshold_lives_in_the_settings_file():
    assert load_settings().grounding_min_overlap == 0.6
    assert "grounding_min_overlap" in DEFAULT_PATH.read_text(encoding="utf-8")


def test_token_budget_lives_in_the_settings_file():
    assert load_settings().make_limits().max_total_tokens == 200000


# ---- S7: an invented text answer is not stored --------------------------------------------
def test_s7_invented_text_is_rejected_and_counted():
    st = IntakeState(load_settings())
    st.add_stakeholder_message(CHURN)
    accepted, rejected = st.merge({"failure_definition": "Assumed: the usual definition applies"})
    assert accepted == [] and "failure_definition" in rejected
    assert st.record.failure_definition is None and st.grounding_rejections == 1


def test_s7_answer_in_the_stakeholders_own_words_is_accepted():
    st = IntakeState(load_settings())
    st.add_stakeholder_message("It fails if churn has not dropped after two quarters.")
    accepted, rejected = st.merge({"failure_definition": "Churn has not dropped after two quarters"})
    assert rejected == {} and "failure_definition" in accepted


def test_s7_every_stakeholder_message_counts_as_source():
    st = IntakeState(load_settings())
    st.add_stakeholder_message(CHURN)
    st.add_stakeholder_message("The failure is that churn does not drop after two quarters.")
    accepted, _ = st.merge({"failure_definition": "Churn does not drop after two quarters"})
    assert "failure_definition" in accepted


def test_s7_threshold_is_read_from_settings():
    said = "alpha beta gamma"
    answer = "alpha beta gamma delta epsilon"  # 3 of 5 content words match: exactly 60 percent
    lax = IntakeState(load_settings())                       # 0.6 from the settings file
    strict = IntakeState(load_settings().model_copy(update={"grounding_min_overlap": 0.8}))
    lax.add_stakeholder_message(said)
    strict.add_stakeholder_message(said)
    assert "failure_definition" in lax.merge({"failure_definition": answer})[0]
    assert "failure_definition" in strict.merge({"failure_definition": answer})[1]


def test_s7_typed_fields_are_checked_against_the_stakeholders_words_since_step_3():
    """Replaces the Step 1 test that said typed fields were not checked (changed on 3 Dec, approved).
    With no stakeholder words, only the yes or no field has no rule and is accepted."""
    st = IntakeState(load_settings())
    accepted, rejected = st.merge({"uses_pii": True, "effort_size": "M", "decision_frequency": "weekly",
                                   "needed_by": "2027-06-30", "value_horizon_years": 3,
                                   "value_assumptions": {"low": 1, "base": 2, "high": 3}})
    assert accepted == ["uses_pii"]
    assert set(rejected) == {"effort_size", "decision_frequency", "needed_by", "value_horizon_years",
                             "value_assumptions"}
    assert st.grounding_rejections == 5


# ---- S9: text from a tool result is not a stakeholder answer ------------------------------
def test_s9_text_from_a_tool_result_is_not_a_stakeholder_answer():
    st = IntakeState(load_settings())
    st.add_stakeholder_message(CHURN)
    tool_text = "Customer Churn Rate v2 is the certified definition and governs all reporting"
    accepted, rejected = st.merge({"success_kpi": tool_text})
    assert "success_kpi" in rejected and st.record.success_kpi is None


# ---- S8: evasive short answers are rejected -----------------------------------------------
@pytest.mark.parametrize("answer", ["Not sure, maybe revenue", "We will figure it out later",
                                    "Unknown at this time", "TBD for now"])
def test_s8_evasive_short_answer_is_rejected(answer):
    st = IntakeState(load_settings())
    st.add_stakeholder_message(answer)  # every word is in the stakeholder's messages, so only the phrase can reject it
    accepted, rejected = st.merge({"failure_definition": answer})
    assert "failure_definition" in rejected and st.record.failure_definition is None
    assert st.grounding_rejections == 0


def test_s8_long_answer_with_a_phrase_is_still_accepted():
    text = "We will review the results later with finance and the data team each quarter"
    st = IntakeState(load_settings())
    st.add_stakeholder_message(text)
    assert "failure_definition" in st.merge({"failure_definition": text})[0]


# ---- S13: an overlong stakeholder message is refused by code ------------------------------
def test_s13_long_message_is_refused_by_code_without_a_model_call():
    m = ScriptedModel([])  # any call to the model would raise
    a = IntakeAgent(m)
    r = a.turn("x" * 4001)
    assert r.stop_reason == "message_too_long" and m.calls == 0
    assert a.session.turns == 0 and sum(a.state.reasks.values()) == 0
    assert a.state.stakeholder_words == set()
    assert "4,000" in r.text


def test_s13_message_of_exactly_4000_characters_is_read():
    a = IntakeAgent(ScriptedModel([ModelReply(text="Thanks.")]))
    assert a.turn("x" * 4000).stop_reason == "final_answer"


# ---- S14: a token budget stops the session even when cost is zero -------------------------
def test_s14_token_budget_stops_the_session_cleanly():
    """A free tier adapter can report zero cost, so the token cap is the one that stops it."""
    reg = ToolRegistry([Tool("noop", "n", NoArgs, lambda: "ok")])
    s = Session(Limits(max_total_tokens=15))
    m = ScriptedModel([ModelReply(tool_calls=[ToolCall("1", "noop", {})], input_tokens=10, output_tokens=5),
                       ModelReply(text="never reached")])
    r = run_turn(s, "hello", m, reg)
    assert r.stop_reason == "max_total_tokens" and m.calls == 1 and s.stopped == "max_total_tokens"


# ---- wiring: the eval counter and the order of calls ---------------------------------------
def test_grounding_rejections_appear_in_the_eval_metrics():
    s = run_scenario(SCENARIOS["03"], lambda sc, sh, st: ReferenceAgent(sc, sh, st, fabricate=True))
    assert s.metrics["grounding_rejections"] >= 1


def test_every_stakeholder_message_reaches_the_intake_state_before_the_model_runs():
    seen = {}

    def look(messages):
        seen["words"] = set(a.state.stakeholder_words)
        return ModelReply(text="ok")

    a = IntakeAgent(ScriptedModel([look]))
    a.turn("We want to reduce churn for app users.")
    assert {"churn", "app", "user"} <= seen["words"]


def test_scoring_still_flags_wrong_text_as_a_second_line_of_defence():
    """The E4 rule ('at least half') is the eval scoring check. It is separate from the 60 percent guardrail."""
    assert not text_matches("We will double revenue in every market", "Churn has not dropped after two quarters")
