"""Start the web app, or use the agent team from a terminal."""

import argparse
import getpass
import sys
from pathlib import Path

from agentflow import accounts, documents, scoring, service, store
from agentflow.costs import describe
from agentflow.errors import UserError
from agentflow.report import build_report


def main() -> None:
    parser = argparse.ArgumentParser(prog="agentflow", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="start the web app")
    serve.add_argument("--host", default="127.0.0.1", help="0.0.0.0 lets other computers connect")
    serve.add_argument("--port", type=int, default=8000)
    commands.add_parser("init", help="create the database tables")
    run = commands.add_parser("run", help="give the team a goal and follow along here")
    run.add_argument("goal")
    run.add_argument("--save", type=Path, metavar="FILE", help="save a Markdown report")
    add = commands.add_parser("add", help="add text, Markdown or PDF files the agents can search")
    add.add_argument("files", nargs="+", type=Path)
    for command in (run, add):
        command.add_argument("--email", help="whose personal workspace to use")
    scored = commands.add_parser("score", help="run example goals and check the answers")
    scored.add_argument("examples", type=Path, help="a file such as samples/goals.json")
    reset = commands.add_parser("reset-password", help="set a new password for somebody")
    reset.add_argument("email")
    args = parser.parse_args()

    if args.command == "serve":
        _serve(args.host, args.port)
        return
    store.init_db()
    try:
        if args.command == "reset-password":
            _reset_password(args.email)
        elif args.command == "score":
            sys.exit(_score(args.examples))
        elif args.command == "add":
            sys.exit(_add(args.files, *_personal_workspace(args.email)))
        elif args.command == "run":
            sys.exit(_follow(args.goal, args.save, *_personal_workspace(args.email)))
    except UserError as error:
        sys.exit(str(error))


def _serve(host: str, port: int) -> None:
    import uvicorn

    print(f"Open http://localhost:{port} in your browser. Press Ctrl+C here to stop.", flush=True)
    uvicorn.run("agentflow.api:app", host=host, port=port, log_level="warning")


def _personal_workspace(email: str | None) -> tuple[str, str]:
    """The workspace and user ids to work as. Both are empty until somebody has an account."""
    if email:
        user = accounts.find_user(email)
        if not user:
            raise UserError(f"There is no account for {email}.")
    else:
        users = accounts.list_users()
        if not users:
            return "", ""
        if len(users) > 1:
            raise UserError("Several people have an account. Add --email to say who you are.")
        user = users[0]
    workspace, _ = accounts.list_workspaces(user.id)[0]
    return workspace.id, user.id


def _reset_password(email: str) -> None:
    user = accounts.find_user(email)
    if not user:
        raise UserError(f"There is no account for {email}.")
    accounts.change_password(user.id, getpass.getpass(f"New password for {user.name}: "))
    print("Saved. They are signed out everywhere and can sign in with the new password.")


def _score(path: Path) -> int:
    examples = scoring.read_examples(path)
    passed = 0
    for result in scoring.score(examples, path.parent):
        passed += not result.problem
        print(f"\n{'FAIL' if result.problem else 'PASS'}  {result.goal} ({result.seconds:.0f} s)")
        for line in filter(None, (result.problem, result.usage)):
            print(f"      {line}")
    print(f"\n{passed} of {len(examples)} goals passed.")
    return 0 if passed == len(examples) else 1


def _add(paths: list[Path], workspace_id: str, user_id: str) -> int:
    failed = False
    for path in paths:
        try:
            print(documents.add_file(path.name, path.read_bytes(), workspace_id, user_id))
        except (documents.UnreadableFile, OSError) as error:
            print(error, file=sys.stderr)
            failed = True
    return 1 if failed else 0


def _follow(goal: str, save_to: Path | None, workspace_id: str, user_id: str) -> int:
    """Run a goal in this terminal, without the queue, stopping to ask when an agent is unsure."""
    run_id = store.create_run(goal, workspace_id, user_id)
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
            store.save_reply(run_id, {"action": action, "message": text, "by": user_id})

    print(f"\n{'=' * 60}\n{run.answer or run.error or 'Stopped.'}")
    if usage := describe(run):
        print(f"\n{usage}")
    if save_to:
        save_to.write_text(build_report(run, store.list_events(run_id)), encoding="utf-8")
        print(f"\nSaved the report to {save_to}")
    return 1 if run.status == "failed" else 0


if __name__ == "__main__":
    main()
