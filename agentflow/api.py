"""The web server: a JSON API for the web app, and the app's own files."""

import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Cookie, Depends, FastAPI, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from agentflow import accounts, costs, documents, memory, service, store
from agentflow.agents import SpecialistName
from agentflow.config import get_settings
from agentflow.database import Comment, Event, Run, User, Workspace
from agentflow.errors import NotFound, NotSignedIn, TooManyTries, UserError
from agentflow.report import build_report, report_name

WEB_FILES = Path(__file__).parent / "web"
COOKIE = "agentflow"
MAX_UPLOAD = 30 * 1024 * 1024
MAX_TRIES = 10
TRY_AGAIN_AFTER = 15 * 60
# Only the app's own files may load, so text written by an agent can't bring in anything else.
CONTENT_POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'"


# What the browser sends


class SignUp(BaseModel):
    name: str
    email: str
    password: str
    invite: str = ""


class SignIn(BaseModel):
    email: str
    password: str


class Name(BaseModel):
    name: str


class NewPassword(BaseModel):
    current: str
    new: str


class Role(BaseModel):
    role: Literal["owner", "member"]


class Goal(BaseModel):
    goal: str = Field(max_length=10_000)
    check_plan: bool = False


class PlanStep(BaseModel):
    agent: SpecialistName
    task: str = Field(max_length=2_000)
    needs_earlier: bool = True


class NewComment(BaseModel):
    message: str = Field(max_length=5_000)


class Reply(BaseModel):
    action: Literal["answer", "approve", "stop"]
    message: str = Field(default="", max_length=10_000)
    steps: list[PlanStep] | None = None


# Who is asking


def signed_in(agentflow: Annotated[str, Cookie()] = "") -> User:
    user = accounts.user_for(agentflow) if agentflow else None
    if not user:
        raise NotSignedIn("Sign in to go on.")
    return user


CurrentUser = Annotated[User, Depends(signed_in)]


def member_of(workspace_id: str, user: CurrentUser) -> Workspace:
    return accounts.get_workspace(user.id, workspace_id)[0]


def run_for(run_id: str, user: CurrentUser) -> Run:
    run = store.get_run(run_id)
    if not run:
        raise NotFound("This run doesn't exist, or you can't see it.")
    try:
        accounts.get_workspace(user.id, run.workspace_id)
    except NotFound as error:
        raise NotFound("This run doesn't exist, or you can't see it.") from error
    return run


CurrentWorkspace = Annotated[Workspace, Depends(member_of)]
CurrentRun = Annotated[Run, Depends(run_for)]


class Tries:
    """Slows down password guessing. Kept in memory, so a restart forgets it."""

    def __init__(self) -> None:
        self.failed: dict[str, list[float]] = defaultdict(list)

    def check(self, key: str) -> None:
        recent = [at for at in self.failed.pop(key, []) if at > time.time() - TRY_AGAIN_AFTER]
        if recent:
            self.failed[key] = recent
        if len(recent) >= MAX_TRIES:
            raise TooManyTries("Too many wrong passwords. Try again in 15 minutes.")

    def add(self, key: str) -> None:
        self.failed[key].append(time.time())

    def clear(self, key: str) -> None:
        self.failed.pop(key, None)


tries = Tries()
api = APIRouter(prefix="/api")


# Signing in


@api.post("/signup")
def sign_up(body: SignUp, request: Request, response: Response):
    user = accounts.sign_up(body.name, body.email, body.password, body.invite)
    _remember_browser(user, request, response)
    return _me(user)


@api.post("/login")
def sign_in(body: SignIn, request: Request, response: Response):
    key = f"{request.client.host} {body.email.strip().lower()}"
    tries.check(key)
    try:
        user = accounts.check_password(body.email, body.password)
    except UserError:
        tries.add(key)
        raise
    tries.clear(key)
    _remember_browser(user, request, response)
    return _me(user)


@api.post("/logout")
def sign_out(response: Response, agentflow: Annotated[str, Cookie()] = ""):
    accounts.close_login(agentflow)
    response.delete_cookie(COOKIE)


@api.get("/me")
def me(user: CurrentUser):
    return _me(user)


@api.patch("/me")
def rename_me(body: Name, user: CurrentUser):
    accounts.rename_user(user.id, body.name)


