import json

import pytest

from agent_a import BLOCK_NAMES, FIELDS, IntakeState, load_settings
from agent_a.intake import submit_intake_schema
from tests.helpers import B1, B2, B3, B4, B5, FULL, said


@pytest.fixture
def st():
    s = IntakeState(load_settings())
    s.add_stakeholder_message(said(FULL))  # the stakeholder has said every answer in FULL
    return s


def test_five_fixed_blocks_and_all_fields_assigned():
    assert list(BLOCK_NAMES) == [1, 2, 3, 4, 5]
    assert len(FIELDS) == 22 and {f.block for f in FIELDS} == {1, 2, 3, 4, 5}
    assert {f.name for f in FIELDS if not f.required} == {"early_warning_sign", "acceptable_assumptions", "comparison"}


def test_schema_shown_to_model_is_typed_and_closed():
    s = submit_intake_schema()
    assert s["additionalProperties"] is False and set(s["properties"]) == {f.name for f in FIELDS}
    assert s["properties"]["effort_size"]["enum"] == ["S", "M", "L"]
    json.dumps(s)


def test_full_record_is_ready(st):
    accepted, rejected = st.merge(FULL)
    assert rejected == {} and len(accepted) == len(FULL)
    assert st.outcome == "ready" and st.record.readiness == "ready" and st.end_turn() == "ready"


def test_block_status_empty_partial_complete(st):
    assert st.block_status(1) == "empty"
    st.merge({"decision_owner": "Head of CRM"})
    assert st.block_status(1) == "partial"
    st.merge(B1)
    assert st.block_status(1) == "complete" and st.current_block == 2


@pytest.mark.parametrize("bad", ["TBD", "n/a", "Not sure.", "I don't know", "unknown", " ", "?"])
def test_non_answers_are_rejected(st, bad):
    accepted, rejected = st.merge({"failure_definition": bad})
    assert accepted == [] and "failure_definition" in rejected and st.record.failure_definition is None


def test_one_bad_field_does_not_lose_the_good_ones(st):
    accepted, rejected = st.merge({**B1, "decision_owner": "TBD"})
    assert "decision_supported" in accepted and "decision_owner" in rejected


def test_business_unit_maps_to_pod_and_unknown_is_rejected(st):
    _, rej = st.merge({"business_unit": "Logistics"})
    assert "Customer" in rej["business_unit"] and st.record.pod is None
    st.merge({"business_unit": "customer"})
    assert st.record.business_unit == "Customer" and st.record.pod == "Customer Pod"


def test_effort_size_maps_to_days(st):
    st.merge({"effort_size": " m "})
    assert st.record.effort_size == "M" and st.record.effort_days == 90
    _, rej = st.merge({"effort_size": "XL"})
    assert "effort_size" in rej


@pytest.mark.parametrize("va", [{"low": 3, "base": 2, "high": 5}, {"low": -1, "base": 2, "high": 5},
                                {"low": 1, "base": 2}, "a lot"])
def test_value_assumptions_must_be_ordered_numbers(st, va):
    _, rej = st.merge({"value_assumptions": va})
    assert "value_assumptions" in rej


def test_out_of_range_and_bad_types_are_rejected(st):
    _, rej = st.merge({"value_horizon_years": 40, "needed_by": "next spring", "decision_frequency": "often",
                       "data_sources_needed": [], "made_up_field": 1})
    assert set(rej) == {"value_horizon_years", "needed_by", "decision_frequency", "data_sources_needed", "made_up_field"}


def test_reask_cap_then_not_ready(st):
    st.merge(B1), st.merge(B2)
    assert st.end_turn() == "needs_info" and st.current_block == 3  # block 3 asked now
    st.merge({"success_kpi": "Customer Churn Rate"})
    assert st.end_turn() == "needs_info" and st.reasks[3] == 0      # partial answer = progress
    assert st.end_turn() == "needs_info" and st.reasks[3] == 1      # nothing new: re-ask 1
    assert st.end_turn() == "needs_info" and st.reasks[3] == 2      # nothing new: re-ask 2
    assert "Stop the interview" in st.status()["next_action"]
    assert st.end_turn() == "not_ready"
    assert st.missing_at_stop == ["failure_definition"] and st.record.readiness == "not_ready"
    assert "failure definition" in st.not_ready_message() and "Scope" in st.not_ready_message()


def test_answer_on_last_reask_still_passes(st):
    st.merge(B1), st.merge(B2), st.end_turn()
    st.end_turn(), st.end_turn()
    st.merge(B3)
    assert st.end_turn() == "needs_info" and st.current_block == 4 and st.outcome is None


def test_optional_fields_never_block(st):
    st.merge(FULL)
    assert st.record.early_warning_sign is None and st.outcome == "ready"


def test_early_answers_for_later_blocks_are_kept_and_blocks_skipped(st):
    st.merge({**B1, **B3})
    assert st.current_block == 2
    st.merge(B2)
    assert st.current_block == 4


def test_changing_an_answer_updates_the_record(st):
    st.merge(FULL)
    st.add_stakeholder_message("Actually the effort is large, not medium.")   # a typed answer must be said
    st.merge({"effort_size": "L"})
    assert st.record.effort_size == "L" and st.record.effort_days == 125 and st.outcome == "ready"


def test_nothing_merges_after_not_ready_until_reopened(st):
    st.end_turn()
    for _ in range(3):
        st.end_turn()
    assert st.outcome == "not_ready"
    assert st.merge(B1)[0] == []
    st.reopen()
    st.merge(B1)
    assert st.end_turn() == "needs_info" and st.current_block == 2


def test_very_long_text_is_rejected(st):
    _, rej = st.merge({"in_scope": "x" * 5000})
    assert "in_scope" in rej


def test_slow_but_honest_answers_are_progress_not_reasks(st):
    """One answer per turn in a block of six must never end as Not ready."""
    st.merge(B1), st.merge(B2), st.merge(B3), st.end_turn()
    for k, v in B4.items():
        st.merge({k: v})
        assert st.end_turn() == "needs_info"
    assert st.current_block == 5 and st.reasks[4] == 0


def test_progress_then_stall_still_stops(st):
    st.end_turn()
    st.merge({"decision_owner": "Head of CRM"})
    assert st.end_turn() == "needs_info" and st.reasks[1] == 0
    assert [st.end_turn() for _ in range(3)] == ["needs_info", "needs_info", "not_ready"]
