"""Step 3, Chunk 1: Agent A's own Kestrel data, built for the roadmap engine.

The engine needs input tables (use cases, projects, data sources, links) and a config. Agent A
generates its own synthetic ones and never changes the engine repos. These tests describe what
the data must look like so that cost, rank and wait are meaningful.
"""
from datetime import date

import pandas as pd
import pytest
from roadmap_engine import load_config, load_input, run_roadmap, tools

from agent_a.kestrel_data import DATA_DIR, PODS, build, to_input_data
from agent_a.settings import load_settings

SCENARIO_SOURCES = ["app events", "loyalty transactions", "store stock levels", "daily sales"]


@pytest.fixture(scope="module")
def kd():
    return build(42)


@pytest.fixture(scope="module")
def settings():
    return load_settings()


@pytest.fixture(scope="module")
def engine_run(kd):
    config = load_config_from_tables(kd)
    return config, run_roadmap(config, to_input_data(kd))


def load_config_from_tables(kd):
    """Write the config tables to a temp workbook the way the engine expects, then load it."""
    import tempfile
    from pathlib import Path
    path = Path(tempfile.mkdtemp()) / "configuration_sheet.xlsx"
    with pd.ExcelWriter(path) as w:
        kd.config.to_excel(w, sheet_name="config", index=False)
        kd.start_date.to_excel(w, sheet_name="start_date", index=False)
        kd.exceptions.to_excel(w, sheet_name="exception_use_cases", index=False)
    return load_config(path)


# ---- shape of the data ---------------------------------------------------------------------
def test_kestrel_has_30_use_cases_with_unique_titles(kd):
    assert len(kd.use_cases) == 30
    assert kd.use_cases["use_case_title"].is_unique


def test_six_pods_match_the_settings(kd, settings):
    assert set(PODS) == set(settings.business_units.values())
    assert set(kd.use_cases["pod_name"]) == set(PODS)          # every pod has work, no unknown pod
    assert set(kd.start_date["pod_name"]) == set(PODS)


def test_settings_know_the_pods_and_the_intake_date(settings):
    assert settings.pods == sorted(set(settings.business_units.values()))
    assert settings.intake_date == date(2027, 2, 1)
    assert settings.default_new_source_cost > 0


def test_every_use_case_has_a_project_and_a_data_source(kd):
    ids = set(kd.use_cases["use_case_id"])
    assert ids == set(kd.projects["use_case_id"])
    assert ids == set(kd.project_sources["use_case_id"])


def test_catalog_titles_are_unique_and_costs_positive(kd):
    ds = kd.data_sources
    assert ds["data_source_title"].str.lower().is_unique
    assert (ds["cost"] > 0).all()


@pytest.mark.parametrize("name", SCENARIO_SOURCES)
def test_the_scenario_sources_are_in_the_catalog_by_exact_name(kd, name):
    assert name in set(kd.data_sources["data_source_title"].str.lower())


def test_some_sources_are_already_enabled_so_they_cost_nothing(kd):
    enabled = kd.data_sources[kd.data_sources["data_source_status"] == "enabled"]
    assert 0 < len(enabled) < len(kd.data_sources)


def test_the_data_is_repeatable_for_one_seed_and_changes_with_another(kd):
    again = build(42)
    assert kd.use_cases.equals(again.use_cases)
    assert kd.data_sources.equals(again.data_sources)
    assert not kd.use_cases.equals(build(43).use_cases)


def test_discount_rate_is_the_company_rate(kd, settings):
    values = dict(zip(kd.config["variable"], kd.config["value"]))
    assert values["discount_rate"] == settings.discount_rate


# ---- the engine runs on it -----------------------------------------------------------------
def test_engine_ranks_all_30_use_cases_once(kd, engine_run):
    config, _ = engine_run
    ranking = tools.rank_use_cases(config, to_input_data(kd))
    assert [r["priority"] for r in ranking] == list(range(1, 31))
    assert len({r["use_case_id"] for r in ranking}) == 30


def test_the_engine_produces_a_schedule(engine_run):
    _, result = engine_run
    assert len(result.df_schedule) > 0
    assert set(result.df_schedule["Team"]) <= set(PODS)


def test_wait_times_differ_by_pod_so_rank_and_wait_mean_something(engine_run, settings):
    config, result = engine_run
    state = tools.RoadmapState.from_result(config, result)
    waits = {pod: tools.check_capacity(state, pod, settings.effort_days["L"], settings.intake_date)["wait_days"]
             for pod in PODS}
    assert min(waits.values()) == 0                              # at least one pod is free
    assert max(waits.values()) >= 60                             # at least one pod is clearly busy
    assert waits["Operations Pod"] == max(waits.values())        # scenario 05 needs a full Operations Pod


# ---- the files that ship with the repo -----------------------------------------------------
def test_committed_files_exist_and_match_the_builder(kd):
    data = load_input(DATA_DIR / "kestrel_input_data.xlsx")
    assert list(data.use_cases["use_case_title"]) == list(kd.use_cases["use_case_title"])
    assert list(data.data_sources["data_source_title"]) == list(kd.data_sources["data_source_title"])
    assert list(data.data_sources["cost"]) == list(kd.data_sources["cost"])
    assert len(data.project_sources) == len(kd.project_sources)
    config = load_config(DATA_DIR / "kestrel_configuration.xlsx")
    assert config.discount_rate == 0.10


def test_the_committed_schedule_can_be_read_by_check_capacity(settings):
    state = tools.RoadmapState.from_files(DATA_DIR / "kestrel_configuration.xlsx",
                                          DATA_DIR / "kestrel_schedule.xlsx")
    assert set(PODS) <= set(state.pods())
    out = tools.check_capacity(state, "Digital Pod", settings.effort_days["S"], settings.intake_date)
    assert out["proposed_start"] is not None
