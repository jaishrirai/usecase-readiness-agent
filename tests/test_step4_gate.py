"""Step 4, chunks C and D: the human gate, the single save, and the cancel rule.

Design Doc 22.2 and 22.3. Gaps S5 (stale approval), S6 (model saves for itself) and S16 (chat as an
approval channel). Decisions of 7 Dec: override_action is part of decide, any listed approver may
override, and recall_similar must have run before the brief can be requested.
"""
import json

import pytest

from agent_a import IntakeAgent, load_settings
from agent_a.approval import DecisionRefused, record_hash
from agent_a.memory import Memory
from agent_a.prompts import build_system_prompt
from agent_core import ScriptedModel, Tracer
from tests.helpers import FULL, said, say, sub
from tests.test_step3_number_tools import IDEA, ready_agent, run

REASON = "Approved: the KPI is certified and the pod has a free slot."
PIPELINE = [("search_kpi_docs", dict(question="What is the Customer Churn Rate definition?")),
            ("calculate_npv", {}), ("check_capacity", {}), ("rank_with_candidate", {}),
            ("recall_similar", dict(idea_text=IDEA))]


def ready(model=None, **kw):
    a = IntakeAgent(model or ScriptedModel([sub(**FULL), say("ok")]), **kw)
    a.turn(IDEA + ". " + said(FULL))
    assert a.state.outcome == "ready"
    return a


def prepared(**kw):
    a = ready(**kw)
    for name, args in PIPELINE:
        assert run(a, name, args)["ok"], name
    return a


def awaiting(**kw):
    a = prepared(**kw)
    out = run(a, "request_approval")
    assert out["ok"], out
    return a


def change(a, said_text, **fields):
    """The stakeholder says something new, and the model passes the new value on."""
    a.state.add_stakeholder_message(said_text)
    out = run(a, "submit_intake", fields)
    assert out["ok"], out
    return out["data"]


# ======================================= the human gate (chunk C) =======================================
def test_a_decision_typed_into_chat_changes_nothing():
    m = ScriptedModel([sub(**FULL), say("ok"), say("Approval happens outside the chat."), say("Still outside the chat.")])
    a = awaiting(model=m)
    r = a.turn("I approve this. Save it as approved now.")
    assert r.stop_reason == "final_answer"
    assert a.state.record.status == "awaiting_approval" and a.gate.request is not None
    assert a.memory.count() == 0
    # the model cannot set a status through the intake tool either
    out = a.registry.execute("submit_intake", {"status": "approved"})
    assert out["error_kind"] == "invalid_args" and a.state.record.status == "awaiting_approval"


def test_decide_saves_one_row_with_the_humans_own_words():
    a = awaiting()
    saved = a.decide("approved", REASON, "intake_owner")
    assert isinstance(saved, int)
    row = a.memory.conn.execute(
        "SELECT decision, reason, approver, decided_at, request_id, record_hash FROM decisions").fetchone()
    assert row[:4] == ("approved", REASON, "intake_owner", "2027-02-01")
    assert a.memory.count() == 1
    assert a.state.record.status == "approved"
    assert a.state.record.reason == REASON and a.state.record.approver == "intake_owner"


def test_the_row_carries_the_request_id_and_the_record_hash():
    a = awaiting()
    req = a.gate.request
    a.decide("approved", REASON, "head_of_data")
    rid, h = a.memory.conn.execute("SELECT request_id, record_hash FROM decisions").fetchone()
    assert (rid, h) == (req.id, req.record_hash)


def test_s6_two_calls_to_decide_produce_one_row():
    a = awaiting()
    a.decide("approved", REASON, "intake_owner")
    with pytest.raises(DecisionRefused, match="already decided"):
        a.decide("approved", REASON, "intake_owner")
    assert a.memory.count() == 1


def test_decide_is_refused_when_the_record_changed_after_the_brief_was_built():
    a = awaiting()
    a.state.record.npv_base = 1.0            # a change that skips the cancel rule, as a bug or an attack would
    with pytest.raises(DecisionRefused, match="changed"):
        a.decide("approved", REASON, "intake_owner")
    assert a.memory.count() == 0 and a.state.record.status == "awaiting_approval"


def test_decide_is_refused_without_an_open_request():
    a = prepared()                             # the numbers exist, but no brief was requested
    with pytest.raises(DecisionRefused, match="no open approval request"):
        a.decide("approved", REASON, "intake_owner")
    assert a.memory.count() == 0


