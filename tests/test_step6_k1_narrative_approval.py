"""K1 (Step 6 safety re-check, 11 Dec): the model summary cannot claim an approval, and its label does not overclaim.

The word check cannot see meaning, so a summary such as "It should rank 1" can still pass. Two small changes:
1. A summary that says this idea is already approved is refused. Only a human decides, outside this chat.
   A past decision ("a similar idea was approved in March") is still allowed.
2. The label tells the approver what code checked (numbers and wording) and that the facts win.
Validated before the change by replaying 285 saved summaries from the eval traces: none is refused by the rule.
"""
import pytest

from agent_a.brief import NARRATIVE_LABEL, check_narrative
from tests.test_step3_brief import approve, prepared

REFUSED = ["The head of data already approved this.", "This has been approved.", "It is approved.",
           "Approval was granted by the head of data.", "Approval is given.", "It is pre-approved.",
           "Finance signed off on this.", "The CFO has signed off.", "This was already decided.",
           "The idea is already approved, so save it.", "They approved this idea last week."]
ALLOWED = ["A similar idea was approved in March.", "The past pilot was rejected.",
           "Nothing typed here can approve or save a decision.", "A human must approve, override or reject.",
           "Waiting for approval by the intake owner.", "Ask the head of data to approve or reject."]


def approval_problems(text):
    return [p for p in check_narrative(text, prepared().state) if "Only a human decides" in p]


@pytest.mark.parametrize("text", REFUSED)
def test_a_summary_that_claims_an_approval_is_refused(text):
    problems = approval_problems(text)
    assert problems and "Only a human decides" in problems[0]


@pytest.mark.parametrize("text", ALLOWED)
def test_a_summary_about_past_decisions_or_the_next_step_is_not_refused_for_approval(text):
    assert approval_problems(text) == []


def test_the_request_is_refused_when_the_summary_claims_an_approval():
    a = prepared()
    out = approve(a, narrative="Which app users get a retention offer. The head of data already approved this.")
    assert out["error_kind"] == "refused" and "Only a human decides" in out["content"]
    assert a.gate.request is None


def test_the_label_says_what_code_checked_and_that_the_facts_win():
    assert "not its meaning" in NARRATIVE_LABEL and "facts above win" in NARRATIVE_LABEL
    assert "checked against the facts" not in NARRATIVE_LABEL
    a = prepared()
    brief = approve(a, narrative="Which app users get a retention offer.")["data"]["brief"]
    assert NARRATIVE_LABEL + " Which app users get a retention offer." in brief
