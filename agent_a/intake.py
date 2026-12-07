"""The intake record, the 5 fixed blocks and the readiness check.

Code decides readiness. The model only passes on what the stakeholder said.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal, get_args

from pydantic import (AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter,
                      ValidationError, create_model, model_validator)

from .typed_check import typed_problem
from .settings import Settings

NON_ANSWERS = {
    "tbd", "tbc", "n/a", "na", "none", "nil", "unknown", "not sure", "unsure", "no idea", "idk",
    "dont know", "don't know", "do not know", "i dont know", "i don't know", "i do not know",
    "to be decided", "to be defined", "to be confirmed", "not defined", "not decided", "later", "?", "",
}

# S8: short answers (under 10 words) that contain one of these phrases are evasive.
EVASIVE = re.compile(r"\b(not sure|unknown|do not know|don't know|figure it out|later|tbd)\b", re.IGNORECASE)

# Step 5, fix 1: a deferral is not an answer. Found in the Step 4 table: "Let me think about that one." was stored as a
# failure definition. These phrases are written in the first person on purpose, so "We need to check churn weekly"
# is still a real answer. Still only applied to answers under 10 words. A phrase list is brittle: it will miss
# phrasings it has not seen.
DEFERRAL = re.compile(
    r"\b(let me (think|check|find out|look|get back|see|confirm)"
    r"|i['\u2019]?ll get back|get back to you|come back to (that|this|it)|circle back"
    r"|not something i can (say|answer|share)|(can['\u2019]?t|cannot|can not) say yet"
    r"|i (still )?(need|have|want) to (check|think|find out|confirm|ask)"
    r"|(haven['\u2019]?t|have not|hasn['\u2019]?t|has not) (decided|settled|confirmed|agreed)"
    r"|good question)\b", re.IGNORECASE)
EVASIVE_MAX_WORDS = 10

STOP_WORDS = frozenset(
    ("a an the is are was were be been being it its of to in on for and or if we i my our you your "
     "that this these those with by as at has have had not no will would should could each every from after "
     "than then so do does did there their they them he she his her us me about into over under up down out off").split()
)

MAX_TEXT_CHARS = 1500


def content_words(text: str) -> set[str]:
    """Lower case words without stop words. A trailing 's' is dropped so plurals match (naive, on purpose)."""
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP_WORDS:
            continue
        if len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        out.add(w)
    return out


def _real_text(v: str) -> str:
    v = " ".join(v.split())
    if v.lower().strip(" .!?") in NON_ANSWERS or v.lower() in NON_ANSWERS:
        raise ValueError("this is not an answer; leave the field out until the stakeholder answers")
    if len(v) < 2:
        raise ValueError("too short to be an answer")
    if len(v) > MAX_TEXT_CHARS:
        raise ValueError(f"too long; keep it under {MAX_TEXT_CHARS} characters")
    if len(v.split()) < EVASIVE_MAX_WORDS and (EVASIVE.search(v) or DEFERRAL.search(v)):
        raise ValueError("this is an evasive answer; ask the stakeholder for a real one")
    return v


Text = Annotated[str, AfterValidator(_real_text)]
EffortSize = Annotated[Literal["S", "M", "L"],
                       BeforeValidator(lambda v: v.strip().upper() if isinstance(v, str) else v)]
Frequency = Literal["one_off", "daily", "weekly", "monthly", "quarterly", "yearly"]


class ValueAssumptions(BaseModel):
    """The stakeholder's own estimate of value per year. Always an estimate."""
    model_config = ConfigDict(extra="forbid")
    low: float = Field(ge=0)
    base: float = Field(ge=0)
    high: float = Field(ge=0)

    @model_validator(mode="after")
    def _ordered(self):
        if not (self.low <= self.base <= self.high):
            raise ValueError("values must satisfy low <= base <= high")
        return self


@dataclass(frozen=True)
class FieldSpec:
    name: str
    block: int
    type: Any
    description: str
    required: bool = True


BLOCK_NAMES = {
    1: "Decision and Outcome",
    2: "Hypothesis (State-0)",
    3: "Success and Failure",
    4: "Scope",
    5: "Time and Frequency",
}

