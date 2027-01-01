"""What a router needs to know about the caller: dependencies and the cookie.

The session and password policy lives in `services/accounts.py`; this module is
the FastAPI adapter around it (`Request`, `Depends`, `Response`).
"""

from __future__ import annotations

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session as OrmSession

from ..core import admin
from ..core.config import get_settings
from ..core.db import get_db
from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..models.session import UserSession
from ..models.user import ROLE_ADMIN, User
from ..services import accounts
from ..services import app_settings


def _session_token(request: Request) -> str | None:
    return request.cookies.get(get_settings().session_cookie)


def get_optional_user(
    request: Request, db: OrmSession = Depends(get_db)
) -> User | None:
    session = accounts.load_session(db, _session_token(request))
    if session is None:
        return None
    return db.get(User, session.user_id)


def get_current_user(
    user: User | None = Depends(get_optional_user),
) -> User:
    if user is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED)
    return user


def get_admin_user(
    token: str,
    user: User | None = Depends(get_optional_user),
) -> User:
    """Gate of the panel: the token first, then the session, then the role.

    The address segment is checked before the session, so a wrong token answers
    exactly like any unknown `/api/...` path (`404 not_found`): probing learns
    neither that the route exists nor that a login would help. A right token
    without an admin session is `401`, and a non-admin account that somehow
    holds it is `403`.
    """
    if not admin.matches(token):
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if user is None:
        raise ApiError(401, ErrorCode.UNAUTHORIZED)
    if user.role != ROLE_ADMIN:
        raise ApiError(403, ErrorCode.FORBIDDEN)
    return user


def set_session_cookie(response: Response, session: UserSession) -> None:
    settings = app_settings.current()
    response.set_cookie(
        key=get_settings().session_cookie,
        value=session.id,
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=get_settings().session_cookie,
        path="/",
        httponly=True,
        samesite="lax",
        secure=app_settings.current().cookie_secure,
    )


__all__ = [
    "clear_session_cookie",
    "get_admin_user",
    "get_current_user",
    "get_optional_user",
    "set_session_cookie",
]
