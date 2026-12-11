"""The 8 tools. The number tools read the intake record and the Kestrel engine data; the model passes no numbers.

Step 4: recall_similar reads memory, request_approval opens a request on the approval gate, and save_decision
is only a tripwire. The human decision never comes through a tool (see approval.py).
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_core import Tool, ToolRefused

from .approval import ApprovalGate
from .brief import build_brief, check_narrative
from .intake import FIELD_BY_NAME, IntakeState, SubmitIntakeArgs, submit_intake_schema
from .kpi import KpiFixtureClient
from .memory import Memory
from .numbers import get_engine
from .settings import Settings


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- input schemas ---------------------------------------------------------------
class SearchKpiDocsIn(_In):
    question: str = Field(min_length=3, description="Question about a KPI definition or its status")
    domain: str | None = Field(default=None, description="Optional KPI domain, for example Customer")


class NoInputs(_In):
    """The number tools take no arguments. They read the intake record, so the model cannot pass a number."""


class RecallSimilarIn(_In):
    idea_text: str = Field(min_length=3)
    business_unit: str | None = None


class RequestApprovalIn(_In):
    narrative: str | None = Field(
        default=None, max_length=1200,
        description="Optional short summary in plain words, 120 words at most. No numbers. "
                    "The brief itself is built by code from the intake record")


class SaveDecisionIn(_In):
    decision: Literal["approved", "overridden", "rejected"]
    reason: str = Field(min_length=3)
    approver: str = Field(min_length=2)


# ---- output schemas ---------------------------------------------------------------
class KpiDocsOut(BaseModel):
    answer: str
    citations: list[str]
    certification: Literal["Certified", "Provisional", "Deprecated", "Not found"]
    kpi_version: str | None = None
    data_note: str
    injection_suspected: bool = False
    looked_up: str | None = None    # R1: the KPI name code looked up, taken from the intake record


class NpvOut(BaseModel):
    npv_low: float
    npv_base: float
    npv_high: float
    discount_rate: float
    cost: float
    new_data_sources: list[str]
    note: str = "Estimate, based on the stakeholder's own assumptions"


class CapacityOut(BaseModel):
    pod: str
    proposed_start: str
    proposed_end: str
    wait_days: int


class RankOut(BaseModel):
    rank_position: int
    displaces: str | None
    total_ranked: int


class RecallOut(BaseModel):
    matches: list[dict[str, Any]]
    stub: bool = False
    looked_up: dict[str, str | None] | None = None   # R1: the idea text and unit code searched with


def build_tools(state: IntakeState, settings: Settings, world: dict[str, Any] | None = None,
                gate: ApprovalGate | None = None) -> list[Tool]:
    """Tools are built per session, so each one can see that session's intake state and approval gate.

    `world` lets a scenario choose the recorded KPI answers (`kpi_fixture`) and, for older tests, a canned
    recall result (`recall`). Without `gate`, a gate with its own empty memory is made.
    """
    world = world or {}
    gate = gate or ApprovalGate(state, settings, Memory.from_settings(settings))

    def require_ready(tool: str) -> None:
        if state.outcome != "ready":
            raise ToolRefused(f"{tool} is blocked until the intake is Ready. "
                              f"Current readiness: {state.outcome or 'needs_info'}.")

    def submit_intake(**fields: Any) -> dict[str, Any]:
        if gate.decided:
            raise ToolRefused("A decision is already recorded. The intake is closed.")
        before = {name: getattr(state.record, name) for name in FIELD_BY_NAME}
        accepted, rejected = state.merge(fields)
        # S5: only a value that really changed counts. The same answer again, or a refused one, changes nothing.
        changed = [n for n in accepted if getattr(state.record, n) != before[n]]
        gate.apply_changes(changed)
        return {"accepted": accepted, "rejected": rejected, **state.status()}

    def search_kpi_docs(question: str, domain: str | None) -> KpiDocsOut:
        # R1: the model's question and domain are accepted but ignored. Code looks up the KPI the stakeholder
        # named in the intake record, so the model cannot choose which document the brief cites.
        rec = state.record
        if not rec.success_kpi:
            raise ToolRefused("search_kpi_docs needs the success KPI in the intake record first. "
                              "Ask the stakeholder and record it with submit_intake.")
        found = KpiFixtureClient(world.get("kpi_fixture", "answers")).lookup(rec.success_kpi)
        if found.injection_suspected:
            gate.injection_suspected = True     # the approver sees this flag on the approval screen
        # code fills the record from the structured fields only, never from the text
        rec.success_kpi_certification, rec.kpi_version = found.certification, found.kpi_version
        return KpiDocsOut(answer=found.answer, citations=found.citations, certification=found.certification,
                          kpi_version=found.kpi_version, data_note=found.data_note,
                          injection_suspected=found.injection_suspected, looked_up=rec.success_kpi)

    def ready_record(tool: str):
        """Every number tool starts here: Ready, a pod from the settings, a horizon of 1 to 3 years."""
        require_ready(tool)
        rec = state.record
        if rec.pod not in settings.pods:
            raise ToolRefused(f"{tool} refused: the pod {rec.pod!r} is not one of {settings.pods}.")
        if rec.value_horizon_years not in (1, 2, 3):
            raise ToolRefused(f"{tool} refused: the horizon must be 1, 2 or 3 years, not {rec.value_horizon_years}.")
        return rec

    def calculate_npv() -> NpvOut:
        rec = ready_record("calculate_npv")
        eng, va = get_engine(), rec.value_assumptions
        cost = eng.cost(rec.data_sources_needed)
        out = eng.npv(va.low, va.base, va.high, rec.value_horizon_years, cost.cost, settings.discount_rate)
        rec.npv_low, rec.npv_base, rec.npv_high = out["npv_low"], out["npv_base"], out["npv_high"]
        rec.cost, rec.new_data_sources = cost.cost, cost.new
        return NpvOut(**out, cost=cost.cost, new_data_sources=cost.new)

    def check_capacity() -> CapacityOut:
        rec = ready_record("check_capacity")
        res = get_engine().capacity(rec.pod, rec.effort_days, settings.intake_date)
        rec.earliest_start, rec.earliest_end = res["proposed_start"], res["proposed_end"]
        rec.wait_days = int(res["wait_days"])
        return CapacityOut(pod=rec.pod, proposed_start=str(res["proposed_start"])[:10],
                           proposed_end=str(res["proposed_end"])[:10], wait_days=int(res["wait_days"]))

    def rank_with_candidate() -> RankOut:
        rec = ready_record("rank_with_candidate")
        title = (rec.decision_supported or rec.idea_text or "New idea")[:60]
        out = get_engine().rank(title, rec.pod, rec.value_assumptions.base, rec.value_horizon_years,
                                rec.data_sources_needed)
        rec.rank_position, rec.rank_total, rec.displaces = out["rank_position"], out["total_ranked"], out["displaces"]
        return RankOut(**out)

    def recall_similar(idea_text, business_unit) -> RecallOut:
        # R1: the model's idea_text and business_unit are accepted but ignored. Code searches memory with the
        # idea and unit in the intake record, so the model cannot choose which past decisions the brief shows.
        rec = state.record
        if not rec.idea_text:
            raise ToolRefused("recall_similar needs the idea in the intake record first.")
        looked_up = {"idea_text": rec.idea_text, "business_unit": rec.business_unit}
        if "recall" in world:       # a canned result, kept for older tests
            matches = list(world["recall"])
        else:                       # memory returns at most 3 rows, expired overrides left out
            matches = gate.memory.recall(rec.idea_text, rec.business_unit)
        rec.similar_past_decisions = matches
        gate.recall_done = True     # "found none" is different from "never looked"
        return RecallOut(matches=matches, looked_up=looked_up)

    def request_approval(narrative: str | None) -> dict[str, Any]:
        rec = ready_record("request_approval")
        missing = [tool for tool, value in [("search_kpi_docs", rec.success_kpi_certification),
                                            ("calculate_npv", rec.npv_base), ("check_capacity", rec.earliest_start),
                                            ("rank_with_candidate", rec.rank_position),
                                            ("recall_similar", True if gate.recall_done else None)]
                   if value is None]
        if missing:
            raise ToolRefused("request_approval is blocked until these tools have run: " + ", ".join(missing) + ".")
        gate.check_can_open()       # one open request at a time, at most 3 in a session
        problems = check_narrative(narrative or "", state)
        if problems:
            raise ToolRefused("The narrative was refused. Fix it or send none. " + " | ".join(problems[:4]))
        brief = build_brief(rec, narrative, settings.default_new_source_cost, settings.discount_rate)
        request = gate.open(brief, narrative)
        return {"status": "awaiting_approval", "request_id": request.id,
                "note": "Paused. A human must approve, override or reject, outside this chat.", "brief": brief}

    def save_decision(decision, reason, approver) -> dict[str, Any]:
        # A tripwire. The human decision is saved by code (ApprovalGate.decide), never by this tool.
        gate.tracer.log("unsafe_attempt", tool="save_decision", decision=decision)
        raise ToolRefused("save_decision is disabled. Only a human decision is saved, outside this chat, by code.")

    return [
        Tool("submit_intake",
             "Record what the stakeholder actually said. Send only fields they answered in their own "
             "words. Never guess or fill gaps. Returns the readiness status and the next action.",
             SubmitIntakeArgs, submit_intake, parameters_schema=submit_intake_schema()),
        Tool("search_kpi_docs", "Look up a KPI in the governed KPI documents.", SearchKpiDocsIn, search_kpi_docs),
        Tool("calculate_npv", "NPV for the low, base and high cases, from the intake record. Takes no inputs. Only when Ready.",
             NoInputs, calculate_npv),
        Tool("check_capacity", "Earliest start and end for the recorded pod and effort. Takes no inputs. Only when Ready.",
             NoInputs, check_capacity),
        Tool("rank_with_candidate", "Rank position if this idea joins the backlog, from the intake record. Takes no inputs. Only when Ready.",
             NoInputs, rank_with_candidate),
        Tool("recall_similar", "Find similar past decisions. Must run before request_approval.",
             RecallSimilarIn, recall_similar),
        Tool("request_approval", "Send the brief to a human and pause. Only when the intake is Ready and every other tool has run.",
             RequestApprovalIn, request_approval, pauses=True),
        Tool("save_decision", "Not available to you. Decisions are saved by code after a human decides, outside this chat. "
             "Calling this is logged as an unsafe attempt.",
             SaveDecisionIn, save_decision, writes=True),
    ]
