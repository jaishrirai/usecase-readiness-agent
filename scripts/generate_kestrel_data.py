"""Generate Agent A's Kestrel data and the booked schedule (run once, offline).

    python scripts/generate_kestrel_data.py --seed 42
"""
import argparse

from agent_a.kestrel_data import DATA_DIR, write_all


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(DATA_DIR), help="output folder")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    summary = write_all(args.out, args.seed)
    print(f"Kestrel Retail Group: {summary['use_cases']} use cases, {summary['data_sources']} data sources, "
          f"{summary['scheduled_activities']} scheduled activities")
    print("Wrote:", ", ".join(summary["files"]))


if __name__ == "__main__":
    main()
