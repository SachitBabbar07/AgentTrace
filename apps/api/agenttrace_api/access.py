import hashlib
import time
from collections import OrderedDict, deque
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import LoginSession, Membership, Project, User, Workspace

COOKIE = "agenttrace_session"
DB = Annotated[Session, Depends(get_db)]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def timestamp(seconds: float | None) -> str | None:
    return (
        datetime.fromtimestamp(seconds, UTC).isoformat().replace("+00:00", "Z")
        if seconds is not None
        else None
    )


class RateLimiter:
    """Bounded, single-process fixed-window accounting."""

    def __init__(self, max_keys: int = 10_000):
        self.max_keys = max_keys
        self.entries: OrderedDict[str, deque[float]] = OrderedDict()
        self.lock = Lock()

    def check(self, key: str, limit: int, period: float = 60):
        now = time.monotonic()
        with self.lock:
            hits = self.entries.setdefault(key, deque())
            self.entries.move_to_end(key)
            if len(self.entries) > self.max_keys:
                self.entries.popitem(last=False)
            while hits and now - hits[0] >= period:
                hits.popleft()
            if len(hits) >= limit:
                remaining = max(1, int(period - (now - hits[0]) + 1))
                raise HTTPException(429, "Too many requests", headers={"Retry-After": str(remaining)})
            hits.append(now)


def optional_user(db: DB, session: Annotated[str | None, Cookie(alias=COOKIE)] = None) -> User | None:
    if not session or len(session) > 128:
        return None
    return db.scalar(
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(LoginSession.digest == digest(session), LoginSession.expires_at > time.time())
    )


def require_user(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if user is None:
        raise HTTPException(401, "Sign in to continue")
    return user


def workspace_role(db: Session, workspace_id: str, user: User) -> str:
    membership = db.get(Membership, (workspace_id, user.id))
    if not membership:
        raise HTTPException(404, "Workspace not found")
    return membership.role


def require_workspace(
    db: Session, workspace_id: str, user: User, *, manage: bool = False
) -> tuple[Workspace, str]:
    role = workspace_role(db, workspace_id, user)
    if manage and role not in {"owner", "admin"}:
        raise HTTPException(403, "Workspace administration requires an owner or admin")
    return db.get(Workspace, workspace_id), role


def require_project(
    project_id: str, db: DB, user: Annotated[User | None, Depends(optional_user)]
) -> Project:
    project = db.get(Project, project_id)
    if project and project.is_demo:
        return project
    if user is None:
        raise HTTPException(401, "Sign in to continue")
    if not project or not db.get(Membership, (project.workspace_id, user.id)):
        raise HTTPException(404, "Project not found")
    return project


def require_project_write(
    project: Annotated[Project, Depends(require_project)],
    db: DB,
    user: Annotated[User | None, Depends(optional_user)],
) -> Project:
    if project.is_demo:
        raise HTTPException(403, "The public demo is read-only")
    if workspace_role(db, project.workspace_id, require_user(user)) == "viewer":
        raise HTTPException(403, "This role has read-only project access")
    return project


def require_project_manage(
    project: Annotated[Project, Depends(require_project_write)],
    db: DB,
    user: Annotated[User, Depends(require_user)],
) -> Project:
    require_workspace(db, project.workspace_id, user, manage=True)
    return project


def check_auth_rate(request: Request, action: str, identity: str):
    host = request.client.host if request.client else "unknown"
    limiter = request.app.state.rate_limiter
    limiter.check(f"auth:{action}:ip:{host}", 20)
    limiter.check(f"auth:{action}:account:{digest(identity)}", 10)
