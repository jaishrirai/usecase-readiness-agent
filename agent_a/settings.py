"""Settings: wording and values that can change without touching the code."""
from __future__ import annotations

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
    limits: dict[str, float] = Field(default_factory=dict)
    # USD per million tokens for the model adapter. Zero on the free tier.
    model_prices_usd_per_million: dict[Literal["input", "output"], float] = Field(
        default_factory=lambda: {"input": 0.0, "output": 0.0})
    questions: dict[int, list[str]]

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
