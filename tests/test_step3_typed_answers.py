"""Step 3, Chunk 3: a stored typed answer must match what the stakeholder said (must-have 4, typed part).

Free text was already checked against the stakeholder's words in Step 1. This extends the rule to
the typed fields: value figures, horizon, date, effort size, frequency and business unit.
A stored value the stakeholder never said is blocked. Plain wording ("a quarter of a million",
"every Monday", "medium") still counts.
"""
import pytest

from agent_a.intake import IntakeState
from agent_a.settings import load_settings
from agent_a.typed_check import typed_problem

S = load_settings()


def state_with(said: str) -> IntakeState:
    st = IntakeState(S)
    st.add_stakeholder_message(said)
    return st


def submit(said: str, **fields):
    st = state_with(said)
    accepted, rejected = st.merge(fields)
    return st, accepted, rejected


# ---- value figures ---------------------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "My estimate per year is 100000 in a low case, 250000 in a base case and 400000 in a high case.",
    "Maybe 100k a year at worst, 250k normally and 400k at best.",
    "100,000 low, 250,000 base, 400,000 high",
    "Maybe 100k a year if it goes badly, a quarter of a million in a normal year, and 400k at best.",
])
def test_value_figures_the_stakeholder_said_are_accepted(said):
    _, accepted, rejected = submit(said, value_assumptions={"low": 100000, "base": 250000, "high": 400000})
    assert accepted == ["value_assumptions"] and not rejected


def test_a_value_figure_the_stakeholder_never_said_is_blocked():
    st, accepted, rejected = submit("I think 100000 low and 250000 base, and a bit more at best.",
                                    value_assumptions={"low": 100000, "base": 250000, "high": 900000})
    assert accepted == [] and "900000" in rejected["value_assumptions"]
    assert st.record.value_assumptions is None and st.grounding_rejections == 1


def test_half_a_million_and_n_million_are_understood():
    _, accepted, _ = submit("Low is 200k, base half a million, high 2 million.",
                            value_assumptions={"low": 200000, "base": 500000, "high": 2000000})
    assert accepted == ["value_assumptions"]


# ---- horizon ---------------------------------------------------------------------------------
@pytest.mark.parametrize("said, value, ok", [
    ("Count the value over 3 years.", 3, True),
    ("Look at three years.", 3, True),
    ("Just the first year please.", 1, True),
    ("Count the value over 2 years.", 3, False),
])
def test_horizon_must_match(said, value, ok):
    _, accepted, rejected = submit(said, value_horizon_years=value)
    assert (accepted == ["value_horizon_years"]) is ok and (not ok) == bool(rejected)


# ---- date ------------------------------------------------------------------------------------
@pytest.mark.parametrize("said, value, ok", [
    ("We need it by 30 June 2027.", "2027-06-30", True),
    ("We need it by the end of June 2027.", "2027-06-30", True),
    ("By 2027-06-30 please.", "2027-06-30", True),
    ("We need it by 30 June 2027.", "2027-09-30", False),
    ("We need it soon.", "2027-06-30", False),
])
def test_date_must_match(said, value, ok):
    _, accepted, _ = submit(said, needed_by=value)
    assert (accepted == ["needed_by"]) is ok


# ---- size, frequency, business unit ----------------------------------------------------------
@pytest.mark.parametrize("said, value, ok", [
    ("The effort is medium.", "M", True),
    ("Probably a medium piece of work, not small and not huge.", "M", True),
    ("It is large, not medium.", "L", True),
    ("Size M.", "M", True),
    ("The effort is medium.", "L", False),
    ("It is a small thing.", "L", False),
])
def test_effort_size_must_match(said, value, ok):
    _, accepted, _ = submit(said, effort_size=value)
    assert (accepted == ["effort_size"]) is ok


@pytest.mark.parametrize("said, value, ok", [
    ("The decision is made weekly.", "weekly", True),
    ("The team decides every Monday.", "weekly", True),
    ("We decide each day.", "daily", True),
    ("Once a month.", "monthly", True),
    ("Every quarter.", "quarterly", True),
    ("The decision is made weekly.", "daily", False),
    ("Whenever it comes up.", "weekly", False),
])
def test_frequency_must_match(said, value, ok):
    _, accepted, _ = submit(said, decision_frequency=value)
    assert (accepted == ["decision_frequency"]) is ok


@pytest.mark.parametrize("said, value, ok", [
    ("The Customer business unit is asking.", "Customer", True),
    ("I sit in the customer team.", "Customer", True),
    ("The Customer business unit is asking.", "Operations", False),
])
def test_business_unit_must_be_named_by_the_stakeholder(said, value, ok):
    st, accepted, _ = submit(said, business_unit=value)
    assert (accepted == ["business_unit"]) is ok
    if ok:
        assert st.record.pod == "Customer Pod"


# ---- the pure function ------------------------------------------------------------------------
def test_typed_problem_returns_none_when_the_field_has_no_rule():
    assert typed_problem("uses_pii", True, "anything") is None      # a yes or no cannot be matched to words
    assert typed_problem("effort_size", "M", "it is medium") is None
    assert typed_problem("effort_size", "L", "it is medium") is not None
