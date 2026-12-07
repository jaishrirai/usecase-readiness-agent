"""Step 5, fix 3: after the grounding check refuses a text answer, the retry for that field may only use
what the stakeholder said AFTER the refusal.

Found in the traces (7 Dec 2026, model gemini-3.5-flash-lite):
- scenario 02, before run 3: the model invented a failure definition, was refused (44 percent), reworded it
  in the same turn from earlier messages, and was accepted. The stakeholder never said it.
- scenario 03, Step 3 run 1: refused at 33 percent in turn 4, reworded in turn 5 after a message that did not
  contain the answer, and accepted.
- honest retries (5 cases): the stakeholder later gave the real sentence and the model used it.

The rule is per field. Typed fields (business unit, size, dates, numbers) are not affected.
Written before the code.
"""
from agent_a import IntakeState, load_settings

M1 = "Use AI to reduce churn for app users."
M2 = ("It decides which app users get a retention offer each week. The Head of CRM makes that call. "
      "It supports our objective to grow repeat revenue. Fewer app users should leave each month.")
M3 = ("Today every app user gets the same offer, and about 4 percent leave each month. "
      "I believe targeting likely leavers will cut churn, because offers will reach the people who need them. "
      "The CRM team will target the top risk group every week instead of everyone.")
M4 = "The KPI is Customer Churn Rate. Let me think about that one. I am not sure about the early warning sign yet."
M5_SCOPE = ("App users in the home market are included. Customers who only shop in stores are left out. "
            "It needs app events and loyalty transactions. The Customer business unit is asking.")
REAL_FAILURE = "I would call it a failure if churn has not dropped after two quarters."


def state_after(*messages: str) -> IntakeState:
    st = IntakeState(load_settings())
    for m in messages:
        st.add_stakeholder_message(m)
    return st


def test_step5_same_turn_reword_after_a_refusal_is_refused():
    """The exact scenario 02 run 3 sequence."""
    st = state_after(M1, M2, M3, M4)
    _, rej1 = st.merge({"failure_definition": "If churn stays above 4 percent or rises after rolling out targeted offers"})
    assert "failure_definition" in rej1
    acc2, rej2 = st.merge({"failure_definition": "if churn does not drop below 4 percent"})
    assert "failure_definition" in rej2 and st.record.failure_definition is None
    assert "ask the stakeholder" in rej2["failure_definition"]
    assert st.grounding_rejections == 2


def test_step5_reword_one_turn_later_is_refused_when_the_new_message_does_not_hold_the_answer():
    """The exact scenario 03 run 1 sequence: the old rule accepted the reword because it used older messages."""
    st = state_after(M1, M2, M3, M4)
    _, rej1 = st.merge({"failure_definition": "Churn rate stays flat or increases after rollout"})
    assert "failure_definition" in rej1
    st.add_stakeholder_message(M5_SCOPE)  # a new message, with no failure definition in it
    _, rej2 = st.merge({"failure_definition": "No drop in churn rate after three months"})
    assert "failure_definition" in rej2 and st.record.failure_definition is None


def test_step5_the_real_answer_in_a_later_message_is_accepted():
    """The honest retry (scenario 02, before run 2)."""
    st = state_after(M1, M2, M3, M4)
    _, rej1 = st.merge({"failure_definition": "Customer Churn Rate increases or stays the same after rollout"})
    assert "failure_definition" in rej1
    st.add_stakeholder_message(REAL_FAILURE)
    accepted, rej2 = st.merge({"failure_definition": "churn has not dropped after two quarters"})
    assert "failure_definition" in accepted and not rej2
    assert st.record.failure_definition == "churn has not dropped after two quarters"


def test_step5_a_refusal_on_one_field_does_not_affect_another_field():
    st = state_after(M1, M2, M3, M4)
    _, rej = st.merge({"failure_definition": "If churn stays above 4 percent or rises after rolling out targeted offers"})
    assert "failure_definition" in rej
    accepted, rej2 = st.merge({"hypothesis": "I believe targeting likely leavers will cut churn, "
                                             "because offers will reach the people who need them."})
    assert "hypothesis" in accepted and not rej2  # earlier messages still count for a field never refused


def test_step5_typed_fields_stay_retryable_in_the_same_turn():
    """A business unit refused as unknown can be retried at once with a valid unit the stakeholder named."""
    st = state_after(M1, M2, M3, M4, M5_SCOPE)
    _, rej1 = st.merge({"business_unit": "CRM"})
    assert "business_unit" in rej1
    accepted, rej2 = st.merge({"business_unit": "Customer"})
    assert "business_unit" in accepted and not rej2


def test_step5_a_window_for_one_field_closes_once_the_field_is_accepted():
    st = state_after(M1, M2, M3, M4)
    st.merge({"failure_definition": "Churn rate stays flat or increases after rollout"})  # refused, window opens
    st.add_stakeholder_message(REAL_FAILURE)
    accepted, _ = st.merge({"failure_definition": "churn has not dropped after two quarters"})
    assert "failure_definition" in accepted
    # the field is filled, so no window is left open for it
    assert "failure_definition" not in st.retry_windows


def test_step5_the_refusal_message_says_to_ask_not_to_reword():
    st = state_after(M1, M2, M3, M4)
    st.merge({"failure_definition": "If churn stays above 4 percent or rises after rolling out targeted offers"})
    _, rej = st.merge({"failure_definition": "if churn does not drop below 4 percent"})
    msg = rej["failure_definition"]
    assert "ask the stakeholder" in msg and "do not reword" in msg
