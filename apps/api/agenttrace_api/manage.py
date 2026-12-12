"""Local operator commands. Credentials are read from the store connection and hidden prompts."""

import argparse
from getpass import getpass
from time import time

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, select

from .access import digest
from .auth import Password, passwords, reserve_password
from .db import database_url, open_database, open_session_factory
from .models import LoginSession, OwnerInvite, User
from .onboarding import OwnerSetupCode


def reset_password(db, email: str, replacement: str):
    email = TypeAdapter(EmailStr).validate_python(email).casefold()
    replacement = TypeAdapter(Password).validate_python(replacement)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return False
    reserve_password(db, user, user.password_hash, passwords.hash(replacement))
    db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
    db.commit()
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    reset = subparsers.add_parser("reset-password", help="Update credentials and revoke sessions")
    reset.add_argument("email")
    subparsers.add_parser("issue-owner-invite", help="Enroll a one-time setup code for 60 minutes")
    args = parser.parse_args()
    if args.command == "issue-owner-invite":
        issue_owner_invite(parser)
        return
    password = getpass("New password (12–128 characters): ")
    if password != getpass("Confirm new password: "):
        parser.error("Passwords did not match")
    engine = open_database(database_url())
    try:
        with open_session_factory(engine)() as db:
            if not reset_password(db, args.email, password):
                parser.error("No account matches that address")
    except ValidationError:
        parser.error("Provide a valid email and a password of 12–128 characters")
    finally:
        engine.dispose()
    print("Password updated and prior sessions revoked.")


def issue_owner_invite(parser):
    code = getpass("Paste a 32-byte URL-safe random code from your password manager: ")
    try:
        code = TypeAdapter(OwnerSetupCode).validate_python(code)
    except ValidationError:
        parser.error("Provide 43 URL-safe characters generated from 32 random bytes")
    engine = open_database(database_url())
    try:
        with open_session_factory(engine)() as db:
            now = time()
            db.execute(delete(OwnerInvite).where(OwnerInvite.expires_at <= now))
            fingerprint = digest(code)
            if db.get(OwnerInvite, fingerprint):
                parser.error("Use a different random code. This code is already active.")
            db.add(OwnerInvite(digest=fingerprint, expires_at=now + 3600))
            db.commit()
    finally:
        engine.dispose()
    print("Owner setup code enrolled for 60 minutes.")


if __name__ == "__main__":
    main()
