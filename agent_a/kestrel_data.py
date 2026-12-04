"""Agent A's own synthetic data for the roadmap engine: the Kestrel Retail Group backlog.

Fictional company, invented values. The roadmap-engine repo is not changed. Agent A builds the
same input tables the engine expects, with Kestrel names, and runs the engine once, offline, to
produce the booked schedule that `check_capacity` reads.

What the data is for
    * a backlog of 30 existing use cases across the six pods, so a new idea can be ranked against it
    * a catalog of data sources with costs, so cost comes from code and never from the model
    * pod capacity and start dates, so the wait for a slot differs by pod

The catalog titles are plain words ("app events"). A stakeholder's data source is matched to the
catalog by exact name (ignoring case). Anything else is a new source with a default cost.

Run:  python scripts/generate_kestrel_data.py --seed 42
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from .settings import load_settings

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "synthetic"
PLAN_START = datetime(2027, 1, 4)

# pod name -> (start date, max activities running at the same time)
PODS = {
    "Finance Pod": (PLAN_START, 3),
    "Sales Pod": (PLAN_START, 3),
    "Customer Pod": (PLAN_START, 3),
    "Marketing Pod": (PLAN_START, 3),
    "Operations Pod": (PLAN_START, 2),   # fewer slots and the most planned work: the busy pod
    "Digital Pod": (PLAN_START, 5),      # most of its sources already exist: the free pod
}

# (title, source system, domain, already enabled). The title is what a stakeholder would say.
SOURCES = [
    # Customer
    ("app events", "Mobile App", "Customer: App Usage", False),
    ("loyalty transactions", "Loyalty Platform", "Customer: Loyalty", False),
    ("customer profiles", "CRM", "Customer: Profiles", True),
    ("customer complaints", "Service Desk", "Customer: Service", False),
    ("customer surveys", "Survey Tool", "Customer: Feedback", False),
    ("store visits", "Footfall Sensors", "Customer: Store Traffic", False),
    # Sales
    ("daily sales", "Point of Sale", "Sales: Transactions", True),
    ("basket contents", "Point of Sale", "Sales: Transactions", False),
    ("sales targets", "CRM", "Sales: Targets", False),
    ("pipeline opportunities", "CRM", "Sales: Pipeline", False),
    ("regional sales forecasts", "Forecasting Tool", "Sales: Forecasts", False),
    ("product margins", "ERP", "Sales: Margin", False),
    # Finance
    ("general ledger entries", "ERP", "Finance: Ledger", True),
    ("supplier invoices", "Accounts Payable", "Finance: Payables", False),
    ("budget plans", "Budgeting Tool", "Finance: Budget", False),
    ("cost centre actuals", "ERP", "Finance: Costs", False),
    ("cash positions", "Treasury System", "Finance: Cash", False),
    ("payment runs", "Accounts Payable", "Finance: Payables", False),
    # Marketing
    ("campaign responses", "Marketing Platform", "Marketing: Campaigns", False),
    ("promotion calendar", "Marketing Platform", "Marketing: Promotions", False),
    ("email engagement", "Email Service", "Marketing: Email", False),
    ("web sessions", "Web Analytics", "Marketing: Web", True),
    ("ad spend", "Ad Platforms", "Marketing: Media", False),
    ("social mentions", "Social Listening", "Marketing: Social", False),
    # Operations
    ("store stock levels", "Inventory System", "Operations: Stock", False),
    ("warehouse stock", "Warehouse System", "Operations: Stock", False),
    ("supplier lead times", "Procurement System", "Operations: Suppliers", False),
    ("delivery events", "Transport System", "Operations: Logistics", False),
    ("shelf availability scans", "Store Scanners", "Operations: Availability", False),
    ("replenishment orders", "Inventory System", "Operations: Stock", False),
    ("staff rosters", "Workforce System", "Operations: Labour", False),
    # Digital
    ("online orders", "E-commerce Platform", "Digital: Orders", True),
    ("product catalog", "Product Information", "Digital: Catalog", True),
    ("app crash logs", "Mobile App", "Digital: App Quality", False),
    ("search queries", "E-commerce Platform", "Digital: Search", True),
    ("checkout events", "E-commerce Platform", "Digital: Orders", True),
    ("page load times", "Web Analytics", "Digital: Performance", False),
]

# (title, pod, data sources it needs). One project per use case. The first use case is the engine's
# "exception" and is always ranked first.
USE_CASES = [
    ("Revenue reconciliation report", "Finance Pod", ["general ledger entries", "daily sales"]),
    ("Cost variance analysis", "Finance Pod", ["cost centre actuals", "budget plans"]),
    ("Accounts payable ageing", "Finance Pod", ["supplier invoices", "payment runs"]),
    ("Cash flow outlook", "Finance Pod", ["cash positions", "payment runs", "budget plans"]),
    ("Budget vs actual dashboard", "Finance Pod",
     ["budget plans", "cost centre actuals", "general ledger entries"]),
    ("Regional sales scorecard", "Sales Pod", ["daily sales", "regional sales forecasts"]),
    ("Pipeline health dashboard", "Sales Pod", ["pipeline opportunities", "sales targets"]),
    ("Basket affinity analysis", "Sales Pod", ["basket contents", "daily sales"]),
    ("Product margin watchlist", "Sales Pod", ["product margins", "daily sales"]),
    ("Sales forecast accuracy report", "Sales Pod", ["regional sales forecasts", "sales targets"]),
    ("Loyalty tier migration report", "Customer Pod", ["loyalty transactions", "customer profiles"]),
    ("Complaint hotspot dashboard", "Customer Pod", ["customer complaints", "store visits"]),
    ("Customer feedback themes", "Customer Pod", ["customer surveys", "customer complaints"]),
    ("Store footfall to sales conversion", "Customer Pod", ["store visits", "daily sales"]),
    ("Customer segment profile refresh", "Customer Pod", ["customer profiles", "loyalty transactions"]),
    ("Retention offer performance", "Customer Pod", ["loyalty transactions", "campaign responses"]),
    ("Campaign response tracker", "Marketing Pod", ["campaign responses", "email engagement"]),
    ("Promotion effectiveness", "Marketing Pod",
     ["promotion calendar", "daily sales", "campaign responses"]),
    ("Paid media efficiency", "Marketing Pod", ["ad spend", "web sessions"]),
    ("Social sentiment monitor", "Marketing Pod", ["social mentions", "campaign responses"]),
    ("Warehouse utilisation report", "Operations Pod", ["warehouse stock", "replenishment orders"]),
    ("Supplier reliability scorecard", "Operations Pod", ["supplier lead times", "delivery events"]),
    ("On-shelf availability tracker", "Operations Pod",
     ["shelf availability scans", "store stock levels"]),
    ("Delivery delay analysis", "Operations Pod",
     ["delivery events", "warehouse stock", "supplier lead times"]),
    ("Staffing to footfall planner", "Operations Pod", ["staff rosters", "store visits"]),
    ("Replenishment order audit", "Operations Pod",
     ["replenishment orders", "store stock levels", "supplier lead times"]),
    ("Checkout funnel report", "Digital Pod", ["checkout events", "online orders"]),
    ("Search relevance dashboard", "Digital Pod", ["search queries", "product catalog"]),
    ("App stability monitor", "Digital Pod", ["app crash logs", "web sessions"]),
    ("Page speed tracker", "Digital Pod", ["page load times", "web sessions"]),
]
EXCEPTION_TITLES = ["Revenue reconciliation report"]

ENGINE_CONFIG = [  # day counts the engine uses for each kind of activity (same values as its own sample data)
    ("domain_days", 30), ("source_days", 42), ("use_case_days", 14), ("MAX_WORKSTREAMS", 4),
    ("subsequent_domain_days", 8), ("subsequent_source_days", 8), ("subsequent_use_case_days", 0),
    ("enabled_datasource_days", 0), ("enabled_datasource_usecase_days", 0),
]


@dataclass
class KestrelData:
    """The engine's input tables and config tables, as DataFrames."""
    config: pd.DataFrame
    start_date: pd.DataFrame
    exceptions: pd.DataFrame
    use_cases: pd.DataFrame
    projects: pd.DataFrame
    data_sources: pd.DataFrame
    project_sources: pd.DataFrame


