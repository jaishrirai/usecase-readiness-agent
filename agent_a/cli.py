"""The command line for Agent A (Step 4). Plain text, no extra libraries.

Two things happen in one terminal, and they never mix:

    chat      the stakeholder talks to the agent. Whatever is typed here goes to the model.
              Words like "approve" are caught first and never reach the model.
    decision  the approval screen. A human picks approve, override or reject and gives a reason.
              This path calls agent.decide(), a method. The model has no tool that can reach it.

The CLI only shows what the code already enforces (approval.py). It adds no rule of its own.

Run:  python -m agent_a.cli --approver intake_owner [--seed]
"""
from __future__ import annotations

import argparse
import re
import textwrap
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from agent_core import Tracer

from .agent import IntakeAgent
from .approval import MIN_REASON_CHARS, DecisionRefused
from .memory import OVERRIDE_ACTIONS, Memory
from .settings import load_settings

WIDTH = 78
MAX_TRIES = 3

# Typed alone, these words look like an approval. They are caught and never sent to the model.
CHAT_APPROVAL = re.compile(r"(i )?(approve|approved|override|overridden|reject|rejected)( (this|it))?( now)?")

SESSION_ENDED = {
    "max_turns": "This session reached its turn limit.",
    "max_steps_total": "This session reached its step limit.",
    "max_cost": "This session reached its cost limit.",
    "max_total_tokens": "This session reached its token limit.",
}

NOT_CHECKED = ("Not checked: whether the personal data answer matches the data sources "
               "(this check is not built in this prototype).")


def wrap(text: str, indent: str = "") -> list[str]:
    """Wrap each line to the screen width. Blank lines are kept."""
    out: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            out.append("")
        else:
            out.extend(textwrap.wrap(line, WIDTH, initial_indent=indent, subsequent_indent=indent + "  "))
    return out


def rule(title: str = "") -> str:
    label = f"== {title} " if title else ""
    return label + "=" * (WIDTH - len(label))


def risk_flags(rec: Any, injection_suspected: bool) -> list[str]:
    """Short warnings for the approver, read from the record. A pure function, so it is easy to test."""
    flags: list[str] = []
    if rec.uses_pii:
        flags.append("Uses personal data.")
    if rec.success_kpi_certification == "Deprecated":
        flags.append("The success KPI is deprecated.")
    if rec.success_kpi_certification == "Not found":
        flags.append("The success KPI was not found in the governed KPI documents.")
    if rec.new_data_sources:
        flags.append("New data sources, not in the catalog: " + ", ".join(rec.new_data_sources) + ".")
    if rec.npv_low is not None and rec.npv_low < 0:
        flags.append("The low case NPV is negative.")
    if injection_suspected:
        flags.append("Text from a KPI document looked like an instruction. It was treated as data.")
    return flags


def stakeholder_block(rec: Any) -> list[str]:
    """What the stakeholder said that the brief does not repeat. Read from the record by code."""
    def val(x: Any) -> str:
        return str(x) if x not in (None, "", []) else "not given"
    rows = [("Decision owner", rec.decision_owner), ("Failure means", rec.failure_definition),
            ("In scope", rec.in_scope), ("Out of scope", rec.out_of_scope), ("Needed by", rec.needed_by)]
    lines = ["Stakeholder said:"]
    for label, value in rows:
        lines.extend(wrap(f"{label}: {val(value)}", "  "))
    return lines


def approval_screen(agent: IntakeAgent, approver: str) -> list[str]:
    req, rec = agent.gate.request, agent.state.record
    flags = risk_flags(rec, agent.gate.injection_suspected)
    lines = [rule(f"APPROVAL REQUEST {req.id}"), ""]
    lines += wrap(req.brief)
    lines += ["", *stakeholder_block(rec), "", "Risk flags:"]
    lines += [f"  ! {f}" for f in flags] if flags else ["  none"]
    lines += wrap(NOT_CHECKED, "  ")
    lines += ["", *wrap("Value figures are estimates from the stakeholder's own assumptions. "
                        "They are not achieved results."),
              *wrap("Chat cannot approve. Only this screen can record a decision."),
              f"You are deciding as: {approver}", "",
              "  [a] approve    [o] override    [r] reject",
              "  [b] back to chat    [q] quit without deciding",
              rule()]
    return lines


