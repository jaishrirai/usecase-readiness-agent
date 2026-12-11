# Eval results: what each file and folder is

## Summary
- Every number here comes from my own runs of the scenarios in `scenarios/`. The model name and date are in each file name.
- The reference agent is a harness check, not a result. Its files are ignored by Git.
- Tables and causes files in this folder are the published results. The sub folders hold the raw per run files behind them.

## Published tables (36 runs unless noted)
| File | Model | Date | Result |
|---|---|---|---|
| `gemini-3.1-flash-lite_2026-11-19.md` | gemini-3.1-flash-lite | 19 Nov 2026 | Baseline: 3 of 36 |
| `gemini-3.5-flash-lite_2026-12-03_task0_table.md` | gemini-3.5-flash-lite | 2 and 3 Dec 2026 | After the stakeholder fix: 4 of 36 |
| `gemini-3.5-flash-lite_2026-12-04_step3_table.md` | gemini-3.5-flash-lite | 4 Dec 2026 | Step 3: 17 of 36, 2 inconclusive |
| `gemini-3.5-flash-lite_2026-12-07_step4_table.md` | gemini-3.5-flash-lite | 7 Dec 2026 | Step 4, the before table: 33 of 36 |
| `gemini-3.5-flash-lite_2026-12-09_step5_after_table.md` | gemini-3.5-flash-lite | 9 Dec 2026 | Step 5, the after table: 33 of 36. No measured change |
| `claude-haiku-5-5_2026-12-09_step6_table.md` | claude-haiku-5-5 | 9 Dec 2026 | Second model, same agent as the after table: 2 of 36. Causes in the `_step6_causes.md` file |

Each table has a `_causes.md` file next to it that explains the failed runs.

## Checks, not tables
| File | Model | Date | What it is |
|---|---|---|---|
| `gemini-3.5-flash-lite_2026-12-11_step6_check.md` | gemini-3.5-flash-lite | 11 Dec 2026 | Check rerun after the R1 and K1 safety fixes: scenarios 04, 11, 06 and 01, 3 runs each, 12 of 12 passed. Shows nothing broke. Not a result table |

## Raw result folders
| Folder | What it is | Part of the 36 run table |
|---|---|---|
| `after_fix_day1`, `after_fix_day2` | Raw runs behind the 2 and 3 Dec table | Yes |
| `step3_day1` | Raw runs of 4 Dec. Scenarios 06 to 09 in it are **discarded**: 11 of 12 hit the free daily quota, so they were rerun | Scenarios 01 to 05 only |
| `step3_day1b` | The rerun of scenarios 06 to 09 | Yes |
| `step3_day2` | Scenarios 10 to 12 | Yes |
| `step4_smoke` | One smoke run before the Step 4 batch | **No**, a smoke run |
| `step4_day1`, `step4_day2` | Raw runs behind the Step 4 table | Yes |
| `step5_before` | Five extra repeats each of scenarios 02 and 10, run on 7 Dec before the fixes | **No.** Not part of the 36 run table. Used only for the direct before and after pairs |
| `step5_after_day1`, `step5_after_day2` | Raw runs behind the Step 5 after table | Yes |
| `step6_check` | Raw runs behind the 11 Dec check rerun | **No.** A check, not a table |
| `step5_after_repeat02`, `step5_after_repeat10` | Five extra repeats each of scenarios 02 and 10 after the fixes | **No.** Not part of the 36 run table. These 10 runs are counted in the 46 after runs and used for the direct pairs |
| `step6_haiku` | Raw runs behind the Haiku 5.5 table, one result file per scenario | Yes |
| `step6_trial` | Trial run of `claude-haiku-5-5` before its 36 run table (Step 6) | **No**, trial run, not counted |

## Notes
- A run hit by a provider error (for example a 503) is inconclusive. It is not counted as an agent failure.
- The free tier allows about 500 requests a day, so each 36 run batch was split over two quota days.
- Traces are not published.
