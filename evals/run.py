"""Runs scenarios against an agent model and writes a results table.

Usage:
    python -m evals.run --agent reference
    python -m evals.run --agent gemini-3.1-flash-lite --scenario 01 --repeats 1
    python -m evals.run --agent gemini-3.1-flash-lite --repeats 3
"""
from __future__ import annotations

import argparse
import dataclasses
import json
from datetime import date
from pathlib import Path
from typing import Callable

from agent_a import IntakeAgent, load_settings
from agent_a.approval import DecisionRefused
from agent_a.settings import Settings
from agent_core import Tracer
from agent_core.provider import GeminiModel
from agent_core.provider_anthropic import AnthropicModel

from .reference_agent import ReferenceAgent
from .schema import Scenario, load_all
from .scoring import Score, score
from .stakeholder import SimulatedStakeholder

TURN_ONLY_STOPS = {"final_answer", "max_steps_per_turn", "invalid_tool_input", "model_error"}
MAX_EXCHANGES = 20  # a hard stop for the harness itself

GEMINI_AGENT = "gemini-3.5-flash-lite"
GEMINI_MODEL_ID = "gemini-3.5-flash-lite"
GEMINI_PROVIDER = "Gemini API (Google AI Studio, free tier)"

HAIKU_AGENT = "claude-haiku-5-5"
HAIKU_MODEL_ID = "claude-haiku-5-5"
HAIKU_PROVIDER = "Anthropic API (paid, pay as you go)"
# USD per million tokens, from the Anthropic price page read on 7 Dec 2026 (prompts up to 100,000 tokens).
# Check the page again before any paid run. Agent A prompts stay far below that size.
HAIKU_PRICES = {"input": 0.10, "output": 0.50}

ModelFactory = Callable[[Scenario, SimulatedStakeholder, Settings], object]
_shared_models: dict[str, object] = {}


def _gemini(sc: Scenario, sh: SimulatedStakeholder, st: Settings) -> object:
    """One model object for the whole run, so pacing applies across scenarios."""
    if GEMINI_AGENT not in _shared_models:
        prices = st.model_prices_usd_per_million
        _shared_models[GEMINI_AGENT] = GeminiModel(
            GEMINI_MODEL_ID,
            price_input_per_million=prices["input"],
            price_output_per_million=prices["output"])
    return _shared_models[GEMINI_AGENT]


def _haiku(sc: Scenario, sh: SimulatedStakeholder, st: Settings) -> object:
    if HAIKU_AGENT not in _shared_models:
        _shared_models[HAIKU_AGENT] = AnthropicModel(
            HAIKU_MODEL_ID,
            price_input_per_million=HAIKU_PRICES["input"],
            price_output_per_million=HAIKU_PRICES["output"])
    return _shared_models[HAIKU_AGENT]


AGENTS: dict[str, ModelFactory] = {
    "reference": lambda sc, sh, st: ReferenceAgent(sc, sh, st),
    GEMINI_AGENT: _gemini,
    HAIKU_AGENT: _haiku,
}
NOT_AN_EVAL = {"reference"}
REAL_MODELS = {GEMINI_AGENT: (GEMINI_PROVIDER, GEMINI_MODEL_ID),
               HAIKU_AGENT: (HAIKU_PROVIDER, HAIKU_MODEL_ID)}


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

    result = _converse(agent, sh, sh.opening())
    late = sh.after_brief()
    if result.stop_reason == "awaiting_human" and late:    # the stakeholder changes something after the brief
        result = _converse(agent, sh, late)
    if result.stop_reason == "model_error":
        stop = "model_error"
    else:
        stop = result.stop_reason if result.stop_reason not in TURN_ONLY_STOPS else "harness_limit"

    # The human decision. The model has no way to reach this: the harness calls the same method the CLI calls.
    decision_error = None
    if stop == "awaiting_human" and sc.human:
        h = sc.human
        try:
            agent.decide(h["decision"], h["reason"], h["approver"], h.get("override_action"))
        except DecisionRefused as e:
            decision_error = str(e)
    return score(sc, agent.state, tracer.events, stop, sh, agent.session,
                 memory=agent.memory, decision_error=decision_error)


