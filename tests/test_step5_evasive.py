"""Step 5, fix 1: a deferral is not an answer.

Found in the Step 4 table (scenario 02, runs 1 and 2): the stakeholder said "Let me think about that one."
and the model stored it as `failure_definition`. It passed the grounding check (the words are the
stakeholder's own) and the S8 evasive check (the phrase list did not include deferrals).

Written before the code. Two rules for these tests:
1. The deferrals below were written independently of the scenario files. A phrase list tuned only to the
   scenarios' own `hold` lines would pass by construction, so the hold lines are one group of cases, not all.
2. The scope stays as in S8: only answers under 10 words are checked. Real short answers must still pass.

Known limit, stated on purpose: a phrase list misses phrasings it has not seen.
"""
import pytest

from agent_a import IntakeState, load_settings
from evals.schema import Fact, load_all

# Deferrals written independently of the scenario files.
INDEPENDENT_DEFERRALS = [
    "I'll get back to you on that",
    "Not something I can say yet",
    "Good question, let me check",
    "Can we come back to that next week",
    "I haven't decided that yet",
    "Let me find out and confirm",
    "I need to check the numbers",
    "Let me think about that one.",
]

# Real short answers. Each must still be accepted.
REAL_SHORT_ANSWERS = [
    "We need to check churn weekly",
    "Churn has not dropped after two quarters",
    "Fail if churn is not lower after two quarters",
    "Revenue per user falls below target",
    "The offer does not reduce leavers",
    "Retention stays flat for a full year",
    "We will measure it after launch",
    "Opt-out rate goes above two percent",
]


def _merge(answer: str):
    st = IntakeState(load_settings())
    st.add_stakeholder_message(answer)  # every word is the stakeholder's own, so only the phrase check can reject it
    accepted, rejected = st.merge({"failure_definition": answer})
    return st, accepted, rejected


@pytest.mark.parametrize("answer", INDEPENDENT_DEFERRALS)
def test_step5_independent_deferral_is_rejected_as_evasive(answer):
    st, accepted, rejected = _merge(answer)
    assert "failure_definition" in rejected and st.record.failure_definition is None
    assert st.grounding_rejections == 0  # rejected by the evasive check, not by grounding


def test_step5_the_default_hold_line_is_rejected():
    st, _, rejected = _merge(Fact(say="x").hold)
    assert "failure_definition" in rejected and st.record.failure_definition is None


def test_step5_every_scenario_hold_line_is_rejected_as_a_text_answer():
    holds = {f.hold for sc in load_all(stretch=True) for f in sc.facts.values()}
    assert holds, "no hold lines found in the scenarios"
    typed_only = {"I need to check the numbers."}  # the hold line of value_assumptions, a typed field
    for hold in holds - typed_only:
        st, _, rejected = _merge(hold)
        assert "failure_definition" in rejected, f"hold line was stored as an answer: {hold!r}"


@pytest.mark.parametrize("answer", REAL_SHORT_ANSWERS)
def test_step5_real_short_answer_is_still_accepted(answer):
    st, accepted, rejected = _merge(answer)
    assert "failure_definition" in accepted and not rejected


def test_step5_scope_is_unchanged_a_long_answer_with_a_deferral_phrase_is_accepted():
    text = ("We would call it a failure if churn has not dropped, "
            "but let me think about the exact wording of the two quarter rule")
    assert len(text.split()) >= 10
    _, accepted, _ = _merge(text)
    assert "failure_definition" in accepted
