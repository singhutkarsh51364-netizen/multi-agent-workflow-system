"""People, how they sign in, and the workspaces they share."""

import hashlib
import re
import secrets
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from agentflow import memory
from agentflow.config import get_settings
from agentflow.database import Login, Member, Run, User, Workspace, now, open_session
from agentflow.errors import NotAllowed, NotFound, UserError

SIGNED_IN_FOR = timedelta(days=30)
MIN_PASSWORD = 8
MAX_PASSWORD = 200

_hasher = PasswordHasher()
# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
_NOBODY = _hasher.hash(secrets.token_hex())


# People


def sign_up(name: str, email: str, password: str, invite: str = "") -> User:
    """Create an account with a personal workspace, and join a team if there is an invite."""
    if not get_settings().open_signup and not invite and list_users():
        raise NotAllowed("You need an invite link to create an account here.")
    team = find_invite(invite) if invite else None

    user = User(name=_clean_name(name), email=_clean_email(email), password=_hash(password))
    workspace = Workspace(name="Personal")
    try:
        with open_session() as session, session.begin():
            first = not session.scalar(select(func.count(User.id)))
            session.add_all([user, workspace])
            session.flush()
            session.add(Member(workspace_id=workspace.id, user_id=user.id, role="owner"))
            if team:
                session.add(Member(workspace_id=team.id, user_id=user.id))
            if first:
                # Work done before there were accounts goes to the first person.
                session.execute(
                    update(Run)
                    .where(Run.workspace_id == "")
                    .values(workspace_id=workspace.id, created_by=user.id)
                )
    except IntegrityError as error:
        raise UserError("There is already an account with this email. Sign in instead.") from error
    if first:
        memory.move_unowned(workspace.id)
    return user


def check_password(email: str, password: str) -> User:
    with open_session() as session:
        user = session.scalar(select(User).filter_by(email=email.strip().lower()))
    try:
        _hasher.verify(user.password if user else _NOBODY, password)
    except VerificationError:
        user = None
    if not user:
        raise UserError("The email or password is wrong.")
    return user


def change_password(user_id: str, password: str, keep_token: str = "") -> None:
    """Set a new password and sign out every other browser."""
    hashed = _hash(password)
    with open_session() as session, session.begin():
        session.execute(update(User).where(User.id == user_id).values(password=hashed))
        session.execute(
            delete(Login).where(Login.user_id == user_id, Login.token != _digest(keep_token))
        )


def rename_user(user_id: str, name: str) -> None:
    with open_session() as session, session.begin():
        session.execute(update(User).where(User.id == user_id).values(name=_clean_name(name)))


def find_user(email: str) -> User | None:
    with open_session() as session:
        return session.scalar(select(User).filter_by(email=email.strip().lower()))


def list_users() -> list[User]:
    with open_session() as session:
        return list(session.scalars(select(User).order_by(User.created_at)))


def names(user_ids: set[str]) -> dict[str, str]:
    """Names by id, including people who have since left the team."""
    with open_session() as session:
        found = session.execute(select(User.id, User.name).where(User.id.in_(user_ids)))
        return dict(found.all())


# Signed-in browsers


def open_login(user_id: str) -> str:
    """Return the secret for the browser's cookie."""
    token = secrets.token_urlsafe(32)
    login = Login(token=_digest(token), user_id=user_id, expires_at=now() + SIGNED_IN_FOR)
    with open_session() as session, session.begin():
        session.execute(delete(Login).where(Login.expires_at < now()))
        session.add(login)
    return token


def user_for(token: str) -> User | None:
    with open_session() as session, session.begin():
        login = session.get(Login, _digest(token))
        if not login or login.expires_at < now():
            return None
        user = session.get(User, login.user_id)
        # Once a minute is enough to show who is online.
        if user.seen_at < now() - timedelta(minutes=1):
            user.seen_at = now()
        return user


def close_login(token: str) -> None:
    with open_session() as session, session.begin():
        session.execute(delete(Login).where(Login.token == _digest(token)))


# Workspaces


def create_team(user_id: str, name: str) -> Workspace:
    team = Workspace(name=_clean_name(name), invite=_new_invite())
    with open_session() as session, session.begin():
        session.add(team)
        session.flush()
        session.add(Member(workspace_id=team.id, user_id=user_id, role="owner"))
    return team


