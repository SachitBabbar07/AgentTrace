import logging
import secrets
import time
from typing import Annotated
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from .access import COOKIE, DB, check_auth_rate, digest, optional_user, require_user
from .models import LoginSession, User

router = APIRouter(prefix="/api/auth", tags=["Authentication"])
log = logging.getLogger("agenttrace.audit")
passwords = PasswordHasher()
dummy_hash = passwords.hash(secrets.token_hex(32))
SESSION_SECONDS = 12 * 60 * 60
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]


class Credentials(BaseModel):
    email: EmailStr
    password: Password


class Registration(Credentials):
    name: Name | None = None


class ProfileUpdate(BaseModel):
    name: Name


class PasswordUpdate(BaseModel):
    current_password: Password
    password: Password


def public_user(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name}


def start_session(db: DB, user: User, request: Request, response: Response):
    token = secrets.token_urlsafe(32)
    previous = request.cookies.get(COOKIE)
    if previous and len(previous) <= 128:
        db.execute(delete(LoginSession).where(LoginSession.digest == digest(previous)))
    db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user.id, LoginSession.expires_at <= time.time()
        )
    )
    db.add(LoginSession(digest=digest(token), user_id=user.id, expires_at=time.time() + SESSION_SECONDS))
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=request.app.state.secure_cookies,
        samesite="lax",
        max_age=SESSION_SECONDS,
        path="/",
    )


@router.post("/register", status_code=201)
def register(body: Registration, request: Request, response: Response, db: DB):
    if not request.app.state.allow_registration:
        raise HTTPException(403, "New registrations are disabled")
    email = body.email.casefold()
    check_auth_rate(request, "register", email)
    user = User(
        id=uuid4().hex,
        name=body.name or email.split("@", 1)[0][:120],
        email=email,
        password_hash=passwords.hash(body.password),
    )
    try:
        db.add(user)
        db.flush()
        start_session(db, user, request, response)
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "An account already exists for this address") from error
    log.info("account_created user_id=%s", user.id)
    return public_user(user)


def verify_password(body: str, stored_hash: str) -> bool:
    try:
        return passwords.verify(stored_hash, body)
    except (VerificationError, InvalidHashError):
        return False


def reserve_password(db: DB, user: User, verified_hash: str, replacement: str):
    """Lock the verified credential through session issuance or invalidate a stale verification."""
    result = db.execute(
        update(User)
        .where(User.id == user.id, User.password_hash == verified_hash)
        .values(password_hash=replacement)
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise HTTPException(401, "Credentials changed during sign-in. Please try again.")


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db: DB):
    email = body.email.casefold()
    check_auth_rate(request, "login", email)
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(body.password, user.password_hash if user else dummy_hash)
    if not user or not valid:
        raise HTTPException(401, "Incorrect email or password")
    verified = user.password_hash
    replacement = passwords.hash(body.password) if passwords.check_needs_rehash(verified) else verified
    reserve_password(db, user, verified, replacement)
    start_session(db, user, request, response)
    return public_user(user)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    request: Request,
    db: DB,
    session: Annotated[str | None, Cookie(alias=COOKIE)] = None,
):
    if session and len(session) <= 128:
        db.execute(delete(LoginSession).where(LoginSession.digest == digest(session)))
        db.commit()
    response.delete_cookie(
        COOKIE, httponly=True, secure=request.app.state.secure_cookies, samesite="lax", path="/"
    )


@router.get("/me")
def me(user: Annotated[User, Depends(require_user)]):
    return public_user(user)


@router.get("/session")
def session_profile(user: Annotated[User | None, Depends(optional_user)]):
    """Return the current browser identity, or null for a guest session."""
    return public_user(user) if user else None


@router.get("/capabilities")
def auth_capabilities(request: Request):
    return {"registration_enabled": request.app.state.allow_registration}


@router.patch("/me")
def update_profile(body: ProfileUpdate, db: DB, user: Annotated[User, Depends(require_user)]):
    user.name = body.name
    db.commit()
    return public_user(user)


@router.post("/password", status_code=204)
def update_password(
    body: PasswordUpdate,
    request: Request,
    response: Response,
    db: DB,
    user: Annotated[User, Depends(require_user)],
):
    check_auth_rate(request, "password", user.id)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(403, "Current password is incorrect")
    reserve_password(db, user, user.password_hash, passwords.hash(body.password))
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    start_session(db, user, request, response)
    log.info("password_changed user_id=%s", user.id)
