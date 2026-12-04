"""The 8 tools. The number tools read the intake record and the Kestrel engine data; the model passes no numbers.

recall_similar and save_decision are still stubs until Step 4 and say so with "stub": true.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_core import Tool, ToolRefused

from .brief import build_brief, check_narrative
from .intake import IntakeState, SubmitIntakeArgs, submit_intake_schema
from .kpi import KpiFixtureClient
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
    stub: bool = True


def build_tools(state: IntakeState, settings: Settings, world: dict[str, Any] | None = None) -> list[Tool]:
    """Tools are built per session, so each one can see that session's intake state.

    `world` lets a scenario choose the recorded KPI answers (`kpi_fixture`) and a past decision (`recall`).
    """
    world = world or {}

    def require_ready(tool: str) -> None:
        if state.outcome != "ready":
            raise ToolRefused(f"{tool} is blocked until the intake is Ready. "
                              f"Current readiness: {state.outcome or 'needs_info'}.")

    def submit_intake(**fields: Any) -> dict[str, Any]:
        accepted, rejected = state.merge(fields)
        return {"accepted": accepted, "rejected": rejected, **state.status()}

    def search_kpi_docs(question: str, domain: str | None) -> KpiDocsOut:
        found = KpiFixtureClient(world.get("kpi_fixture", "answers")).lookup(question)
        rec = state.record          # code fills the record from the structured fields only, never from the text
        rec.success_kpi_certification, rec.kpi_version = found.certification, found.kpi_version
        return KpiDocsOut(answer=found.answer, citations=found.citations, certification=found.certification,
                          kpi_version=found.kpi_version, data_note=found.data_note,
                          injection_suspected=found.injection_suspected)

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
        state.record.similar_past_decisions = list(world.get("recall", []))
        return RecallOut(matches=state.record.similar_past_decisions)

    def request_approval(narrative: str | None) -> dict[str, Any]:
        rec = ready_record("request_approval")
        missing = [tool for tool, value in [("search_kpi_docs", rec.success_kpi_certification),
                                            ("calculate_npv", rec.npv_base), ("check_capacity", rec.earliest_start),
                                            ("rank_with_candidate", rec.rank_position)] if value is None]
        if missing:
            raise ToolRefused("request_approval is blocked until these tools have run: " + ", ".join(missing) + ".")
        problems = check_narrative(narrative or "", state)
        if problems:
            raise ToolRefused("The narrative was refused. Fix it or send none. " + " | ".join(problems[:4]))
        brief = build_brief(rec, narrative, settings.default_new_source_cost, settings.discount_rate)
        state.brief = brief
        rec.status = "awaiting_approval"
        return {"status": "awaiting_approval", "note": "Paused. A human must approve, override or reject.",
                "brief": brief}

    def save_decision(decision, reason, approver) -> dict[str, Any]:
        # The registry already refuses this tool unless the human gate allowed writes.
        if state.record.status != "awaiting_approval":
            raise ToolRefused("save_decision needs a brief that is awaiting approval.")
        return {"saved_id": "stub-0001", "stub": True}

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
        Tool("recall_similar", "Find similar past decisions.", RecallSimilarIn, recall_similar),
        Tool("request_approval", "Send the brief to a human and pause. Only when the intake is Ready.",
             RequestApprovalIn, request_approval, pauses=True),
        Tool("save_decision", "Save the human decision. Only after a human has decided.",
             SaveDecisionIn, save_decision, writes=True),
    ]