@api.post("/me/password")
def change_password(body: NewPassword, user: CurrentUser, agentflow: Annotated[str, Cookie()] = ""):
    try:
        accounts.check_password(user.email, body.current)
    except UserError as error:
        raise UserError("Your current password is wrong.") from error
    accounts.change_password(user.id, body.new, keep_token=agentflow)


# Teams


@api.post("/workspaces")
def create_team(body: Name, user: CurrentUser):
    return {"id": accounts.create_team(user.id, body.name).id}


@api.patch("/workspaces/{workspace_id}")
def rename_team(workspace_id: str, body: Name, user: CurrentUser):
    accounts.rename_team(user.id, workspace_id, body.name)


@api.get("/workspaces/{workspace_id}/members")
def list_members(workspace: CurrentWorkspace):
    active: dict[str, int] = defaultdict(int)
    started: dict[str, int] = defaultdict(int)
    for run in store.list_runs(workspace.id, limit=1_000):
        started[run.created_by] += 1
        active[run.created_by] += run.status in ("queued", "running", "waiting")
    return [
        {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": member.role,
            "joined_at": _time(member.joined_at),
            "seen_at": _time(user.seen_at),
            "runs": started[user.id],
            "active_runs": active[user.id],
        }
        for user, member in accounts.list_members(workspace.id)
    ]


@api.patch("/workspaces/{workspace_id}/members/{member_id}")
def set_role(workspace_id: str, member_id: str, body: Role, user: CurrentUser):
    accounts.set_role(user.id, workspace_id, member_id, body.role)


@api.delete("/workspaces/{workspace_id}/members/{member_id}")
def remove_member(workspace_id: str, member_id: str, user: CurrentUser):
    accounts.remove_member(user.id, workspace_id, member_id)


@api.post("/workspaces/{workspace_id}/invite")
def reset_invite(workspace_id: str, user: CurrentUser):
    return {"invite": accounts.reset_invite(user.id, workspace_id)}


@api.get("/invites/{code}")
def show_invite(code: str):
    team = accounts.find_invite(code)
    return {"team": team.name, "members": len(accounts.list_members(team.id))}


@api.post("/invites/{code}")
def accept_invite(code: str, user: CurrentUser):
    return {"id": accounts.accept_invite(user.id, code).id}


# Runs


@api.get("/workspaces/{workspace_id}/runs")
def list_runs(workspace: CurrentWorkspace):
    runs = store.list_runs(workspace.id)
    people = accounts.names({run.created_by for run in runs})
    comments = store.count_comments([run.id for run in runs])
    return [{**_run_summary(run, people), "comments": comments.get(run.id, 0)} for run in runs]


@api.post("/workspaces/{workspace_id}/runs")
def start_run(body: Goal, workspace: CurrentWorkspace, user: CurrentUser):
    return {"id": service.start_run(body.goal, workspace.id, user.id, body.check_plan)}


@api.get("/runs/{run_id}")
def show_run(run: CurrentRun):
    events = store.list_events(run.id)
    comments = store.list_comments(run.id)
    everybody = {run.created_by, *(item.user_id for item in [*events, *comments])}
    people = accounts.names(everybody)
    return {
        **_run_summary(run, people),
        "asks": run.asks,
        "question": run.question,
        "draft": run.draft,
        "answer": run.answer,
        "error": run.error,
        "usage": costs.describe(run),
        "can_retry": run.can_retry,
        "events": [_event(event, people) for event in events],
        "comments": [_comment(comment, people) for comment in comments],
    }


@api.post("/runs/{run_id}/reply")
def reply_to_run(body: Reply, run: CurrentRun, user: CurrentUser):
    steps = body.steps and [step.model_dump() for step in body.steps]
    service.reply_to_run(run.id, body.action, body.message, user.id, steps)


@api.post("/runs/{run_id}/retry")
def retry_run(run: CurrentRun):
    service.retry_run(run.id)


@api.post("/runs/{run_id}/comments")
def add_comment(body: NewComment, run: CurrentRun, user: CurrentUser):
    message = body.message.strip()
    if not message:
        raise UserError("Write a comment first.")
    store.add_comment(run.id, user.id, message)


@api.delete("/runs/{run_id}/comments/{comment_id}")
def delete_comment(comment_id: int, run: CurrentRun, user: CurrentUser):
    if not store.delete_comment(run.id, user.id, comment_id):
        raise NotFound("This comment is gone, or it isn't yours.")


