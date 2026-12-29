"""Step 6 (session E): the public text says who built it, uses one name, and states true counts."""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "Use Case Readiness Agent"
CREDIT = ("I set the problem, scope and rules and made the design decisions. Claude (Anthropic), my coding "
          "assistant, wrote code, tests and documents inside those rules. I ran the evals and reviewed the results.")
CHECK = "evals/results/gemini-3.5-flash-lite_2026-12-11_step6_check.md"


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def page():
    spec = importlib.util.spec_from_file_location("build_overview_6e", ROOT / "scripts" / "build_overview.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.build_html(ROOT)


def section(title):
    return read("README.md").split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_readme_opens_with_the_new_first_screen():
    text = read("README.md")
    assert text.startswith(f"# {NAME} (Agent A)\n")
    order = ["## In short", "## The problem", "## What it does", "## What the numbers show",
             "## What this does not prove", "## How it was built", "## Start here"]
    places = [text.index(f"\n{h}\n") for h in order]
    assert places == sorted(places)


def test_readme_and_footer_carry_the_same_credit():
    assert CREDIT in section("How it was built")
    footer = page().split("<footer>", 1)[1]
    assert CREDIT in footer and "Built by Jaishri Rai" not in footer


def test_one_display_name_everywhere():
    html = page()
    assert f"<h1>{NAME}</h1>" in html and f"<title>{NAME}" in html
    for rel in ("README.md", "docs/demo.md", "docs/running_in_a_company.md", "docs/overview.html"):
        assert NAME in read(rel), rel
        assert "Use Case Intake" not in read(rel), rel


def test_readme_test_count_is_the_real_count():
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"], cwd=ROOT,
                         capture_output=True, text=True).stdout
    real = re.search(r"(\d+) tests collected", out).group(1)
    assert re.findall(r"(\d+) offline tests", read("README.md")) == [real, real]


def test_haiku_row_does_not_contradict_the_real_faults():
    row = next(l for l in read("README.md").splitlines() if l.startswith("| Cross-check"))
    assert "all 34 failures are scorer flags" not in row
    assert "2 real faults" in row


def test_known_limits_state_the_narrow_coverage():
    bases = {m for p in (ROOT / "scenarios").glob("*.yaml")
             for m in re.findall(r"^base: *(\S+)", p.read_text(encoding="utf-8"), re.M)}
    entries = json.loads(read("fixtures/kpi/answers.json"))
    limits = section("Known limits")
    assert f"{len(bases)} base ideas" in limits and f"{len(entries)} recorded KPI entries" in limits


def test_docs_row_lists_everything_in_docs():
    row = next(l for l in read("README.md").splitlines() if l.startswith("| `docs/`"))
    for p in (ROOT / "docs").iterdir():
        assert p.name + ("/" if p.is_dir() else "") in row, p.name


def test_check_file_notes_the_new_hash():
    assert re.search(r"`3acce9c` is now `90b3375`", read(CHECK))


def test_readme_says_which_commit_each_table_describes():
    text = read("README.md")
    assert "**The tables describe the agent at commit 2cc20f8.**" not in text
    assert text.count("9 Dec tables describe the agent at commit 2cc20f8") == 2


def test_readme_leads_with_the_demo_and_warns_about_the_html_file():
    text = read("README.md")
    assert text.index("docs/demo.md") < text.index("docs/overview.html")
    line = next(l for l in text.splitlines() if l.startswith("- **One page overview:**"))
    assert "open it in a browser" in line


def test_new_public_text_has_no_dashes_or_banned_word():
    for rel in ("README.md", "docs/demo.md", "docs/running_in_a_company.md", "docs/overview.html", CHECK):
        text = read(rel)
        assert chr(0x2014) not in text and chr(0x2013) not in text, rel
        assert "prod" + "uction" not in text.lower(), rel