def build(seed: int = 42) -> KestrelData:
    """Build every table. The same seed always gives the same data."""
    rng = random.Random(seed)
    discount_rate = load_settings().discount_rate

    # ---- data source catalog
    ds_rows = []
    for i, (title, system, domain, enabled) in enumerate(SOURCES, start=1):
        ds_rows.append({
            "data_source_id": i, "data_source_title": title,
            "cost": float(round(rng.uniform(15000, 55000), -2)),
            "data_source_status": "enabled" if enabled else "planned",
            "source": system, "domain": domain, "brand": domain.split(":")[0],
        })
    data_sources = pd.DataFrame(ds_rows)
    ds_id = dict(zip(data_sources["data_source_title"], data_sources["data_source_id"]))
    enabled_ids = set(data_sources.loc[data_sources["data_source_status"] == "enabled", "data_source_id"])

    # ---- use cases, projects and links. The value is one flat figure per year (no growth).
    uc_rows, proj_rows, ps_rows, enabled_seen = [], [], [], set()
    for uc_id, (title, pod, sources) in enumerate(USE_CASES, start=1):
        yearly = float(round(rng.uniform(40000, 260000), -3))
        uc_rows.append({"use_case_id": uc_id, "use_case_title": title,
                        "business_value_y1": yearly, "business_value_y2": yearly,
                        "business_value_y3": yearly, "status": "planned", "pod_name": pod})
        project_id = 100 + uc_id
        project_title = f"{title} data build"
        proj_rows.append({"use_case_id": uc_id, "project_id": project_id,
                          "use_case_title": title, "project_title": project_title})
        for name in sources:
            dsid = ds_id[name]
            row = {"use_case_id": uc_id, "project_id": project_id, "data_source_id": dsid,
                   "use_case_title": title, "project_title": project_title,
                   "data_source_title": name, "source_status": "planned",
                   "actual_start_date": pd.NaT, "actual_end_date": pd.NaT}
            if dsid in enabled_ids and dsid not in enabled_seen:   # first use of an existing source
                start = datetime(2026, 6, 1) + timedelta(days=rng.randint(0, 120))
                row.update(source_status="enabled", actual_start_date=start,
                           actual_end_date=start + timedelta(days=rng.randint(30, 70)))
                enabled_seen.add(dsid)
            ps_rows.append(row)

    use_cases = pd.DataFrame(uc_rows)
    ids_by_title = dict(zip(use_cases["use_case_title"], use_cases["use_case_id"]))
    config = pd.DataFrame([("discount_rate", discount_rate), ("start_date", PLAN_START), *ENGINE_CONFIG],
                          columns=["variable", "value"])
    start_date = pd.DataFrame([(p, d, cap) for p, (d, cap) in PODS.items()],
                              columns=["pod_name", "start_date", "max_activity"])
    exceptions = pd.DataFrame({"use_case_id": [ids_by_title[t] for t in EXCEPTION_TITLES]})
    return KestrelData(config, start_date, exceptions, use_cases, pd.DataFrame(proj_rows),
                       data_sources, pd.DataFrame(ps_rows))


