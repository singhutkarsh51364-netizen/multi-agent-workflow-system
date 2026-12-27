"""Runs and their history, in PostgreSQL (or SQLite on a laptop)."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from sqlalchemy import JSON, ForeignKey, String, Text, create_engine, make_url, or_, select, update
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from agentflow.config import get_settings

# After this long without news, assume the worker died and let the user retry.
STALE_AFTER = timedelta(minutes=10)


def _now() -> datetime:
    # SQLite can't store time zones, so every time in the database is plain UTC.
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Run(Base):
    """One goal. Status is queued, running, waiting, done, stopped or failed."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    question: Mapped[str] = mapped_column(Text, default="")
    draft: Mapped[str] = mapped_column(Text, default="")
    reply: Mapped[dict | None] = mapped_column(JSON, default=None)
    answer: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(default=_now)
    updated_at: Mapped[datetime] = mapped_column(default=_now)

    @property
    def can_retry(self) -> bool:
        stuck = self.status in ("queued", "running") and self.updated_at < _now() - STALE_AFTER
        return self.status == "failed" or stuck


class Event(Base):
    """One line in a run's timeline."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    agent: Mapped[str] = mapped_column(String(20))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=_now)


@lru_cache
def _engine():
    settings = get_settings()
    if not settings.uses_postgres:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
    return create_engine(settings.database_url, pool_pre_ping=True)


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
    Base.metadata.create_all(_engine())
    with open_checkpointer() as checkpointer:
        checkpointer.setup()


def create_run(goal: str) -> str:
    run_id = str(uuid.uuid4())
    with Session(_engine()) as session, session.begin():
        session.add(Run(id=run_id, goal=goal))
    return run_id


def get_run(run_id: str) -> Run | None:
    with Session(_engine()) as session:
        return session.get(Run, run_id)


def list_runs(limit: int = 30) -> list[Run]:
    with Session(_engine()) as session:
        return list(session.scalars(select(Run).order_by(Run.created_at.desc()).limit(limit)))


def list_events(run_id: str) -> list[Event]:
    with Session(_engine()) as session:
        return list(session.scalars(select(Event).filter_by(run_id=run_id).order_by(Event.id)))


def add_event(run_id: str, kind: str, agent: str, message: str) -> None:
    with Session(_engine()) as session, session.begin():
        session.add(Event(run_id=run_id, kind=kind, agent=agent, message=message))
        session.execute(update(Run).where(Run.id == run_id).values(updated_at=_now()))


def update_run(run_id: str, **values) -> None:
    _change(Run.id == run_id, **values)


def claim_run(run_id: str) -> bool:
    """Move a queued run to running. Only one worker can win, even if a job arrives twice."""
    return _change(Run.id == run_id, Run.status == "queued", status="running", error="")


def save_reply(run_id: str, reply: dict) -> bool:
    """Put a waiting run back in the queue with the human's reply."""
    return _change(Run.id == run_id, Run.status == "waiting", status="queued", reply=reply)


def requeue_run(run_id: str) -> bool:
    stuck = Run.status.in_(("queued", "running")) & (Run.updated_at < _now() - STALE_AFTER)
    return _change(Run.id == run_id, or_(Run.status == "failed", stuck), status="queued")


def _change(*conditions, **values) -> bool:
    with Session(_engine()) as session, session.begin():
        result = session.execute(update(Run).where(*conditions).values(updated_at=_now(), **values))
        return result.rowcount == 1
