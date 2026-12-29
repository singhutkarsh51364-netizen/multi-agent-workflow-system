"""Runs and their history, in PostgreSQL (or SQLite on a laptop)."""

from collections.abc import Iterator
from contextlib import contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import func, make_url, null, or_, select, update

from agentflow.config import get_settings
from agentflow.database import STALE_AFTER, Event, Run, create_tables, now, open_session


@contextmanager
def open_checkpointer() -> Iterator[PostgresSaver | SqliteSaver]:
    """Where LangGraph keeps the state of each run between steps."""
    settings = get_settings()
    if settings.uses_postgres:
        url = make_url(settings.database_url).set(drivername="postgresql")
        with PostgresSaver.from_conn_string(url.render_as_string(hide_password=False)) as saver:
            yield saver
    else:
        with SqliteSaver.from_conn_string(make_url(settings.database_url).database) as saver:
            yield saver


def init_db() -> None:
    create_tables()
    with open_checkpointer() as checkpointer:
        checkpointer.setup()


def create_run(
    goal: str, workspace_id: str = "", user_id: str = "", check_plan: bool = False
) -> str:
    run = Run(goal=goal, workspace_id=workspace_id, created_by=user_id, check_plan=check_plan)
    with open_session() as session, session.begin():
        session.add(run)
    return run.id


def get_run(run_id: str) -> Run | None:
    with open_session() as session:
        return session.get(Run, run_id)


def list_runs(workspace_id: str, limit: int = 100) -> list[Run]:
    """Newest first."""
    newest = select(Run).filter_by(workspace_id=workspace_id).order_by(Run.created_at.desc())
    with open_session() as session:
        return list(session.scalars(newest.limit(limit)))


def count_waiting(workspace_ids: list[str]) -> dict[str, int]:
    """How many runs need a person, for each workspace that has any."""
    waiting = select(Run.workspace_id, func.count()).where(
        Run.workspace_id.in_(workspace_ids), Run.status == "waiting"
    )
    with open_session() as session:
        return dict(session.execute(waiting.group_by(Run.workspace_id)).all())


def list_events(run_id: str) -> list[Event]:
    with open_session() as session:
        return list(session.scalars(select(Event).filter_by(run_id=run_id).order_by(Event.id)))


def add_event(run_id: str, kind: str, agent: str, message: str, user_id: str = "") -> None:
    event = Event(run_id=run_id, kind=kind, agent=agent, message=message, user_id=user_id)
    with open_session() as session, session.begin():
        session.add(event)
        session.execute(update(Run).where(Run.id == run_id).values(updated_at=now()))


def update_run(run_id: str, **values) -> None:
    _change(Run.id == run_id, **values)


def add_usage(run_id: str, input_tokens: int, output_tokens: int, cost: float | None) -> None:
    """Count one AI call. Adding an unknown cost makes the run's total unknown."""
    _change(
        Run.id == run_id,
        ai_calls=Run.ai_calls + 1,
        input_tokens=Run.input_tokens + input_tokens,
        output_tokens=Run.output_tokens + output_tokens,
        cost=null() if cost is None else Run.cost + cost,
    )


def claim_run(run_id: str) -> bool:
    """Move a queued run to running. Only one worker can win, even if a job arrives twice."""
    return _change(Run.id == run_id, Run.status == "queued", status="running", error="")


def save_reply(run_id: str, reply: dict) -> bool:
    """Put a waiting run back in the queue with the human's reply. The first reply wins."""
    return _change(Run.id == run_id, Run.status == "waiting", status="queued", reply=reply)


def requeue_run(run_id: str) -> bool:
    stuck = Run.status.in_(("queued", "running")) & (Run.updated_at < now() - STALE_AFTER)
    return _change(Run.id == run_id, or_(Run.status == "failed", stuck), status="queued")


def _change(*conditions, **values) -> bool:
    with open_session() as session, session.begin():
        result = session.execute(update(Run).where(*conditions).values(updated_at=now(), **values))
        return result.rowcount == 1
