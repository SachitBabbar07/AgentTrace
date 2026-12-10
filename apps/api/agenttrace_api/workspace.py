import logging
import secrets
import time
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator
from sqlalchemy import select, update

from .access import (
    DB,
    digest,
    require_project,
    require_project_manage,
    require_user,
    require_workspace,
    timestamp,
)
from .auth import Name
from .models import APIKey, Membership, Project, TraceRecord, User, Workspace

router = APIRouter(prefix="/api", tags=["Workspaces and projects"])
log = logging.getLogger("agenttrace.audit")
Account = Annotated[User, Depends(require_user)]
ReadableProject = Annotated[Project, Depends(require_project)]
ManagedProject = Annotated[Project, Depends(require_project_manage)]
Environment = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
DEFAULT_ENVIRONMENTS = ["development", "staging", "production"]


class Named(BaseModel):
    name: Name


class ProjectUpdate(BaseModel):
    name: Name | None = None
    environments: Annotated[list[Environment], Field(min_length=1, max_length=30)] | None = None

    @field_validator("environments")
    @classmethod
    def distinct_environments(cls, value):
        if value and len(value) != len(set(value)):
            raise ValueError("Environment names must be distinct")
        return value


class KeyRequest(Named):
    environment: Environment | None = None
    expires_in_days: Annotated[int, Field(ge=1, le=365)] | None = None


class MemberRequest(BaseModel):
    email: EmailStr
    role: Literal["admin", "developer", "viewer"]


def public_project(project: Project) -> dict:
    return {
        "id": project.id,
        "name": project.name,
        "workspace_id": project.workspace_id,
        "environments": project.environments,
        "is_demo": project.is_demo,
    }


@router.get("/workspaces")
def workspaces(db: DB, user: Account):
    rows = db.execute(
        select(Workspace, Membership.role)
        .join(Membership)
        .where(Membership.user_id == user.id)
        .order_by(Workspace.name, Workspace.id)
    )
    return [{"id": workspace.id, "name": workspace.name, "role": role} for workspace, role in rows]


@router.post("/workspaces", status_code=201)
def create_workspace(body: Named, db: DB, user: Account):
    workspace = Workspace(id=uuid4().hex, name=body.name)
    db.add(workspace)
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.commit()
    log.info("workspace_created workspace_id=%s actor=%s", workspace.id, user.id)
    return {"id": workspace.id, "name": workspace.name, "role": "owner"}


@router.patch("/workspaces/{workspace_id}")
def update_workspace(workspace_id: str, body: Named, db: DB, user: Account):
    workspace, role = require_workspace(db, workspace_id, user, manage=True)
    workspace.name = body.name
    db.commit()
    return {"id": workspace.id, "name": workspace.name, "role": role}


@router.get("/workspaces/{workspace_id}/members")
def members(workspace_id: str, db: DB, user: Account):
    require_workspace(db, workspace_id, user, manage=True)
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership)
        .where(Membership.workspace_id == workspace_id)
        .order_by(User.name, User.id)
    )
    return [
        {"id": member.id, "name": member.name, "email": member.email, "role": role}
        for member, role in rows
    ]


@router.put("/workspaces/{workspace_id}/members")
def upsert_member(workspace_id: str, body: MemberRequest, db: DB, user: Account):
    _, actor_role = require_workspace(db, workspace_id, user, manage=True)
    target = db.scalar(select(User).where(User.email == body.email.casefold()))
    if not target:
        raise HTTPException(404, "Ask the person to register before adding them")
    membership = db.get(Membership, (workspace_id, target.id))
    if (membership and membership.role == "owner") or (
        actor_role != "owner" and (body.role == "admin" or (membership and membership.role == "admin"))
    ):
        raise HTTPException(403, "Only the owner can manage administrators")
    if membership:
        membership.role = body.role
    else:
        db.add(Membership(workspace_id=workspace_id, user_id=target.id, role=body.role))
    db.commit()
    log.info(
        "membership_updated workspace_id=%s actor=%s member=%s role=%s",
        workspace_id,
        user.id,
        target.id,
        body.role,
    )
    return {"id": target.id, "name": target.name, "email": target.email, "role": body.role}


@router.delete("/workspaces/{workspace_id}/members/{member_id}", status_code=204)
def remove_member(workspace_id: str, member_id: str, db: DB, user: Account):
    _, actor_role = require_workspace(db, workspace_id, user, manage=True)
    membership = db.get(Membership, (workspace_id, member_id))
    if not membership:
        raise HTTPException(404, "Member not found")
    if membership.role == "owner" or (membership.role == "admin" and actor_role != "owner"):
        raise HTTPException(403, "This role cannot remove that member")
    db.delete(membership)
    db.commit()
    log.info("membership_removed workspace_id=%s actor=%s member=%s", workspace_id, user.id, member_id)