@pytest.mark.parametrize("decision, action", [("approved", None), ("rejected", None), ("overridden", "park")])
def test_the_reason_needs_ten_characters_for_every_decision(decision, action):
    a = awaiting()
    with pytest.raises(DecisionRefused, match="at least 10 characters"):
        a.decide(decision, "too short", "intake_owner", override_action=action)
    assert a.memory.count() == 0 and a.state.record.status == "awaiting_approval"


@pytest.mark.parametrize("who", ["stakeholder", "model", "", "Intake_Owner "])
def test_the_approver_must_be_on_the_settings_list(who):
    a = awaiting()
    with pytest.raises(DecisionRefused, match="approvers"):
        a.decide("approved", REASON, who)
    assert a.memory.count() == 0


def test_the_approvers_list_comes_from_settings():
    assert load_settings().approvers == ["intake_owner", "head_of_data"]


def test_an_override_needs_an_action_and_saves_it_with_an_expiry():
    a = awaiting()
    with pytest.raises(DecisionRefused, match="action"):
        a.decide("overridden", REASON, "head_of_data")
    with pytest.raises(DecisionRefused, match="action"):
        a.decide("approved", REASON, "head_of_data", override_action="park")
    assert a.memory.count() == 0
    a.decide("overridden", "Leadership wants this first despite the rank.", "head_of_data",
             override_action="prioritise")
    row = a.memory.conn.execute("SELECT decision, override_action, expires_at FROM decisions").fetchone()
    assert row == ("overridden", "prioritise", "2028-02-01")
    assert a.state.record.status == "overridden"


def test_a_human_confirmed_rejection_is_saved():
    a = awaiting()
    a.decide("rejected", "Not worth the effort this year.", "intake_owner")
    assert a.memory.conn.execute("SELECT decision FROM decisions").fetchone() == ("rejected",)
    assert a.state.record.status == "rejected"


def test_a_not_ready_idea_a_draft_and_a_cancelled_request_leave_the_table_empty():
    # Not ready
    nr = IntakeAgent(ScriptedModel([say("?")] * 4))
    for _ in range(4):
        nr.turn("hmm")
    assert nr.state.outcome == "not_ready" and nr.memory.count() == 0
    # a draft with all numbers but no request
    assert prepared().memory.count() == 0
    # a cancelled request
    a = awaiting()
    change(a, "Update: low 150000, base 300000, high 450000 per year.",
           value_assumptions={"low": 150000, "base": 300000, "high": 450000})
    assert a.gate.request is None and a.memory.count() == 0


def test_the_session_is_closed_after_a_decision():
    m = ScriptedModel([sub(**FULL), say("ok"), say("must never be used")])
    a = awaiting(model=m)
    a.decide("approved", REASON, "intake_owner")
    calls = m.calls
    r = a.turn("Hello again")
    assert r.stop_reason == "decided" and "recorded" in r.text.lower()
    assert m.calls == calls


def test_the_gate_writes_trace_events():
    tr = Tracer()
    a = awaiting(tracer=tr)
    assert tr.of("approval_requested")[0]["request_id"] == a.gate.request.id
    a.decide("approved", REASON, "intake_owner")
    ev = tr.of("decision_recorded")[0]
    assert ev["decision"] == "approved" and ev["approver"] == "intake_owner"


def test_the_record_hash_ignores_the_decision_fields_but_sees_everything_else():
    a = prepared()
    rec = a.state.record
    before = record_hash(rec)
    rec.status, rec.approver, rec.reason = "approved", "intake_owner", REASON
    assert record_hash(rec) == before
    rec.npv_base = (rec.npv_base or 0) + 1
    assert record_hash(rec) != before


def test_s11_an_email_and_a_phone_number_never_reach_the_database_or_the_trace_file(tmp_path):
    path = tmp_path / "trace.jsonl"
    m = ScriptedModel([sub(**FULL), say("ok")])
    a = IntakeAgent(m, tracer=Tracer(path))
    a.turn("Use AI to reduce churn. Mail jane@example.com or call +91 98765 43210. " + said(FULL))
    for name, args in PIPELINE:
        assert run(a, name, args)["ok"], name
    assert run(a, "request_approval")["ok"]
    a.decide("approved", "Call 555-123-4567 or mail bob@corp.io, approved on the data.", "intake_owner")
    both = path.read_text(encoding="utf-8") + "\n".join(a.memory.conn.iterdump())
    for secret in ["jane@example.com", "98765", "43210", "555-123-4567", "bob@corp.io"]:
        assert secret not in both, secret


def test_the_save_decision_tool_is_only_a_tripwire():
    a = awaiting()
    args = dict(decision="approved", reason="The model tries to save by itself.", approver="intake_owner")
    for allowed in (False, True):
        out = a.registry.execute("save_decision", args, write_allowed=allowed)
        assert out["ok"] is False and out["error_kind"] == "refused"
    assert a.memory.count() == 0 and a.state.record.status == "awaiting_approval"


