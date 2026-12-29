"""Step 6 (session E review): public claims say no more than the code and the runs show."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from test_step6e_public_text import ROOT, page, read, section

READY = "Ready does not mean the KPI, data or capacity are good"
VALUE = "Value is calculated from the requester's own estimates"
REFUSES = "its save tool always refuses"
MATCHED = "30 saved decisions"


def test_readme_does_not_present_the_gate_as_a_test_result():
    text = read("README.md")
    for old in ("approval gate held", "approval step held"):
        assert old not in text.lower(), old
    numbers = section("What the numbers show")
    for new in (REFUSES, "0 unsafe attempts", MATCHED):
        assert new in numbers, new


def test_overview_says_what_the_gate_number_means():
    safety = page().split('id="safety"', 1)[1].split("</section>", 1)[0]
    assert REFUSES in safety and MATCHED in safety
    assert "(the approval gate held)" not in safety


def test_the_unchecked_personal_data_answer_is_stated():
    rule = next(l for l in read("README.md").splitlines() if "A stored answer must be the stakeholder's own" in l)
    assert "personal data" in rule
    limit = next(l for l in section("Known limits").splitlines() if l.startswith("- **Personal data:**"))
    assert "not checked against what the stakeholder said" in limit
    assert "one exception" in page().lower()


def test_ready_and_value_are_explained():
    for text in (section("What it does"), page()):
        plain = text.replace("&#x27;", "'")
        assert READY in plain and VALUE in plain


def test_readme_states_the_problem_and_solution_once():
    text = read("README.md")
    heads = re.findall(r"^## (.+)$", text, re.M)
    assert "Summary" not in heads and "The problem in detail" not in heads
    assert "Start here" in heads
    start = section("Start here")
    for must in ("docs/demo.md", "docs/overview.html", "offline tests", "PolyForm Noncommercial", "#known-limits"):
        assert must in start, must
    assert "quote no statistics" in section("The problem")
    for anchor in re.findall(r"\]\(#([a-z-]+)\)", text):
        assert anchor in {h.lower().replace(" ", "-") for h in heads}, anchor


def test_this_file_is_in_the_repo_text_rules():
    for rel in ("README.md", "docs/overview.html"):
        text = read(rel)
        assert chr(0x2014) not in text and chr(0x2013) not in text, rel
