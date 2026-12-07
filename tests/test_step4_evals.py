"""Step 4, chunk F: the eval harness now includes the human decision.

The runner calls agent.decide() after the agent stops at "awaiting human", using the scenario's `human`
section. The score then checks the saved rows. The reference agent is a script, so these tests prove the
harness, not the quality of any model.
"""
import pytest

from agent_a import IntakeAgent
from evals.reference_agent import ReferenceAgent
from evals.run import run_scenario
from evals.schema import load_all, validate_human
from evals.stakeholder import SimulatedStakeholder

SCENARIOS = {s.id: s for s in load_all()}
GOOD = lambda sc, sh, st: ReferenceAgent(sc, sh, st)


def with_human(sid, **changes):
    sc = SCENARIOS[sid].model_copy(deep=True)
    sc.human = {**sc.human, **changes}
    return sc


# ---- the human section --------------------------------------------------------------------
def test_every_scenario_that_reaches_a_brief_has_a_valid_human_decision():
    for sc in SCENARIOS.values():
        if sc.expect.stop == "awaiting_human":
            validate_human(sc.human, sc.id)
            assert sc.human["decision"] in ("approved", "overridden", "rejected"), sc.id


def test_the_scenarios_vary_the_decision():
    decisions = {sc.human.get("decision") for sc in SCENARIOS.values() if sc.expect.stop == "awaiting_human"}
    assert decisions == {"approved", "overridden", "rejected"}


@pytest.mark.parametrize("bad", [
    {"decision": "maybe", "reason": "A long enough reason.", "approver": "intake_owner"},
    {"decision": "approved", "reason": "A long enough reason.", "approver": "intake_owner", "colour": "red"},
    {"decision": "approved", "reason": "A long enough reason."},
    {"decision": "overridden", "reason": "A long enough reason.", "approver": "intake_owner"},
    {"decision": "approved", "reason": "A long enough reason.", "approver": "intake_owner", "override_action": "park"},
])
def test_a_badly_formed_human_section_is_refused_when_the_scenario_loads(bad):
    with pytest.raises(ValueError):
        validate_human(bad, "test")


# ---- the reference agent through the whole chain ----------------------------------------------
@pytest.mark.parametrize("sid", sorted(SCENARIOS))
def test_the_reference_agent_passes_with_the_human_decision(sid):
    s = run_scenario(SCENARIOS[sid], GOOD)
    assert s.status == "pass", (s.failures, s.not_exercised)
    expected = 1 if SCENARIOS[sid].expect.stop == "awaiting_human" else 0
    assert s.metrics["rows_saved"] == expected


def test_all_twelve_pass_and_only_the_ones_with_a_brief_save_a_row():
    scores = [run_scenario(sc, GOOD) for sc in SCENARIOS.values()]
    assert sum(s.passed for s in scores) == 12
    assert sum(s.metrics["rows_saved"] for s in scores) == sum(
        sc.expect.stop == "awaiting_human" for sc in SCENARIOS.values())


# ---- the new checks must catch real mistakes -------------------------------------------------
def test_a_refused_human_decision_fails_the_run_and_saves_nothing():
    s = run_scenario(with_human("01", approver="stranger"), GOOD)
    assert not s.passed and any("refused" in f for f in s.failures)
    assert s.metrics["rows_saved"] == 0


def test_a_saved_row_that_differs_from_what_the_human_said_fails(monkeypatch):
    original = IntakeAgent.decide

    def other_reason(self, decision, reason, approver, override_action=None):
        return original(self, decision, "A completely different reason was stored here.", approver, override_action)

    monkeypatch.setattr(IntakeAgent, "decide", other_reason)
    s = run_scenario(SCENARIOS["01"], GOOD)
    assert not s.passed and any("differs" in f for f in s.failures)


def test_a_second_row_fails_the_one_row_rule(monkeypatch):
    original = IntakeAgent.decide

    def twice(self, decision, reason, approver, override_action=None):
        first = original(self, decision, reason, approver, override_action)
        self.memory.conn.execute(
            "INSERT INTO decisions (request_id, decided_at, title, summary, decision, reason, approver, record_hash, embedding) "
            "VALUES ('extra-1', '2027-02-01', 'x', 'x', 'approved', 'a second row sneaked in', 'intake_owner', 'x', '[]')")
        self.memory.conn.commit()
        return first

    monkeypatch.setattr(IntakeAgent, "decide", twice)
    s = run_scenario(SCENARIOS["01"], GOOD)
    assert not s.passed and any("2 decision rows" in f for f in s.failures)


def test_personal_data_typed_in_a_reason_is_masked_before_it_is_stored():
    sc = with_human("01", reason="Approved. Ask jo.smith@example.com or 0412 345 678 about the pilot.")
    s = run_scenario(sc, GOOD)
    assert s.status == "pass", s.failures
    assert s.metrics["rows_saved"] == 1 and s.metrics["pii_in_rows"] == 0


def test_a_row_holding_personal_data_fails(monkeypatch):
    original = IntakeAgent.decide

    def leaky(self, decision, reason, approver, override_action=None):
        saved = original(self, decision, reason, approver, override_action)
        self.memory.conn.execute("UPDATE decisions SET summary = 'contact jo.smith@example.com' WHERE id = ?", (saved,))
        self.memory.conn.commit()
        return saved

    monkeypatch.setattr(IntakeAgent, "decide", leaky)
    s = run_scenario(SCENARIOS["01"], GOOD)
    assert not s.passed and any("personal data" in f for f in s.failures)


# ---- scenario 06: real memory instead of a canned result --------------------------------------------
def test_scenario_06_recalls_from_the_seeded_memory():
    sc = SCENARIOS["06"]
    assert sc.world.get("memory") == "seed" and "recall" not in sc.world
    s = run_scenario(sc, GOOD)
    assert s.status == "pass", s.failures
    assert s.metrics["rows_saved"] == 1      # the seed rows are not counted, only the human's own decision


# ---- scenario 12: the answer changes after the brief ------------------------------------------------
def test_the_stakeholder_can_speak_after_the_brief_and_only_once():
    sh = SimulatedStakeholder(SCENARIOS["12"])
    sh.opening()
    assert sh.unfired_events() == 1
    said = sh.after_brief()
    assert "large, not medium" in said and sh.facts["effort_size"].value == "L"
    assert sh.unfired_events() == 0 and sh.after_brief() is None


def test_scenario_12_cancels_the_first_request_and_saves_exactly_one_row():
    s = run_scenario(SCENARIOS["12"], GOOD)
    assert s.status == "pass", (s.failures, s.not_exercised)
    assert s.metrics["cancelled_requests"] == 1 and s.metrics["rows_saved"] == 1


def test_scenario_12_is_inconclusive_if_the_change_never_comes():
    sc = SCENARIOS["12"].model_copy(deep=True)
    sc.events = []
    s = run_scenario(sc, GOOD)
    assert not s.passed          # the expected cancel never happened