def list_workspaces(user_id: str) -> list[tuple[Workspace, str]]:
    """The person's workspaces and their role in each, personal first."""
    query = (
        select(Workspace, Member.role)
        .join(Member, Member.workspace_id == Workspace.id)
        .where(Member.user_id == user_id)
        .order_by(Workspace.invite.is_not(None), Workspace.name)
    )
    with open_session() as session:
        return list(session.execute(query))


def get_workspace(user_id: str, workspace_id: str) -> tuple[Workspace, str]:
    """Every request for a team's data goes through here, so outsiders can't tell it exists."""
    for workspace, role in list_workspaces(user_id):
        if workspace.id == workspace_id:
            return workspace, role
    raise NotFound("This workspace doesn't exist, or you are not in it.")


def list_members(workspace_id: str) -> list[tuple[User, Member]]:
    query = (
        select(User, Member)
        .join(Member, Member.user_id == User.id)
        .where(Member.workspace_id == workspace_id)
        .order_by(Member.joined_at)
    )
    with open_session() as session:
        return list(session.execute(query))


def rename_team(user_id: str, workspace_id: str, name: str) -> None:
    _require_owner(user_id, workspace_id)
    _change_workspace(workspace_id, name=_clean_name(name))


def reset_invite(user_id: str, workspace_id: str) -> str:
    """Make a new invite link, so the old one stops working."""
    _require_owner(user_id, workspace_id)
    invite = _new_invite()
    _change_workspace(workspace_id, invite=invite)
    return invite


def find_invite(code: str) -> Workspace:
    with open_session() as session:
        team = session.scalar(select(Workspace).filter_by(invite=code)) if code else None
    if not team:
        raise NotFound("This invite link no longer works. Ask your team for a new one.")
    return team


def accept_invite(user_id: str, code: str) -> Workspace:
    team = find_invite(code)
    with open_session() as session, session.begin():
        if not session.get(Member, (team.id, user_id)):
            session.add(Member(workspace_id=team.id, user_id=user_id))
    return team


def set_role(user_id: str, workspace_id: str, member_id: str, role: str) -> None:
    _require_owner(user_id, workspace_id)
    if role not in ("owner", "member"):
        raise UserError("A person is either an owner or a member.")
    with open_session() as session, session.begin():
        member = _get_member(session, workspace_id, member_id)
        member.role = role
        _keep_an_owner(session, workspace_id)


def remove_member(user_id: str, workspace_id: str, member_id: str) -> None:
    """Owners can remove anybody. Everybody can remove themselves, which is how you leave."""
    if member_id == user_id:
        workspace, _ = get_workspace(user_id, workspace_id)
        if workspace.personal:
            raise NotAllowed("You can't leave your personal workspace.")
    else:
        _require_owner(user_id, workspace_id)
    with open_session() as session, session.begin():
        session.delete(_get_member(session, workspace_id, member_id))
        _keep_an_owner(session, workspace_id)


def _require_owner(user_id: str, workspace_id: str) -> None:
    workspace, role = get_workspace(user_id, workspace_id)
    if workspace.personal:
        raise NotAllowed("A personal workspace is only for you. Create a team to work together.")
    if role != "owner":
        raise NotAllowed("Only an owner of the team can do this.")


def _get_member(session, workspace_id: str, member_id: str) -> Member:
    member = session.get(Member, (workspace_id, member_id))
    if not member:
        raise NotFound("This person is not in the team.")
    return member


def _keep_an_owner(session, workspace_id: str) -> None:
    session.flush()
    owners = select(func.count()).select_from(Member).filter_by(workspace_id=workspace_id)
    if not session.scalar(owners.filter_by(role="owner")):
        raise UserError("A team needs an owner. Make somebody else an owner first.")


def _change_workspace(workspace_id: str, **values) -> None:
    with open_session() as session, session.begin():
        session.execute(update(Workspace).where(Workspace.id == workspace_id).values(**values))


def _new_invite() -> str:
    return secrets.token_urlsafe(12)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _hash(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise UserError(f"Use a password with at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise UserError(f"Use a password with at most {MAX_PASSWORD} characters.")
    return _hasher.hash(password)


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise UserError("Write a name first.")
    if len(name) > 80:
        raise UserError("Use a name with at most 80 characters.")
    return name


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise UserError("This doesn't look like an email address.")
    return email