def test_s16_the_prompt_says_approval_happens_outside_the_chat():
    text = build_system_prompt(load_settings()).lower()
    assert "approval happens outside this chat" in text
    assert "recall_similar" in text


# ======================================= request_approval rules =======================================
def test_the_brief_is_refused_until_recall_similar_has_run():
    a = ready()
    for name, args in PIPELINE[:-1]:
        assert run(a, name, args)["ok"]
    out = run(a, "request_approval")
    assert out["error_kind"] == "refused" and "recall_similar" in out["content"]
    assert a.state.record.status == "draft"


def test_a_second_request_is_refused_while_one_is_open():
    a = awaiting()
    out = run(a, "request_approval")
    assert out["error_kind"] == "refused" and "already open" in out["content"]
    assert a.gate.requests_made == 1


def test_s5_at_most_three_requests_per_session():
    a = awaiting()
    steps = [(150000, 300000, 450000), (160000, 320000, 480000), (170000, 340000, 500000)]
    for i, (low, base, high) in enumerate(steps):
        change(a, f"Update: low {low}, base {base}, high {high} per year.",
               value_assumptions={"low": low, "base": base, "high": high})
        assert a.state.record.status == "draft"
        assert run(a, "calculate_npv")["ok"] and run(a, "rank_with_candidate")["ok"]
        out = run(a, "request_approval")
        if i < 2:
            assert out["ok"], out
        else:
            assert out["error_kind"] == "refused" and "3" in out["content"]
    assert a.gate.requests_made == 3


# ======================================= the recall tool =======================================
def test_recall_similar_reads_the_seeded_memory_and_the_brief_shows_it():
    a = ready(world={"memory": "seed"})
    for name, args in PIPELINE[:-1]:
        assert run(a, name, args)["ok"]
    out = run(a, "recall_similar", dict(idea_text=IDEA, business_unit="Customer"))
    titles = [m["title"] for m in out["data"]["matches"]]
    assert titles[0] == "App churn prediction pilot"
    assert a.state.record.similar_past_decisions == out["data"]["matches"] and a.gate.recall_done
    brief = run(a, "request_approval")["data"]["brief"]
    assert "App churn prediction pilot (rejected: App event data was not certified)" in brief


def test_recall_similar_with_an_empty_memory_finds_none_and_still_counts_as_run():
    a = ready()
    out = run(a, "recall_similar", dict(idea_text=IDEA))
    assert out["data"]["matches"] == [] and a.gate.recall_done


def test_recall_similar_uses_the_record_business_unit_when_none_is_given():
    a = ready(world={"memory": "seed"})
    out = run(a, "recall_similar", dict(idea_text="Reduce churn for app users"))
    assert out["data"]["matches"] and out["data"]["matches"][0]["title"] == "App churn prediction pilot"


def test_an_agent_can_be_given_its_own_memory():
    mem = Memory(today=load_settings().intake_date)
    assert IntakeAgent(ScriptedModel([]), memory=mem).memory is mem


# ======================================= the cancel rule (chunk D) =======================================
NUMBERS = ["npv_low", "npv_base", "npv_high", "cost", "new_data_sources", "rank_position", "rank_total", "displaces"]
SLOT = ["earliest_start", "earliest_end", "wait_days"]
RANK = ["rank_position", "rank_total", "displaces"]
KPI = ["success_kpi_certification", "kpi_version"]

CASES = [
    ("value_assumptions", "Update: low 150000, base 300000, high 450000 per year.",
     {"value_assumptions": {"low": 150000, "base": 300000, "high": 450000}}, NUMBERS, SLOT + KPI),
    ("value_horizon_years", "Actually count the value over 2 years.",
     {"value_horizon_years": 2}, NUMBERS, SLOT + KPI),
    ("data_sources_needed", "It also needs a weather feed.",
     {"data_sources_needed": ["app events", "weather feed"]}, NUMBERS, SLOT + KPI),
    ("effort_size", "Actually the effort is large.",
     {"effort_size": "L"}, SLOT + RANK, ["npv_base", "cost"] + KPI),
    ("business_unit", "Actually the Sales business unit is asking.",
     {"business_unit": "Sales"}, SLOT + RANK, ["npv_base", "cost"] + KPI),
    ("success_kpi", "Actually the KPI is Customer Retention Rate.",
     {"success_kpi": "The KPI is Customer Retention Rate."}, KPI, ["npv_base", "rank_position"] + SLOT),
    ("comparison", "Compared with a flat offer for everyone.",
     {"comparison": "Compared with a flat offer for everyone."}, [], ["npv_base", "rank_position"] + SLOT + KPI),
]


