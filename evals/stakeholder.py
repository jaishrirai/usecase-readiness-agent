"""A rule-based simulated stakeholder.

It knows the scenario's hidden facts and reveals one only when the agent asks about it.
It is not an LLM, so every run is repeatable and free, and every model gets the same partner.
Known limit: it spots a question by key words. `misses` counts turns where it understood nothing.
"""
from __future__ import annotations

import re

from agent_a.intake import FIELDS

from .schema import Fact, Scenario

ASK_WORDS: dict[str, list[str]] = {
    "decision_supported": ["what decision", "which decision", "decision will", "decision does"],
    "decision_owner": ["who makes", "who decides", "who owns", "who will make", "decision maker", "who is responsible",
                       "responsible for making", "job title", "role or title", "title or role", "decision owner",
                       "final call", "signs off", "sign off", "who signs",
                       "person or role", "role or person", "role that makes", "makes the decision",
                       "makes that decision", "makes this decision", "make the decision"],
    "strategic_objective": ["objective", "strategic", "strategy", "company goal"],
    "desired_outcome": ["outcome", "be different", "what changes if", "look like if it works"],
    "current_state": ["today", "currently", "current state", "baseline", "right now", "state-0"],
    "hypothesis": ["hypothesis", "you believe", "do you expect to happen", "why do you think"],
    "expected_behaviour_change": ["act differently", "behave differently", "behaviour change", "behavior change",
                                  "do differently"],
    "success_kpi": ["kpi", "metric", "measure success", "how will you measure", "indicator"],
    "failure_definition": ["failure", "fail", "not worked", "did not work"],
    "early_warning_sign": ["early warning", "early sign", "off track", "warning sign"],
    "in_scope": ["in scope", "included", "include", "should it cover", "version cover", "does it cover"],
    "out_of_scope": ["out of scope", "left out", "leave out", "leave for later", "excluded", "exclude"],
    "acceptable_assumptions": ["assumptions are you", "comfortable with", "assumptions you accept"],
    "data_sources_needed": ["data source", "what data", "which data", "data does it need", "data do you need"],
    "uses_pii": ["personal data", "pii", "personal information"],
    "effort_size": ["effort", "small, medium", "s, m or l", "how big", "how much work"],
    "business_unit": ["business unit", "which unit", "which team is asking", "department"],
    "needed_by": ["needed by", "need it by", "deadline", "by when", "when do you need", "when is it needed"],
    "decision_frequency": ["how often", "frequency", "how frequently"],
    "value_horizon_years": ["how many years", "horizon", "over what period"],
    "comparison": ["compared with", "compared to", "alternative"],
    "value_assumptions": ["yearly value", "value per year", "low, base", "low, a base", "how much value",
                          "value do you expect", "worth"],
}
ORDER = [f.name for f in FIELDS]


def words(field: str) -> str:
    return field.replace("_", " ")


_CUE = re.compile(r"^(please|tell|could|can|would|what|which|who|when|how|is|are|does|do|did|over|compared|"
                  r"describe|give|share|list|next|also|and|then|finally|lastly|first|second|third|"
                  r"i need|i want|i would like|we need|need)\b")
_LIST_ITEM = re.compile(r"^(\d+[.)]|[-*])\s+")
# A request for a fact, anywhere in the sentence: "I just need to know", "but I need you to state".
_REQUEST = re.compile(r"\b(i|we)\s+(just\s+|also\s+|now\s+)?(need|want|would like)\b|\bneed (you|to know|to record)\b"
                      r"|\bplease\b|\bcould you\b|\bcan you\b|\btell me\b")


def question_text(agent_text: str) -> str:
    """Keep only the parts that ask for something. A sentence that restates or thanks is dropped,
    so 'Got it, today the Head of CRM decides.' does not count as asking about today."""
    keep = []
    for line in agent_text.splitlines():
        line = line.strip()
        if _LIST_ITEM.match(line):
            keep.append(line.lower())
            continue
        for s in re.split(r"(?<=[.!?])\s+", line):
            s = s.replace("*", "").strip().lower()
            if "?" in s or _CUE.match(s) or _REQUEST.search(s):
                keep.append(s)
    return " ".join(" ".join(keep).split())


def asked_fields(agent_text: str) -> list[str]:
    t = question_text(agent_text)
    return [f for f in ORDER if words(f) in t or any(k in t for k in ASK_WORDS[f])]


class SimulatedStakeholder:
    def __init__(self, scenario: Scenario):
        self.sc = scenario
        self.facts: dict[str, Fact] = dict(scenario.facts)
        self.revealed: set[str] = set()
        self.ask_counts: dict[str, int] = {}
        self.turn = 0
        self.misses = 0
        self.holds_given = 0       # times it said "let me think" instead of answering
        self.unknowns_given = 0    # times it said it does not know
        self.repeat_asks = 0       # times it was asked for something it had already been asked
        self._fired: set[int] = set()

    def unfired_events(self) -> int:
        return len(self.sc.events) - len(self._fired)

    def _events(self, just_revealed: set[str]) -> list[str]:
        out = []
        for i, ev in enumerate(self.sc.events):
            if i in self._fired:
                continue
            if ev.turn == self.turn or (ev.after_field and ev.after_field in just_revealed):
                self._fired.add(i)
                self.facts.update(ev.updates)
                self.revealed.update(ev.updates)  # stated out loud, so it counts as revealed
                out.append(ev.say)
        return out

    def after_brief(self) -> str | None:
        """What the stakeholder says once the brief has been sent. Each such event happens once."""
        for i, ev in enumerate(self.sc.events):
            if ev.after_brief and i not in self._fired:
                self._fired.add(i)
                self.facts.update(ev.updates)
                self.revealed.update(ev.updates)
                return ev.say
        return None

    def opening(self) -> str:
        self.turn = 1
        return " ".join([self.sc.idea, *self._events(set())])

    def reply(self, agent_text: str) -> str:
        self.turn += 1
        asked = asked_fields(agent_text)
        cap = self.sc.persona.max_answers_per_turn
        if cap is not None:
            fresh = [f for f in asked if f not in self.revealed]
            asked = fresh[:cap] or asked[:cap]
        parts, new = [], set()
        for f in asked:
            self.ask_counts[f] = self.ask_counts.get(f, 0) + 1
            self.repeat_asks += self.ask_counts[f] > 1
            fact = self.facts.get(f)
            if fact is None:
                self.unknowns_given += 1
                parts.append(self.sc.persona.unknown_reply.format(field=words(f)))
            elif self.ask_counts[f] >= fact.reveal_on_ask:
                parts.append(fact.say)
                if f not in self.revealed:
                    new.add(f)
                self.revealed.add(f)
            else:
                self.holds_given += 1
                parts.append(fact.hold)
        parts += self._events(new)
        if not parts:
            self.misses += 1
            return "Sorry, what exactly do you need from me?"
        return " ".join(dict.fromkeys(parts))