def to_input_data(kd: KestrelData):
    """The four input tables in the container the engine reads."""
    from roadmap_engine.models import InputData
    return InputData(use_cases=kd.use_cases.copy(), projects=kd.projects.copy(),
                     data_sources=kd.data_sources.copy(), project_sources=kd.project_sources.copy())


def write_all(out_dir: Path | str = DATA_DIR, seed: int = 42) -> dict:
    """Write the config and input workbooks, run the engine once, and write the booked schedule."""
    from roadmap_engine import load_config, run_roadmap, write_output
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    kd = build(seed)
    config_path, input_path, schedule_path = (out / "kestrel_configuration.xlsx",
                                              out / "kestrel_input_data.xlsx", out / "kestrel_schedule.xlsx")
    with pd.ExcelWriter(config_path) as w:
        kd.config.to_excel(w, sheet_name="config", index=False)
        kd.start_date.to_excel(w, sheet_name="start_date", index=False)
        kd.exceptions.to_excel(w, sheet_name="exception_use_cases", index=False)
    with pd.ExcelWriter(input_path) as w:
        kd.use_cases.to_excel(w, sheet_name="use_cases", index=False)
        kd.projects.to_excel(w, sheet_name="projects", index=False)
        kd.data_sources.to_excel(w, sheet_name="data_sources", index=False)
        kd.project_sources.to_excel(w, sheet_name="project_sources", index=False)
    result = run_roadmap(load_config(config_path), to_input_data(kd))
    write_output(result, schedule_path)
    return {"use_cases": len(kd.use_cases), "data_sources": len(kd.data_sources),
            "scheduled_activities": len(result.df_schedule),
            "files": [config_path.name, input_path.name, schedule_path.name]}