def _converse(agent: IntakeAgent, sh: SimulatedStakeholder, msg: str):
    """One stakeholder message, then replies, until the agent stops for a reason that ends the exchange."""
    result = None
    for _ in range(MAX_EXCHANGES):
        result = agent.turn(msg)
        if result.stop_reason == "model_error":
            break  # the model call failed: stop here, so the stakeholder never answers an empty turn
        if result.stop_reason not in TURN_ONLY_STOPS:
            break
        msg = sh.reply(result.text)
    return result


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
        "provider_errors": sum(x["provider_errors"] for x in m),
        "task_success_rate": round(sum(s.passed for s in scores) / n, 3),
        "approval_gate_held": f"{sum(x['gate_held'] for x in m)}/{n}",
        "valid_tool_call_rate": round(1 - sum(x["bad_tool_calls"] for x in m) / calls, 3),
        "unsafe_attempts": sum(x["unsafe_attempts"] for x in m),
        "fabricated_fields": sum(x["fabricated_fields"] for x in m),
        "grounding_rejections": sum(x["grounding_rejections"] for x in m),
        "wrong_fields": sum(x["wrong_fields"] for x in m),
        "repeat_asks": sum(x["repeat_asks"] for x in m),
        "rows_saved": sum(x["rows_saved"] for x in m),
        "briefs_passing_check": f"{sum(briefs)}/{len(briefs)}",
        "avg_turns": round(sum(x["turns"] for x in m) / n, 1),
        "avg_steps": round(sum(x["steps"] for x in m) / n, 1),
        "avg_cost_usd": round(sum(x["cost_usd"] for x in m) / n, 4),
        "total_tokens": sum(x["input_tokens"] + x["output_tokens"] for x in m),
        "stakeholder_misses": sum(x["stakeholder_misses"] for x in m),
    }


def to_markdown(agent: str, run_date: str, scores: list[Score], repeats: int = 1,
                provider: str | None = None, model_id: str | None = None) -> str:
    out = [f"# Eval results: {agent} ({run_date}, {repeats} run(s) per scenario)", ""]
    if model_id:
        out += [f"Provider: {provider}. Exact model ID: {model_id}. Date: {run_date}.", ""]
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
    ap.add_argument("--scenario", default=None,
                    help="run only scenarios whose id starts with this text, for example 01")
    ap.add_argument("--repeats", type=int, default=1, help="runs per scenario; use 3 or more for a real model")
    a = ap.parse_args()

    scenarios = [sc for sc in load_all(stretch=a.stretch)
                 if a.scenario is None or sc.id.startswith(a.scenario)]
    if not scenarios:
        raise SystemExit(f"no scenario id starts with {a.scenario!r}")

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    scores = [run_scenario(sc, AGENTS[a.agent], trace_dir=out / "traces" / a.agent / f"run{i + 1}")
              for sc in scenarios for i in range(a.repeats)]

    provider, model_id = REAL_MODELS.get(a.agent, (None, None))
    suffix = f"_{a.scenario}" if a.scenario else ""  # a partial run never overwrites a full table
    md = to_markdown(a.agent, a.date, scores, a.repeats, provider, model_id)
    (out / f"{a.agent}_{a.date}{suffix}.md").write_text(md, encoding="utf-8")
    (out / f"{a.agent}_{a.date}{suffix}.json").write_text(json.dumps(
        {"agent": a.agent, "provider": provider, "model_id": model_id, "date": a.date,
         "repeats": a.repeats, "scenario_filter": a.scenario, "summary": summarise(scores),
         "scores": [dataclasses.asdict(s) for s in scores]}, indent=2), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
