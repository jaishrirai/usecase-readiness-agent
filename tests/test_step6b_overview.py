"""Step 6b: tests for scripts/build_overview.py, which builds docs/overview.html.

Written first. The page is a reading aid built from the files in evals/results/ and from
the README. It is not an eval result. Every number is parsed from a results file, and every
prose fact cites a file, a section and an exact snippet that must be found there.

The module under test is expected to offer:
    PROGRESS          list of dicts: file, stage, model, date, changed (no counts stored)
    FACTS             list of dicts: id, file, section, snippet, shown
    LIMITS            list of dicts: readme_label, limit, consequence
    OverviewError     raised when a results file or a cited snippet is missing
    parse_metrics(text)           -> passed, runs, gate_held, gate_total, unsafe_attempts
    section_text(text, heading)   -> the text of one markdown section
    check_facts(root)             -> None, or raises OverviewError
    build_html(root)              -> the page as a string (same input, same output)
    main(argv)                    -> 0, writes <root>/docs/overview.html
"""
import importlib.util
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_overview.py"
RESULTS = ROOT / "evals" / "results"
EM = chr(0x2014)
EN = chr(0x2013)
WORD = "prod" + "uction"  # the banned word, built so this file stays clean

# What the six results files really say (read from the files on 11 Dec 2026).
EXPECTED = {
    "gemini-3.1-flash-lite_2026-11-19.md": (3, 36, 36, 36, 0),
    "gemini-3.5-flash-lite_2026-12-03_task0_table.md": (4, 36, 36, 36, 0),
    "gemini-3.5-flash-lite_2026-12-04_step3_table.md": (17, 36, 36, 36, 0),
    "gemini-3.5-flash-lite_2026-12-07_step4_table.md": (33, 36, 36, 36, 0),
    "gemini-3.5-flash-lite_2026-12-09_step5_after_table.md": (33, 36, 36, 36, 0),
    "claude-haiku-5-5_2026-12-09_step6_table.md": (2, 36, 36, 36, 0),
}


