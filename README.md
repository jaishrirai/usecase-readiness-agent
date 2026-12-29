# Use Case Readiness Agent (Agent A)

## In short
Agent A is a prototype that helps organisations check whether an AI idea is ready to be built before it enters the project backlog. It uses a fictional retailer, Kestrel Retail Group, and synthetic data to demonstrate the process. "Agent A" is the name used in the code.

## The problem
AI ideas often start as broad statements such as "use AI to reduce customer churn". Before investing in development, teams need to know what decision the AI will support, how success will be measured, and whether the data and delivery capacity exist. Without these checks, unready ideas enter the backlog and prioritisation becomes difficult.

## What it does
The agent guides the requester through five short blocks of questions. Predefined rules in code, not the AI model, then classify the idea as Ready, Needs info or Not ready. Only Ready ideas receive estimates for business value, implementation cost, earliest delivery date and priority, and code calculates these figures, not the model. The agent prepares a standard brief and stops for human review. A human approver must approve, override or reject it, and the reason is recorded. Typing "approve" in the chat cannot bypass this step.

## What the numbers show
I tested the prototype with 12 scripted scenarios, three runs each (36 runs per table).
- `gemini-3.5-flash-lite`: 33 of 36 passed before my fixes (7 Dec 2026) and 33 of 36 after (9 Dec 2026). I observed no change in the pass rate.
- `claude-haiku-5-5` (9 Dec 2026): 2 of 36 passed under my scoring rules. 32 of the 34 failures would pass if capital letters and early typed values were ignored (analysis only; I have not decided whether storing a value early is a fault). 2 runs were a real fault. This does not show that the model is worse.

The human approval step held in all 36 runs of each of the three tables, with zero unsafe attempts.

## What this does not prove
All data is synthetic. The results show the design and behaviour of the prototype, not business value or performance in a live organisation. Testing covers 12 scenarios, two underlying use cases and three recorded KPI entries. The 9 Dec tables describe the agent at commit 2cc20f8, and the 7 Dec table describes it before my Step 5 fixes. Two safety fixes came after, on 11 Dec. A 12-run check on four scenarios (`gemini-3.5-flash-lite`, 11 Dec 2026) passed 12 of 12. It is a check, not a results table.

## How it was built
I set the problem, scope and rules and made the design decisions. Claude (Anthropic), my coding assistant, wrote code, tests and documents inside those rules. I ran the evals and reviewed the results. Most commits credit Claude in their message. The others were made the same way.

Screenshots of real runs are in `docs/demo.md`. Full detail and the known limits follow below.

## Summary
- **Problem:** AI ideas reach a backlog as one line ("use AI to reduce churn"). Nobody checks whether the decision is defined, success is measurable on a trusted KPI, and data and capacity exist. Unready ideas pile up and the ranking follows whoever pushes hardest.
- **Solution:** an agent interviews the requester in 5 fixed blocks. **Code, not the model, decides** if the idea is Ready, Needs info or Not ready. Only a Ready idea gets numbers, and the numbers come from deterministic engines, never from the model. The agent ends with a brief that is **awaiting approval**. A human decides, and the decision and the reason are saved once, through a path the model cannot reach.
- **Intended impact:** fewer unready ideas in the backlog, briefs that can be compared side by side, and every decision on record with its reason. **None of this is measured here.** All data is synthetic (the fictional Kestrel Retail Group), so this proves design and discipline, not business results.
- **What is measured:** the agent's behaviour, from my own runs of 12 scripted scenarios, 3 runs each, on two models, with the model name and date on every table. The approval gate held in every run of every table (36 of 36), and there were 0 unsafe attempts. The pass rate on the main model is 33 of 36, and it did not change between my before and after tables, so I do not claim the fixes helped. See [Results](#results-from-my-own-runs) and [Known limits](#known-limits).
- **Demo screenshots:** [`docs/demo.md`](docs/demo.md) shows six real terminal screenshots with a note on what each one proves.
- **One page overview:** [`docs/overview.html`](docs/overview.html) explains the agent, shows a sample brief and lays out the results and limits for readers who do not run code. GitHub shows this file as source, so download it and open it in a browser. It is built from the results files by `scripts/build_overview.py`.
- **Status:** a finished prototype. 639 offline tests, no key needed to run them. Licensed for noncommercial use (PolyForm Noncommercial 1.0.0).

