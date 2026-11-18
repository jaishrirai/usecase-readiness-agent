# Agent A (prototype on synthetic data)

## Summary
- Use case intake and prioritization agent for the fictional Kestrel Retail Group.
- It interviews a stakeholder in 5 fixed blocks, and code (not the model) decides if the idea is Ready, Needs info or Not ready.
- Status: Steps 1 and 2 of 6 are done. The eval harness for Step 5 is designed and checked offline: 12 scenarios, a simulated stakeholder and rule-based scoring. 108 offline tests, no LLM key needed.
- Seven of the eight tools are still stubs. They return canned values marked `"stub": true`.
- Not built yet: the LLM adapter, real tools (Step 3), memory and the approval flow (Step 4), eval runs on a real model (Step 5), the demo (Step 6).
- No results are claimed yet. Numbers will come only from my own eval runs.

## What is in the repo
| Folder | What it holds |
|---|---|
| `agent_core/` | The loop for one turn, the session budget, the tool registry, the tracer. Reusable. |
| `agent_a/` | The intake record, the 5 blocks, the readiness check, the 8 tools, the system prompt |
| `data/synthetic/` | Kestrel settings: question wording, business units, effort sizes, limits |
| `scripts/demo_offline.py` | A scripted run that ends in "Not ready" |
| `scenarios/` | 12 core eval scenarios in YAML |
| `evals/` | Simulated stakeholder, scoring, brief check, runner. See `evals/README.md` |
| `tests/` | 108 tests |

## Rules enforced in code
- Only listed tools can run, and every input is validated.
- Budget caps per turn and per session: steps, cost and turns.
- At most 2 re-asks per block. A re-ask is a turn that brings no new answer for the block. After that the idea is returned as Not ready.
- A non-answer such as "TBD" or "not sure" is never stored as an answer.
- The number tools and the approval request are refused until the intake is Ready.
- The number tools refuse inputs that differ from the intake record.
- A tool that writes data is refused until a human has approved.

## Run it
```
pip install -e ".[dev]"
python -m pytest -q
python scripts/demo_offline.py
python -m evals.run --agent reference    # harness check only, not an eval result
```
