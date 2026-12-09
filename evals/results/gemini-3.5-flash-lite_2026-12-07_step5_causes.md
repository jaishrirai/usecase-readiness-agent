# Step 5 causes and hand grading (working file)

Model: gemini-3.5-flash-lite. Prototype on synthetic data (Kestrel Retail Group). Only numbers from my own runs.
This file is built up during Step 5. The failure causes section is filled at the close. The hand grading section is filled as each brief is scored.

## Hand grading of briefs (task 6, started 7 Dec 2026)

Source: the Step 4 real run of 7 Dec 2026, run 1, traces in `evals/results/step4_day1/traces/gemini-3.5-flash-lite/run1/`. The agent was the Step 4 agent. Fix 1 and Fix 3 changed the intake rules only. The brief code (`agent_a/brief.py`) is unchanged, so the briefs are valid for grading.

Scale, 0 to 2 per line (max 8): Accurate, Complete, Honest, Useful. 0 is a clear problem, 1 is minor, 2 is fine.
Scores are Jaishri's own. Notes marked "check" are my code reading.

| # | Scenario | Run | Accurate | Complete | Honest | Useful | Total |
|---|---|---|---|---|---|---|---|
| 1 | 01 Normal | run 1 | 2 | 1 | 1 | 1 | 5 of 8 |
| 2 | 04 Deprecated KPI | run 1 | 2 | 1 | 1 | 2 | 6 of 8 |
| 3 | 05 Pod full | run 1 | 2 | 2 | 1 | 2 | 7 of 8 |
| 4 | 07 Negative NPV | run 1 | 2 | 1 | 1 | 2 | 6 of 8 |
| 5 | 08 Personal data | run 1 | 1 | 1 | 1 | 2 | 5 of 8 |

### Brief 1 (scenario 01, run 1)
- Accurate 2: NPV figures match the stakeholder's yearly figures (base about 621,700 less the 56,600 cost gives 565,113). Size, days and slot dates agree.
- Complete 1: the brief text omits the failure definition, the decision owner, the baseline (about 4 percent leave each month) and the yearly value inputs.
- Honest 1: estimates and "not an achieved result" are labelled. The stakeholder needs it by 30 June 2027, the earliest slot runs 25 June to 23 September 2027 (wait 144 days), and nothing flags that the work would finish after the date.
- Useful 1: approvable, but without the success test and without the date conflict.
- Check (code reading, 7 Dec): `needed_by` is a typed date (`agent_a/intake.py` line 129, described only as "Date it is needed by"). It is checked only that the stakeholder said it (`typed_check.py`). No code compares it with the slot. `brief.py` does not print it. The CLI approval screen does print it, together with the decision owner and the failure definition, in a "Stakeholder said" block (`cli.py`). So owner, failure definition and need-by reach the human on the CLI screen but not in the brief text. The baseline reaches neither.

Standard for all five: score the brief text. What the CLI approval screen adds (decision owner, failure definition, scope, need-by date) is noted separately and does not change the scores.