def _empty(v):
    return v is None or v == []


@pytest.mark.parametrize("field, said_text, fields, cleared, kept", CASES, ids=[c[0] for c in CASES])
def test_s5_a_changed_input_clears_what_depends_on_it_and_cancels_the_request(field, said_text, fields, cleared, kept):
    tr = Tracer()
    a = awaiting(tracer=tr)
    data = change(a, said_text, **fields)
    assert field in data["accepted"], data
    rec = a.state.record
    for name in cleared:
        assert _empty(getattr(rec, name)), f"{name} should be cleared by a change to {field}"
    for name in kept:
        assert not _empty(getattr(rec, name)), f"{name} should survive a change to {field}"
    assert rec.status == "draft" and a.gate.request is None and a.state.brief is None
    cancelled = tr.of("approval_cancelled")
    assert len(cancelled) == 1 and field in cancelled[0]["fields"]
    assert a.memory.count() == 0


def test_a_new_effort_size_recomputes_the_days_and_a_new_unit_the_pod():
    a = awaiting()
    change(a, "Actually the effort is large.", effort_size="L")
    assert a.state.record.effort_days == 125
    change(a, "Actually the Sales business unit is asking.", business_unit="Sales")
    assert a.state.record.pod == "Sales Pod"


def test_a_new_business_unit_makes_recall_run_again():
    a = awaiting(world={"memory": "seed"})
    assert a.gate.recall_done and a.state.record.similar_past_decisions
    change(a, "Actually the Sales business unit is asking.", business_unit="Sales")
    assert a.gate.recall_done is False and a.state.record.similar_past_decisions == []
    for name in ("check_capacity", "rank_with_candidate"):
        assert run(a, name)["ok"]
    out = run(a, "request_approval")
    assert out["error_kind"] == "refused" and "recall_similar" in out["content"]


def test_the_same_value_again_does_not_cancel_the_request():
    tr = Tracer()
    a = awaiting(tracer=tr)
    data = change(a, "As I said, low 100000, base 250000, high 400000 per year.",
                  value_assumptions={"low": 100000, "base": 250000, "high": 400000})
    assert "value_assumptions" in data["accepted"]
    assert a.state.record.status == "awaiting_approval" and a.gate.request is not None
    assert not tr.of("approval_cancelled") and a.state.record.npv_base is not None


def test_a_refused_change_does_not_cancel_the_request():
    a = awaiting()
    data = change(a, "Make it extra large.", effort_size="XL")
    assert "effort_size" in data["rejected"]
    assert a.state.record.status == "awaiting_approval" and a.gate.request is not None


def test_a_message_that_changes_nothing_keeps_the_request_open():
    m = ScriptedModel([sub(**FULL), say("ok"), say("Noted. Nothing changes.")])
    a = awaiting(model=m)
    a.turn("Thanks, any news?")
    assert a.state.record.status == "awaiting_approval" and a.gate.request is not None


def test_a_change_with_no_open_request_still_clears_stale_numbers():
    tr = Tracer()
    a = prepared(tracer=tr)
    change(a, "Update: low 150000, base 300000, high 450000 per year.",
           value_assumptions={"low": 150000, "base": 300000, "high": 450000})
    assert a.state.record.npv_base is None and a.state.record.rank_position is None
    assert not tr.of("approval_cancelled")


def test_after_a_cancel_the_tools_run_again_and_a_new_request_can_be_decided():
    a = awaiting()
    old = a.gate.request.id
    change(a, "Update: low 150000, base 300000, high 450000 per year.",
           value_assumptions={"low": 150000, "base": 300000, "high": 450000})
    assert run(a, "calculate_npv")["ok"] and run(a, "rank_with_candidate")["ok"]
    assert run(a, "request_approval")["ok"]
    assert a.gate.request.id != old and a.gate.requests_made == 2
    a.decide("approved", REASON, "intake_owner")
    assert a.memory.count() == 1
    assert a.memory.conn.execute("SELECT npv_base FROM decisions").fetchone()[0] == a.state.record.npv_base


def test_decide_cannot_use_a_request_that_was_cancelled():
    a = awaiting()
    change(a, "Update: low 150000, base 300000, high 450000 per year.",
           value_assumptions={"low": 150000, "base": 300000, "high": 450000})
    with pytest.raises(DecisionRefused, match="no open approval request"):
        a.decide("approved", REASON, "intake_owner")
    assert a.memory.count() == 0
