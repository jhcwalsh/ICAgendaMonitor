from __future__ import annotations

import argparse

from .agent import check_tracked_sources, seed_tracked_sources, watch_tracked_sources
from .pipeline import run_pipeline



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ic-monitor",
        description="Monitor public pension investment committee agendas and summarize them.",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Discover new agendas and summarize them.")
    run_cmd.add_argument("--sources", required=True, help="Path to source config file.")
    run_cmd.add_argument("--db", default="data/agenda_monitor.db", help="SQLite DB path.")
    run_cmd.add_argument("--output", default="data/latest_summaries.json", help="JSON output path.")

    seed_cmd = sub.add_parser("seed-tracked", help="Import validated agenda URLs into the tracking database.")
    seed_cmd.add_argument("--csv", required=True, help="CSV file with validated agenda URLs.")
    seed_cmd.add_argument("--db", default="data/agenda_monitor.db", help="SQLite DB path.")

    check_cmd = sub.add_parser("check-tracked", help="Check tracked agenda URLs for changes.")
    check_cmd.add_argument("--db", default="data/agenda_monitor.db", help="SQLite DB path.")
    check_cmd.add_argument("--output", default="data/agent_updates.json", help="JSON output path for detected changes.")

    watch_cmd = sub.add_parser("watch", help="Run the agenda agent on a recurring polling interval.")
    watch_cmd.add_argument("--db", default="data/agenda_monitor.db", help="SQLite DB path.")
    watch_cmd.add_argument("--output", default="data/agent_updates.json", help="JSON output path for detected changes.")
    watch_cmd.add_argument("--interval-minutes", type=int, default=360, help="Polling interval in minutes.")

    return parser



def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.command == "run":
        stats = run_pipeline(args.sources, args.db, args.output)
        print("Pipeline completed.")
        print(f"Sources: {stats['sources']}")
        print(f"Discovered: {stats['discovered']}")
        print(f"New agendas: {stats['new_agendas']}")
        print(f"Summaries generated: {stats['summaries_generated']}")
    elif args.command == "seed-tracked":
        stats = seed_tracked_sources(args.csv, args.db)
        print("Tracked source import completed.")
        print(f"Tracked sources: {stats['tracked_sources']}")
        print(f"Agendas inserted: {stats['agendas_inserted']}")
    elif args.command == "check-tracked":
        stats = check_tracked_sources(args.db, args.output)
        print("Tracked source check completed.")
        print(f"Tracked sources: {stats['tracked_sources']}")
        print(f"Changes detected: {stats['changes_detected']}")
        print(f"Errors: {stats['errors']}")
    elif args.command == "watch":
        watch_tracked_sources(args.db, args.output, args.interval_minutes)


if __name__ == "__main__":
    main()