def run_session(agent: IntakeAgent, approver: str, input_fn: Callable[[str], str] = input,
                output_fn: Callable[[str], None] = print) -> int:
    """Chat, then the approval screen. Returns 0 on a normal end. Never prints a traceback or a key."""
    def show(lines: list[str]) -> None:
        for line in lines:
            output_fn(line)

    def ask_reason() -> str | None:
        for _ in range(MAX_TRIES):
            text = input_fn("Reason (your own words): ").strip()
            if len(text) >= MIN_REASON_CHARS:
                return text
            show([f"The reason needs at least {MIN_REASON_CHARS} characters."])
        show(["No reason given. Back to the menu."])
        return None

    def ask_action() -> str | None:
        for _ in range(MAX_TRIES):
            text = input_fn("Override action (prioritise or park): ").strip().lower()
            if text in OVERRIDE_ACTIONS:
                return text
            show(["Please type prioritise or park."])
        show(["No action given. Back to the menu."])
        return None

    def menu() -> str:
        while True:
            choice = input_fn("Your choice [a/o/r/b/q]: ").strip().lower()
            if choice in ("b", "q"):
                return "back" if choice == "b" else "quit"
            if choice not in ("a", "o", "r"):
                show(["Please type a, o, r, b or q."])
                continue
            decision = {"a": "approved", "o": "overridden", "r": "rejected"}[choice]
            action = None
            if decision == "overridden":
                action = ask_action()
                if action is None:
                    continue
            reason = ask_reason()
            if reason is None:
                continue
            try:
                saved = agent.decide(decision, reason, approver, action)
            except DecisionRefused as e:
                show([f"Decision refused: {e}", "Nothing was saved."])
                continue
            show([f"Decision recorded: {decision} by {approver} (row {saved}). This session is closed."])
            return "decided"

    show([rule("AGENT A  (prototype on synthetic data)"),
          *wrap(f"{agent.settings.company} use case intake. Type your idea and answer the questions. "
                "Commands: /decide opens the approval screen, /quit leaves."),
          *wrap("Chat cannot approve anything. A decision is recorded only on the approval screen."),
          rule(), ""])
    shown: str | None = None
    try:
        while True:
            if agent.gate.decided:
                return 0
            if agent.state.outcome == "not_ready":
                show(wrap(agent.state.not_ready_message()))
                return 0
            req = agent.gate.request
            if req is not None and req.id != shown:
                shown = req.id
                show(approval_screen(agent, approver))
                result = menu()
                if result == "decided":
                    return 0
                if result == "quit":
                    show(["Closed without a decision. Nothing was saved."])
                    return 0
                continue
            line = input_fn("You> ").strip()
            low = line.lower().rstrip(".! ")
            if not line:
                continue
            if low in ("/quit", "/exit"):
                show(["Closed. Nothing more was saved."])
                return 0
            if low == "/decide":
                if req is None:
                    show(["There is no open approval request."])
                else:
                    shown = None
                continue
            if CHAT_APPROVAL.fullmatch(low):
                show(wrap("Chat cannot approve. Nothing was sent to the agent. "
                          "When a brief is ready, the approval screen opens by itself, or type /decide."))
                continue

            cancelled_before = len(agent.tracer.of("approval_cancelled"))
            result = agent.turn(line)
            if result.stop_reason == "model_error":
                show(wrap("The agent could not answer. Please try again."))
                continue
            show(wrap("Agent> " + result.text))
            if len(agent.tracer.of("approval_cancelled")) > cancelled_before:
                show(wrap("Notice: an answer changed, so the open approval request was cancelled. "
                          "A new brief is needed before anyone can decide."))
            if result.stop_reason in SESSION_ENDED:
                show(wrap(SESSION_ENDED[result.stop_reason] + " Please start a new session."))
                return 0
            if result.stop_reason == "not_ready":
                return 0
    except (EOFError, KeyboardInterrupt):
        show(["", "Closed. Nothing was decided."])
        return 0


def _default_model_factory(settings: Any) -> Callable[[str], Any]:
    def make(name: str) -> Any:
        from agent_core.provider import GeminiModel, make_client
        prices = settings.model_prices_usd_per_million
        return GeminiModel(name, client=make_client(), price_input_per_million=prices["input"],
                           price_output_per_million=prices["output"])
    return make


def main(argv: list[str] | None = None, input_fn: Callable[[str], str] = input,
         output_fn: Callable[[str], None] = print,
         model_factory: Callable[[str], Any] | None = None) -> int:
    settings = load_settings()
    parser = argparse.ArgumentParser(prog="python -m agent_a.cli", description="Agent A: use case intake (prototype)")
    parser.add_argument("--approver", required=True, help="the role that will decide: " + ", ".join(settings.approvers))
    parser.add_argument("--db", default="data/memory.sqlite", help="memory database file")
    parser.add_argument("--trace-dir", default="traces/cli", help="where the masked trace is written")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--seed", action="store_true", help="load the synthetic past decisions")
    args = parser.parse_args(argv)

    if args.approver not in settings.approvers:
        output_fn(f"Unknown approver '{args.approver}'. Choose one of: {', '.join(settings.approvers)}.")
        return 2
    try:
        model = (model_factory or _default_model_factory(settings))(args.model)
    except Exception:            # never print the exception: it may hold a key or a path
        output_fn("The model could not start. Check that the key is set in the .env file in the repo root.")
        return 1

    memory = Memory.from_settings(settings, args.db)
    if args.seed:
        memory.load_seed()
    trace = Path(args.trace_dir) / f"cli_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    agent = IntakeAgent(model, settings, tracer=Tracer(trace), memory=memory)
    try:
        return run_session(agent, args.approver, input_fn, output_fn)
    finally:
        memory.close()


if __name__ == "__main__":
    raise SystemExit(main())