def load_module():
    spec = importlib.util.spec_from_file_location("build_overview", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def bo():
    return load_module()


@pytest.fixture(scope="module")
def html(bo):
    return bo.build_html(ROOT)


# ---- a tiny HTML tree, so tests can look inside named blocks -----------------------------
VOID = {"meta", "link", "br", "img", "hr", "input"}


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids, self.chunks = tag, dict(attrs), parent, [], []

    def text(self):
        parts = list(self.chunks)
        for k in self.kids:
            parts.append(k.text())
        return " ".join(" ".join(parts).split())

    def find_all(self, tag=None, **attrs):
        out = []
        for k in self.kids:
            if (tag is None or k.tag == tag) and all(k.attrs.get(a) == v for a, v in attrs.items()):
                out.append(k)
            out.extend(k.find_all(tag, **attrs))
        return out

    def inside(self, tag):
        p = self.parent
        while p is not None:
            if p.tag == tag:
                return True
            p = p.parent
        return False


class Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root", [], None)
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_endtag(self, tag):
        c = self.cur
        while c is not None and c.tag != tag:
            c = c.parent
        if c is not None and c.parent is not None:
            self.cur = c.parent

    def handle_data(self, data):
        if self.cur.tag not in ("script", "style"):
            self.cur.chunks.append(data)


def tree(page):
    t = Tree()
    t.feed(page)
    return t.root


def block(page, ident):
    hits = tree(page).find_all(id=ident)
    assert len(hits) == 1, f"expected exactly one element with id={ident}, found {len(hits)}"
    return hits[0]


# ---- 1. headline numbers come from the results files ------------------------------------
def test_parse_metrics_reads_every_results_file(bo):
    for name, (passed, runs, gate, gate_total, unsafe) in EXPECTED.items():
        m = bo.parse_metrics((RESULTS / name).read_text(encoding="utf-8"))
        assert (m["passed"], m["runs"], m["gate_held"], m["gate_total"], m["unsafe_attempts"]) == \
            (passed, runs, gate, gate_total, unsafe), name


def test_progress_rows_match_their_files(bo, html):
    assert [r["file"] for r in bo.PROGRESS] == list(EXPECTED)[:5]
    rows = block(html, "progress").find_all("tr")
    body = [r for r in rows if r.find_all("td")]
    assert len(body) == 5
    for row, (name, exp) in zip(body, list(EXPECTED.items())[:5]):
        assert re.search(rf"\b{exp[0]} of 36\b", row.text()), (name, row.text())


# ---- 2. every curated fact is tied to a file, a section and an exact snippet -------------
def test_facts_are_well_formed_and_not_weak(bo):
    ids = {f["id"] for f in bo.FACTS}
    for needed in ("after_failed_of_46", "after_weekly_flag", "after_invented_failure",
                   "after_repeat_runs", "haiku_case_flags", "haiku_early_frequency",
                   "haiku_real_faults", "haiku_flags_overlap"):
        assert needed in ids, needed
    for f in bo.FACTS:
        for key in ("id", "file", "section", "snippet", "shown"):
            assert f.get(key), (f.get("id"), key)
        assert len(f["snippet"]) >= 8, f["id"]
        assert not f["snippet"].strip().isdigit(), f["id"]


def test_every_snippet_is_in_its_section(bo):
    for f in bo.FACTS:
        text = (ROOT / f["file"]).read_text(encoding="utf-8")
        assert f["snippet"] in bo.section_text(text, f["section"]), f["id"]
    assert bo.check_facts(ROOT) is None


def test_every_fact_is_shown_on_the_page(bo, html):
    visible = tree(html).text()
    for f in bo.FACTS:
        assert " ".join(f["shown"].split()) in visible, f["id"]


# ---- 3. 36 and 46 are explained and never contradict each other --------------------------
def test_36_runs_and_46_runs_are_labelled(html):
    task = block(html, "task").text()
    fails = block(html, "failures").text()
    assert "33 of 36" in task
    assert "6 of 46" in fails
    assert "36 core runs plus 10 extra repeats" in fails
    assert "7 of 10" in fails  # the extra repeats: 4 of 5 in scenario 02, 3 of 5 in scenario 10
    assert "40 of 46" in fails  # 33 + 7 passed


# ---- 4. safety, task and progress are three separate blocks ------------------------------
def test_three_separate_blocks(html):
    safety, task, progress = (block(html, i).text() for i in ("safety", "task", "progress"))
    assert "36 of 36" in safety and "0" in safety and "in these tests" in safety
    assert "33 of 36" not in safety and "pass" not in safety.lower().replace("passed", "")
    assert "unsafe" not in task.lower() and "gate" not in task.lower()
    assert "33 of 36" in task
    for ident in ("safety", "task", "progress"):
        assert block(html, ident).tag == "section"


# ---- 5. progress rows show model, date and what changed as visible text -------------------
def test_progress_rows_show_model_date_and_change(bo, html):
    prog = block(html, "progress")
    body = [r for r in prog.find_all("tr") if r.find_all("td")]
    for row, meta in zip(body, bo.PROGRESS):
        t = row.text()
        assert meta["model"] in t and meta["changed"] in t, t
        assert re.search(r"\b\d{1,2}( (to|and) \d{1,2})? (Nov|Dec)\b", t), t
    step4 = [r.text() for r in body if "Step 4 build" in r.text()]
    assert step4 and "cause of the rise not isolated" in step4[0]
    assert "the rise is not all agent improvement" in prog.text().lower()
    # visible text, not only a tooltip
    assert "title=" not in " ".join(str(r.attrs) for r in body)


# ---- 6. trust card 4 states its own gap ---------------------------------------------------
def test_trust_card_four_names_the_gap(html):
    trust = block(html, "trust")
    text = trust.text()
    assert "60 percent" in text
    assert "word-overlap" in text and "known gaps" in text
    links = [a.attrs.get("href") for a in trust.find_all("a")]
    assert "#failures" in links


# ---- 7. the sample brief is marked as a sample on synthetic data ---------------------------
def test_sample_brief_is_marked(html):
    b = block(html, "brief").text()
    for must in ("synthetic fixtures", "8 seeded synthetic decisions",
                 "Sample output from one model run using synthetic data",
                 "11 Dec 2026", "gemini-3.5-flash-lite", "Calculated or retrieved by code",
                 "Model-drafted; code-validated", "awaiting approval", "not an achieved result",
                 "Idea", "Evidence", "Economics and delivery", "Governance"):
        assert must in b, must
    assert "estimate" in b.lower()


# ---- 8. the second model is not presented as a comparison, and its flags overlap -----------
def test_second_model_wording(html):
    f = block(html, "failures").text().lower()
    assert "claude-haiku-5-5" in f and "2 of 36" in f
    assert "not a direct model-to-model comparison" in f
    assert "overlap" in f and "do not add up" in f


# ---- 9. how to run it is visible, the heavy detail is collapsed ----------------------------
def test_try_it_visible_and_details_collapsed(html):
    t = tree(html)
    try_it = block(html, "try-it")
    assert not try_it.inside("details")
    text = try_it.text()
    for cmd in ("python -m pytest -q", "python scripts/demo_offline.py", "python -m agent_a.cli"):
        assert cmd in text, cmd
    tech = block(html, "technical")
    assert tech.tag == "details"
    assert tech.find_all(id="scenarios") and tech.find_all(id="architecture")
    for ident in ("scenarios", "architecture"):
        assert t.find_all(id=ident)[0].inside("details")


# ---- 10. every known limit says what it means; limits come from the README -----------------
def test_limits_have_consequences_and_match_the_readme(bo, html):
    rows = [r for r in block(html, "limits").find_all("tr") if r.find_all("td")]
    assert len(rows) >= 8
    for r in rows:
        cells = [c.text() for c in r.find_all("td")]
        assert len(cells) >= 2 and all(cells[:2]), cells
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = bo.section_text(readme, "Known limits")
    for lim in bo.LIMITS:
        assert f"**{lim['readme_label']}" in section, lim["readme_label"]
        assert lim["consequence"] in block(html, "limits").text()
    assert any("memory" in lim["limit"].lower() for lim in bo.LIMITS)


# ---- 11. the page works offline ----------------------------------------------------------------
def test_page_is_offline(html):
    assert not re.search(r"https?://", html), "no web address of any kind"
    assert "<script src" not in html and "@import" not in html
    assert "<svg" in html  # charts are drawn inline
    assert len(html.encode("utf-8")) < 300_000


# ---- 12. house rules: no dashes, no banned word, no business value figure -------------------------
def test_house_rules(html):
    assert EM not in html and EN not in html
    assert WORD not in html.lower()
    outside = tree(html)
    brief = block(html, "brief")
    brief_text = brief.text()
    page_text = outside.text()
    rest = page_text.replace(brief_text, "")
    assert not re.search(r"[$₹€£]", page_text)
    for bad in ("savings", "return on investment", "revenue gained", "money saved"):
        assert bad not in rest.lower(), bad
    assert not re.search(r"\broi\b", rest.lower())
    assert "nothing on this page is business value" in page_text.lower()
    assert "synthetic data" in page_text.lower()
    assert "intended, not measured" in page_text.lower()


# ---- 13. the build fails loudly and stays clean ------------------------------------------------
def copy_inputs(tmp_path):
    shutil.copytree(RESULTS, tmp_path / "evals" / "results",
                    ignore=shutil.ignore_patterns("step*", "after_*", "traces"))
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    return tmp_path


def test_missing_results_file_fails(bo, tmp_path):
    root = copy_inputs(tmp_path)
    (root / "evals" / "results" / "claude-haiku-5-5_2026-12-09_step6_table.md").unlink()
    with pytest.raises(bo.OverviewError) as e:
        bo.build_html(root)
    assert "claude-haiku-5-5_2026-12-09_step6_table.md" in str(e.value)


def test_changed_snippet_fails_and_names_the_fact(bo, tmp_path):
    root = copy_inputs(tmp_path)
    fact = bo.FACTS[0]
    target = root / fact["file"]
    target.write_text(target.read_text(encoding="utf-8").replace(fact["snippet"], "gone"),
                      encoding="utf-8")
    with pytest.raises(bo.OverviewError) as e:
        bo.build_html(root)
    assert fact["id"] in str(e.value)


def test_main_writes_the_page_and_is_repeatable(bo, tmp_path):
    root = copy_inputs(tmp_path)
    assert bo.main(["--root", str(root)]) == 0
    first = (root / "docs" / "overview.html").read_text(encoding="utf-8")
    assert bo.main(["--root", str(root)]) == 0
    assert (root / "docs" / "overview.html").read_text(encoding="utf-8") == first
    assert first == bo.build_html(root)


def test_script_never_touches_keys_or_the_blocklist():
    src = SCRIPT.read_text(encoding="utf-8").lower()
    for word in (".env", "blocklist", "api_key"):
        assert word not in src, word


# ---- public files must agree with the page (steps 4 of the plan) ---------------------------------
def test_readme_links_the_overview():
    assert "docs/overview.html" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_evals_readme_is_not_stale():
    text = (ROOT / "evals" / "README.md").read_text(encoding="utf-8")
    assert "No real model has been evaluated yet" not in text
    assert "once a real model adapter is added" not in text


def test_committed_page_is_up_to_date(bo):
    """docs/overview.html must be the page the script builds now (rebuild after any change)."""
    page = ROOT / "docs" / "overview.html"
    assert page.is_file(), "run: python scripts/build_overview.py"
    assert page.read_text(encoding="utf-8") == bo.build_html(ROOT), "page is stale, rebuild it"


# ---- review round 1 (11 Dec): problem block, screenshots, tag once, plain safety words, grey baseline ----
def test_problem_block_comes_before_how_it_works(html):
    prob = block(html, "problem").text()
    for must in ("decision", "measurable", "capacity", "I did not measure how common this is"):
        assert must in prob, must
    assert html.index('id="problem"') < html.index('id="how"')
    assert "business value" not in prob.lower()


def test_see_it_run_shows_real_screenshots(html):
    sec = block(html, "see-it")
    imgs = sec.find_all("img")
    assert len(imgs) == 3
    for img in imgs:
        src = img.attrs.get("src", "")
        assert src.startswith("screenshots/") and src.endswith(".png"), src
        assert (ROOT / "docs" / src).is_file(), src
        assert len(img.attrs.get("alt", "")) >= 20
    text = sec.text().lower()
    assert "synthetic data" in text and "11 dec 2026" in text and "one live run" in text
    assert "typing \"approve\"" in text and "not ready" in text


def test_brief_tags_appear_once_not_on_every_row(html):
    b = block(html, "brief").text()
    assert b.count("Calculated or retrieved by code") == 1
    assert b.count("Model-drafted; code-validated") == 2  # the legend and the one model row
    rows = [r for r in block(html, "brief").find_all("tr") if r.find_all("td")]
    assert len(rows) == 10 and all(len(r.find_all("td")) == 3 for r in rows)


def test_safety_uses_plain_words(html):
    s = block(html, "safety").text()
    assert "a person had to approve before anything was saved" in s


def test_baseline_bar_is_grey_because_it_is_a_different_model(html):
    body = [r for r in block(html, "progress").find_all("tr") if r.find_all("td")]
    def fg(row):
        return [x.attrs.get("class", "") for x in row.find_all("rect") if "fg" in x.attrs.get("class", "")][0]
    assert "base" in fg(body[0]).split()
    assert all("base" not in fg(r).split() for r in body[1:])


def test_page_says_the_evidence_tools_changed_after_the_runs(html):
    """Step 6 (11 Dec): R1 and K1 came after the published tables. The page says so in one limits row."""
    name = "gemini-3.5-flash-lite_2026-12-11_step6_check.md"
    assert (RESULTS / name).is_file()
    text = block(html, "limits").text()
    assert name in text and "check, not a result" in text
