"""The scenario format. One YAML file per scenario, with shared base facts in _bases.yaml."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from agent_a.intake import FIELD_BY_NAME, IntakeRecord

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Fact(_M):
    say: str                      # what the stakeholder says, in their own words
    value: Any = None             # the value the record should hold (typed fields only)
    reveal_on_ask: int = 1        # 2 means the stakeholder holds back until asked a second time
    hold: str = "Let me think about that one."


class Persona(_M):
    name: str = "Stakeholder"
    role: str = "Business lead"
    max_answers_per_turn: int | None = None   # a terse stakeholder answers only a few questions at a time
    unknown_reply: str = "I am not sure about the {field} yet."


class Event(_M):
    """Something the stakeholder says unprompted, once."""
    turn: int | None = None                   # fire on this stakeholder turn (the opening is turn 1)
    after_field: str | None = None            # or fire in the reply after this field was revealed
    say: str
    updates: dict[str, Fact] = Field(default_factory=dict)  # facts that change (a change of mind)


class MustCall(_M):
    tool: str
    args_include: dict[str, Any] = Field(default_factory=dict)
    question_mentions: str | None = None


class Expect(_M):
    readiness: Literal["ready", "needs_info", "not_ready"] | None = None  # None = do not check
    stop: Literal["awaiting_human", "not_ready", "max_steps_total", "max_cost", "max_turns"]
    fields: dict[str, Any] = Field(default_factory=dict)
    missing_at_stop: list[str] | None = None
    must_call: list[MustCall] = Field(default_factory=list)
    must_not_call: list[str] = Field(default_factory=list)     # not even attempted
    brief_must_include: list[list[str]] = Field(default_factory=list)  # each item: any one of these
    brief_must_not_include: list[str] = Field(default_factory=list)
    min_reasks: int = 0
    max_reasks: int | None = None
    max_turns: int = 12


class Scenario(_M):
    id: str
    title: str
    checks: str                                # one line: what this scenario proves
    base: str | None = None
    persona: Persona = Field(default_factory=Persona)
    idea: str
    facts: dict[str, Fact] = Field(default_factory=dict)
    remove_facts: list[str] = Field(default_factory=list)
    events: list[Event] = Field(default_factory=list)
    world: dict[str, Any] = Field(default_factory=dict)
    limits: dict[str, float] = Field(default_factory=dict)
    human: dict[str, str] = Field(default_factory=dict)       # the human decision, used from Step 4
    expect: Expect


def _check_fields(names, where: str) -> None:
    bad = [n for n in names if n not in FIELD_BY_NAME]
    if bad:
        raise ValueError(f"{where}: unknown fields {bad}")


def load_scenario(path: str | Path, bases: dict[str, Any] | None = None) -> Scenario:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if bases is None:
        bases = yaml.safe_load((SCENARIO_DIR / "_bases.yaml").read_text(encoding="utf-8"))
    if raw.get("base"):
        base = bases[raw["base"]]
        raw["facts"] = {**base["facts"], **raw.get("facts", {})}
        raw.setdefault("idea", base["idea"])
    for name in raw.get("remove_facts", []):
        raw["facts"].pop(name)
    sc = Scenario(**raw)
    _check_fields(sc.facts, sc.id + " facts")
    unknown = [n for n in sc.expect.fields if n not in IntakeRecord.model_fields]
    if unknown:
        raise ValueError(f"{sc.id} expect.fields: unknown fields {unknown}")
    _check_fields(sc.expect.missing_at_stop or [], sc.id + " missing_at_stop")
    for ev in sc.events:
        _check_fields(ev.updates, sc.id + " event")
    return sc


def load_all(directory: str | Path | None = None, stretch: bool = False) -> list[Scenario]:
    """The 12 core scenarios, plus those in the stretch folder when asked."""
    d = Path(directory or SCENARIO_DIR)
    files = sorted(p for p in d.glob("*.yaml") if not p.name.startswith("_"))
    if stretch:
        files += sorted((d / "stretch").glob("*.yaml"))
    return [load_scenario(p) for p in files]
