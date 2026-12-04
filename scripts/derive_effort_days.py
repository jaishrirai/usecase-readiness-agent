"""Derive effort days for S, M and L from the velocity-analytics results (run once, offline).

    python scripts/derive_effort_days.py --velocity-repo ../velocity-analytics

Reads the velocity-analytics synthetic data, runs its engine, takes the average working days of every
stage row (not the Average row), sums them along the delivery chain, converts to calendar days and
rounds to the nearest 5. Writes data/synthetic/effort_days_derivation.json and prints the result.
The settings file holds the final numbers; this script is the proof of where they came from.
"""
import argparse
import json
from pathlib import Path

from agent_a.effort_days import CONVERSION_NOTE, STAGE_CHAIN_END, derive_sizes, to_calendar_days, working_days_by_size
from agent_a.kestrel_data import DATA_DIR


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--velocity-repo", required=True, help="path to a local copy of velocity-analytics")
    ap.add_argument("--out", default=str(DATA_DIR / "effort_days_derivation.json"))
    args = ap.parse_args()

    from velocity_analytics import Config, load_history, load_lookups, run_velocity
    data = Path(args.velocity_repo) / "data" / "synthetic"
    config = Config(max_working_days=20, holiday_calendar="us_federal")
    result = run_velocity(load_history(data / "issue_history.csv"), load_lookups(data / "lookup_tables.xlsx"), config)
    frame = result.average_velocity
    frame = frame[frame["Main Stage"] != "Average"]
    table = [(str(m), float(d)) for m, d in zip(frame["Main Stage"], frame["Overall"])]

    working = working_days_by_size(table)
    record = {
        "source": "velocity-analytics synthetic data, average_velocity table, Overall column",
        "velocity_settings": {"max_working_days": config.max_working_days,
                              "holiday_calendar": config.holiday_calendar},
        "size_ends_at_stage": STAGE_CHAIN_END,
        "stage_rows": [{"main_stage": m, "avg_working_days": round(d, 4)} for m, d in table],
        "working_days_by_size": {k: round(v, 4) for k, v in working.items()},
        "calendar_days_by_size": {k: round(to_calendar_days(v), 4) for k, v in working.items()},
        "conversion": CONVERSION_NOTE,
        "result_calendar_days_rounded": derive_sizes(table),
    }
    Path(args.out).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print("working days:", record["working_days_by_size"])
    print("calendar days:", record["calendar_days_by_size"])
    print("rounded:", record["result_calendar_days_rounded"])


if __name__ == "__main__":
    main()
