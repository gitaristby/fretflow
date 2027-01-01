"""Accounts: password hashing, sessions and user lookups.

Nothing here imports FastAPI or commits: the router owns the request and the
transaction, calls these helpers, then commits and sets the cookie. The HTTP
side (Request, Depends, Response) lives in `api/deps.py`.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..core.time import as_utc, now
from ..models.session import UserSession
from ..models.user import User
from . import app_settings

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def session_expiry() -> datetime:
    ttl = app_settings.current().session_ttl_days
    return now() + timedelta(days=ttl)


def create_session(db: OrmSession, user: User) -> UserSession:
    """Create and persist a fresh session token for `user`."""
    token = secrets.token_urlsafe(32)
    session = UserSession(id=token, user_id=user.id, expires_at=session_expiry())
    db.add(session)
    db.flush()
    return session


def load_session(db: OrmSession, token: str | None) -> UserSession | None:
    """Return a non-expired session for `token`, or `None`.

    An expired row is skipped, not deleted: a request is not a transaction
    owner here, so its delete would roll back. `purge_expired_sessions` sweeps
    them at startup.
    """
    if not token:
        return None
    session = db.get(UserSession, token)
    if session is None:
        return None
    if as_utc(session.expires_at) <= now():
        return None
    return session


def purge_expired_sessions(db: OrmSession) -> int:
    """Delete expired session rows; the caller owns the commit.

    Rows of requests that died before logging out live here forever otherwise.
    """
    result = db.execute(delete(UserSession).where(UserSession.expires_at <= now()))
    return int(result.rowcount or 0)


def find_session_by_token(db: OrmSession, token: str | None) -> UserSession | None:
    if not token:
        return None
    return db.scalar(select(UserSession).where(UserSession.id == token))


def find_by_username(db: OrmSession, username: str) -> User | None:
    """Case-insensitive lookup: the lowered copy carries the uniqueness."""
    return db.scalar(
        select(User).where(User.username_lower == username.strip().lower())
    )


def find_by_email(db: OrmSession, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def find_by_login(db: OrmSession, identifier: str) -> User | None:
    """Resolve an e-mail address or a username to its user."""
    value = identifier.strip()
    if not value:
        return None
    # Usernames may not contain "@", so the character picks the lookup branch.
    if "@" in value:
        return find_by_email(db, value)
    return find_by_username(db, value)


def register(db: OrmSession, *, username: str, email: str, password: str) -> User:
    """Add a new account after the uniqueness checks; the caller commits.

    `flush` lets a concurrent registration surface as `409` before the caller
    writes the session and commits.
    """
    username = username.strip()
    username_lower = username.lower()
    email = email.strip().lower()

    if find_by_username(db, username_lower) is not None:
        raise ApiError(409, ErrorCode.USERNAME_TAKEN)
    if find_by_email(db, email) is not None:
        raise ApiError(409, ErrorCode.EMAIL_TAKEN)

    user = User(
        username=username,
        username_lower=username_lower,
        email=email,
        password_hash=hash_password(password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        # Lost a race against a concurrent registration.
        db.rollback()
        if find_by_username(db, username_lower) is not None:
            raise ApiError(409, ErrorCode.USERNAME_TAKEN) from exc
        raise ApiError(409, ErrorCode.EMAIL_TAKEN) from exc
    return user


def authenticate(db: OrmSession, *, login: str, password: str) -> User:
    """The user behind a valid login pair; `401` otherwise."""
    user = find_by_login(db, login)
    if user is None or not verify_password(user.password_hash, password):
        raise ApiError(401, ErrorCode.INVALID_CREDENTIALS)
    return user


__all__ = [
    "authenticate",
    "create_session",
    "find_by_email",
    "find_by_login",
    "find_by_username",
    "find_session_by_token",
    "hash_password",
    "load_session",
    "purge_expired_sessions",
    "register",
    "session_expiry",
    "verify_password",
]