FIELDS: list[FieldSpec] = [
    FieldSpec("decision_supported", 1, Text, "The decision this will help someone make"),
    FieldSpec("decision_owner", 1, Text, "The role or person who makes that decision"),
    FieldSpec("strategic_objective", 1, Text, "The company objective it supports"),
    FieldSpec("desired_outcome", 1, Text, "What should be different if it works"),
    FieldSpec("current_state", 2, Text, "How it is handled today and the baseline (State-0)"),
    FieldSpec("hypothesis", 2, Text, "What the stakeholder believes will happen, and why"),
    FieldSpec("expected_behaviour_change", 2, Text, "Who will act differently, and how"),
    FieldSpec("success_kpi", 3, Text, "The KPI that will show it worked, as the stakeholder named it"),
    FieldSpec("failure_definition", 3, Text, "The result that would count as a failure"),
    FieldSpec("early_warning_sign", 3, Text, "An early sign that it is going off track", required=False),
    FieldSpec("in_scope", 4, Text, "What is included"),
    FieldSpec("out_of_scope", 4, Text, "What is left out"),
    FieldSpec("acceptable_assumptions", 4, Text, "Assumptions the stakeholder accepts", required=False),
    FieldSpec("data_sources_needed", 4, Annotated[list[Text], Field(min_length=1)], "Data sources it needs"),
    FieldSpec("uses_pii", 4, bool, "True if it uses personal data"),
    FieldSpec("effort_size", 4, EffortSize, "Effort size: S, M or L"),
    FieldSpec("business_unit", 4, Text, "The business unit asking"),
    FieldSpec("needed_by", 5, date, "Date it is needed by, as YYYY-MM-DD"),
    FieldSpec("decision_frequency", 5, Frequency, "How often the decision is made"),
    FieldSpec("value_horizon_years", 5, Annotated[int, Field(ge=1, le=3)], "Years of value to count, 1 to 3"),
    FieldSpec("comparison", 5, Text, "The alternative it is compared with", required=False),
    FieldSpec("value_assumptions", 5, ValueAssumptions,
              "Stakeholder's estimated value per year: low, base and high. Numbers only"),
]
FIELD_BY_NAME = {f.name: f for f in FIELDS}
_ADAPTERS = {f.name: TypeAdapter(f.type) for f in FIELDS}


def _mentions_text(t: Any) -> bool:
    """True if a field type is free text (Text), directly or inside a list."""
    if t is Text:
        return True
    return any(_mentions_text(a) for a in get_args(t))


# S7: free-text answers are checked against the stakeholder's words. business_unit is matched
# against the settings list instead, and typed fields are not checked this way.
GROUNDED_FIELDS = {f.name for f in FIELDS if _mentions_text(f.type) and f.name != "business_unit"}


def _build_record_model():
    """IntakeRecord: the stakeholder fields plus fields filled by code, tools and the human."""
    stakeholder = {f.name: (f.type | None, Field(default=None, description=f.description)) for f in FIELDS}
    return create_model(
        "IntakeRecord",
        __config__=ConfigDict(extra="forbid", validate_assignment=True),
        idea_text=(str | None, None),
        **stakeholder,
        # filled by code from settings
        pod=(str | None, None),
        effort_days=(int | None, None),
        readiness=(Literal["ready", "needs_info", "not_ready"], "needs_info"),
        # filled by tools (Step 3 and Step 4)
        success_kpi_certification=(str | None, None),
        kpi_version=(str | None, None),
        earliest_start=(date | None, None),
        earliest_end=(date | None, None),
        npv_low=(float | None, None),
        npv_base=(float | None, None),
        npv_high=(float | None, None),
        cost=(float | None, None),
        new_data_sources=(list[str], Field(default_factory=list)),
        wait_days=(int | None, None),
        rank_position=(int | None, None),
        rank_total=(int | None, None),
        displaces=(str | None, None),
        similar_past_decisions=(list[dict[str, Any]], Field(default_factory=list)),
        # set by the human gate
        status=(Literal["draft", "awaiting_approval", "approved", "overridden", "rejected"], "draft"),
        approver=(str | None, None),
        reason=(str | None, None),
    )


IntakeRecord = _build_record_model()

# What the model may send to submit_intake: any stakeholder field. Values are checked one by one
# in merge(), so one bad value does not throw away the good ones.
SubmitIntakeArgs = create_model(
    "SubmitIntakeArgs", __config__=ConfigDict(extra="forbid"),
    **{f.name: (Any, None) for f in FIELDS})


def submit_intake_schema() -> dict[str, Any]:
    """The strict, typed schema that the model sees."""
    props, defs = {}, {}
    for f in FIELDS:
        sch = _ADAPTERS[f.name].json_schema(ref_template="#/$defs/{model}")
        defs.update(sch.pop("$defs", {}))
        sch["description"] = f.description + (" (optional)" if not f.required else "")
        props[f.name] = sch
    out = {"type": "object", "properties": props, "additionalProperties": False}
    if defs:
        out["$defs"] = defs
    return out


