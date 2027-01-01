"""Registration, login, logout and the current-user endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session as OrmSession

from ..core.config import get_settings
from ..core.db import get_db
from ..models.user import User
from ..schemas.auth import LoginIn, RegisterIn, UserOut
from ..services import accounts
from .deps import clear_session_cookie, get_current_user, set_session_cookie
from .serializers import user_out

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(
    payload: RegisterIn,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> UserOut:
    user = accounts.register(
        db,
        username=payload.username,
        email=payload.email,
        password=payload.password,
    )
    session = accounts.create_session(db, user)
    db.commit()
    set_session_cookie(response, session)
    return user_out(user)


@router.post("/login", response_model=UserOut)
def login(
    payload: LoginIn,
    response: Response,
    db: OrmSession = Depends(get_db),
) -> UserOut:
    user = accounts.authenticate(db, login=payload.login, password=payload.password)
    session = accounts.create_session(db, user)
    db.commit()
    set_session_cookie(response, session)
    return user_out(user)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    db: OrmSession = Depends(get_db),
) -> Response:
    settings = get_settings()
    session = accounts.find_session_by_token(
        db, request.cookies.get(settings.session_cookie)
    )
    if session is not None:
        db.delete(session)
        db.commit()

    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return user_out(user)