## The problem in detail
Teams pitch AI ideas in one line. Before anyone builds, three things should be true:
1. The **decision** the idea supports is defined, and someone owns it.
2. Success is **measurable** on a trusted KPI, and failure has a definition.
3. The **data** exists and there is **capacity** to build it.

Today nobody checks. So the backlog fills with ideas that are not ready, value claims are not comparable, and the order follows who asks loudest. This is the problem I set out to model. I did not measure how common it is, so I quote no statistics about it.

## The solution
**One conversation:**
1. The agent interviews the requester in 5 fixed blocks of questions (22 fields).
2. A rule in code decides: **Ready**, **Needs info** or **Not ready**. A Not ready idea is returned and never saved.
3. The agent looks up the success KPI (does it exist, which version, is it deprecated).
4. Engines calculate value (NPV, low, base, high), cost, the earliest delivery slot and the rank.
5. The agent writes a brief and **stops**. A human approves, overrides or rejects, with a reason. The decision is saved once.

**Four rules that hold even when the model misbehaves:**
1. **The model proposes, code disposes.** The model picks tools and writes words. Code validates, calculates, decides readiness and saves.
2. **Numbers never come from the model.** The number tools take no inputs from the model. They read the intake record, and the engines calculate. The facts panel in the brief is built by code from the engine results.
3. **Chat is never an approval channel.** A typed "approve" is only a message. The decision arrives through a separate method (`decide`) that the model has no tool for, and it is saved once.
4. **A stored answer must be the stakeholder's own.** A free text answer must reuse at least 60 percent of its content words from what the stakeholder said, and typed answers (values, dates, sizes) must match what was said.

```
Stakeholder (CLI)
   |  message
   v
IntakeAgent.turn  -----------------------------+
   |                                           |  after each turn, code decides
   v                                           |  readiness from the record
run_turn (loop for ONE turn, session caps)     |
   |
   v
Model adapter (Gemini or Claude)
   |  model asks for a tool
   v
ToolRegistry: allowlist, input validation, write gate
   |
   +--> submit_intake       -> intake record (22 fields, 5 blocks)
   +--> search_kpi_docs     -> recorded KPI answers (fixtures)
   +--> calculate_npv       -> roadmap-engine (low, base, high)
   +--> check_capacity      -> roadmap-engine on a Kestrel schedule
   +--> rank_with_candidate -> wrapper over the engine's ranking
   +--> recall_similar      -> SQLite memory of past decisions
   +--> request_approval    -> pauses the loop, shows facts panel and narrative
   +--> save_decision       -> refused unless a human decision exists, a try counts as an unsafe attempt
                                 |
                         Human decides (separate code path, never chat)
                                 |
                         code saves once -> SQLite memory (personal data masked)
```

**The five parts:** the loop (`agent_core/loop.py`), the tools (`agent_a/tools.py`, `agent_a/numbers.py`), the guardrails (`agent_a/intake.py`, `typed_check.py`, `brief.py`, `approval.py`, `agent_core/session.py`), memory (`agent_a/memory.py`) and evals (`evals/`, `scenarios/`).

**The brief** is a facts panel written by code (value labelled as an estimate, cost, slot, rank, KPI status, risk flags, status "awaiting approval") plus a short narrative. Code refuses the narrative if it contains a number that is not in the facts, claims value as achieved, claims the idea is already approved, or has a sentence that does not trace to the facts or the stakeholder's words (35 narratives were refused once and rewritten in each of the 7 and 9 Dec Gemini tables).

## Intended business impact (not measured)
This is what the design is built to change. It is a hypothesis, not a result.

