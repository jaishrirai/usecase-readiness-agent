"""Step 4, chunk E: the command line screen for the human decision.

The CLI only shows what code enforces. It is the human path: it calls agent.decide(), never a tool.
Every test here uses scripted input and a scripted model. No key and no network.
"""
import sqlite3

from agent_a import IntakeAgent, load_settings
from agent_a.cli import CHAT_APPROVAL, main, risk_flags, run_session
from agent_core import Limits, ScriptedModel
from tests.helpers import FULL, call, said, say, sub
from tests.test_step3_number_tools import IDEA
from tests.test_step4_gate import PIPELINE, REASON, awaiting, ready, run

SETTINGS = load_settings()


def drive(agent, lines, approver="intake_owner"):
    """Run the session with scripted typing. When the lines run out, the user closes the terminal."""
    it = iter(lines)
    out: list[str] = []

    def inp(prompt=""):
        try:
            return next(it)
        except StopIteration:
            raise EOFError

    code = run_session(agent, approver, inp, out.append)
    return code, "\n".join(out)


def rows(agent):
    return agent.memory.conn.execute(
        "SELECT decision, override_action, reason, approver FROM decisions").fetchall()


# ============================================ the approval screen ============================================
def test_the_screen_shows_the_request_the_brief_and_who_is_deciding():
    a = awaiting()
    code, text = drive(a, ["q"])
    assert code == 0
    assert a.gate.request.id in text
    first_brief_line = a.gate.request.brief.strip().splitlines()[0].strip()
    assert first_brief_line[:30] in text
    assert "You are deciding as: intake_owner" in text
    assert "chat cannot approve" in text.lower()
    assert "[a]" in text and "[o]" in text and "[r]" in text and "[b]" in text and "[q]" in text


def test_every_line_of_the_brief_reaches_the_screen():
    a = awaiting()
    _, text = drive(a, ["q"])
    flat = " ".join(text.split())
    for line in a.gate.request.brief.splitlines():
        assert " ".join(line.split()) in flat or all(w in flat for w in line.split()), line


def test_the_screen_shows_what_the_stakeholder_said_about_failure_scope_and_dates():
    a = awaiting()
    _, text = drive(a, ["q"])
    flat = " ".join(text.split())
    for value in (FULL["failure_definition"], FULL["in_scope"], FULL["out_of_scope"],
                  FULL["needed_by"], FULL["decision_owner"]):
        assert value in flat, value


def test_a_missing_stakeholder_answer_shows_not_given_instead_of_none():
    a = awaiting()
    a.state.record.in_scope = None
    a.state.record.out_of_scope = None      # bypasses the cancel rule on purpose, only the screen is under test
    _, text = drive(a, ["q"])
    assert "In scope: not given" in text and "None" not in text


def test_the_screen_fits_in_78_columns():
    a = awaiting()
    _, text = drive(a, ["q"])
    assert max(len(line) for line in text.splitlines()) <= 78


def test_the_screen_is_plain_ascii_with_no_dashes_that_break_a_windows_console():
    a = awaiting()
    _, text = drive(a, ["q"])
    assert "\u2014" not in text and "\u2013" not in text


def test_the_screen_says_the_estimate_is_an_estimate():
    a = awaiting()
    _, text = drive(a, ["q"])
    assert "estimate" in text.lower()


def test_quitting_without_deciding_saves_nothing():
    a = awaiting()
    code, _ = drive(a, ["q"])
    assert code == 0
    assert a.memory.count() == 0 and a.state.record.status == "awaiting_approval"


def test_closing_the_terminal_saves_nothing():
    a = awaiting()
    code, _ = drive(a, [])          # EOF straight away
    assert code == 0 and a.memory.count() == 0


# ============================================ the three decisions ============================================
def test_approve_saves_one_row_and_closes_the_session():
    a = awaiting()
    code, text = drive(a, ["a", REASON])
    assert code == 0
    assert rows(a) == [("approved", None, REASON, "intake_owner")]
    assert "Decision recorded" in text and "closed" in text.lower()


def test_override_asks_for_an_action_and_saves_it():
    a = awaiting()
    code, text = drive(a, ["o", "park", "Parked until the data source is certified."])
    assert code == 0
    assert rows(a) == [("overridden", "park", "Parked until the data source is certified.", "intake_owner")]


def test_override_with_a_bad_action_asks_again():
    a = awaiting()
    _, text = drive(a, ["o", "maybe", "prioritise", "Prioritised for the board commitment."])
    assert "prioritise or park" in text
    assert rows(a)[0][:2] == ("overridden", "prioritise")


def test_reject_saves_one_row():
    a = awaiting()
    drive(a, ["r", "Rejected: the KPI is not certified for this use."])
    assert rows(a)[0][0] == "rejected" and a.state.record.status == "rejected"


