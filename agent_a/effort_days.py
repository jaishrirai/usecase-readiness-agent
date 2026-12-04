"""Effort days for S, M and L, derived from the velocity-analytics results.

Method (approved 3 Dec 2026). The velocity data gives the average working days of each delivery
stage. S, M and L mean how far down the delivery chain the work goes:
    S = everything up to and including Raw Vault
    M = S plus Business Vault
    L = the whole chain, up to BI
Working days are turned into calendar days (times 7/5), because the roadmap engine schedules in
calendar days, and then rounded to the nearest 5 days. This runs once, offline. At run time a size
is only looked up in the settings file.
"""
from __future__ import annotations

import math
from typing import Iterable

STAGE_CHAIN_END = {"S": "Raw Vault", "M": "Business Vault", "L": "BI"}
CONVERSION_NOTE = "calendar days = working days x 7/5, rounded to the nearest 5"


def to_calendar_days(working_days: float) -> float:
    return working_days * 7 / 5


def round_to_5(value: float) -> int:
    """Nearest multiple of 5. A value exactly halfway goes up."""
    return int(math.floor(value / 5 + 0.5) * 5)


def working_days_by_size(table: Iterable[tuple[str, float]]) -> dict[str, float]:
    """Cumulative working days along the delivery chain.

    `table` is (main stage, average working days) in delivery order, one row per stage. A main stage
    may appear on several rows. A size ends at the LAST row of its end stage.
    """
    rows = list(table)
    total, running, last_row = 0.0, [], {}
    for i, (main, days) in enumerate(rows):
        total += float(days)
        running.append(total)
        last_row[main] = i
    out: dict[str, float] = {}
    for size, end_stage in STAGE_CHAIN_END.items():
        if end_stage not in last_row:
            raise ValueError(f"the velocity table has no stage called {end_stage!r}, so size {size} "
                             "cannot be derived")
        out[size] = running[last_row[end_stage]]
    return out


def derive_sizes(table: Iterable[tuple[str, float]]) -> dict[str, int]:
    """Calendar days for S, M and L, rounded to the nearest 5."""
    return {s: round_to_5(to_calendar_days(d)) for s, d in working_days_by_size(table).items()}
