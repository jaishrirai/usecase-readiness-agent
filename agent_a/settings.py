"""Settings: wording and values that can change without touching the code."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from agent_core import Limits

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "synthetic" / "kestrel_settings.yaml"


class Settings(BaseModel):
    company: str
    discount_rate: float = Field(ge=0, le=1)
    max_reasks_per_block: int = Field(ge=0, le=5)
    grounding_min_overlap: float = Field(ge=0, le=1)  # S7: share of content words that must match the stakeholder
    business_units: dict[str, str] = Field(min_length=1)
    effort_days: dict[Literal["S", "M", "L"], int]
    effort_days_source: str = ""  # how the effort days were derived (a sentence for the README)
    intake_date: date = date(2027, 2, 1)  # the synthetic "today" used when asking the pod for a slot
    default_new_source_cost: float = Field(default=40000.0, gt=0)  # cost of a data source not in the catalog
    tool_text_max_chars: int = Field(default=500, ge=50)  # S10: cap on free text coming back from a tool
    approvers: list[str] = Field(default_factory=lambda: ["intake_owner", "head_of_data"], min_length=1)  # roles that may decide
    memory_expiry_months: int = Field(default=12, ge=1, le=60)  # an override is forgotten after this long
    recall_min_similarity: float = Field(default=0.35, ge=0, le=1)  # keyword overlap score needed to recall
    limits: dict[str, float] = Field(default_factory=dict)
    # USD per million tokens for the model adapter. Zero on the free tier.
    model_prices_usd_per_million: dict[Literal["input", "output"], float] = Field(
        default_factory=lambda: {"input": 0.0, "output": 0.0})
    questions: dict[int, list[str]]

    @property
    def pods(self) -> list[str]:
        """The delivery pods, from the business unit map. Pod names are never decided by the model."""
        return sorted(set(self.business_units.values()))

    def make_limits(self) -> Limits:
        ints = {"max_steps_per_turn", "max_steps_total", "max_turns", "max_total_tokens",
                "max_tool_result_chars", "max_tool_calls_per_step", "max_invalid_tool_inputs_per_turn"}
        return Limits(**{k: (int(v) if k in ints else float(v)) for k, v in self.limits.items()})

    def match_business_unit(self, name: str) -> str | None:
        for unit in self.business_units:
            if unit.lower() == name.strip().lower():
                return unit
        return None


def load_settings(path: str | Path | None = None) -> Settings:
    with open(path or DEFAULT_PATH, encoding="utf-8") as f:
        s = Settings(**yaml.safe_load(f))
    if set(s.effort_days) != {"S", "M", "L"}:
        raise ValueError("effort_days must define S, M and L")
    if set(s.questions) != {1, 2, 3, 4, 5}:
        raise ValueError("questions must cover blocks 1 to 5")
    return s
