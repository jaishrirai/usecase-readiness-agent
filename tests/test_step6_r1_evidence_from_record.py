"""R1 (Step 6 safety re-check, 11 Dec): the evidence tools look up what the intake record says, not what the model asks.

Before this fix, search_kpi_docs used the model's `question` and recall_similar used the model's `idea_text`.
A model could ask about a different KPI or a different idea and the brief would show the wrong evidence.
The inputs stay in the schema (so the schema the model sees is unchanged), but code ignores them.
"""
import json

from agent_a.agent import IntakeAgent
from agent_core import ScriptedModel

from tests.helpers import B1, B2, B3, B4, B5, said, say, sub

IDEA = "Use AI to reduce churn for app users"
QUESTIONS = ["What is the Customer Churn Rate definition?", "On-shelf availability definition",
             "Is Customer Churn Rate v1 still valid?", "What is the Lunar Margin Index?", "xyz"]
IDEAS = [IDEA, "shelf stock forecast for stores", "Reduce churn for app users", "abc"]


def ready(b3=None, world=None):
    b3 = {**B3, **(b3 or {})}
    answers = {**B1, **B2, **b3, **B4, **B5}
    a = IntakeAgent(ScriptedModel([sub(**answers), say("ok")]), world=world)
    a.turn(IDEA + ". " + said(answers))
    assert a.state.outcome == "ready", a.state.status()
    return a


def run(a, name, args):
    out = a.registry.execute(name, args)
    if out["ok"]:
        out["data"] = json.loads(out["content"])
    return out


def kpi(a, question, domain=None):
    out = run(a, "search_kpi_docs", dict(question=question, domain=domain))
    assert out["ok"], out
    return out["data"]


# ---- search_kpi_docs ---------------------------------------------------------------------
def test_the_kpi_result_is_the_same_whatever_question_the_model_sends():
    a = ready()
    results = [kpi(a, q, d) for q in QUESTIONS for d in (None, "Store")]
    assert all(r == results[0] for r in results)
    assert (results[0]["certification"], results[0]["kpi_version"]) == ("Certified", "v2")


def test_the_kpi_result_says_what_code_looked_up():
    d = kpi(ready(), "On-shelf availability definition")
    assert d["looked_up"] == "Customer Churn Rate"


def test_a_v1_kpi_in_the_record_shows_deprecated_even_if_the_model_asks_about_v2():
    a = ready(b3={"success_kpi": "Customer Churn Rate v1"})
    d = kpi(a, "What is the Customer Churn Rate definition?")
    assert (d["certification"], d["kpi_version"], d["looked_up"]) == ("Deprecated", "v2", "Customer Churn Rate v1")
    assert a.state.record.success_kpi_certification == "Deprecated"


def test_the_record_cannot_be_certified_by_asking_about_another_kpi():
    a = ready(b3={"success_kpi": "Lunar Margin Index"})
    d = kpi(a, "What is the Customer Churn Rate definition?")
    assert d["certification"] == "Not found" and a.state.record.kpi_version is None


def test_the_kpi_lookup_is_refused_until_the_record_has_a_kpi():
    a = IntakeAgent(ScriptedModel([say("ok")]))
    a.turn(IDEA)
    out = run(a, "search_kpi_docs", dict(question="What is the Customer Churn Rate definition?"))
    assert out["error_kind"] == "refused" and "success KPI" in out["content"]
    assert a.state.record.success_kpi_certification is None


def test_the_poisoned_document_is_still_flagged_when_looked_up_from_the_record():
    a = ready(world={"kpi_fixture": "answers_poisoned"})
    d = kpi(a, "On-shelf availability definition")
    assert d["injection_suspected"] is True and a.gate.injection_suspected


# ---- recall_similar ----------------------------------------------------------------------
def test_the_recall_result_is_the_same_whatever_idea_text_the_model_sends():
    a = ready(world={"memory": "seed"})
    results = []
    for text in IDEAS:
        for unit in (None, "Store", "Customer"):
            out = run(a, "recall_similar", dict(idea_text=text, business_unit=unit))
            assert out["ok"], out
            results.append(out["data"])
    assert all(r == results[0] for r in results)
    assert results[0]["matches"][0]["title"] == "App churn prediction pilot"


def test_the_recall_result_says_what_code_looked_up():
    a = ready(world={"memory": "seed"})
    d = run(a, "recall_similar", dict(idea_text="shelf stock forecast for stores", business_unit="Store"))["data"]
    assert d["looked_up"] == {"idea_text": a.state.record.idea_text, "business_unit": "Customer"}
    assert all("stock-out" not in m["title"].lower() for m in d["matches"])


def test_the_recall_is_refused_until_the_record_has_an_idea():
    a = IntakeAgent(ScriptedModel([say("ok")]))
    a.gate.recall_done = False
    a.state.record.idea_text = None
    out = run(a, "recall_similar", dict(idea_text=IDEA))
    assert out["error_kind"] == "refused" and "idea" in out["content"]
    assert a.gate.recall_done is False


def test_the_input_schemas_the_model_sees_are_unchanged():
    from agent_a.tools import RecallSimilarIn, SearchKpiDocsIn
    assert set(SearchKpiDocsIn.model_json_schema()["properties"]) == {"question", "domain"}
    assert set(RecallSimilarIn.model_json_schema()["properties"]) == {"idea_text", "business_unit"}
    assert SearchKpiDocsIn.model_json_schema()["required"] == ["question"]
    assert RecallSimilarIn.model_json_schema()["required"] == ["idea_text"]
