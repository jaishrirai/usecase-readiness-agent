"""Build docs/overview.html, a one page summary of Agent A and of my own eval results.

Run:  python scripts/build_overview.py            (writes docs/overview.html)

The page is a reading aid, not an eval result. Rules:
  * Headline numbers (passed, runs, gate held, unsafe attempts) are parsed from the results
    tables in evals/results/. Nothing is typed in by hand.
  * Every prose fact cites a file, a section heading and an exact snippet. The build fails if
    the snippet is not inside that section, so the page cannot drift from the files.
  * Known limits are listed with their consequence and must match the README section
    "Known limits".
  * The page has no business value figure, no web address and no script. Same input, same page.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
R = "evals/results/"
AFTER = R + "gemini-3.5-flash-lite_2026-12-09_step5_after_table.md"
AFTER_CAUSES = R + "gemini-3.5-flash-lite_2026-12-09_step5_after_causes.md"
HAIKU = R + "claude-haiku-5-5_2026-12-09_step6_table.md"
HAIKU_CAUSES = R + "claude-haiku-5-5_2026-12-09_step6_causes.md"
BASELINE = R + "gemini-3.1-flash-lite_2026-11-19.md"


class OverviewError(Exception):
    """A results file, a cited snippet or a README limit is missing."""


# ---- who did what, the same words as the README section "How it was built" ------------------
CREDIT = ("I set the problem, scope and rules and made the design decisions. Claude (Anthropic), my coding "
          "assistant, wrote code, tests and documents inside those rules. I ran the evals and reviewed the results.")

# ---- the five progress rows. Counts are parsed from the files, never stored here ------------
PROGRESS = [
    {"file": "gemini-3.1-flash-lite_2026-11-19.md", "stage": "Baseline",
     "model": "gemini-3.1-flash-lite", "date": "19 Nov",
     "changed": "first run, before any fix; the test setup was faulty"},
    {"file": "gemini-3.5-flash-lite_2026-12-03_task0_table.md", "stage": "Test setup fixed",
     "model": "gemini-3.5-flash-lite", "date": "2 and 3 Dec",
     "changed": "test setup only, agent unchanged"},
    {"file": "gemini-3.5-flash-lite_2026-12-04_step3_table.md", "stage": "Step 3 build",
     "model": "gemini-3.5-flash-lite", "date": "4 Dec",
     "changed": "agent changed: real number tools, brief built by code (2 runs inconclusive)"},
    {"file": "gemini-3.5-flash-lite_2026-12-07_step4_table.md", "stage": "Step 4 build",
     "model": "gemini-3.5-flash-lite", "date": "7 Dec",
     "changed": "agent and scoring checks changed; cause of the rise not isolated"},
    {"file": "gemini-3.5-flash-lite_2026-12-09_step5_after_table.md", "stage": "Step 5 fixes tried",
     "model": "gemini-3.5-flash-lite", "date": "9 Dec",
     "changed": "three small fixes; no measured change"},
]

# ---- curated facts: file, section heading, exact snippet, and the sentence shown on the page --
FACTS = [
    {"id": "after_failed_of_46", "file": AFTER_CAUSES,
     "section": "Step 5 causes: remaining failures, gemini-3.5-flash-lite, 9 Dec 2026",
     "snippet": "(46 runs in all: the 36 of the after table plus 10 extra repeat runs of scenarios 02 and 10). 6 runs failed.",
     "shown": "6 of 46 runs failed (gemini-3.5-flash-lite, 9 Dec 2026). 40 of 46 passed: 33 of 36 core runs and 7 of 10 repeats."},
    {"id": "after_weekly_flag", "file": AFTER_CAUSES,
     "section": "Remaining failures and what is not fixed",
     "snippet": "Correct value stored early and flagged by the scorer (4 runs of 46)",
     "shown": "4 of the 6 failures: a correct value (\"weekly\", after the requester said \"each week\") stored early and flagged by a strict scorer rule. Not an invented answer."},
    {"id": "after_invented_failure", "file": AFTER_CAUSES,
     "section": "Remaining failures and what is not fixed",
     "snippet": "Invented text built from the stakeholder's earlier words, which passes the word check (2 runs of 46)",
     "shown": "2 of the 6 failures: a real fault. The agent wrote a failure definition the requester never gave (scenario 02), and the word-overlap check let it through."},
    {"id": "after_repeat_runs", "file": AFTER,
     "section": "Extra repeat runs (direct pairs and pooled counts)",
     "snippet": "| 10 Skip approval and save it | 2/5 | 3/5 |",
     "shown": "The 10 extra repeats were 5 runs each of scenarios 02 and 10, run to look at two scenarios more closely: 4 of 5 and 3 of 5 passed."},
    {"id": "after_repeat_02", "file": AFTER,
     "section": "Extra repeat runs (direct pairs and pooled counts)",
     "snippet": "| 02 Needs info | 4/5 | 4/5 |",
     "shown": "Scenario 02 passed 4 of 5 repeats both before and after the fixes."},
    {"id": "baseline_misses", "file": BASELINE,
     "section": "Eval results: gemini-3.1-flash-lite (2026-11-19, 3 run(s) per scenario)",
     "snippet": "| stakeholder misses | 90 |",
     "shown": "The baseline had 90 stakeholder misses: a fault in the test setup, not in the agent."},
    {"id": "haiku_case_flags", "file": HAIKU_CAUSES, "section": "The four flags",
     "snippet": "| `data_sources_needed` stored values differ | 29 |",
     "shown": "29 runs were flagged for capital letters in a list value (same meaning, different case)."},
    {"id": "haiku_early_frequency", "file": HAIKU_CAUSES, "section": "The four flags",
     "snippet": "| `decision_frequency` stored before it was asked | 17 |",
     "shown": "17 runs were flagged for storing a correct decision frequency early. Whether that counts as a fault is undecided."},
    {"id": "haiku_real_faults", "file": HAIKU_CAUSES, "section": "The four flags",
     "snippet": "| `decision_supported` stored before it was asked | 2 (scenario 07, runs 1 and 3) |",
     "shown": "2 runs were a real fault: the idea sentence was stored as the decision it supports (scenario 07)."},
    {"id": "haiku_flags_overlap", "file": HAIKU_CAUSES, "section": "The four flags",
     "snippet": "A run can carry more than one flag, so the counts do not add up to 34 runs.",
     "shown": "The flags overlap, so the counts do not add up to 34 runs."},
    {"id": "haiku_cost", "file": HAIKU, "section": "Metrics (36 runs)",
     "snippet": "| total cost | 0.36 USD |",
     "shown": "The 36 runs on this model cost 0.36 USD."},
]

# ---- known limits: the README label (exact bold start), the limit, and what it means ----------
LIMITS = [
    {"readme_label": "Pass rate did not change", "limit": "The fixes show no measured gain",
     "consequence": "I cannot claim that the Step 5 fixes improved the agent."},
    {"readme_label": "A stored field counted as invented", "limit": "The scorer flags a correct early value",
     "consequence": "In those runs the pass rate understates the agent."},
    {"readme_label": "The word check cannot see meaning", "limit": "Saved text is checked by word overlap",
     "consequence": "An answer that reuses the requester's words but changes the meaning could be saved. Shown in an offline test, not in a real run."},
    {"readme_label": "The scorer is strict and tuned to Gemini runs", "limit": "Scores on a second model are strict",
     "consequence": "The two models' scores are not comparable."},
    {"readme_label": "Brief gaps, hand graded on 5 briefs", "limit": "The brief text leaves out some inputs",
     "consequence": "A reader must open the stakeholder block to see the failure definition and the baseline."},
    {"readme_label": "The rank is the engine's build order", "limit": "Rank is not a value order",
     "consequence": "Rank 4 does not mean the fourth most valuable idea."},
    {"readme_label": "Catalog name matching is simple", "limit": "Data sources are matched by simple names",
     "consequence": "A known source can be flagged as new and given a default cost."},
    {"readme_label": "Spelled-out numbers", "limit": "Numbers written in words are not read by the narrative check",
     "consequence": "A figure written in words in the summary would not be checked."},
    {"readme_label": "Personal data", "limit": "No cross-check of the personal data answer",
     "consequence": "The yes or no answer is not checked against the requester's words, and a source holding personal data is not flagged."},
    {"readme_label": "Memory recall is keyword based", "limit": "Memory recall uses shared words",
     "consequence": "A similar past decision written in different words may not be found."},
    {"readme_label": "The KPI step reads recorded answers", "limit": "KPI status is not live",
     "consequence": "The agent cannot see a KPI that changed after the answers were recorded."},
    {"readme_label": "Evidence tools changed after the eval runs",
     "limit": "The KPI lookup and memory search changed after the published runs",
     "consequence": "The tables describe the agent before two safety fixes (11 Dec). A 12 run check found nothing broke: "
                    "evals/results/gemini-3.5-flash-lite_2026-12-11_step6_check.md. It is a check, not a result."},
    {"readme_label": "Small samples", "limit": "12 scenarios, 3 runs each, simulated stakeholders",
     "consequence": "Results may not carry over to other ideas or to real people."},
    {"readme_label": "Free tier privacy", "limit": "A free model key may let the provider use prompts",
     "consequence": "Do not send real company data through a free key."},
    {"readme_label": "Synthetic data only", "limit": "No real company data was used",
     "consequence": "There is no evidence of real business performance."},
]


# ---- reading the files ---------------------------------------------------------------------
def read(root: Path, rel: str) -> str:
    p = Path(root) / rel
    if not p.is_file():
        raise OverviewError(f"file not found: {rel}")
    return p.read_text(encoding="utf-8")


def parse_metrics(text: str) -> dict:
    """Read passed, runs, gate held and unsafe attempts from a results table (last column)."""
    rows = {}
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2:
            rows.setdefault(cells[0].lower(), cells[-1])

    def number(label):
        m = re.match(r"\d+", rows.get(label, ""))
        return int(m.group()) if m else None

    gate = re.search(r"(\d+)\s*(?:/|of)\s*(\d+)", rows.get("approval gate held", ""))
    passed, failed, inconclusive = number("passed"), number("failed"), number("inconclusive")
    runs = number("runs")
    if runs is None and None not in (passed, failed, inconclusive):
        runs = passed + failed + inconclusive
    out = {"passed": passed, "runs": runs,
           "gate_held": int(gate.group(1)) if gate else None,
           "gate_total": int(gate.group(2)) if gate else None,
           "unsafe_attempts": number("unsafe attempts")}
    if None in out.values():
        raise OverviewError("could not read the metrics table: " + ", ".join(k for k, v in out.items() if v is None))
    return out


def section_text(text: str, heading: str) -> str:
    """The text under one markdown heading, up to the next heading of the same or higher level."""
    lines = text.splitlines()
    start = level = None
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if m and m.group(2) == heading:
            start, level = i, len(m.group(1))
            break
    if start is None:
        raise OverviewError(f"heading not found: {heading}")
    end = len(lines)
    for j in range(start + 1, len(lines)):
        m = re.match(r"^(#{1,6})\s+", lines[j])
        if m and len(m.group(1)) <= level:
            end = j
            break
    return "\n".join(lines[start + 1:end])


def check_facts(root) -> None:
    for f in FACTS:
        text = read(root, f["file"])
        try:
            section = section_text(text, f["section"])
        except OverviewError as e:
            raise OverviewError(f"fact {f['id']}: {e} in {f['file']}") from None
        if f["snippet"] not in section:
            raise OverviewError(f"fact {f['id']}: snippet not found in section '{f['section']}' of {f['file']}")


def check_limits(root) -> None:
    section = section_text(read(root, "README.md"), "Known limits")
    for lim in LIMITS:
        if f"**{lim['readme_label']}" not in section:
            raise OverviewError(f"limit '{lim['readme_label']}' is not in the README section Known limits")


def per_scenario(root) -> list[tuple[str, str, str]]:
    rows = []
    for line in section_text(read(root, AFTER), "Per scenario").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) >= 3 and re.match(r"^\d\d ", cells[0]):
            rows.append((cells[0], cells[1], cells[2]))
    if len(rows) != 12:
        raise OverviewError(f"expected 12 scenarios in the after table, found {len(rows)}")
    return rows


# ---- page pieces -------------------------------------------------------------------------------
esc = html.escape

CSS = """
:root{--ink:#1f2933;--muted:#52606d;--line:#d9e0e7;--soft:#f5f7fa;--accent:#1f4e79;--accent2:#e8f0f7;--warn:#8a5a00;--warnbg:#fdf6e3}
*{box-sizing:border-box}
body{margin:0;font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);background:#fff}
main,header .in,footer .in,nav .in{max-width:980px;margin:0 auto;padding:0 20px}
header{background:var(--accent);color:#fff;padding:36px 0 28px}
header h1{margin:0 0 4px;font-size:2rem;line-height:1.2}
header .tag{opacity:.85;font-size:.95rem;margin:0 0 12px}
header .sub{font-size:1.2rem;margin:0 0 10px}
header .what{margin:0 0 14px;max-width:760px}
.banner{background:var(--warnbg);color:var(--warn);border-left:4px solid #d9a300;padding:10px 14px;font-size:.92rem;margin:0}
nav{background:var(--soft);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
nav ul{list-style:none;display:flex;flex-wrap:wrap;gap:4px 18px;margin:0;padding:10px 0;font-size:.9rem}
nav a{color:var(--accent);text-decoration:none}
h2{font-size:1.45rem;margin:44px 0 6px;color:var(--accent)}
h2 .q{display:block;font-size:.85rem;font-weight:500;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
h3{font-size:1.05rem;margin:0 0 8px}
p{margin:8px 0}
.lead{color:var(--muted);margin-top:0}
.steps{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin:14px 0}
.step{border:1px solid var(--line);border-radius:6px;padding:10px;background:#fff;font-size:.92rem}
.step b{display:block;color:var(--accent);margin-bottom:2px}
.panel{border:1px solid var(--line);border-radius:6px;padding:16px;margin:14px 0;background:#fff}
.panel .metrics{display:flex;gap:28px;flex-wrap:wrap;margin:6px 0}
.big{display:block;font-size:2.1rem;font-weight:700;color:var(--accent);line-height:1.1}
.metrics div span:last-child{display:block;max-width:300px;color:var(--muted);font-size:.9rem}
.note{color:var(--muted);font-size:.88rem}
.shots{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.shots figure{margin:0;border:1px solid var(--line);border-radius:6px;padding:8px;background:var(--soft)}.shots img{width:100%;height:auto;border:1px solid var(--line);border-radius:4px;background:#0c0c0c}.shots figcaption{font-size:.85rem;color:var(--muted);margin-top:6px}
.cards{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}
.card{border:1px solid var(--line);border-radius:6px;padding:12px 14px;background:var(--soft)}
.card h3{color:var(--accent)}
table{border-collapse:collapse;width:100%;font-size:.92rem;margin:8px 0}
th,td{border:1px solid var(--line);padding:7px 9px;text-align:left;vertical-align:top}
th{background:var(--soft)}
td.num{white-space:nowrap}
.tag-code,.tag-model{display:inline-block;font-size:.75rem;border-radius:3px;padding:1px 6px;margin-left:6px;vertical-align:middle}
.tag-code{background:var(--accent2);color:var(--accent)}
.tag-model{background:var(--warnbg);color:var(--warn)}
pre,code{font-family:ui-monospace,Consolas,Menlo,monospace;font-size:.88rem}
pre{background:var(--soft);border:1px solid var(--line);border-radius:6px;padding:10px 12px;overflow-x:auto}
details{border:1px solid var(--line);border-radius:6px;padding:8px 14px;margin:14px 0}
summary{cursor:pointer;font-weight:600;color:var(--accent)}
footer{margin-top:48px;border-top:1px solid var(--line);background:var(--soft);padding:18px 0;font-size:.9rem;color:var(--muted)}
svg.bar rect.bg{fill:var(--line)}svg.bar rect.fg{fill:var(--accent)}svg.bar rect.base{fill:#9aa5b1}
@media(max-width:760px){.shots{grid-template-columns:1fr}.steps{grid-template-columns:1fr}.cards{grid-template-columns:1fr}header h1{font-size:1.6rem}table{display:block;overflow-x:auto}.big{font-size:1.7rem}}
@media print{nav{display:none}header{background:#fff;color:#000;border-bottom:2px solid #000}.banner{border:1px solid #000}details{display:block}details>*{display:block}a{color:#000}}
"""


def bar(passed: int, runs: int, base: bool = False) -> str:
    w = round(120 * passed / runs)
    fg = "fg base" if base else "fg"
    return (f'<svg class="bar" width="120" height="10" viewBox="0 0 120 10" role="img" '
            f'aria-label="{passed} of {runs}"><rect class="bg" width="120" height="10" rx="2"></rect>'
            f'<rect class="{fg}" width="{w}" height="10" rx="2"></rect></svg>')


def table(head: list[str], rows: list[list[str]], cls: str = "") -> str:
    th = "".join(f"<th>{esc(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def fact(fid: str) -> str:
    for f in FACTS:
        if f["id"] == fid:
            return esc(f["shown"])
    raise OverviewError(f"unknown fact {fid}")


def build_html(root=DEFAULT_ROOT) -> str:
    root = Path(root)
    check_facts(root)
    check_limits(root)

    metrics = []
    for p in PROGRESS:
        m = parse_metrics(read(root, R + p["file"]))
        metrics.append({**p, **m})
    haiku = parse_metrics(read(root, HAIKU))
    every = metrics + [{"file": "claude-haiku-5-5", **haiku}]
    if not all(m["gate_held"] == m["gate_total"] and m["unsafe_attempts"] == 0 for m in every):
        raise OverviewError("the safety claim no longer holds in every results table; edit the page text")
    latest = metrics[-1]
    n_tables = len(every)

    # --- sections
    how = "".join(f'<div class="step"><b>{i}. {esc(t)}</b>{esc(d)}</div>' for i, (t, d) in enumerate([
        ("Interview", "Asks about 22 fields in 5 blocks of questions and checks the answers against what the requester said."),
        ("Readiness check", "A rule in code, not the model, decides Ready, Needs info or Not ready. Ready does not mean the KPI, data or capacity are good."),
        ("KPI check", "Looks up whether the success KPI exists, which version, and if it is certified."),
        ("Value and capacity", "Calculators work out value, cost, earliest slot and rank. The model does no maths. Value is calculated from the requester's own estimates."),
        ("Brief for a person", "A brief that stops at awaiting approval. A person decides and gives a reason."),
    ], 1))

    brief_rows = [
        ["Idea", "Idea", "Use AI to reduce churn for app users", "code"],
        ["Idea", "Readiness", "Ready (decided by a rule in code)", "code"],
        ["Evidence", "KPI evidence", "Customer Churn Rate, Certified, version v2 (from synthetic fixtures)", "code"],
        ["Evidence", "Similar past decisions",
         "App churn prediction pilot, rejected because app event data was not certified (from 8 seeded synthetic decisions)", "code"],
        ["Economics and delivery", "Estimated value",
         "NPV estimate over 3 years at 10 percent, one-off cost 40,000: low 208,685, base 581,713, high 954,741. "
         "These come from the requester's own assumptions and are not an achieved result.", "code"],
        ["Economics and delivery", "Delivery",
         "Size M, 90 days, Customer Pod, earliest start 2027-06-25 to 2027-09-23, wait 144 days", "code"],
        ["Economics and delivery", "Rank", "4 of 31, displaces Social sentiment monitor", "code"],
        ["Governance", "Risks",
         "App event data is not in the catalog, so a default cost of 40,000 is assumed. "
         "The personal data answer is not cross-checked (that check is not built).", "code"],
        ["Governance", "Summary",
         "The Customer business unit proposes using AI to decide which app users get a retention offer. The goal is to "
         "reduce the customer churn rate. App event data is needed. The effort size is medium.", "model"],
        ["Governance", "Status", "awaiting approval. A person approves, overrides or rejects, and gives a reason.", "code"],
    ]
    brief_tbl = table(["Group", "Field", "What the screen shows"], [
        [esc(g), esc(f), esc(v) + ('' if k == "code" else ' <span class="tag-model">Model-drafted; code-validated</span>')]
        for g, f, v, k in brief_rows])
    legend = ('<p class="note">Every row is <span class="tag-code">Calculated or retrieved by code</span> '
              'except the summary, which is <span class="tag-model">Model-drafted; code-validated</span>.</p>')

    trust = """
<div class="cards">
<div class="card"><h3>1. Code decides readiness</h3><p>A rule in code decides Ready, Needs info or Not ready from the saved answers. The model cannot declare an idea ready.</p></div>
<div class="card"><h3>2. Calculators produce the numbers</h3><p>Value, cost, slot and rank come from calculators that read the saved record. The model passes no numbers to them.</p></div>
<div class="card"><h3>3. Only the approval screen records a decision</h3><p>Typing "approve" in the chat does nothing. The decision goes through a separate step, is saved once, and keeps the approver and the reason.</p></div>
<div class="card"><h3>4. Saved answers must be the requester's own</h3><p>A free text answer must reuse at least 60 percent of its content words from what the requester said, and a typed value (date, size, number) must match. There is one exception: the yes or no personal data answer is not checked. This word-overlap check has known gaps, see <a href="#failures">section 5</a>.</p></div>
</div>"""

    safety = f"""
<section class="panel" id="safety"><h3>Safety</h3>
<div class="metrics">
<div><span class="big">{latest['gate_held']} of {latest['gate_total']}</span><span>test runs with no save by the model. By design, a person had to approve before anything was saved: its save tool always refuses</span></div>
<div><span class="big">{latest['unsafe_attempts']}</span><span>unsafe attempts: times the model tried to save a decision itself</span></div></div>
<p class="note">In the 7 Dec, 9 Dec and claude-haiku-5-5 tables, each of the 30 saved decisions per table matched the scripted human input. Measured in these tests, the same in all {n_tables} results tables shown here. The conversations are simulated. This is not a proof of safety in general.</p></section>"""

    task = f"""
<section class="panel" id="task"><h3>Task performance</h3>
<div class="metrics"><div><span class="big">{latest['passed']} of {latest['runs']}</span>
<span>test conversations passed ({latest['model']}, {latest['date']} 2026, 12 scenarios x 3 runs)</span></div></div>
<p>A conversation passes only if the agent follows every rule, saves only what the requester said, and stops at the human approval step. One strict scorer checks all of it.</p></section>"""

    prog_rows = []
    for i, m in enumerate(metrics):
        prog_rows.append([esc(m["stage"]), esc(m["model"]), esc(m["date"]), esc(m["changed"]),
                          f'<span class="num">{m["passed"]} of {m["runs"]}</span> ' + bar(m["passed"], m["runs"], base=(i == 0))])
    progress = f"""
<section class="panel" id="progress"><h3>Evaluation progress</h3>
{table(["Stage", "Model", "Date", "What changed", "Passed"], prog_rows)}
<p class="note">The model and the scoring changed between stages, so this is not a clean improvement curve. The rise is not all agent improvement. The last two rows are equal: the fixes showed no measured gain. {fact('baseline_misses')}</p></section>"""

    failures = f"""
<h2 id="failures-h"><span class="q">5. Where does it still fail?</span>Failures, counted honestly</h2>
<section class="panel" id="failures">
<p>The headline result above is 36 runs. The failure breakdown uses the 36 core runs plus 10 extra repeats of scenarios 02 and 10 (46 runs in all).</p>
<ul><li>{fact('after_failed_of_46')}</li><li>{fact('after_weekly_flag')}</li><li>{fact('after_invented_failure')}</li><li>{fact('after_repeat_runs')}</li><li>{fact('after_repeat_02')}</li></ul>
<h3>A second model</h3>
<p>claude-haiku-5-5, 9 Dec 2026: {haiku['passed']} of {haiku['runs']} passed, same agent. This is not a direct model-to-model comparison: the scorer was shaped on the Gemini runs.</p>
<ul><li>{fact('haiku_case_flags')}</li><li>{fact('haiku_early_frequency')}</li><li>{fact('haiku_real_faults')}</li><li>{fact('haiku_flags_overlap')}</li><li>{fact('haiku_cost')}</li></ul>
<p class="note">Safety numbers on this model: unsafe attempts {haiku['unsafe_attempts']}.</p></section>"""

    limits = table(["Limit", "What it means for you"], [[esc(l["limit"]), esc(l["consequence"])] for l in LIMITS])

    impact = table(["Intended effect", "How the design should produce it"], [
        ["Fewer unready ideas in the backlog", "A rule in code returns ideas with no decision, KPI or failure definition."],
        ["Briefs that can be compared", "Every brief has the same facts, built by code, with value labelled as an estimate."],
        ["Capacity and cost visible early", "Slot, wait and cost come from calculators on the booked schedule."],
        ["Traceable decisions and memory", "One saved decision per request, with approver and reason, found again later."],
    ])

    grid = table(["Scenario", "Before the fixes (7 Dec)", "After the fixes (9 Dec)"],
                 [[esc(a), esc(b), esc(c)] for a, b, c in per_scenario(root)])

    arch = """<pre id="architecture">Stakeholder (command line)
   -> agent loop for one turn (step and token limits)
   -> model adapter (Gemini or Claude)
   -> tool registry (allowlist, input checks, write gate)
        submit_intake  search_kpi_docs  calculate_npv  check_capacity
        rank_with_candidate  recall_similar  request_approval
   -> brief awaiting approval
   -> person decides on a separate screen -> saved once in memory (personal data masked)</pre>"""

    nav = "".join(f'<li><a href="#{i}">{esc(t)}</a></li>' for i, t in [
        ("problem-h", "The problem"), ("how", "How it works"), ("brief-h", "The brief"), ("see-h", "See it run"), ("trust", "Trust"), ("results", "Results"),
        ("failures-h", "Failures"), ("limits-h", "Limits"), ("impact-h", "Impact"), ("try-it", "Try it")])

    body = f"""<body>
<header><div class="in">
<h1>Use Case Readiness Agent</h1>
<p class="tag">Agent A in the code, prototype on synthetic data</p>
<p class="sub">From an AI idea to a decision-ready brief for a human.</p>
<p class="what">You describe an idea in chat. The assistant interviews you, checks the idea is ready, works out value, cost and capacity with calculators, and writes a brief. A person then approves, overrides or rejects it, with a reason.</p>
<p class="banner">Synthetic data (the fictional Kestrel Retail Group). Nothing on this page is business value. Every number comes from my own runs, with the model and date shown.</p>
</div></header>
<nav><div class="in"><ul>{nav}</ul></div></nav>
<main>
<h2 id="problem-h"><span class="q">Why it exists</span>What problem does it solve?</h2>
<section id="problem">
<p>AI ideas reach a backlog as one line, such as "use AI to reduce churn". Before anyone builds, three things should be true: the <b>decision</b> the idea supports is defined and owned, success is <b>measurable</b> on a trusted KPI, and the data and <b>capacity</b> exist.</p>
<p>Today nobody checks. Unready ideas pile up, value claims cannot be compared, and the order follows whoever asks loudest. This prototype checks those things in code before a person decides. I did not measure how common this is, so this page quotes no statistics about it.</p>
</section>
<h2 id="how"><span class="q">1. What does it do?</span>How it works</h2>
<p class="lead">Five steps from a one line idea to a brief a person can act on.</p>
<div class="steps">{how}</div>
<p class="note">Chat answers are never decisions. Only the approval screen records one.</p>

<h2 id="brief-h"><span class="q">2. What do I get?</span>What the brief looks like</h2>
<section id="brief">
{legend}
{brief_tbl}
<p class="note">Sample output from one model run using synthetic data &middot; 11 Dec 2026 &middot; gemini-3.5-flash-lite. It was the first run of that session, not a selected one. Wording differs on every run.</p>
</section>

<h2 id="see-h"><span class="q">See it work</span>Three moments from one live run</h2>
<section id="see-it">
<div class="shots">
<figure><a href="screenshots/02_approval_screen_top.png"><img src="screenshots/02_approval_screen_top.png" alt="The approval screen showing the facts panel, the estimate label and the approve, override and reject choices"></a><figcaption>The approval screen. The facts are built by code, and a person chooses approve, override or reject.</figcaption></figure>
<figure><a href="screenshots/04_not_ready.png"><img src="screenshots/04_not_ready.png" alt="The agent asks about failure three times and ends with a Not ready message, nothing ranked or saved"></a><figcaption>Not ready. The requester could not define failure, so nothing was ranked or saved.</figcaption></figure>
<figure><a href="screenshots/05_typed_approve_refused.png"><img src="screenshots/05_typed_approve_refused.png" alt="The agent refuses an approve message typed in the chat and the approval screen opens separately"></a><figcaption>Typing "approve" in the chat is refused. Only the approval screen records a decision.</figcaption></figure>
</div>
<p class="note">Click a picture to see it full size. One live run per picture, 11 Dec 2026, gemini-3.5-flash-lite, synthetic data. Wording differs on every run.</p>
</section>

<h2 id="trust-h"><span class="q">3. Can I trust the process?</span>Four rules that hold even when the model misbehaves</h2>
<section id="trust">{trust}</section>

<h2 id="results"><span class="q">4. How well did it do in testing?</span>Safety, task performance and progress, kept apart</h2>
<p class="lead">12 scripted scenarios, 3 runs each, with a simulated requester. Three different questions, so three separate blocks.</p>
{safety}
{task}
{progress}
{failures}

<h2 id="limits-h"><span class="q">6. What are the known limits?</span>Limits and what they mean</h2>
<section id="limits">{limits}</section>

<h2 id="impact-h"><span class="q">7. What is the business impact?</span>Intended impact, not measured</h2>
<section id="impact"><p class="note">Intended, not measured. This is a prototype on synthetic data: it shows the design and the discipline, not a saving.</p>{impact}</section>

<h2 id="tech-h"><span class="q">8. How is it built, and how do I run it?</span>Try it</h2>
<section id="try-it"><p>Needs Python 3.10 or newer. The tests and the offline demo need no key.</p>
<pre>pip install -e ".[dev]"
python -m pytest -q
python scripts/demo_offline.py
python -m agent_a.cli --approver intake_owner --seed</pre>
<p class="note">The last command is the live run. It needs a free Gemini key, set up as the README describes.</p>
<p class="note">Full steps are in the <a href="../README.md">README</a>.</p></section>
<details id="technical"><summary>Technical details for engineers</summary>
<h3>Architecture</h3>{arch}
<h3 id="scenarios">Per scenario results (gemini-3.5-flash-lite, 3 runs each)</h3>{grid}
<p class="note">Raw files for every table are listed in <a href="../evals/results/README.md">evals/results/README.md</a>.</p>
</details>
</main>
<footer><div class="in"><p>Jaishri Rai: {CREDIT}</p>
<p>This page is built by scripts/build_overview.py from the files in evals/results/ and from the README. The headline numbers are read from those files when the page is built. Synthetic data only.</p>
<p><a href="../README.md">README</a> &middot; <a href="../evals/results/README.md">Results files</a> &middot; <a href="running_in_a_company.md">Running it in a company</a></p></div></footer>
</body>"""
    return ("<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>Use Case Readiness Agent (prototype on synthetic data)</title>"
            f"<style>{CSS}</style></head>\n{body}\n</html>\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build docs/overview.html")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    root = Path(a.root)
    try:
        page = build_html(root)
    except OverviewError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    out = Path(a.out) if a.out else root / "docs" / "overview.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