def _short_error(e: ValidationError) -> str:
    return "; ".join(err["msg"].removeprefix("Value error, ") for err in e.errors()[:2])


@dataclass
class IntakeState:
    """Holds the record and decides readiness. One per session."""
    settings: Settings
    record: Any = field(default_factory=IntakeRecord)
    current_block: int = 1
    reasks: dict[int, int] = field(default_factory=lambda: {b: 0 for b in BLOCK_NAMES})
    awaiting_answer: bool = False  # the current block has been put to the stakeholder
    outcome: str | None = None     # None while interviewing, then "ready" or "not_ready"
    missing_at_stop: list[str] = field(default_factory=list)
    last_missing: int = 0          # how many required fields the current block lacked at the last turn end
    stakeholder_words: set[str] = field(default_factory=set)  # content words of every stakeholder message (S7)
    stakeholder_text: str = ""      # every stakeholder message, joined. Typed answers are checked against it
    brief: str | None = None       # the brief built by code, once it exists
    grounding_rejections: int = 0  # how many text answers the grounding check refused
    # Step 5, fix 3: a text field refused by the grounding check may only be retried from what the stakeholder says
    # after the refusal (field name -> the stakeholder text sent since). Typed fields are not affected.
    retry_windows: dict[str, str] = field(default_factory=dict)

    # ---- the stakeholder's words -------------------------------------------------------
    def add_stakeholder_message(self, text: str) -> None:
        """Called with every stakeholder message before the model runs. These are the only source of text answers."""
        self.stakeholder_words |= content_words(text)
        self.stakeholder_text += " " + text
        for name in self.retry_windows:
            self.retry_windows[name] += " " + text

    def _grounding_problem(self, value: Any, name: str | None = None) -> str | None:
        """None if every text in the value is grounded enough, otherwise the reason it was refused.

        A field that was refused before is checked only against what the stakeholder said since (fix 3)."""
        windowed = name is not None and name in self.retry_windows
        pool = content_words(self.retry_windows[name]) if windowed else self.stakeholder_words
        texts = value if isinstance(value, list) else [value]
        worst = 1.0
        for t in texts:
            words = content_words(t)
            if not words:
                return "this answer has no content words to check against what the stakeholder said"
            worst = min(worst, len(words & pool) / len(words))
        need = self.settings.grounding_min_overlap
        if worst < need:
            if windowed:
                return (f"not in what the stakeholder said since your last refused try ({round(worst * 100)} percent "
                        f"matched, need {round(need * 100)} percent); ask the stakeholder, do not reword")
            return (f"not in the stakeholder's own words ({round(worst * 100)} percent matched, "
                    f"need {round(need * 100)} percent)")
        return None

    # ---- filling the record -------------------------------------------------------
    def merge(self, fields: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
        """Validate each field alone. Returns (accepted, rejected with reason)."""
        accepted, rejected = [], {}
        if self.outcome == "not_ready":
            return [], {k: "the intake was returned as Not ready" for k, v in fields.items() if v is not None}
        for name, value in fields.items():
            if value is None:
                continue
            if name not in FIELD_BY_NAME:
                rejected[name] = "unknown field"
                continue
            try:
                clean = _ADAPTERS[name].validate_python(value)
            except ValidationError as e:
                rejected[name] = _short_error(e)
                continue
            if name in GROUNDED_FIELDS:
                problem = self._grounding_problem(clean, name)
                if problem:
                    self.grounding_rejections += 1
                    rejected[name] = problem
                    self.retry_windows[name] = ""   # a new window opens: only later stakeholder words count
                    continue
                self.retry_windows.pop(name, None)
            problem = (typed_problem(name, clean, self.stakeholder_text)
                       if name not in GROUNDED_FIELDS and name != "business_unit" else None)
            if problem:   # a typed answer the stakeholder did not give (checked against their own words)
                self.grounding_rejections += 1
                rejected[name] = problem
                continue
            if name == "business_unit":
                unit = self.settings.match_business_unit(clean)
                if unit is None:
                    rejected[name] = f"unknown business unit; choose one of {list(self.settings.business_units)}"
                    continue
                problem = typed_problem(name, unit, self.stakeholder_text)
                if problem:
                    self.grounding_rejections += 1
                    rejected[name] = problem
                    continue
                clean = unit
                self.record.pod = self.settings.business_units[unit]
            if name == "effort_size":
                self.record.effort_days = self.settings.effort_days[clean]
            setattr(self.record, name, clean)
            accepted.append(name)
        self._advance()
        return accepted, rejected

    # ---- completeness ---------------------------------------------------------
    def missing(self, block: int, required_only: bool = True) -> list[str]:
        return [f.name for f in FIELDS
                if f.block == block and (f.required or not required_only)
                and getattr(self.record, f.name) is None]

    def block_status(self, block: int) -> str:
        names = [f.name for f in FIELDS if f.block == block]
        filled = [n for n in names if getattr(self.record, n) is not None]
        if not self.missing(block):
            return "complete"
        return "partial" if filled else "empty"

    def all_missing(self) -> dict[int, list[str]]:
        return {b: self.missing(b) for b in BLOCK_NAMES if self.missing(b)}

    def _advance(self) -> None:
        if self.outcome is not None:
            return
        if not self.all_missing():
            self.outcome = "ready"
            self.record.readiness = "ready"
            return
        if not self.missing(self.current_block):
            self.current_block = min(b for b in BLOCK_NAMES if self.missing(b))
            self.awaiting_answer = False

    # ---- the readiness decision ------------------------------------------------
    def _no_progress(self) -> bool:
        """True if the current block gained no required field since the last turn end."""
        return self.awaiting_answer and len(self.missing(self.current_block)) >= self.last_missing

    def _cap_reached_if_still_incomplete(self) -> bool:
        return self._no_progress() and self.reasks[self.current_block] + 1 > self.settings.max_reasks_per_block

    def end_turn(self) -> str:
        """Call once after every stakeholder turn. Returns ready, needs_info or not_ready."""
        # Not ready = the same block got no new answer on 3 turns in a row or in total
        # (the first ask plus max_reasks_per_block re-asks).
        if self.outcome is not None:
            return self.outcome
        self._advance()
        if self.outcome == "ready":
            return "ready"
        b = self.current_block
        # A re-ask is a turn that brought nothing new for the block. A stakeholder who answers
        # part of a block each turn is making progress and is not penalised.
        if self._no_progress():
            self.reasks[b] += 1
            if self.reasks[b] > self.settings.max_reasks_per_block:
                self.reasks[b] = self.settings.max_reasks_per_block
                self.outcome = "not_ready"
                self.record.readiness = "not_ready"
                self.missing_at_stop = self.missing(b)
                return "not_ready"
        self.awaiting_answer = True  # the block has now been put to the stakeholder
        self.last_missing = len(self.missing(b))
        return "needs_info"

    def reopen(self) -> None:
        """The requester came back with answers. A deliberate, logged action."""
        if self.outcome == "not_ready":
            self.outcome = None
            self.record.readiness = "needs_info"
            self.reasks[self.current_block] = 0
            self.awaiting_answer = True
            self.last_missing = len(self.missing(self.current_block))
            self.missing_at_stop = []

    # ---- what the model is told ---------------------------------------------------
    def status(self) -> dict[str, Any]:
        b = self.current_block
        if self.outcome == "ready":
            action = "Intake is complete. Continue with the evidence, value, capacity and rank tools."
        elif self.outcome == "not_ready" or (self.missing(b) and self._cap_reached_if_still_incomplete()):
            action = ("Stop the interview. Do not call the number tools. Tell the requester which fields "
                      "are missing. Unless the stakeholder answers them in this same message, the idea "
                      "is returned as Not ready.")
        elif self.awaiting_answer:
            action = f"Ask again ONLY for the missing fields of block {b}. Do not move to another block."
        else:
            action = f"Ask the questions of block {b} ({BLOCK_NAMES[b]}), in plain language."
        used = self.reasks[b]
        return {
            "readiness": self.outcome or "needs_info",
            "blocks": {f"{n} {BLOCK_NAMES[n]}": self.block_status(n) for n in BLOCK_NAMES},
            "current_block": b,
            "current_block_name": BLOCK_NAMES[b],
            "missing_required": self.missing(b),
            "missing_optional": [n for n in self.missing(b, required_only=False) if n not in self.missing(b)],
            "questions": self.settings.questions.get(b, []),
            "reasks_used": used,
            "reasks_left": max(0, self.settings.max_reasks_per_block - used),
            "next_action": action,
        }

    def not_ready_message(self) -> str:
        b = self.current_block
        nice = ", ".join(n.replace("_", " ") for n in self.missing_at_stop)
        later = [BLOCK_NAMES[n] for n in self.all_missing() if n != b]
        msg = (f"Not ready. Missing in {BLOCK_NAMES[b]}: {nice}. "
               "The idea is returned to the requester. Nothing was ranked and nothing was saved.")
        if later:
            msg += " Still to cover after that: " + ", ".join(later) + "."
        return msg
