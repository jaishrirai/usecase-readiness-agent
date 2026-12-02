"""Step 3 task 0: owner question wordings the stakeholder missed in the 20 Nov batch (3.5 model)."""
import pytest

from evals.stakeholder import asked_fields

# Real agent texts from the 20 Nov traces (runs 2/09, 3/01, 3/08). The stakeholder answered "Sorry".
OWNER_TEXTS = [
    "Who is the person or role that will make the decision using this?",
    "To complete this first step, I just need to know who (which role or person) makes the decision "
    "to take action on app user churn based on this.",
    "Who is the specific person or role that makes the decision on which app users get a retention offer?",
    "Who is the person or role that makes that decision?",
    "I just need to know who is the person or role that makes that decision.",
]

# Questions about WHICH decision, not WHO decides. They must not be taken for the owner question.
NOT_OWNER_TEXTS = [
    "What decision will this help you make?",
    "Which decision will you make with this model?",
    "What decision does this idea support?",
]


@pytest.mark.parametrize("text", OWNER_TEXTS)
def test_owner_question_is_recognised(text):
    assert "decision_owner" in asked_fields(text)


@pytest.mark.parametrize("text", NOT_OWNER_TEXTS)
def test_a_question_about_which_decision_is_not_the_owner_question(text):
    assert "decision_owner" not in asked_fields(text)
    assert "decision_supported" in asked_fields(text)
