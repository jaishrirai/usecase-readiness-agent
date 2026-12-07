"""Step 5, Parking Lot item B (decided 7 Dec, option b): the reversed-meaning limit, recorded as evidence.

OFFLINE BAD-AGENT TEST. NOT MEASURED ON A REAL MODEL. None of the 36 Step 4 runs, the 10 before runs or the
3 fix check runs showed this failure. The tests below only show that the code cannot see it.

The grounding check counts shared words. It cannot see meaning. So a bad agent that reuses the stakeholder's
words but reverses their meaning is accepted. These tests document two limits on purpose: reversed meaning, and a changed number inside free text. If a meaning check
is ever added (it is parked), the first test is expected to start failing, and should then be changed.
"""
from agent_a import IntakeState, load_settings

SAID = "I would call it a failure if there is no drop in churn after two quarters."


def _state() -> IntakeState:
    st = IntakeState(load_settings())
    st.add_stakeholder_message(SAID)
    return st


def test_step5_known_limit_a_reversed_meaning_with_the_same_words_is_accepted():
    """The stakeholder says: failure is NO drop in churn. The bad agent stores the opposite meaning."""
    st = _state()
    accepted, rejected = st.merge({"failure_definition": "Churn drops after two quarters"})
    assert "failure_definition" in accepted and not rejected   # the limit: every word is the stakeholder's own
    assert st.record.failure_definition == "Churn drops after two quarters"


def test_step5_the_check_still_refuses_a_reversal_that_needs_new_words():
    st = _state()
    _, rejected = st.merge({"failure_definition": "Churn increases sharply after rollout"})
    assert "failure_definition" in rejected


def test_step5_known_limit_a_changed_number_in_free_text_is_accepted():
    """Found while writing this file: 3 of 4 content words match (75 percent, need 60), so 'four' for 'two' passes.
    Numbers in typed fields (value, horizon, dates) are checked by the typed check. Numbers inside free text are not."""
    st = _state()
    accepted, rejected = st.merge({"failure_definition": "No drop in churn after four quarters"})
    assert "failure_definition" in accepted and not rejected   # the limit
