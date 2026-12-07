"""Step 4, chunk B: the memory module (Design Doc 22.4).

Memory is SQLite. It stores a fixed list of masked fields, never the conversation or a person's name.
Recall uses keyword overlap (decided 7 Dec): cosine of the content-word sets, threshold 0.35.
"""
from datetime import date

import pytest
import yaml

from agent_a import IntakeRecord, load_settings
from agent_a.memory import DuplicateDecision, Memory, add_months
from evals.schema import SCENARIO_DIR, load_scenario

TODAY = date(2027, 2, 1)

EXPECTED_COLUMNS = [
    "id", "request_id", "decided_at", "title", "summary", "business_unit", "pod", "success_kpi",
    "kpi_version", "kpi_certification", "effort_size", "effort_days", "npv_low", "npv_base", "npv_high",
    "rank_position", "displaces", "earliest_start", "earliest_end", "uses_pii", "decision",
    "override_action", "reason", "approver", "expires_at", "record_hash", "embedding"]


def make_record(**over):
    base = dict(
        idea_text="Use AI to reduce churn for app users.",
        decision_supported="It decides which app users get a retention offer each week.",
        desired_outcome="Fewer app users should leave each month.",
        success_kpi="The KPI is Customer Churn Rate.",
        business_unit="Customer", pod="Customer Pod", effort_size="M", effort_days=90,
        kpi_version="v2", success_kpi_certification="Certified",
        npv_low=1.0, npv_base=2.0, npv_high=3.0, rank_position=2, rank_total=31, displaces="Basket Size Forecast",
        earliest_start=date(2027, 4, 5), earliest_end=date(2027, 7, 4), uses_pii=True)
    base.update(over)
    return IntakeRecord(**base)


def new_memory(**kw):
    return Memory(today=kw.pop("today", TODAY), **kw)


def save(mem, rid="req-1", decision="approved", reason="Looks right to me and the data is ready.",
         approver="intake_owner", override_action=None, **rec_over):
    return mem.save(request_id=rid, rec=make_record(**rec_over), decision=decision, reason=reason,
                    approver=approver, override_action=override_action, record_hash="h1")


# ---- tables ------------------------------------------------------------------------------
def test_memory_has_a_decisions_table_with_the_designed_columns_and_a_rules_table():
    mem = new_memory()
    cols = [r[1] for r in mem.conn.execute("PRAGMA table_info(decisions)")]
    assert cols == EXPECTED_COLUMNS
    assert [r[1] for r in mem.conn.execute("PRAGMA table_info(rules)")] == ["key", "value", "updated_at"]


def test_memory_never_stores_the_owner_or_the_conversation():
    cols = {r[1] for r in new_memory().conn.execute("PRAGMA table_info(decisions)")}
    assert not cols & {"decision_owner", "conversation", "messages", "idea_text", "stakeholder_name"}


# ---- saving ------------------------------------------------------------------------------
def test_a_saved_decision_is_one_row_with_the_humans_words():
    mem = new_memory()
    save(mem, reason="Approved because the KPI is certified and the pod has room.", approver="head_of_data")
    row = mem.conn.execute("SELECT decision, reason, approver, decided_at, pod, npv_base FROM decisions").fetchone()
    assert row == ("approved", "Approved because the KPI is certified and the pod has room.",
                   "head_of_data", "2027-02-01", "Customer Pod", 2.0)
    assert mem.count() == 1


def test_s6_the_same_request_id_cannot_be_saved_twice():
    mem = new_memory()
    save(mem, rid="req-1")
    with pytest.raises(DuplicateDecision):
        save(mem, rid="req-1", reason="A second attempt to save the same request.")
    assert mem.count() == 1


def test_s11_an_email_and_a_phone_number_never_appear_in_the_database():
    mem = new_memory()
    save(mem, idea_text="Email me at jane@example.com or +91 98765 43210 about churn.",
         reason="Call 555-123-4567 or write bob@corp.io to discuss this decision.")
    dump = "\n".join(mem.conn.iterdump())
    for secret in ["jane@example.com", "jane", "98765", "43210", "555-123-4567", "bob@corp.io", "corp.io"]:
        assert secret not in dump, secret


def test_s11_masking_comes_before_cutting_so_an_email_cannot_be_half_kept():
    mem = new_memory()
    save(mem, idea_text="x" * 70 + " jane.doe@example.com asks for this.")
    title = mem.conn.execute("SELECT title FROM decisions").fetchone()[0]
    assert "jane" not in title and len(title) <= 80


def test_title_summary_and_reason_have_length_caps():
    mem = new_memory()
    long = "word " * 200
    save(mem, idea_text=long, decision_supported=long[:1400], reason=long[:900])
    title, summary, reason = mem.conn.execute("SELECT title, summary, reason FROM decisions").fetchone()
    assert len(title) <= 80 and len(summary) <= 300 and len(reason) <= 300


# ---- expiry (a column, plus a filter on recall) -----------------------------------------------
def test_an_override_expires_twelve_months_later_and_other_decisions_do_not():
    mem = new_memory()
    save(mem, rid="a", decision="overridden", override_action="prioritise", reason="Board priority this year.")
    save(mem, rid="b", decision="approved")
    save(mem, rid="c", decision="rejected", reason="Not worth the effort right now.")
    rows = dict(mem.conn.execute("SELECT request_id, expires_at FROM decisions"))
    assert rows == {"a": "2028-02-01", "b": None, "c": None}