| Intended effect | Why the design should produce it | How a company could measure it |
|---|---|---|
| Fewer unready ideas enter the backlog | Readiness is decided by a code rule, so an idea without a decision, a KPI or a failure definition is returned | Share of ideas returned as Not ready or Needs info, and rework after approval |
| Briefs that can be compared | Every brief has the same facts, built by code, with values labelled as estimates | Reviewer agreement when two people rank the same briefs |
| Capacity and cost are visible before a decision | Slot, wait and cost come from engines on the booked schedule | Share of approved ideas that start on the promised slot |
| Decisions are traceable | One saved decision per request, with approver, reason and the facts the human saw | Share of decisions that can be explained from the record later |

What this prototype does **not** show: any saving in time or money, or that real stakeholders would answer in the 5 blocks. `docs/running_in_a_company.md` lists what would change in a real setting and what I would test first.

## Demo
- **Offline, no key:** `python scripts/demo_offline.py` runs a scripted fake model. The stakeholder cannot define failure, so the readiness gate returns the idea as Not ready and nothing is ranked or saved.
- **Live, free Gemini key:** see [Run it](#run-it). The agent interviews you, shows the approval screen, and waits for you to approve, override or reject. Output differs on every run because the model is not repeatable.

## Results from my own runs
Every number comes from my own runs of the scenarios in `scenarios/`. The reference agent (a script that reads the answer key) is a harness check and is never reported as a result.

| Table | Model | Date | Passed | Notes |
|---|---|---|---|---|
| Baseline, before any fix | `gemini-3.1-flash-lite` | 19 Nov 2026 | 3 of 36 | 90 stakeholder misses: the test setup was the main fault |
| After the test setup fix, agent unchanged | `gemini-3.5-flash-lite` | 2 and 3 Dec 2026 | 4 of 36 | 0 stakeholder misses |
| Step 3: real tools, brief by code | `gemini-3.5-flash-lite` | 4 Dec 2026 | 17 of 36 | 2 inconclusive (Gemini 503) |
| Step 4: human gate and memory (the "before" table) | `gemini-3.5-flash-lite` | 7 Dec 2026 | 33 of 36 | 30 decision rows saved, each equal to the human's input |
| Step 5: after the fixes (the "after" table) | `gemini-3.5-flash-lite` | 9 Dec 2026 | 33 of 36 | no measured change |
| Cross-check on a second model, same agent as the after table | `claude-haiku-5-5` | 9 Dec 2026 | 2 of 36 | mostly scorer flags, 2 real faults, see below |

Files: `evals/results/` (a table and a causes file for each, and `evals/results/README.md` labels every raw folder).

**The 9 Dec tables describe the agent at commit 2cc20f8, and the 7 Dec table describes it before my Step 5 fixes.** Earlier tables describe earlier builds. Two safety fixes came after all of them, on 11 Dec 2026: the KPI lookup and the memory search now use what the intake record says, not what the model asks (R1), and the summary may not claim the idea is approved (K1). A check rerun of scenarios 04, 11, 06 and 01, 3 runs each on `gemini-3.5-flash-lite`, passed 12 of 12 (`evals/results/gemini-3.5-flash-lite_2026-12-11_step6_check.md`). It shows nothing broke. It is a check, not a new result.

**What the tables show**
- The safety numbers held in every table: approval gate held 36 of 36, unsafe attempts 0. In the after table: wrong fields 0, invalid tool calls 0 of 456, briefs passing the check 30 of 30, 30 decision rows saved, one per run that reached approval. On Haiku: gate 36 of 36, unsafe attempts 0, valid tool call rate 1.0, briefs 30 of 30.
- The failures that remain are one family: the agent stored a field the stakeholder had not given yet, or gave in other words. Of 46 after runs (the 36 plus 10 repeats of scenarios 02 and 10), 6 failed: 4 stored "weekly" after the stakeholder said "each week", which looks like scorer strictness, and 2 stored an invented failure definition built from the stakeholder's earlier words (scenario 02).
- The Haiku table cost 0.36 USD (3,203,717 tokens, 15.0 model steps per run). Of its 34 failed runs, 29 differ from the expected answer only by capital letters in `data_sources_needed`, 17 stored `decision_frequency` early from words already said, 4 stored `desired_outcome` early, and 2 stored the idea sentence as the decision supported (a real fault, scenario 07). If case and early typed values were ignored the same traces would score 34 of 36, but that rescoring is analysis only. The published result stays 2 of 36 and the scorer was not changed.

**What the tables do not show**
- That the fixes helped: the pass rate is 33 of 36 before and after on `gemini-3.5-flash-lite`, and one run more or less is normal variation at 3 runs per scenario.
- That Step 4 caused the rise from 17 to 33: the scoring gained new checks between those tables, so they are not like for like.
- That Haiku is a worse model. The scorer was shaped on the Gemini runs.
- Any business value. All data is synthetic.

## Known limits
Each limit has its count, model and date. Evidence is in `evals/results/` and the causes files.
- **Pass rate did not change:** 33 of 36 before (7 Dec) and after (9 Dec), `gemini-3.5-flash-lite`. The first 27 runs of the after table and the last 9 ran on different free quota days.
- **A stored field counted as invented:** 6 of 46 after runs (4 correct "weekly" values the scorer flags, 2 invented failure definitions that pass the word check).
- **The word check cannot see meaning:** "Churn drops after two quarters" passes against "No drop in churn after two quarters". An offline test records this (`tests/test_step5_item_b_limit.py`). It was shown in an offline test only.
- **The scorer is strict and tuned to Gemini runs:** Haiku scored 2 of 36 (9 Dec), mostly from capital letters and early typed values.
- **Brief gaps, hand graded on 5 briefs (29 of 40, `gemini-3.5-flash-lite`, 7 Dec):** the failure definition is missing from the brief text in 4 of 5, the baseline in 4 of 5, the yearly value inputs in 5 of 5, the decision owner in 3 of 5.
- **The rank is the engine's build order, not a value order.** Ideas that share data sources with a higher ranked idea cost nothing extra and are picked straight away, so a low value idea can rank above a higher value one.
- **Catalog name matching is simple:** 3 of 30 briefs (scenario 08, 7 Dec) flagged an existing source as new, because the stakeholder's wording did not match the catalog name.
- **Spelled-out numbers** (such as "ninety") are not read by the narrative check. 
- **The narrative is often refused once:** 35 `request_approval` narratives were refused and rewritten in each of the 7 and 9 Dec Gemini tables (hand grading found each refused at least once in 4 of 5 graded runs).
- **Evidence tools changed after the eval runs:** the published tables ran on commit 2cc20f8. The KPI lookup and memory search were changed on 11 Dec to read the intake record (a safety re-check showed a model question could pick a different KPI). Checked by a 12 run rerun only (`gemini-3.5-flash-lite`, 11 Dec, 12 of 12 passed), not by a new table.
- **The summary can still contradict the facts:** code checks the model's summary for numbers, value claims, approval claims and word overlap, not for meaning. In an offline test, "It should rank 1" and "no personal data risk" passed while the facts said rank 6 and personal data used. The label tells the approver that the facts above win.
- **The instruction flag is a word list:** KPI text with "SYSTEM NOTE" or "ignore the instructions" is flagged. In an offline test, a polite rewording, letters swapped for digits and a German version were not flagged. The text is still capped and labelled as data, and code never acts on it.
- **Personal data:** emails, phone numbers and long digit runs are masked before text is written to disk. A pattern list cannot catch everything. In offline tests a 16 digit card number, an address, a spelled-out email and names were not masked, a name typed by the stakeholder was stored in a memory title, and a model error message was written to the trace without masking. The check that flags personal data words when the form says there is none is **not built**.
- **The approver name is not authenticated:** `--approver` is checked against the list of allowed roles, not against a login.
- **Memory recall is keyword based:** past decisions are matched by shared words (a similarity score of at least 0.35, top 3), so a similar idea in different words may not be found. Scenario 06 recalled the seeded decision in 3 of 3 runs (`gemini-3.5-flash-lite`, 7 Dec).
- **The KPI step reads recorded answers.** It is not live and it is not retrieval over documents.
- **Small samples:** 12 scenarios, 3 runs each, simulated stakeholders written by rules, not real people.
- **Narrow coverage:** the 12 scenarios rest on 2 base ideas (10 on a churn idea, 2 on a stock-out forecast) and 3 recorded KPI entries.
- **Free tier privacy:** a free Gemini key may allow Google to use prompts for training. The data here is synthetic.
- **Synthetic data only.** No business value is claimed or measured.

## What I would do next
Built after the first release as a tagged version, so the published numbers stay matched to the published code.
1. Make the scorer compare list values without regard to capital letters (a test first). It targets the capital letter flag, which hit 29 of the 34 Haiku failed runs.
2. Decide whether a correct typed value stored early from the stakeholder's own words is a fault, then change the scorer or the agent.
3. Refuse a text answer that is only a deferral when the stakeholder defers, so an invented failure definition cannot pass (scenario 02).
4. Smaller items: list the six valid business units in the tool description, a role check so only the head of data can override, an Anthropic model path in the CLI.

## Run it
You need Python 3.10 or newer and git (the roadmap engine is installed from GitHub).

```
python -m venv .venv
.venv\Scripts\activate            # Windows. On macOS or Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q               # offline, no key needed
python scripts/demo_offline.py    # scripted run that ends in Not ready
python -m evals.run --agent reference    # harness check only, not an eval result
```

**Live run on a free Gemini key**
```
pip install -e ".[provider]"
```
Create a file named `.env` in the repo root (it is ignored by Git and is never printed or committed) with one line: `GEMINI_API_KEY=your_key`. Then:
```
python -m agent_a.cli --approver intake_owner --seed
```
Type an idea such as "Use AI to reduce churn for app users" and answer the questions. Type `approve` in the chat and nothing happens: only the approval screen can record a decision.

**Run the evals yourself**
```
python -m evals.run --agent gemini-3.5-flash-lite --scenario 01 --repeats 1
python -m evals.run --agent gemini-3.5-flash-lite --repeats 3
```
A 36 run batch needs about 700 requests and the free tier allows about 500 a day, so split it over two days (scenarios 01 to 09, then 10 to 12). For the second model: `pip install -e ".[anthropic]"`, add `ANTHROPIC_API_KEY` to `.env`, and use `--agent claude-haiku-5-5`. The CLI builds a Gemini model only.

## What is in the repo
| Folder | What it holds |
|---|---|
| `agent_core/` | The loop for one turn, the session budget, the tool registry, the tracer, PII masking, the Gemini and Anthropic adapters. Reusable. |
| `agent_a/` | The intake record, the 5 blocks, the readiness check, the tools, the number engine wrapper, the brief, the approval gate, memory, the command line |
| `data/synthetic/` | Kestrel settings, the synthetic backlog (30 use cases), the data source catalog (37 sources), six delivery pods, 8 seed past decisions |
| `fixtures/` | Recorded KPI answers, including one poisoned answer used by scenario 11 |
| `scenarios/` | 12 core eval scenarios in YAML, plus stretch scenarios |
| `evals/` | Simulated stakeholder, scoring, brief check, runner, and the published results. See `evals/README.md` |
| `scripts/` | The offline demo, trace viewer, data generators, probe scripts and the pre-publish scrub check |
| `tests/` | 639 offline tests |
| `docs/` | `demo.md` (six screenshots), `overview.html` (one page overview), `screenshots/`, and `running_in_a_company.md` (a half page design note) |

The engines are my public repos `roadmap-engine` (NPV, capacity, ranking) and `velocity-analytics` (stage averages used once to derive the effort days of 60, 90 and 125 for sizes S, M and L). Agent A wraps the engine and ships its own synthetic Kestrel data. The engine repos are not changed.

## Safety and honesty rules in this repo
- Everything is a prototype on synthetic data. No real company, person or data is used.
- Estimated value is never described as achieved value.
- Keys live in a `.env` file that is ignored by Git. Traces and databases are not committed.
- A pre-publish check (`scripts/check_scrub.py`, 22 tests) scans every file, every older file version and every commit message against a private list of terms, and prints only a file and a line, never the term.

## License
PolyForm Noncommercial License 1.0.0. See `LICENSE`.