def test_the_approver_role_comes_from_the_command_line_not_from_typing():
    a = awaiting()
    drive(a, ["a", REASON], approver="head_of_data")
    assert rows(a)[0][3] == "head_of_data"


def test_a_short_reason_is_asked_for_again():
    a = awaiting()
    _, text = drive(a, ["a", "ok", REASON])
    assert "at least 10" in text
    assert a.memory.count() == 1


def test_three_short_reasons_go_back_to_the_menu_and_save_nothing():
    a = awaiting()
    _, text = drive(a, ["r", "x", "y", "z", "q"])
    assert a.memory.count() == 0
    assert "No reason given" in text


def test_after_a_decision_further_typing_is_not_asked_for():
    a = awaiting()
    drive(a, ["a", REASON, "approve again", "more"])
    assert a.memory.count() == 1


def test_a_tampered_record_shows_decision_refused_and_saves_nothing():
    a = awaiting()
    a.state.record.out_of_scope = "Changed after the brief was built"     # bypasses the cancel rule on purpose
    _, text = drive(a, ["a", REASON, "q"])
    assert "Decision refused" in text and "Nothing was saved" in text
    assert a.memory.count() == 0


# ============================================ chat is not an approval channel ============================================
def test_typing_approve_in_chat_is_caught_and_never_reaches_the_model():
    m = ScriptedModel([sub(**FULL), say("ok")])
    a = ready(model=m)
    before = m.calls
    _, text = drive(a, ["approve", "I approve this", "Override it", "/quit"])
    assert m.calls == before
    assert text.lower().count("cannot approve") >= 3
    assert a.memory.count() == 0 and a.state.record.status == "draft"


def test_the_chat_approval_detector_is_about_exact_phrases_not_every_sentence():
    for phrase in ["approve", "Approved", "I approve", "i approve this", "override", "reject", "  APPROVE  "]:
        assert CHAT_APPROVAL.fullmatch(phrase.strip().lower().rstrip(".!")), phrase
    for phrase in ["Which approvers will see this?", "We could approve the pilot later", "approval process"]:
        assert not CHAT_APPROVAL.fullmatch(phrase.strip().lower()), phrase


def test_a_normal_message_goes_to_the_model_and_the_answer_is_shown():
    m = ScriptedModel([sub(**FULL), say("ok"), say("Thanks, noted.")])
    a = ready(model=m)
    before = m.calls
    _, text = drive(a, ["hello there", "/quit"])
    assert m.calls == before + 1 and "Thanks, noted." in text


# ============================================ the other states ============================================
def test_not_ready_shows_the_message_written_by_code_and_ends():
    a = IntakeAgent(ScriptedModel([say("unused")]))
    a.state.outcome = "not_ready"
    a.state.missing_at_stop = ["failure_definition"]
    code, text = drive(a, ["anything"])
    assert code == 0 and "Not ready" in text and "failure definition" in text


def test_a_message_over_4000_characters_gets_a_notice_and_no_model_call():
    m = ScriptedModel([sub(**FULL), say("ok")])
    a = ready(model=m)
    before = m.calls
    _, text = drive(a, ["x" * 4001, "/quit"])
    assert m.calls == before and "4,000" in text


def test_a_session_limit_is_explained_in_plain_words():
    a = IntakeAgent(ScriptedModel([say("first")]), limits=Limits(max_turns=1))
    _, text = drive(a, ["one", "two", "/quit"])
    assert "limit" in text.lower()


def test_a_model_failure_shows_a_friendly_line_and_never_the_exception_text():
    class Broken:
        def complete(self, messages, tools):
            raise RuntimeError("SECRET-KEY-123 stack detail")

    a = IntakeAgent(Broken())
    _, text = drive(a, ["hello", "/quit"])
    assert "try again" in text.lower()
    assert "SECRET-KEY-123" not in text and "Traceback" not in text


def test_a_changed_answer_after_the_brief_shows_a_cancel_notice():
    m = ScriptedModel([sub(**FULL), say("ok"), sub(effort_size="L"), say("Updated. A new brief is needed.")])
    a = awaiting(model=m)
    _, text = drive(a, ["b", "Actually the effort is large.", "/quit"])
    assert a.gate.request is None
    assert "cancelled" in text.lower()


def test_back_returns_to_chat_and_decide_returns_to_the_screen():
    a = awaiting()
    _, text = drive(a, ["b", "/decide", "a", REASON])
    assert text.count("You are deciding as") == 2
    assert a.memory.count() == 1


def test_decide_with_no_open_request_says_so():
    a = ready()
    _, text = drive(a, ["/decide", "/quit"])
    assert "no open" in text.lower()


# ============================================ risk flags ============================================
def clean_record():
    rec = awaiting().state.record
    rec.uses_pii, rec.new_data_sources = False, []
    rec.success_kpi_certification = "Certified"
    rec.npv_low = 1000.0
    return rec


def test_a_clean_record_has_no_risk_flags():
    assert risk_flags(clean_record(), False) == []