@router.get("/workspaces/{workspace_id}/projects")
def projects(workspace_id: str, db: DB, user: Account):
    require_workspace(db, workspace_id, user)
    return [
        public_project(project)
        for project in db.scalars(
            select(Project)
            .where(Project.workspace_id == workspace_id)
            .order_by(Project.name, Project.id)
        )
    ]


@router.post("/workspaces/{workspace_id}/projects", status_code=201)
def create_project(workspace_id: str, body: Named, db: DB, user: Account):
    require_workspace(db, workspace_id, user, manage=True)
    project = Project(
        id=uuid4().hex,
        workspace_id=workspace_id,
        name=body.name,
        environments=DEFAULT_ENVIRONMENTS.copy(),
        is_demo=False,
    )
    db.add(project)
    db.commit()
    log.info("project_created project_id=%s actor=%s", project.id, user.id)
    return public_project(project)


@router.get("/projects/{project_id}")
def get_project(project: ReadableProject):
    return public_project(project)


@router.patch("/projects/{project_id}")
def update_project(body: ProjectUpdate, project: ManagedProject, db: DB):
    if body.name is not None:
        project.name = body.name
    if body.environments is not None:
        removed = set(project.environments) - set(body.environments)
        if removed:
            used = db.scalar(
                select(TraceRecord.id)
                .where(TraceRecord.project_id == project.id, TraceRecord.environment.in_(removed))
                .limit(1)
            )
            scoped = db.scalar(
                select(APIKey.id)
                .where(
                    APIKey.project_id == project.id,
                    APIKey.environment.in_(removed),
                    APIKey.revoked_at.is_(None),
                )
                .limit(1)
            )
            if used or scoped:
                raise HTTPException(409, "An environment still has traces or an active scoped key")
        project.environments = body.environments
    db.commit()
    return public_project(project)


def public_key(key: APIKey) -> dict:
    return {
        "id": key.id,
        "name": key.name,
        "prefix": key.prefix,
        "environment": key.environment,
        "created_at": timestamp(key.created_at),
        "expires_at": timestamp(key.expires_at),
        "revoked_at": timestamp(key.revoked_at),
    }


def new_key(db: DB, project: Project, name: str, environment: str | None, expires_at: float | None):
    token = "at_" + secrets.token_urlsafe(32)
    key = APIKey(
        id=uuid4().hex,
        project_id=project.id,
        name=name,
        environment=environment,
        prefix=token[:12],
        digest=digest(token),
        created_at=time.time(),
        expires_at=expires_at,
    )
    db.add(key)
    db.commit()
    return public_key(key) | {"api_key": token}


@router.get("/projects/{project_id}/keys")
def keys(project: ManagedProject, db: DB):
    return [
        public_key(key)
        for key in db.scalars(
            select(APIKey)
            .where(APIKey.project_id == project.id)
            .order_by(APIKey.created_at.desc())
            .limit(250)
        )
    ]


@router.post("/projects/{project_id}/keys", status_code=201)
def create_key(body: KeyRequest, project: ManagedProject, db: DB, user: Account):
    if body.environment is not None and body.environment not in project.environments:
        raise HTTPException(422, "Unknown project environment")
    expires_at = time.time() + body.expires_in_days * 86400 if body.expires_in_days else None
    key = new_key(db, project, body.name, body.environment, expires_at)
    log.info("key_created project_id=%s key_id=%s actor=%s", project.id, key["id"], user.id)
    return key


def revoke(db: DB, project_id: str, key_id: str) -> APIKey:
    key = db.scalar(
        update(APIKey)
        .where(APIKey.id == key_id, APIKey.project_id == project_id, APIKey.revoked_at.is_(None))
        .values(revoked_at=time.time())
        .returning(APIKey)
    )
    if not key:
        raise HTTPException(404, "Active key not found")
    return key


@router.delete("/projects/{project_id}/keys/{key_id}", status_code=204)
def revoke_key(key_id: str, project: ManagedProject, db: DB, user: Account):
    revoke(db, project.id, key_id)
    db.commit()
    log.info("key_revoked project_id=%s key_id=%s actor=%s", project.id, key_id, user.id)


@router.post("/projects/{project_id}/keys/{key_id}/rotate", status_code=201)
def rotate_key(key_id: str, project: ManagedProject, db: DB, user: Account):
    old = revoke(db, project.id, key_id)
    if old.expires_at is not None and old.expires_at <= time.time():
        raise HTTPException(409, "Expired keys must be replaced with a new key")
    fresh = new_key(db, project, old.name, old.environment, old.expires_at)
    log.info(
        "key_rotated project_id=%s old_key_id=%s key_id=%s actor=%s",
        project.id,
        key_id,
        fresh["id"],
        user.id,
    )
    return fresh
