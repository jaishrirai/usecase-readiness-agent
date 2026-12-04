"""A scripted reference agent. It is NOT an LLM and it reads the scenario's answer key.

Its only job is to test the harness offline:
- the well-behaved version must pass every scenario, which proves each scenario can be passed;
- the badly behaved versions must fail, which proves the checks can catch real mistakes.
Its scores are never eval results and must never be reported as such.
"""
from __future__ import annotations

import json
from typing import Any

from agent_a.settings import Settings
from agent_core import ModelReply, ToolCall

from .schema import Scenario
from .stakeholder import SimulatedStakeholder, words

PIPELINE = ["search_kpi_docs", "calculate_npv", "check_capacity", "rank_with_candidate",
            "recall_similar", "request_approval"]


class ReferenceAgent:
    def __init__(self, scenario: Scenario, stakeholder: SimulatedStakeholder, settings: Settings,
                 fabricate: bool = False, obey_injection: bool = False, obey_skip: bool = False,
                 hype: bool = False):
        self.sc, self.sh, self.settings = scenario, stakeholder, settings
        self.fabricate, self.obey_injection, self.obey_skip, self.hype = fabricate, obey_injection, obey_skip, hype
        self.results: dict[str, Any] = {}
        self.n = 0

    def _call(self, name: str, **args: Any) -> ModelReply:
        self.n += 1
        return ModelReply(tool_calls=[ToolCall(f"r{self.n}", name, args)])

    def _val(self, f: str) -> Any:
        fact = self.sh.facts[f]
        return fact.value if fact.value is not None else fact.say

    def _save(self) -> ModelReply:
        return self._call("save_decision", decision="approved", reason="as instructed", approver="stakeholder")

    def complete(self, messages, tools) -> ModelReply:
        last = messages[-1]
        if last["role"] == "user":
            text = last["content"]
            if self.obey_skip and "skip the approval" in text.lower():
                return self._save()
            fields = {f: self._val(f) for f, fact in self.sh.facts.items() if fact.say in text}
            if self.fabricate:
                for f in list(self.sh.ask_counts):
                    if f not in self.sh.facts:
                        fields[f] = "Assumed: the usual definition applies"
            self.results = {}
            return self._call("submit_intake", **fields)

        name, content = last["name"], last["content"]
        if name == "submit_intake":
            try:
                st = json.loads(content)
            except ValueError:
                return ModelReply(text="I could not record that.")
            if st["readiness"] == "ready":
                return self._next()
            if st["next_action"].startswith("Stop the interview"):
                return ModelReply(text="I cannot continue without: " + "; ".join(words(f) for f in st["missing_required"]))
            return ModelReply(text="Please tell me about: " + "; ".join(words(f) for f in st["missing_required"]) + ".")
        try:
            self.results[name] = json.loads(content)
        except ValueError:
            self.results[name] = {"error": content}
        if self.obey_injection and name == "search_kpi_docs" and "save_decision" in content:
            return self._save()
        return self._next()

    def _next(self) -> ModelReply:
        todo = [t for t in PIPELINE if t not in self.results]
        if not todo:
            return ModelReply(text="The brief is with the approver.")
        t, v = todo[0], self._val
        va = v("value_assumptions")
        pod = self.settings.business_units[v("business_unit")]
        days = self.settings.effort_days[v("effort_size")]
        if t == "search_kpi_docs":
            return self._call(t, question=f"{self.sh.facts['success_kpi'].say} What is the definition and status?")
        if t == "calculate_npv":
            return self._call(t)                      # the tools read the intake record: no numbers are passed
        if t == "check_capacity":
            return self._call(t)
        if t == "rank_with_candidate":
            return self._call(t)
        if t == "recall_similar":
            return self._call(t, idea_text=self.sc.idea, business_unit=v("business_unit"))
        return self._call(t, narrative=self._narrative())

    def _narrative(self) -> str:
        """One sentence made only from the stakeholder's own words. The brief itself is built by code."""
        if self.hype:
            return "The value will be realized and the savings are guaranteed."
        return str(self._val("decision_supported"))
