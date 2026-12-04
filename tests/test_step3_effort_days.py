"""Step 3, Chunk 1: effort days for S, M and L come from the velocity-analytics results.

Method (approved 3 Dec): the velocity data gives the average working days of each delivery stage.
S is the work up to and including Raw Vault, M adds Business Vault, L is the whole chain up to BI.
Working days are converted to calendar days (x 7/5) because the engine schedules in calendar days,
then rounded to the nearest 5 days.
"""
import json

import pytest

from agent_a.effort_days import (STAGE_CHAIN_END, derive_sizes, round_to_5, to_calendar_days,
                                 working_days_by_size)
from agent_a.kestrel_data import DATA_DIR
from agent_a.settings import load_settings

TABLE = [  # (main stage, average working days), in delivery order
    ("Staging", 10.0), ("Business Requirements", 5.0), ("Raw Vault", 15.0),
    ("Business Vault", 20.0), ("Info Mart", 10.0), ("BI", 10.0),
]


def test_sizes_are_cumulative_along_the_delivery_chain():
    assert working_days_by_size(TABLE) == {"S": 30.0, "M": 50.0, "L": 70.0}


def test_chain_ends_are_named_in_one_place():
    assert STAGE_CHAIN_END == {"S": "Raw Vault", "M": "Business Vault", "L": "BI"}


def test_working_days_become_calendar_days():
    assert to_calendar_days(10) == pytest.approx(14.0)
    assert to_calendar_days(64.02) == pytest.approx(89.628)


@pytest.mark.parametrize("value, expected", [(57.8, 60), (89.6, 90), (126.8, 125), (62.5, 65), (62.4, 60)])
def test_round_to_the_nearest_5_days_with_halves_going_up(value, expected):
    assert round_to_5(value) == expected


def test_derive_sizes_end_to_end_on_a_small_table():
    assert derive_sizes(TABLE) == {"S": 40, "M": 70, "L": 100}   # 42, 70, 98 calendar days, rounded


def test_a_missing_stage_is_an_error_not_a_guess():
    with pytest.raises(ValueError, match="Raw Vault"):
        derive_sizes([("Staging", 10.0), ("BI", 5.0)])


def test_the_settings_hold_the_approved_values():
    s = load_settings()
    assert s.effort_days == {"S": 60, "M": 90, "L": 125}
    assert s.effort_days["S"] < s.effort_days["M"] < s.effort_days["L"]
    assert "velocity-analytics" in s.effort_days_source


def test_the_derivation_record_matches_the_settings():
    record = json.loads((DATA_DIR / "effort_days_derivation.json").read_text(encoding="utf-8"))
    s = load_settings()
    assert record["result_calendar_days_rounded"] == s.effort_days
    assert set(record["working_days_by_size"]) == {"S", "M", "L"}
    assert record["source"].startswith("velocity-analytics")
    assert record["conversion"] == "calendar days = working days x 7/5, rounded to the nearest 5"