@api.get("/runs/{run_id}/report")
def download_report(run: CurrentRun):
    events = store.list_events(run.id)
    people = accounts.names({event.user_id for event in events})
    headers = {"Content-Disposition": f'attachment; filename="{quote(report_name(run))}"'}
    return Response(build_report(run, events, people), media_type="text/markdown", headers=headers)


# Documents


@api.get("/workspaces/{workspace_id}/documents")
def list_documents(workspace: CurrentWorkspace):
    stored = memory.list_documents(workspace.id)
    people = accounts.names({document.added_by for document in stored})
    return [
        {
            "name": document.name,
            "pages": document.pages,
            "added_by": people.get(document.added_by, ""),
            "added_at": document.added_at,
        }
        for document in stored
    ]


@api.post("/workspaces/{workspace_id}/documents")
def add_document(file: UploadFile, workspace: CurrentWorkspace, user: CurrentUser):
    if file.size and file.size > MAX_UPLOAD:
        raise UserError(f"{file.filename} is too big. The limit is 30 MB.")
    added = documents.add_file(file.filename or "", file.file.read(), workspace.id, user.id)
    return {"message": str(added)}


@api.delete("/workspaces/{workspace_id}/documents")
def delete_document(name: str, workspace: CurrentWorkspace):
    memory.delete_document(name, workspace.id)


# What the browser gets back


def _me(user: User) -> dict:
    workspaces = accounts.list_workspaces(user.id)
    waiting = store.count_waiting([workspace.id for workspace, _ in workspaces])
    return {
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "demo": get_settings().llm_provider == "demo",
        "workspaces": [
            {
                "id": workspace.id,
                "name": workspace.name,
                "personal": workspace.personal,
                "role": role,
                "invite": workspace.invite if role == "owner" else None,
                "waiting": waiting.get(workspace.id, 0),
            }
            for workspace, role in workspaces
        ],
    }


def _run_summary(run: Run, people: dict[str, str]) -> dict:
    return {
        "id": run.id,
        "workspace_id": run.workspace_id,
        "goal": run.goal,
        "status": run.status,
        "plan": run.plan,
        "step": run.step,
        "together": run.together,
        "created_by": run.created_by,
        "started_by": people.get(run.created_by, ""),
        "created_at": _time(run.created_at),
        "updated_at": _time(run.updated_at),
    }


def _event(event: Event, people: dict[str, str]) -> dict:
    return {
        "id": event.id,
        "kind": event.kind,
        "agent": event.agent,
        "person": people.get(event.user_id, ""),
        "message": event.message,
        "created_at": _time(event.created_at),
    }


def _comment(comment: Comment, people: dict[str, str]) -> dict:
    return {
        "id": comment.id,
        "user_id": comment.user_id,
        "person": people.get(comment.user_id, ""),
        "message": comment.message,
        "created_at": _time(comment.created_at),
    }


def _time(moment: datetime) -> str:
    return moment.isoformat() + "Z"


def _remember_browser(user: User, request: Request, response: Response) -> None:
    response.set_cookie(
        COOKIE,
        accounts.open_login(user.id),
        max_age=int(accounts.SIGNED_IN_FOR.total_seconds()),
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )


@asynccontextmanager
async def _start(app: FastAPI):
    store.init_db()
    yield


app = FastAPI(title="Agentflow", lifespan=_start, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    """Refuse changes that another website asks the person's browser to make."""
    origin = request.headers.get("origin")
    changes = request.method not in ("GET", "HEAD", "OPTIONS")
    if changes and origin and urlparse(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "This request came from another website."}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CONTENT_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(UserError)
def show_problem(request: Request, error: UserError):
    return JSONResponse({"detail": str(error)}, error.status)


@app.exception_handler(RequestValidationError)
def show_invalid(request: Request, error: RequestValidationError):
    first = error.errors()[0]
    return JSONResponse({"detail": f"{first['loc'][-1]}: {first['msg']}"}, 422)


app.include_router(api)


@app.get("/api/{path:path}", include_in_schema=False)
def unknown_api(path: str):
    raise NotFound("There is nothing here.")


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    """The app's files. Every other address gets the app itself, which shows the right page."""
    file = (WEB_FILES / path).resolve()
    if path and file.is_file() and file.is_relative_to(WEB_FILES.resolve()):
        # Files in assets have a hash in their name, so they never change.
        age = "max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers={"Cache-Control": f"public, {age}"})
    return FileResponse(WEB_FILES / "index.html", headers={"Cache-Control": "no-cache"})
