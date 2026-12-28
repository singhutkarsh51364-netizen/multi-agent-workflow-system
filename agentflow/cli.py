"""Use the agent team from a terminal."""

import argparse
import sys
from pathlib import Path

from agentflow import documents, service, store
from agentflow.report import build_report


def main() -> None:
    parser = argparse.ArgumentParser(prog="agentflow", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database tables")
    run = commands.add_parser("run", help="give the team a goal and follow along here")
    run.add_argument("goal")
    run.add_argument("--save", type=Path, metavar="FILE", help="save a Markdown report")
    add = commands.add_parser("add", help="add text, Markdown or PDF files the agents can search")
    add.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()

    if args.command == "add":
        sys.exit(_add(args.files))

    store.init_db()
    if args.command == "run":
        sys.exit(_follow(args.goal, args.save))


def _add(paths: list[Path]) -> int:
    failed = False
    for path in paths:
        try:
            print(documents.add_file(path.name, path.read_bytes()))
        except (documents.UnreadableFile, OSError) as error:
            print(error, file=sys.stderr)
            failed = True
    return 1 if failed else 0


def _follow(goal: str, save_to: Path | None) -> int:
    """Run a goal in this terminal, without the queue, stopping to ask when an agent is unsure."""
    run_id = store.create_run(goal)
    shown = 0
    while True:
        service.execute_run(run_id)
        events = store.list_events(run_id)
        for event in events[shown:]:
            print(f"\n[{event.agent}] {event.message}")
        shown = len(events)

        run = store.get_run(run_id)
        if run.status != "waiting":
            break
        print("\nType an answer, 'approve' to accept the work as it is, or 'stop'.")
        text = input("> ").strip()
        action = text.lower() if text.lower() in ("approve", "stop") else "answer"
        if text:
            store.save_reply(run_id, {"action": action, "message": text})

    print(f"\n{'=' * 60}\n{run.answer or run.error or 'Stopped.'}")
    if save_to:
        save_to.write_text(build_report(run, store.list_events(run_id)), encoding="utf-8")
        print(f"\nSaved the report to {save_to}")
    return 1 if run.status == "failed" else 0


if __name__ == "__main__":
    main()
