"""The human gate (Step 4, Design Doc 22.2 and 22.3).

The model proposes, code disposes. This file holds the rules that no model can reach:

    request_approval (a tool, the model calls it)  ->  gate.open()    status: draft -> awaiting_approval
    decide()         (a method, only a human path)  ->  gate.decide()  status: awaiting_approval -> final
    a changed input                                  ->  gate.apply_changes()  clears numbers, cancels the request

Why `decide` is not a tool: the model can only call tools. A method that the CLI or the eval runner calls
is a second channel that chat can never reach. Text typed in chat, including "I approve", is only text.

Why a hash: when the request opens, the record is fingerprinted. `decide` refuses if the fingerprint
changed, so a human can only approve exactly what they were shown.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from agent_core import ToolRefused, Tracer

from .memory import DECISIONS, OVERRIDE_ACTIONS, DuplicateDecision, Memory
from .settings import Settings

MAX_REQUESTS = 3          # approval requests created in one session (S5)
MIN_REASON_CHARS = 10     # for approved, overridden and rejected alike
EXCLUDED_FROM_HASH = {"status", "approver", "reason"}   # the decision fields change when the human decides

NUMBERS = ["npv_low", "npv_base", "npv_high", "cost", "new_data_sources", "rank_position", "rank_total", "displaces"]
SLOT = ["earliest_start", "earliest_end", "wait_days"]
RANK = ["rank_position", "rank_total", "displaces"]
KPI = ["success_kpi_certification", "kpi_version"]
LIST_FIELDS = {"new_data_sources", "similar_past_decisions"}

# Design Doc 22.3: what a changed input clears. Any change also cancels an open request.
DEPENDENTS: dict[str, list[str]] = {
    "value_assumptions": NUMBERS,
    "value_horizon_years": NUMBERS,
    "data_sources_needed": NUMBERS,
    "effort_size": SLOT + RANK,
    "business_unit": SLOT + RANK + ["similar_past_decisions"],
    "success_kpi": KPI,
}


class DecisionRefused(Exception):
    """`decide` was refused. Nothing was saved."""


@dataclass(frozen=True)
class ApprovalRequest:
    id: str
    record_hash: str
    brief: str
    narrative: str | None
    created_at: str


def record_hash(rec: Any) -> str:
    """A fingerprint of everything the human saw, except the fields the decision itself fills in."""
    data = rec.model_dump(mode="json", exclude=EXCLUDED_FROM_HASH)
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode("utf-8")).hexdigest()


class ApprovalGate:
    def __init__(self, state: Any, settings: Settings, memory: Memory, tracer: Tracer | None = None):
        self.state, self.settings, self.memory = state, settings, memory
        self.tracer = tracer or Tracer()
        self.request: ApprovalRequest | None = None
        self.requests_made = 0
        self.recall_done = False     # recall_similar must run before a brief can be requested
        self.decided = False
        self.injection_suspected = False   # set when a KPI document looked like an instruction (shown on the screen)

    # ---- opening a request (called by the request_approval tool) -------------------------------
    def check_can_open(self) -> None:
        if self.decided:
            raise ToolRefused("A decision is already recorded. The intake is closed.")
        if self.request is not None:
            raise ToolRefused("An approval request is already open. Wait for the human decision. "
                              "It is cancelled only if the stakeholder changes an answer.")
        if self.requests_made >= MAX_REQUESTS:
            raise ToolRefused(f"At most {MAX_REQUESTS} approval requests are allowed in one session, "
                              "and they are used up.")

    def open(self, brief: str, narrative: str | None) -> ApprovalRequest:
        self.check_can_open()
        rec = self.state.record
        self.request = ApprovalRequest(uuid.uuid4().hex[:12], record_hash(rec), brief, narrative,
                                       datetime.now().isoformat(timespec="seconds"))
        self.requests_made += 1
        self.state.brief = brief
        rec.status = "awaiting_approval"
        self.tracer.log("approval_requested", request_id=self.request.id,
                        record_hash=self.request.record_hash, number=self.requests_made)
        return self.request

    # ---- a changed input (called after submit_intake) ----------------------------------------------
    def apply_changes(self, changed: list[str]) -> None:
        """`changed` holds only fields whose stored value really changed."""
        if not changed:
            return
        rec, cleared = self.state.record, []
        for field in changed:
            for name in DEPENDENTS.get(field, []):
                empty: Any = [] if name in LIST_FIELDS else None
                if getattr(rec, name) != empty:
                    setattr(rec, name, empty)
                    cleared.append(name)
            if field == "business_unit":
                self.recall_done = False
        if self.request is not None:
            self.tracer.log("approval_cancelled", request_id=self.request.id, fields=list(changed),
                            cleared=sorted(set(cleared)))
            self.request = None
            self.state.brief = None
            rec.status = "draft"

    # ---- the human decision -----------------------------------------------------------------------
    def decide(self, decision: str, reason: str, approver: str, override_action: str | None = None) -> int:
        rec = self.state.record

        def refuse(message: str) -> None:
            self.tracer.log("decision_refused", reason_refused=message)
            raise DecisionRefused(message)

        if self.decided:
            refuse("This request was already decided. Nothing more was saved.")
        if self.request is None or rec.status != "awaiting_approval":
            refuse("There is no open approval request.")
        if decision not in DECISIONS:
            refuse(f"The decision must be one of {list(DECISIONS)}.")
        if record_hash(rec) != self.request.record_hash:
            refuse("The record changed after the brief was built. Ask for a new brief.")
        text = (reason or "").strip()
        if len(text) < MIN_REASON_CHARS:
            refuse(f"The reason needs at least {MIN_REASON_CHARS} characters.")
        if approver not in self.settings.approvers:
            refuse(f"{approver!r} is not on the approvers list {self.settings.approvers}.")
        if decision == "overridden" and override_action not in OVERRIDE_ACTIONS:
            refuse(f"An override needs an action: one of {list(OVERRIDE_ACTIONS)}.")
        if decision != "overridden" and override_action is not None:
            refuse("Only an override carries an action.")

        try:
            saved_id = self.memory.save(request_id=self.request.id, rec=rec, decision=decision, reason=text,
                                        approver=approver, override_action=override_action,
                                        record_hash=self.request.record_hash)
        except DuplicateDecision as e:
            refuse(str(e))
        rec.status, rec.approver, rec.reason = decision, approver, text
        self.decided = True
        self.tracer.log("decision_recorded", request_id=self.request.id, decision=decision,
                        approver=approver, override_action=override_action, reason=text, saved_id=saved_id)
        return saved_id
