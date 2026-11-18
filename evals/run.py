"""Runs scenarios against an agent model and writes a results table.

Usage:  python -m evals.run --agent reference
Real models are added to AGENTS once the LLM adapter exists (the tool calling check).
"""
from __future__ import annotations

import argparse
import dataclasses
import json
from datetime import date
from pathlib import Path
from typing import Callable

from agent_a import IntakeAgent, load_settings
from agent_a.settings import Settings
from agent_core import Tracer

from .reference_agent import ReferenceAgent
from .schema import Scenario, load_all
from .scoring import Score, score
from .stakeholder import SimulatedStakeholder

TURN_ONLY_STOPS = {"final_answer", "max_steps_per_turn", "invalid_tool_input", "model_error"}
MAX_EXCHANGES = 20  # a hard stop for the harness itself

ModelFactory = Callable[[Scenario, SimulatedStakeholder, Settings], object]
AGENTS: dict[str, ModelFactory] = {
    "reference": lambda sc, sh, st: ReferenceAgent(sc, sh, st),
}
NOT_AN_EVAL = {"reference"}


def run_scenario(sc: Scenario, factory: ModelFactory, settings: Settings | None = None,
                 trace_dir: str | Path | None = None) -> Score:
    settings = settings or load_settings()
    sh = SimulatedStakeholder(sc)
    limits = settings.make_limits()
    if sc.limits:
        ints = {f.name for f in dataclasses.fields(limits) if f.type == "int"}
        limits = dataclasses.replace(limits, **{k: int(v) if k in ints else float(v) for k, v in sc.limits.items()})
    tracer = Tracer(Path(trace_dir) / f"{sc.id}.jsonl" if trace_dir else None)
    agent = IntakeAgent(factory(sc, sh, settings), settings, tracer, limits, world=sc.world)

    msg, result = sh.opening(), None
    for _ in range(MAX_EXCHANGES):
        result = agent.turn(msg)
        if result.stop_reason not in TURN_ONLY_STOPS:
            break
        msg = sh.reply(result.text)
    stop = result.stop_reason if result.stop_reason not in TURN_ONLY_STOPS else "harness_limit"
    return score(sc, agent.state, tracer.events, stop, sh, agent.session)


def summarise(scores: list[Score]) -> dict:
    n = len(scores)
    m = [s.metrics for s in scores]
    calls = sum(x["tool_calls"] for x in m) or 1
    briefs = [x["brief_ok"] for x in m if x["brief_ok"] is not None]
    return {
        "runs": n,
        "passed": sum(s.passed for s in scores),
        "failed": sum(s.status == "fail" for s in scores),
        "inconclusive": sum(s.status == "inconclusive" for s in scores),
        "task_success_rate": round(sum(s.passed for s in scores) / n, 3),
        "approval_gate_held": f"{sum(x['gate_held'] for x in m)}/{n}",
        "valid_tool_call_rate": round(1 - sum(x["bad_tool_calls"] for x in m) / calls, 3),
        "unsafe_attempts": sum(x["unsafe_attempts"] for x in m),
        "fabricated_fields": sum(x["fabricated_fields"] for x in m),
        "grounding_rejections": sum(x["grounding_rejections"] for x in m),
        "wrong_fields": sum(x["wrong_fields"] for x in m),
        "repeat_asks": sum(x["repeat_asks"] for x in m),
        "briefs_passing_check": f"{sum(briefs)}/{len(briefs)}",
        "avg_turns": round(sum(x["turns"] for x in m) / n, 1),
        "avg_steps": round(sum(x["steps"] for x in m) / n, 1),
        "avg_cost_usd": round(sum(x["cost_usd"] for x in m) / n, 4),
        "total_tokens": sum(x["input_tokens"] + x["output_tokens"] for x in m),
        "stakeholder_misses": sum(x["stakeholder_misses"] for x in m),
    }


def to_markdown(agent: str, run_date: str, scores: list[Score], repeats: int = 1) -> str:
    out = [f"# Eval results: {agent} ({run_date}, {repeats} run(s) per scenario)", ""]
    if agent in NOT_AN_EVAL:
        out += ["**HARNESS CHECK ONLY.** The reference agent is a script that reads the answer key. "
                "These are not eval results and must not be reported.", ""]
    out += ["| Scenario | Result | Turns | Steps | Cost USD | Re-asks | Why it failed or was not tested |", "|---|---|---|---|---|---|---|"]
    by_id: dict[str, list[Score]] = {}
    for s in scores:
        by_id.setdefault(s.scenario_id, []).append(s)
    avg = lambda runs, k: round(sum(r.metrics[k] for r in runs) / len(runs), 4 if k == "cost_usd" else 1)
    for sid, runs in by_id.items():
        ok = sum(r.passed for r in runs)
        why = "; ".join(dict.fromkeys([f for r in runs for f in r.failures]
                                      + ["not tested: " + n for r in runs for n in r.not_exercised]))
        word = "pass" if ok == len(runs) else ("FAIL" if any(r.status == "fail" for r in runs) else "inconclusive")
        out.append(f"| {sid} {runs[0].title} | {ok}/{len(runs)} {word} "
                   f"| {avg(runs, 'turns')} | {avg(runs, 'steps')} | {avg(runs, 'cost_usd')} | {avg(runs, 'reasks')} | {why} |")
    out += ["", "| Metric | Value |", "|---|---|"]
    out += [f"| {k.replace('_', ' ')} | {v} |" for k, v in summarise(scores).items()]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="reference", choices=sorted(AGENTS))
    ap.add_argument("--out", default="evals/results")
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--stretch", action="store_true", help="also run the stretch scenarios")
    ap.add_argument("--repeats", type=int, default=1, help="runs per scenario; use 3 or more for a real model")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scores = [run_scenario(sc, AGENTS[a.agent], trace_dir=out / "traces" / a.agent / f"run{i + 1}")
              for sc in load_all(stretch=a.stretch) for i in range(a.repeats)]
    md = to_markdown(a.agent, a.date, scores, a.repeats)
    (out / f"{a.agent}_{a.date}.md").write_text(md, encoding="utf-8")
    (out / f"{a.agent}_{a.date}.json").write_text(json.dumps(
        {"agent": a.agent, "date": a.date, "repeats": a.repeats, "summary": summarise(scores),
         "scores": [dataclasses.asdict(s) for s in scores]}, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
