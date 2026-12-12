"""Single-use setup for a new, isolated workspace owner."""

import logging
from time import time
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import StringConstraints
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from .access import DB, check_auth_rate, digest
from .auth import Registration, passwords, public_user, start_session
from .models import Membership, OwnerInvite, Project, User, Workspace
from .workspace import DEFAULT_ENVIRONMENTS, public_project

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
log = logging.getLogger("agenttrace.audit")
OwnerSetupCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]


class OwnerSetup(Registration):
    code: OwnerSetupCode


def invalid_invite():
    return HTTPException(403, "The owner setup code is invalid, expired, or already used.")


@router.post("/owner-setup", status_code=201)
def setup_owner(body: OwnerSetup, request: Request, response: Response, db: DB):
    email = body.email.casefold()
    check_auth_rate(request, "owner_setup", email)
    fingerprint = digest(body.code)
    invite = db.scalar(
        select(OwnerInvite.digest).where(
            OwnerInvite.digest == fingerprint, OwnerInvite.expires_at > time()
        )
    )
    if invite is None:
        raise invalid_invite()

    user = User(
        id=uuid4().hex,
        email=email,
        name=body.name or email.split("@", 1)[0][:120],
        password_hash=passwords.hash(body.password),
    )
    workspace = Workspace(id=uuid4().hex, name="Personal workspace")
    project = Project(
        id=uuid4().hex,
        workspace_id=workspace.id,
        name="AgentTrace project",
        environments=DEFAULT_ENVIRONMENTS.copy(),
        is_demo=False,
    )
    try:
        consumed = db.scalar(
            delete(OwnerInvite)
            .where(OwnerInvite.digest == fingerprint, OwnerInvite.expires_at > time())
            .returning(OwnerInvite.digest)
        )
        if consumed is None:
            raise invalid_invite()
        db.add_all([user, workspace])
        db.flush()
        db.add_all([Membership(workspace_id=workspace.id, user_id=user.id, role="owner"), project])
        start_session(db, user, request, response)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            409, "An account already exists for this address. Sign in or use a new address."
        ) from error

    log.info("owner_workspace_created user_id=%s workspace_id=%s", user.id, workspace.id)
    return {"user": public_user(user), "project": public_project(project)}
