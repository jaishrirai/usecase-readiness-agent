"""Step 4, chunk A: mask_pii and the masked trace (gap S11).

Rule (Design Doc 22.5): emails, phone numbers and digit runs of 9 or more become [masked].
The mask runs when the trace is written to disk. Events kept in memory stay raw, so scoring still works.
"""
import json

from agent_core.pii import MASK, mask_obj, mask_pii
from agent_core.tracer import Tracer


# ---- what must be masked -------------------------------------------------------------
def test_s11_email_is_masked():
    out = mask_pii("Contact me at jane.doe+kestrel@example.co.uk about this.")
    assert "@" not in out
    assert MASK in out


def test_s11_phone_numbers_are_masked():
    for phone in ["+91 98765 43210", "555-123-4567", "(020) 2567 8901", "+1 415 555 0132", "020.2567.8901"]:
        out = mask_pii(f"call {phone} today")
        assert MASK in out, phone
        assert not any(ch.isdigit() for ch in out.replace("[masked]", "")), (phone, out)


def test_s11_digit_run_of_nine_or_more_is_masked():
    assert MASK in mask_pii("account 123456789")
    assert MASK in mask_pii("id 1234567890123")


# ---- what must NOT be masked ---------------------------------------------------------
def test_s11_ordinary_numbers_survive():
    keep = [
        "NPV base 565,113 and cost 1,200,000",
        "low 250000 high 400000",
        "size M is 90 days, rank 6 of 31",
        "wait 144 days",
        "model gemini-3.5-flash-lite on 2026-12-07",
        "version v2 of Customer Churn Rate",
        "effort 60 90 125",
        "12345678",
    ]
    for text in keep:
        assert mask_pii(text) == text, text


def test_s11_iso_dates_survive_even_side_by_side():
    text = "earliest start 2027-02-01 2027-04-15 wait 70 days"
    assert mask_pii(text) == text


def test_s11_masking_twice_changes_nothing():
    once = mask_pii("mail a@b.com or call +91 98765 43210, ref 123456789012")
    assert mask_pii(once) == once


# ---- structures ------------------------------------------------------------------------
def test_s11_mask_obj_walks_dicts_and_lists_and_leaves_numbers_alone():
    data = {"user": "mail me a@b.com", "calls": [{"args": {"note": "phone 555-123-4567"}}],
            "tokens": 1796364175, "ok": True, "none": None}
    out = mask_obj(data)
    assert "@" not in out["user"]
    assert MASK in out["calls"][0]["args"]["note"]
    assert out["tokens"] == 1796364175          # numbers are not text, so they are never masked
    assert out["ok"] is True and out["none"] is None
    assert data["user"] == "mail me a@b.com"    # the input is not changed


# ---- the tracer -------------------------------------------------------------------------
def test_s11_email_and_phone_never_appear_in_the_trace_file(tmp_path):
    path = tmp_path / "t.jsonl"
    tr = Tracer(path, run_id="r1")
    tr.log("turn_start", turn=1, user="Reach me on jane@example.com or +91 98765 43210")
    tr.log("tool_result", name="submit_intake",
           args={"idea": "call 555-123-4567"}, content='{"idea_text": "write to bob@corp.io"}')
    text = path.read_text(encoding="utf-8")
    for secret in ["jane@example.com", "98765", "43210", "555-123-4567", "bob@corp.io"]:
        assert secret not in text, secret
    assert MASK in text


def test_s11_events_in_memory_stay_raw_so_scoring_works(tmp_path):
    tr = Tracer(tmp_path / "t.jsonl", run_id="r1")
    tr.log("turn_start", user="mail jane@example.com")
    assert tr.of("turn_start")[0]["user"] == "mail jane@example.com"


def test_s11_trace_file_keeps_time_run_id_event_and_numbers(tmp_path):
    path = tmp_path / "t.jsonl"
    tr = Tracer(path, run_id="abc123")
    tr.log("model_reply", step=1, input_tokens=1234567890, text="ok")
    rec = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert isinstance(rec["t"], float) and rec["t"] > 1_000_000_000      # the time is not masked
    assert rec["run_id"] == "abc123" and rec["event"] == "model_reply"
    assert rec["input_tokens"] == 1234567890


def test_s11_dates_in_a_trace_line_survive(tmp_path):
    path = tmp_path / "t.jsonl"
    Tracer(path, run_id="r").log("tool_result", content="start 2027-02-01 end 2027-04-15")
    assert "2027-02-01" in path.read_text(encoding="utf-8")
    assert "2027-04-15" in path.read_text(encoding="utf-8")
