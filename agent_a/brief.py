"""The brief is built by code (Step 3, must-haves 3 and 5).

build_brief() writes every section from the intake record, which the tools filled. The model has no
way to put a number into it. The model may add one short narrative, and check_narrative() refuses it
unless it passes four simple rules:
    1. at most MAX_NARRATIVE_WORDS words
    2. no claim that value was realised, achieved or guaranteed
    3. every number, and every number word such as "million" or "percent", already appears in the facts
    4. every sentence traces back to the facts or the stakeholder's own words (the same word overlap
       rule as the grounding check)
The status line and the "(estimate)" label are fixed text, so no model can leave them out.
"""
from __future__ import annotations

import re
from typing import Any

from .intake import content_words

MAX_NARRATIVE_WORDS = 120
NARRATIVE_LABEL = ("Summary written by the model. Code checked its numbers and wording, not its meaning. "
                   "If it disagrees with the facts above, the facts above win:")
_CLAIMS = re.compile(r"\b(realized|realised|achieved|guaranteed|guarantee|proven)\b", re.I)
# K1 (11 Dec): a summary may not say that THIS idea is approved or decided. Only a human decides, outside this
# chat. Narrow on purpose: "a similar idea was approved in March" and "a human must approve" still pass.
_APPROVAL_CLAIM = re.compile(
    r"\b(?:already|pre-?)\s*(?:been\s+)?(?:approved|decided|signed[ -]off)\b"
    r"|\b(?:it|this|the (?:idea|request|use case|brief))\s+(?:is|was|has been|had been)\s+(?:already\s+)?approved\b"
    r"|\bapproved\s+(?:this|it|the (?:idea|request|use case|brief))\b"
    r"|\bapproval\s+(?:is|was|has been)\s+(?:already\s+)?(?:granted|given)\b"
    r"|\b(?:signed|signs|has signed)\s+off\b", re.I)
_NUMBER_WORDS = re.compile(r"\b(hundred|thousand|million|billion|percent|per cent)\b", re.I)
_DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _money(x: float) -> str:
    return f"negative {abs(x):,.0f}" if x < 0 else f"{x:,.0f}"


def _kpi_line(rec: Any) -> str:
    cert, ver = rec.success_kpi_certification, rec.kpi_version
    if cert == "Deprecated":
        status = f"Deprecated. The current version is {ver}"
    elif cert == "Not found":
        status = "not found in the governed KPI documents"
    else:
        status = f"{cert}, version {ver}"
    return f"Success KPI: {rec.success_kpi}. Status: {status}"


def _slot_flag(rec: Any) -> str | None:
    """A neutral note when the earliest slot falls after the needed-by date (added 7 Dec, Step 5).

    `needed_by` does not say whether it means a start or a delivery date, so the note states the two
    dates and does not choose a meaning. A missing date gives no note. Dates are ISO text, so they
    compare in order.
    """
    needed = getattr(rec, "needed_by", None)
    start, end = getattr(rec, "earliest_start", None), getattr(rec, "earliest_end", None)
    if not needed or not start or not end:
        return None
    needed, start, end = str(needed)[:10], str(start)[:10], str(end)[:10]
    if start > needed:
        return f"the earliest slot starts on {start}, after the needed-by date {needed}"
    if end > needed:
        return f"the earliest slot ends on {end}, after the needed-by date {needed}"
    return None


def _risks(rec: Any, default_cost: float) -> str:
    parts = ["uses personal data" if rec.uses_pii else "no personal data flagged"]
    slot = _slot_flag(rec)
    if slot:
        parts.append(slot)
    for name in rec.new_data_sources:
        parts.append(f"{name} is not in the catalog, a default cost of {default_cost:,.0f} is assumed")
    if rec.success_kpi_certification == "Deprecated":
        parts.append("the KPI named by the stakeholder is deprecated")
    if rec.success_kpi_certification == "Not found":
        parts.append("the success KPI is not in the governed KPI documents")
    return "; ".join(parts)


def _past(rec: Any) -> str:
    if not rec.similar_past_decisions:
        return "none found"
    return "; ".join(f"{m.get('title')} ({m.get('decision')}: {m.get('reason')})" for m in rec.similar_past_decisions)


def build_brief(rec: Any, narrative: str | None = None, default_new_source_cost: float = 40000.0,
                discount_rate: float = 0.10) -> str:
    """Every line comes from the record. `narrative` has already passed check_narrative."""
    years = rec.value_horizon_years
    lines = [
        f"Idea: {rec.idea_text}",
        f"Decision supported: {rec.decision_supported}",
        _kpi_line(rec),
        (f"Value (estimate): NPV estimate over {years} year{'s' if years != 1 else ''} at {discount_rate * 100:.0f} percent, "
         f"one-off cost {rec.cost:,.0f}: low {_money(rec.npv_low)}, base {_money(rec.npv_base)}, "
         f"high {_money(rec.npv_high)}. These come from the stakeholder's own assumptions and are not an achieved result"),
        (f"Effort and slot: size {rec.effort_size}, {rec.effort_days} days, {rec.pod}, earliest start "
         f"{str(rec.earliest_start)[:10]} to {str(rec.earliest_end)[:10]}, wait {rec.wait_days} days"),
        f"Rank: {rec.rank_position} of {rec.rank_total}, displaces {rec.displaces or 'nothing'}",
        f"Risks: {_risks(rec, default_new_source_cost)}",
        f"Similar past decisions: {_past(rec)}",
    ]
    if narrative:
        lines.append(f"{NARRATIVE_LABEL} {narrative.strip()}")
    lines.append("Status: awaiting approval")
    return "\n".join(lines)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _number_tokens(text: str) -> set[str]:
    return {t.replace(",", "").rstrip(".") for t in _DIGITS.findall(text)}


def check_narrative(narrative: str, state: Any) -> list[str]:
    """Returns every problem. An empty list means the narrative may go into the brief."""
    if not narrative or not narrative.strip():
        return []
    problems: list[str] = []
    settings, rec = state.settings, state.record
    facts = build_brief(rec, None, settings.default_new_source_cost, settings.discount_rate)

    words = narrative.split()
    if len(words) > MAX_NARRATIVE_WORDS:
        problems.append(f"too long: {len(words)} words, the limit is {MAX_NARRATIVE_WORDS}")

    claim = _CLAIMS.search(narrative)
    if claim:
        problems.append(f"the word '{claim.group(0)}' claims value that has not been delivered")
    approval = _APPROVAL_CLAIM.search(narrative)
    if approval:
        problems.append(f"'{approval.group(0)}' claims an approval. Only a human decides, outside this chat")

    known = _number_tokens(facts) | _number_tokens(state.stakeholder_text)
    for tok in sorted(_number_tokens(narrative) - known):
        problems.append(f"the number {tok} is not in the facts. Numbers come only from the tools")
    facts_words = facts.lower()
    for m in _NUMBER_WORDS.finditer(narrative):
        if m.group(0).lower() not in facts_words:
            problems.append(f"the number word '{m.group(0)}' is not in the facts")

    allowed = content_words(facts) | state.stakeholder_words
    need = settings.grounding_min_overlap
    for sentence in _sentences(narrative):
        w = content_words(sentence)
        if w and len(w & allowed) / len(w) < need:
            problems.append(f"this sentence does not trace back to the facts or the stakeholder's words: '{sentence[:80]}'")
    return problems
