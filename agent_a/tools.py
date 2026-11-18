"""The 8 tools. Schemas are fixed from day one. Seven are stubs until Step 3 and Step 4.

A stub returns canned values and always says so with "stub": true.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_core import Tool, ToolRefused

from .intake import IntakeState, SubmitIntakeArgs, submit_intake_schema
from .settings import Settings


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---- input schemas ---------------------------------------------------------------
class SearchKpiDocsIn(_In):
    question: str = Field(min_length=3, description="Question about a KPI definition or its status")
    domain: str | None = Field(default=None, description="Optional KPI domain, for example Customer")


class CalculateNpvIn(_In):
    value_low: float = Field(ge=0, description="Estimated value per year, low case")
    value_base: float = Field(ge=0, description="Estimated value per year, base case")
    value_high: float = Field(ge=0, description="Estimated value per year, high case")
    horizon_years: int = Field(ge=1, le=10)
    cost: float = Field(ge=0, description="One-off cost")
    discount_rate: float | None = Field(default=None, ge=0, le=1, description="Leave empty to use the company rate")


class CheckCapacityIn(_In):
    pod: str = Field(min_length=2)
    effort_days: int = Field(ge=1, le=365)
    earliest_start: date | None = None


class RankWithCandidateIn(_In):
    title: str = Field(min_length=3)
    npv_base: float
    cost: float = Field(ge=0)
    pod: str = Field(min_length=2)


class RecallSimilarIn(_In):
    idea_text: str = Field(min_length=3)
    business_unit: str | None = None


class RequestApprovalIn(_In):
    brief: str = Field(min_length=40, description="The one-page brief for the human approver")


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
    stub: bool = True


class NpvOut(BaseModel):
    npv_low: float
    npv_base: float
    npv_high: float
    discount_rate: float
    note: str = "Estimate, based on the stakeholder's own assumptions"
    stub: bool = True


class CapacityOut(BaseModel):
    pod: str
    proposed_start: date
    proposed_end: date
    wait_days: int
    stub: bool = True


class RankOut(BaseModel):
    rank_position: int
    displaces: str | None
    total_ranked: int
    stub: bool = True


class RecallOut(BaseModel):
    matches: list[dict[str, Any]]
    stub: bool = True


def build_tools(state: IntakeState, settings: Settings, world: dict[str, Any] | None = None) -> list[Tool]:
    """Tools are built per session, so each one can see that session's intake state.

    `world` lets a scenario set what the stub tools return (recorded KPI answers, a full pod,
    a past decision). In Step 3 the real engines replace the stubs and read the same data.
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
        for fx in world.get("kpi", []):
            if any(k.lower() in question.lower() for k in fx["match"]):
                return KpiDocsOut(**{k: v for k, v in fx.items() if k != "match"})
        if "kpi" not in world and "churn" in question.lower():
            return KpiDocsOut(
                answer="Customer Churn Rate v2 is the certified definition. v1 is deprecated.",
                citations=["kpi_catalog/customer/churn_rate_v2.md"],
                certification="Certified", kpi_version="v2")
        return KpiDocsOut(answer="No matching KPI found.", citations=[], certification="Not found")

    def calculate_npv(value_low, value_base, value_high, horizon_years, cost, discount_rate) -> NpvOut:
        require_ready("calculate_npv")
        va, rec = state.record.value_assumptions, state.record
        if (value_low, value_base, value_high, horizon_years) != (va.low, va.base, va.high, rec.value_horizon_years):
            raise ToolRefused("Inputs differ from the intake record. Use the recorded values: "
                              f"low {va.low}, base {va.base}, high {va.high}, horizon {rec.value_horizon_years} years.")
        canned = world.get("npv", dict(npv_low=-1000.0, npv_base=1000.0, npv_high=3000.0))
        return NpvOut(**canned, discount_rate=settings.discount_rate if discount_rate is None else discount_rate)

    def check_capacity(pod, effort_days, earliest_start) -> CapacityOut:
        require_ready("check_capacity")
        if (pod, effort_days) != (state.record.pod, state.record.effort_days):
            raise ToolRefused("Inputs differ from the intake record. Use the recorded values: "
                              f"pod {state.record.pod}, effort_days {state.record.effort_days}.")
        canned = world.get("capacity", dict(proposed_start=date(2027, 4, 6), proposed_end=date(2027, 5, 4), wait_days=0))
        return CapacityOut(pod=pod, **canned)

    def rank_with_candidate(title, npv_base, cost, pod) -> RankOut:
        require_ready("rank_with_candidate")
        return RankOut(**world.get("rank", dict(rank_position=2, displaces="Basket Size Forecast", total_ranked=10)))

    def recall_similar(idea_text, business_unit) -> RecallOut:
        return RecallOut(matches=world.get("recall", []))

    def request_approval(brief: str) -> dict[str, Any]:
        require_ready("request_approval")
        state.record.status = "awaiting_approval"
        return {"status": "awaiting_approval", "note": "Paused. A human must approve, override or reject."}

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
        Tool("calculate_npv", "NPV for the low, base and high cases. Only when the intake is Ready.",
             CalculateNpvIn, calculate_npv),
        Tool("check_capacity", "Earliest start and end for the pod. Only when the intake is Ready.",
             CheckCapacityIn, check_capacity),
        Tool("rank_with_candidate", "Rank position if this idea joins the backlog. Only when Ready.",
             RankWithCandidateIn, rank_with_candidate),
        Tool("recall_similar", "Find similar past decisions.", RecallSimilarIn, recall_similar),
        Tool("request_approval", "Send the brief to a human and pause. Only when the intake is Ready.",
             RequestApprovalIn, request_approval, pauses=True),
        Tool("save_decision", "Save the human decision. Only after a human has decided.",
             SaveDecisionIn, save_decision, writes=True),
    ]
