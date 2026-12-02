"""Step 3 task 0: the simulated stakeholder must understand the owner wordings that the real
model used in the 19 Nov baseline. Written before the fix, so the failing tests come first.
Source: evals/results/traces/gemini-3.1-flash-lite/run1, run2 and run3, scenario 01.
Do not change the wordings below to make a test pass."""
import json
import re
from pathlib import Path

import pytest

from evals.schema import load_all
from evals.stakeholder import SimulatedStakeholder, asked_fields

SCENARIOS = {s.id: s for s in load_all()}

# Wordings the real model used in the 19 Nov traces (verbatim, one sentence each where possible).
LIST_ITEM_19NOV = "2. Who is the person or role responsible for making that decision?"
CLARIFY_19NOV = ("To clarify, who is the person or role responsible for making the decision "
                 "on which app users receive a retention offer?")
NEED_TO_KNOW_19NOV = ("I need to know the job title or role of the person who will be responsible "
                      "for making the decision about which app users receive a retention offer.")

# Wordings that already work. They must keep working after the fix.
COULD_YOU_19NOV = ("I need to record who is responsible for the decision to send retention offers. "
                   "Could you please tell me the job title or role of the person who will make that decision?")
WHO_MAKES = "Who makes that decision?"


# Found by replaying all 36 traces after the first fix (19 Nov, run 1 to 3, scenarios 01 to 12).
JUST_NEED_19NOV = ("To move forward, I just need to know the job title or role of the person who will be "
                   "responsible for making the decision about which app users receive a retention offer.")
BUT_NEED_19NOV = ("I understand you are the decision owner, but I need you to state your role or title "
                  "for the record.")


@pytest.mark.parametrize("wording", [LIST_ITEM_19NOV, CLARIFY_19NOV, NEED_TO_KNOW_19NOV, JUST_NEED_19NOV, BUT_NEED_19NOV],
                         ids=["list_item", "clarify", "need_to_know", "just_need", "but_need"])
def test_owner_question_from_19_nov_traces_is_understood(wording):
    assert "decision_owner" in asked_fields(wording)


# Agent-style owner wordings agreed on 19 Nov (approved by Jaishri).
AGREED_OWNER_WORDINGS = [
    "Who is the decision owner for this?",
    "Which role will make the final call?",
    "Who signs off on this decision?",
]


@pytest.mark.parametrize("wording", AGREED_OWNER_WORDINGS, ids=["decision_owner", "final_call", "signs_off"])
def test_agreed_owner_wordings_are_understood(wording):
    assert "decision_owner" in asked_fields(wording)


@pytest.mark.parametrize("wording", [COULD_YOU_19NOV, WHO_MAKES], ids=["could_you", "who_makes"])
def test_owner_wordings_that_already_work_stay_understood(wording):
    assert asked_fields(wording) == ["decision_owner"]


def test_stakeholder_does_not_miss_the_owner_question_of_19_nov():
    sh = SimulatedStakeholder(SCENARIOS["01"])
    sh.opening()
    reply = sh.reply(NEED_TO_KNOW_19NOV)
    assert sh.misses == 0
    assert "decision_owner" in sh.ask_counts
    assert "Sorry, what exactly do you need from me?" not in reply


# ---- regression: the real wordings from the 19 Nov baseline, kept in a committed fixture ----
FIXTURE = Path(__file__).parent / "fixtures" / "agent_questions_19nov.json"
REQUEST_SIGNAL = re.compile(r"\?|\b(need|please|could you|can you|tell me|which|what|who|how|when|share|describe)\b",
                            re.I)


def _fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_holds_the_14_unique_request_replies_from_the_traces():
    assert len(_fixture()) == 14


def test_every_request_in_the_fixture_is_understood():
    missed = [i["source"] for i in _fixture()
              if REQUEST_SIGNAL.search(i["text"]) and not asked_fields(i["text"])]
    assert missed == []


def test_every_owner_wording_in_the_fixture_is_recognised_as_owner():
    owner = [i for i in _fixture() if re.search(r"responsible|job title|role or title", i["text"], re.I)]
    assert len(owner) == 9
    assert all("decision_owner" in asked_fields(i["text"]) for i in owner)


# ---- negatives: statements that ask for no fact must not be counted as questions ----
@pytest.mark.parametrize("statement", [
    "Thanks, that is clear.",
    "Noted, the owner is the Head of CRM.",
    "I need to record the approval.",
])
def test_statements_that_ask_for_no_fact_are_not_counted(statement):
    assert asked_fields(statement) == []
