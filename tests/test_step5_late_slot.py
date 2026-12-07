"""Step 5: the brief flags a slot that ends after the needed-by date (found in the hand grading of
7 Dec 2026: 5 of 5 graded briefs had this gap).

`needed_by` does not say whether it means a start date or a delivery date, so the wording is neutral:
it states the dates and does not say which meaning applies. Code does this, no model is involved.
"""
from datetime import date
from types import SimpleNamespace as NS

from agent_a.brief import build_brief
from tests.test_step3_brief import prepared, approve


def rec(needed_by, start="2027-06-25", end="2027-09-23", pii=False):
    return NS(idea_text="Idea", decision_supported="D", success_kpi="K", success_kpi_certification="Certified",
              kpi_version="v1", value_horizon_years=2, cost=1000, npv_low=1, npv_base=2, npv_high=3,
              effort_size="M", effort_days=90, pod="Customer Pod", earliest_start=start, earliest_end=end,
              wait_days=10, rank_position=1, rank_total=31, displaces="X", uses_pii=pii,
              new_data_sources=[], similar_past_decisions=[], needed_by=needed_by)


def risks_line(r):
    return next(l for l in build_brief(r, None).splitlines() if l.startswith("Risks:"))


def test_a_slot_that_ends_after_the_needed_by_date_is_flagged():
    line = risks_line(rec(date(2027, 6, 30)))  # starts 25 Jun, ends 23 Sep
    assert "2027-09-23" in line and "2027-06-30" in line
    assert "ends" in line and "after" in line


def test_a_slot_that_ends_before_the_needed_by_date_gets_no_flag():
    line = risks_line(rec(date(2027, 12, 31)))
    assert "needed-by" not in line and "after" not in line


def test_a_slot_that_ends_on_the_needed_by_date_gets_no_flag():
    line = risks_line(rec(date(2027, 9, 23)))
    assert "needed-by" not in line


def test_a_missing_needed_by_date_gets_no_flag():
    line = risks_line(rec(None))
    assert "needed-by" not in line


def test_a_missing_slot_end_gets_no_flag():
    line = risks_line(rec(date(2027, 6, 30), start=None, end=None))
    assert "needed-by" not in line


def test_a_start_later_than_the_needed_by_date_has_its_own_wording():
    line = risks_line(rec(date(2027, 9, 30), start="2027-10-11", end="2028-02-13"))
    assert "starts" in line and "2027-10-11" in line and "2027-09-30" in line
    assert "ends" not in line  # one flag, with the start wording


def test_the_wording_does_not_choose_between_a_start_and_a_delivery_meaning():
    for r in (rec(date(2027, 6, 30)), rec(date(2027, 9, 30), start="2027-10-11", end="2028-02-13")):
        line = risks_line(r).lower()
        for word in ("deadline", "late", "miss", "deliver", "overdue", "fail"):
            assert word not in line


def test_the_flag_sits_next_to_the_other_risks_and_keeps_them():
    line = risks_line(rec(date(2027, 6, 30), pii=True))
    assert "uses personal data" in line and "2027-09-23" in line
    assert line.count("Risks:") == 1


def test_the_flag_does_not_change_any_other_line_of_the_brief():
    flagged = build_brief(rec(date(2027, 6, 30)), None).splitlines()
    clean = build_brief(rec(date(2027, 12, 31)), None).splitlines()
    assert [l for l in flagged if not l.startswith("Risks:")] == [l for l in clean if not l.startswith("Risks:")]


def test_end_to_end_the_flag_follows_the_record():
    a = prepared()
    r = a.state.record
    brief = approve(a)["data"]["brief"]
    risks = next(l for l in brief.splitlines() if l.startswith("Risks:"))
    needed, end = r.needed_by, str(r.earliest_end)[:10]
    assert (("needed-by" in risks) == (end > needed.isoformat())), (needed, end, risks)