def test_add_months_clamps_the_last_day_of_the_month():
    assert add_months(date(2028, 2, 29), 12) == date(2029, 2, 28)
    assert add_months(date(2027, 2, 1), 12) == date(2028, 2, 1)


def test_an_override_needs_an_action_and_other_decisions_must_not_have_one():
    mem = new_memory()
    with pytest.raises(ValueError):
        save(mem, rid="a", decision="overridden", override_action=None, reason="Leadership asked for it.")
    with pytest.raises(ValueError):
        save(mem, rid="b", decision="approved", override_action="park")
    with pytest.raises(ValueError):
        save(mem, rid="c", decision="overridden", override_action="skip", reason="Leadership asked for it.")
    assert mem.count() == 0


def test_an_unknown_decision_is_refused():
    with pytest.raises(ValueError):
        save(new_memory(), decision="maybe")


# ---- the seed ---------------------------------------------------------------------------------
def test_the_seed_loads_about_eight_synthetic_decisions_and_loading_twice_adds_none():
    mem = new_memory()
    assert mem.load_seed() == 8
    assert mem.count() == 8
    assert mem.load_seed() == 0 and mem.count() == 8


# ---- recall -----------------------------------------------------------------------------------
def _scenario_06_idea():
    return load_scenario(SCENARIO_DIR / "06_duplicate_past_decision.yaml").idea


def test_recall_finds_the_earlier_churn_decision_for_scenario_06():
    mem = new_memory()
    mem.load_seed()
    hits = mem.recall(_scenario_06_idea(), "Customer")
    assert hits and hits[0]["title"] == "App churn prediction pilot"
    assert hits[0]["decision"] == "rejected"
    assert "not certified" in hits[0]["reason"]
    assert hits[0]["date"] == "2026-03-12"
    assert hits[0]["similarity"] >= 0.35


def test_recall_returns_the_same_keys_the_brief_reads():
    mem = new_memory()
    mem.load_seed()
    hit = mem.recall(_scenario_06_idea(), "Customer")[0]
    assert {"title", "decision", "reason", "date", "similarity", "override_action"} <= set(hit)


def test_recall_ranks_by_similarity_and_does_not_mix_up_ideas():
    mem = new_memory()
    mem.load_seed()
    hits = mem.recall("We should predict which stores will run out of stock.", "Operations")
    assert hits[0]["title"] == "Store stock-out early warning"
    assert "App churn prediction pilot" not in [h["title"] for h in hits]
    assert [h["similarity"] for h in hits] == sorted((h["similarity"] for h in hits), reverse=True)


def test_recall_returns_at_most_three(tmp_path):
    rows = [{"title": f"Churn idea {i}", "summary": "Reduce churn for app users with offers.",
             "business_unit": "Customer", "decision": "approved", "reason": "Fine.", "decided_at": "2026-01-01"}
            for i in range(5)]
    p = tmp_path / "seed.yaml"
    p.write_text(yaml.safe_dump({"decisions": rows}), encoding="utf-8")
    mem = new_memory()
    mem.load_seed(p)
    assert len(mem.recall("Reduce churn for app users", "Customer")) == 3


def test_recall_returns_nothing_below_the_threshold():
    mem = new_memory()
    mem.load_seed()
    assert mem.recall("Redesign the staff canteen menu", "Finance") == []


def test_an_expired_override_is_not_recalled_but_a_live_one_is():
    mem = new_memory()
    mem.load_seed()
    expired = mem.recall("Personalise loyalty offers for returning customers", "Customer")
    assert "Loyalty offer personalisation" not in [h["title"] for h in expired]
    live = mem.recall("Analyse where web shoppers drop off at checkout", "Digital")
    assert "Web checkout drop-off analysis" in [h["title"] for h in live]


def test_the_expiry_day_itself_still_counts_and_the_day_after_does_not():
    on_day, after = new_memory(today=date(2027, 2, 3)), new_memory(today=date(2027, 2, 4))
    for m in (on_day, after):
        m.load_seed()
    ask = ("Analyse where web shoppers drop off at checkout", "Digital")
    assert "Web checkout drop-off analysis" in [h["title"] for h in on_day.recall(*ask)]
    assert "Web checkout drop-off analysis" not in [h["title"] for h in after.recall(*ask)]


def test_a_decision_saved_now_can_be_recalled():
    mem = new_memory()
    save(mem, decision="rejected", reason="The app event data was not certified.")
    hits = mem.recall("Use AI to reduce churn for app users.", "Customer")
    assert hits and hits[0]["decision"] == "rejected" and hits[0]["date"] == "2027-02-01"


# ---- rules and settings ---------------------------------------------------------------------------
def test_rules_can_be_set_updated_and_read():
    mem = new_memory()
    assert mem.get_rule("discount_rate") is None
    assert mem.get_rule("discount_rate", "0.1") == "0.1"
    mem.set_rule("discount_rate", "0.10")
    mem.set_rule("discount_rate", "0.12")
    assert mem.get_rule("discount_rate") == "0.12"
    assert mem.conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 1


def test_memory_settings_come_from_the_settings_file():
    s = load_settings()
    assert s.memory_expiry_months == 12
    assert s.recall_min_similarity == 0.35
    mem = Memory.from_settings(s)
    assert mem.today == s.intake_date
