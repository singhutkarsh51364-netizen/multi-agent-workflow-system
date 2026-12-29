"""The database connection, the tables, and small upgrades for databases made by older versions."""

import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import JSON, ForeignKey, String, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from agentflow.config import get_settings

# After this long without news, assume the worker died and let the user retry.
STALE_AFTER = timedelta(minutes=10)


def now() -> datetime:
    # SQLite can't store time zones, so every time in the database is plain UTC.
    return datetime.now(UTC).replace(tzinfo=None)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password: Mapped[str] = mapped_column(String(200))  # hashed
    seen_at: Mapped[datetime] = mapped_column(default=now)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Login(Base):
    """One signed-in browser. Only a hash of its cookie is kept."""

    __tablename__ = "logins"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime]


class Workspace(Base):
    """Where runs and documents live. A personal one has no invite code, so nobody can join it."""

    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80))
    invite: Mapped[str | None] = mapped_column(String(32), unique=True, default=None)
    created_at: Mapped[datetime] = mapped_column(default=now)

    @property
    def personal(self) -> bool:
        return self.invite is None


class Member(Base):
    """Role is owner or member."""

    __tablename__ = "members"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(10), default="member")
    joined_at: Mapped[datetime] = mapped_column(default=now)


class Run(Base):
    """One goal. Status is queued, running, waiting, done, stopped or failed."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    # Both are empty for runs started in a terminal before anybody had an account.
    workspace_id: Mapped[str] = mapped_column(String(36), default="", server_default="", index=True)
    created_by: Mapped[str] = mapped_column(String(36), default="", server_default="")
    goal: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    plan: Mapped[list | None] = mapped_column(JSON, default=None)
    step: Mapped[int] = mapped_column(default=0, server_default="0")  # how many steps are done
    # True when the person who started the run wants to see the plan before work starts.
    check_plan: Mapped[bool] = mapped_column(default=False, server_default="0")
    # What a waiting run needs: an answer to its question, or a look at its plan.
    asks: Mapped[str] = mapped_column(String(10), default="answer", server_default="answer")
    # How many steps are being worked on at the same time, counted from `step`.
    together: Mapped[int] = mapped_column(default=1, server_default="1")
    question: Mapped[str] = mapped_column(Text, default="")
    draft: Mapped[str] = mapped_column(Text, default="")
    reply: Mapped[dict | None] = mapped_column(JSON, default=None)
    answer: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    ai_calls: Mapped[int] = mapped_column(default=0, server_default="0")
    input_tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    # In US dollars. Null once any call had an unknown price, because the total is unknown too.
    cost: Mapped[float | None] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now)

    @property
    def can_retry(self) -> bool:
        stuck = self.status in ("queued", "running") and self.updated_at < now() - STALE_AFTER
        return self.status == "failed" or stuck


class Event(Base):
    """One line in a run's timeline."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    agent: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[str] = mapped_column(String(36), default="", server_default="")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Comment(Base):
    """What teammates say to each other about a run. The agents don't read it."""

    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=now)


@lru_cache
def engine():
    settings = get_settings()
    if not settings.uses_postgres:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
    return create_engine(settings.database_url, pool_pre_ping=True)


def open_session() -> Session:
    """A session whose results can still be read after it closes."""
    return Session(engine(), expire_on_commit=False)


def create_tables() -> None:
    Base.metadata.create_all(engine())
    _add_missing_columns()


def _add_missing_columns() -> None:
    """Bring tables from an older version up to date. New columns need a default or allow null."""
    existing = inspect(engine())
    with engine().begin() as connection:
        for table in Base.metadata.sorted_tables:
            present = {column["name"] for column in existing.get_columns(table.name)}
            missing = [column for column in table.columns if column.name not in present]
            for column in missing:
                kind = column.type.compile(engine().dialect)
                default = f" DEFAULT '{column.server_default.arg}'" if column.server_default else ""
                null = "" if column.nullable else " NOT NULL"
                connection.execute(
                    text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {kind}{default}{null}")
                )
            for index in table.indexes:
                if any(column in missing for column in index.columns):
                    index.create(connection)
