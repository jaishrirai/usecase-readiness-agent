"""The only place where Agent A's numbers are made. Every figure comes from here, never from the model.

KestrelEngine wraps the roadmap-engine functions (the engine repo itself is not changed):
    cost      sum of catalog costs for the data sources the idea needs
    npv       roadmap_engine.tools.calculate_npv, called for the low, base and high cases
    capacity  roadmap_engine.tools.check_capacity on the booked Kestrel schedule
    rank      roadmap_engine.tools.rank_use_cases, with the new idea added to the backlog

The Kestrel files are made once, offline, by scripts/generate_kestrel_data.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

import pandas as pd
from roadmap_engine import load_config, load_input
from roadmap_engine import tools as engine_tools
from roadmap_engine.models import InputData

from .kestrel_data import DATA_DIR
from .settings import Settings, load_settings

CANDIDATE_USE_CASE_ID = 9999
CANDIDATE_PROJECT_ID = 9999


@dataclass
class CostResult:
    cost: float
    paid: list[str] = field(default_factory=list)      # catalog sources that still have to be built
    enabled: list[str] = field(default_factory=list)   # catalog sources that already exist, so cost 0
    new: list[str] = field(default_factory=list)       # not in the catalog, charged the default cost


class KestrelEngine:
    def __init__(self, settings: Settings | None = None, data_dir: Path | str = DATA_DIR):
        self.settings = settings or load_settings()
        d = Path(data_dir)
        self.config = load_config(d / "kestrel_configuration.xlsx")
        self.data: InputData = load_input(d / "kestrel_input_data.xlsx")
        self.state = engine_tools.RoadmapState.from_files(d / "kestrel_configuration.xlsx", d / "kestrel_schedule.xlsx")
        ds = self.data.data_sources
        self._catalog = {str(t).strip().lower(): row for t, row in
                         ((r.data_source_title, r) for r in ds.itertuples(index=False))}
        self._baseline: list[dict] | None = None

    # ---- cost ---------------------------------------------------------------------------
    def cost(self, sources: list[str]) -> CostResult:
        out = CostResult(0.0)
        for name in sources:
            row = self._catalog.get(name.strip().lower())
            if row is None:
                out.new.append(name.strip())
                out.cost += self.settings.default_new_source_cost
            elif str(row.data_source_status).lower() == "enabled":
                out.enabled.append(row.data_source_title)
            else:
                out.paid.append(row.data_source_title)
                out.cost += float(row.cost)
        return out

    # ---- NPV ----------------------------------------------------------------------------
    def npv(self, low: float, base: float, high: float, years: int, cost: float, rate: float | None = None) -> dict:
        """The same yearly figure is counted for every year of the horizon (no growth)."""
        rate = self.settings.discount_rate if rate is None else rate
        one = lambda v: float(engine_tools.calculate_npv([v] * years, cost, rate)["npv"])
        return {"npv_low": one(low), "npv_base": one(base), "npv_high": one(high), "discount_rate": rate}

    # ---- capacity -----------------------------------------------------------------------
    def capacity(self, pod: str, effort_days: int, earliest_start: date | None = None) -> dict:
        start = pd.Timestamp(earliest_start or self.settings.intake_date)
        return engine_tools.check_capacity(self.state, pod, effort_days, start)

    # ---- rank ---------------------------------------------------------------------------
    def baseline_rank(self) -> list[dict]:
        if self._baseline is None:
            self._baseline = engine_tools.rank_use_cases(self.config, self._copy(self.data))
        return self._baseline

    @staticmethod
    def _copy(data: InputData) -> InputData:
        return InputData(use_cases=data.use_cases.copy(), projects=data.projects.copy(),
                         data_sources=data.data_sources.copy(), project_sources=data.project_sources.copy())

    def rank(self, title: str, pod: str, base_per_year: float, years: int, sources: list[str]) -> dict:
        """Add the idea to a copy of the backlog, rank everything, read the idea's position.

        `displaces` is the backlog item that sits at that position today and moves down one place.
        """
        data = self._copy(self.data)
        ds, ps = data.data_sources, data.project_sources
        rows = []
        for name in sources:
            hit = ds[ds["data_source_title"].str.strip().str.lower() == name.strip().lower()]
            if hit.empty:                                    # a new source: add it to the catalog copy
                new_id = int(ds["data_source_id"].max()) + 1
                ds = pd.concat([ds, pd.DataFrame([{
                    "data_source_id": new_id, "data_source_title": name.strip(),
                    "cost": float(self.settings.default_new_source_cost), "data_source_status": "planned",
                    "source": "New source", "domain": "New", "brand": "New"}])], ignore_index=True)
                row = {"data_source_id": new_id, "source_status": "planned",
                       "actual_start_date": pd.NaT, "actual_end_date": pd.NaT}
            else:
                dsid = int(hit.iloc[0]["data_source_id"])
                template = ps[ps["data_source_id"] == dsid]
                row = template.iloc[0].to_dict() if not template.empty else {
                    "data_source_id": dsid, "source_status": str(hit.iloc[0]["data_source_status"]),
                    "actual_start_date": pd.NaT, "actual_end_date": pd.NaT}
            row.update(use_case_id=CANDIDATE_USE_CASE_ID, project_id=CANDIDATE_PROJECT_ID,
                       use_case_title=title, project_title=f"{title} data build",
                       data_source_title=str(ds.loc[ds["data_source_id"] == row["data_source_id"], "data_source_title"].iloc[0]))
            rows.append(row)
        data.data_sources = ds
        data.project_sources = pd.concat([ps, pd.DataFrame(rows)], ignore_index=True)
        data.projects = pd.concat([data.projects, pd.DataFrame([{
            "use_case_id": CANDIDATE_USE_CASE_ID, "project_id": CANDIDATE_PROJECT_ID,
            "use_case_title": title, "project_title": f"{title} data build"}])], ignore_index=True)
        values = [base_per_year if n < years else 0.0 for n in range(3)]
        data.use_cases = pd.concat([data.use_cases, pd.DataFrame([{
            "use_case_id": CANDIDATE_USE_CASE_ID, "use_case_title": title,
            "business_value_y1": values[0], "business_value_y2": values[1], "business_value_y3": values[2],
            "status": "planned", "pod_name": pod}])], ignore_index=True)

        ranked = engine_tools.rank_use_cases(self.config, data)
        position = next(r["priority"] for r in ranked if r["use_case_id"] == CANDIDATE_USE_CASE_ID)
        before = {r["priority"]: r["use_case_title"] for r in self.baseline_rank()}
        return {"rank_position": int(position), "total_ranked": len(ranked), "displaces": before.get(int(position))}


@lru_cache(maxsize=1)
def get_engine() -> KestrelEngine:
    """One engine per process. The data files do not change while the agent runs."""
    return KestrelEngine()
