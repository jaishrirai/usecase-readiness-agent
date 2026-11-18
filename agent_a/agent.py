"""IntakeAgent: wires the loop, the tools and the readiness check for one session."""
from __future__ import annotations

from agent_core import Limits, Model, Session, ToolRegistry, Tracer, TurnResult, run_turn

from .intake import IntakeState
from .prompts import build_system_prompt
from .settings import Settings, load_settings
from .tools import build_tools

_NO_COUNT = {"model_error", "max_steps_total", "max_cost", "max_turns"}


class IntakeAgent:
    def __init__(self, model: Model, settings: Settings | None = None,
                 tracer: Tracer | None = None, limits: Limits | None = None,
                 world: dict | None = None):
        self.settings = settings or load_settings()
        self.model = model
        self.session = Session(limits=limits or self.settings.make_limits())
        self.tracer = tracer or Tracer()
        self.tracer.run_id = self.tracer.run_id or self.session.run_id
        self.state = IntakeState(self.settings)
        self.session.state["intake"] = self.state
        self.session.messages.append({"role": "system", "content": build_system_prompt(self.settings)})
        self.registry = ToolRegistry(build_tools(self.state, self.settings, world))

    def turn(self, user_message: str) -> TurnResult:
        if self.state.outcome == "not_ready":
            return TurnResult(self.state.not_ready_message(), "not_ready", 0)
        if self.state.record.idea_text is None:
            self.state.record.idea_text = user_message

        result = run_turn(self.session, user_message, self.model, self.registry, self.tracer)
        if result.stop_reason in _NO_COUNT:
            return result  # the stakeholder's answer was not processed, so it is not a re-ask

        readiness = self.state.end_turn()
        self.tracer.log("readiness", readiness=readiness, current_block=self.state.current_block,
                        reasks=dict(self.state.reasks), missing=self.state.all_missing())
        if readiness == "not_ready":
            text = self.state.not_ready_message()  # written by code, not by the model
            self.session.messages.append({"role": "assistant", "content": text, "tool_calls": []})
            self.tracer.log("returned_to_requester", missing=self.state.missing_at_stop, saved=False)
            return TurnResult(text, "not_ready", result.steps)
        return result

    def reopen(self) -> None:
        """The requester returned with answers after a Not ready outcome."""
        self.state.reopen()
        self.tracer.log("reopened", current_block=self.state.current_block)