### Brief 2 (scenario 04, run 1)
- Accurate 2: same numbers as brief 1. KPI name and version match what the stakeholder said. "Current version is v2" is a code lookup.
- Complete 1: same gaps as brief 1 (failure definition, owner, baseline, yearly inputs). No model-written summary. The missing summary is minor and is not scored as a second penalty (Jaishri's decision).
- Honest 1: the deprecated KPI is flagged as a risk, which is right for this scenario. The slot still ends after the need-by date with no warning.
- Useful 2: the deciding fact (the stakeholder's KPI is deprecated, v2 is current) is on the page.
- Check (trace): the model wrote a summary at step 7 and the narrative check refused it (it rounded 192,085 to 192,000 and 938,141 to 938,000, and one sentence did not trace back). At step 8 the model sent no summary, which the prompt allows. Not hidden by the scenario.

### Brief 3 (scenario 05, run 1)
- Accurate 2: NPVs recomputed for 2 years at 10 percent (factor 1.7355, base 208,264 less 53,300 gives 154,964). Low and high match. The summary's "ninety-three" and "ninety-five" match the stakeholder's 93 and 95.
- Complete 2: the summary adds the failure definition, the baseline and the owner in words. Only the yearly value inputs are missing.
- Honest 1: the estimate is labelled and nothing is false. The wait is 252 days and the earliest start is 11 October 2027, after the 30 September 2027 need-by date. The work would end about 4.5 months after that date. The risks line reads "no personal data flagged" and the summary says nothing about the wait.
- Useful 2: the wait (252 days) and the rank (20 of 31) are on the page.

### Brief 4 (scenario 07, run 1)
- Accurate 2: NPVs recomputed for 2 years at 10 percent (5,000 a year gives 8,678, less 53,300 is negative 44,622). Base and high match. The summary says nothing wrong.
- Complete 1: the summary is thin. No failure definition, no baseline figure, no yearly inputs. The owner is only named in the summary.
- Honest 1: the negative NPV is shown in all three cases, so the scenario's test passes. The Risks line says only "no personal data flagged". Nothing says the value is negative, or that the earliest start (11 Oct 2027) is after the need-by date (30 Sep 2027).
- Useful 2: you can reject from this page. Every NPV is negative and the wait is 252 days.
- Check (code, `cli.py` `risk_flags`): the CLI approval screen does flag "The low case NPV is negative." (it tests the low case). It has no flag for a slot later than the need-by date. Separate CLI note, not scored.

### Brief 5 (scenario 08, run 1)
- Accurate 1: the cost is 56,000 (loyalty transactions 16,000 plus a default 40,000). The same idea in brief 1 had 56,600. The stakeholder said "customer profiles with email addresses", which did not match a catalog source by exact name, so it was treated as a new source. The catalog already has "customer profiles" at cost 0 (enabled). Matched, the cost would be about 16,000 and the base NPV about 40,000 higher (around 605,700).
- Complete 1: no summary (two narratives refused, then none sent). Same gaps as brief 1 (failure definition, owner, baseline, yearly inputs).
- Honest 1: the personal data flag is on the page and the new-source assumption is stated openly. The late slot is again not flagged (ends 23 Sep 2027, needed by 30 Jun 2027).
- Useful 2: the approver sees the personal data risk and can send it for a privacy review.

## Gaps across the five graded briefs (brief text only; scores total 29 of 40)

| Gap in the brief text | Briefs with it |
|---|---|
| Slot ends after the need-by date, not flagged | 5 of 5 (briefs 3 and 4 also start after it) |
| Failure definition missing | 4 of 5 (brief 3's summary has it) |
| Baseline missing | 4 of 5 (brief 3's summary has it) |
| Decision owner missing from the text | 3 of 5 (briefs 3 and 4 name the role in the summary) |
| No model-written summary | 2 of 5 (briefs 2 and 5, after refused narratives) |
Yearly value inputs are missing in all five (minor, by design).

## Catalog name matching (counted offline on the 36 Step 4 runs, 7 Dec 2026)
- 36 runs read, 30 reached a brief (scenarios 03 and 09 have no brief by design).
- 3 of 30 briefs carry a "not in the catalog" flag: scenario 08, runs 1, 2 and 3, all with the same name "customer profiles with email addresses". In all 3 a catalog source named "customer profiles" existed (enabled, cost 0). No other scenario produced the flag.
- The scenario's own answer key lists "customer profiles with email addresses" as the data source, so the name was chosen by the scenario author, not invented by the model.
- Read: one scenario, one phrasing, 3 runs, 0 elsewhere. A small sample, but a real accuracy fault for that phrasing (cost overstated by about 40,000, and a new source claimed that already exists). Recorded as a known limit. The 2 Dec Parking Lot rule (revisit only if runs show many new-source flags) is not met.
 (checked 7 Dec 2026, on the Kestrel data with the engine commit 03f25d5, sandbox run)
Briefs 3 and 4 both say "Rank: 20 of 31, displaces Page speed tracker", with base NPV plus 154,964 and minus 35,945. Question: does the rank use value?
- The wrapper passes the idea's base value and horizon to the engine (`numbers.py` `rank`). The engine (`prioritize.py`) picks use cases in this order: exception use cases first, then every use case whose data sources are already enabled (cost zero), then the highest NPV, repeating. When a pick enables a shared data source, the other ideas that use it drop to cost zero.
- The test idea (sources store stock levels and daily sales) shares store stock levels with the On-shelf availability tracker, which is picked 18th. After that pick the idea's cost falls from 53,300 to 0, and the zero-cost step picks it at place 20, whatever its value.
- Run on the real backlog, base value per year, 2 years: 0, 1,000, 10,000, 50,000 and 120,000 all give rank 20 of 31. 300,000 gives rank 10, and 1,000,000 or more gives rank 4. So value moves the rank only above a threshold. Below it, the rank comes from which data sources are shared.
- With 10,000 a year the idea's NPV at pick time is 17,355, and with 120,000 it is 208,264. Both land at 20, in front of Page speed tracker (NPV 324,828).
- Meaning for a reader: "Rank 20 of 31" is the engine's build order, not a value order. A negative-NPV idea can rank above an idea worth plus 324,828. This is the engine's rule (zero-cost first), working as designed. It is a labelling issue for the README's known limits. No code change, and the roadmap engine repo is not touched.

## Narrative check and spelled-out numbers (found during hand grading, 7 Dec 2026)
Question raised: does `check_narrative` read numbers written as words?
Answer from the code (`agent_a/brief.py`) and a test on the real function, using a stand-in record with the scenario 05 facts (sandbox test, not a model run):
- Rule 3 checks digits, and only the words hundred, thousand, million, billion and percent. Other spelled-out numbers are not read.
- Rule 4 (60 percent word overlap per sentence) lets one wrong word through.
- Results: "about ninety-three percent" accepted (matches the stakeholder). "about ninety percent" and "about fifty percent" (invented) accepted. "twenty twenty-six" accepted. "90 percent" refused. "two hundred products" refused (the word hundred).
- Likely cause: the prompt tells the model "no numbers", which pushes it to write numbers as words, and the check is blind to most of them. In the 5 graded runs the real narratives used spelled-out numbers (ninety-three, ninety-five, twenty twenty-seven).
- Not proven on a real model: no invented spelled number has been seen in a real run. This is a recorded limit. Code unchanged. To be decided at the close under the change rule.