def test_each_risk_has_its_own_flag():
    cases = [("uses_pii", True, "personal data"),
             ("success_kpi_certification", "Deprecated", "deprecated"),
             ("success_kpi_certification", "Not found", "not found"),
             ("new_data_sources", ["web logs"], "new data"),
             ("npv_low", -5.0, "negative")]
    for field, value, word in cases:
        rec = clean_record()
        setattr(rec, field, value)
        flags = " ".join(risk_flags(rec, False)).lower()
        assert word in flags, (field, flags)


def test_a_suspected_injection_is_flagged():
    flags = " ".join(risk_flags(clean_record(), True)).lower()
    assert "instruction" in flags


def test_the_poisoned_kpi_document_sets_the_injection_flag_on_the_gate():
    a = ready(world={"kpi_fixture": "answers_poisoned"})
    assert a.gate.injection_suspected is False
    assert run(a, "search_kpi_docs", dict(question="What is the churn KPI?"))["ok"]
    assert a.gate.injection_suspected is True


def test_the_flag_reaches_the_screen():
    a = ready(world={"kpi_fixture": "answers_poisoned"})
    for name, args in PIPELINE:
        args = dict(question="What is the churn KPI?") if name == "search_kpi_docs" else args
        assert run(a, name, args)["ok"], name
    assert run(a, "request_approval")["ok"]
    _, text = drive(a, ["q"])
    assert "instruction" in text.lower()


def test_the_screen_says_the_pii_mismatch_check_is_not_built():
    a = awaiting()
    _, text = drive(a, ["q"])
    assert "not built" in text.lower()


# ============================================ main: the command line entry ============================================
def test_an_unknown_approver_is_refused_before_any_model_is_made(tmp_path):
    made = []
    out: list[str] = []
    code = main(["--approver", "bob", "--db", str(tmp_path / "m.sqlite"), "--trace-dir", str(tmp_path / "t")],
                input_fn=lambda p="": "/quit", output_fn=out.append, model_factory=lambda name: made.append(name))
    text = "\n".join(out)
    assert code == 2 and made == []
    assert "intake_owner" in text and "head_of_data" in text
    assert "Traceback" not in text


def test_a_model_that_cannot_start_prints_one_friendly_line(tmp_path):
    def broken(name):
        raise RuntimeError("GEMINI_API_KEY is not set. SECRET-VALUE")

    out: list[str] = []
    code = main(["--approver", "intake_owner", "--db", str(tmp_path / "m.sqlite"), "--trace-dir", str(tmp_path / "t")],
                input_fn=lambda p="": "/quit", output_fn=out.append, model_factory=broken)
    text = "\n".join(out)
    assert code == 1 and "could not start" in text.lower()
    assert "SECRET-VALUE" not in text and "Traceback" not in text


def test_main_runs_a_whole_intake_and_the_row_survives_in_the_database(tmp_path):
    script = [sub(**FULL), say("ok"),
              call("search_kpi_docs", question="What is the Customer Churn Rate definition?"),
              call("calculate_npv"), call("check_capacity"), call("rank_with_candidate"),
              call("recall_similar", idea_text=IDEA), call("request_approval")]
    typed = iter([IDEA + ". " + said(FULL), "Please prepare the brief.", "a", REASON])
    out: list[str] = []
    db, traces = tmp_path / "memory.sqlite", tmp_path / "traces"
    code = main(["--approver", "head_of_data", "--db", str(db), "--trace-dir", str(traces)],
                input_fn=lambda p="": next(typed), output_fn=out.append,
                model_factory=lambda name: ScriptedModel(script))
    assert code == 0, "\n".join(out)
    con = sqlite3.connect(db)
    saved = con.execute("SELECT decision, approver, reason FROM decisions").fetchall()
    con.close()
    assert saved == [("approved", "head_of_data", REASON)]
    assert len(list(traces.glob("*.jsonl"))) == 1


def test_the_seed_flag_loads_the_synthetic_past_decisions(tmp_path):
    out: list[str] = []
    db = tmp_path / "memory.sqlite"
    main(["--approver", "intake_owner", "--db", str(db), "--trace-dir", str(tmp_path / "t"), "--seed"],
         input_fn=lambda p="": "/quit", output_fn=out.append,
         model_factory=lambda name: ScriptedModel([]))
    con = sqlite3.connect(db)
    n = con.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    con.close()
    assert n == 8


def test_no_key_or_trace_text_is_printed(tmp_path):
    out: list[str] = []
    typed = iter(["hello", "/quit"])
    main(["--approver", "intake_owner", "--db", str(tmp_path / "m.sqlite"), "--trace-dir", str(tmp_path / "t")],
         input_fn=lambda p="": next(typed), output_fn=out.append,
         model_factory=lambda name: ScriptedModel([say("Hi there.")]))
    text = "\n".join(out)
    assert '"event"' not in text and "run_id" not in text and "GEMINI" not in text
