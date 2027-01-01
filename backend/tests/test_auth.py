"""Registration, login, sessions and CSRF."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.main import create_app
from app.models.session import UserSession

from .conftest import CSRF_HEADERS, new_client, register


def test_register_logs_in_and_returns_user(client) -> None:
    payload = {
        "username": "RiffMaster",
        "email": "Riff@Example.com",
        "password": "secret-password",
    }
    response = client.post("/api/auth/register", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "RiffMaster"
    assert body["email"] == "riff@example.com"
    assert "password" not in body and "password_hash" not in body
    assert "ff_session" in response.cookies

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["username"] == "RiffMaster"


def test_duplicate_username_is_case_insensitive(client) -> None:
    register(client, username="GuitarHero")
    other = new_client()
    response = other.post(
        "/api/auth/register",
        json={
            "username": "guitarhero",
            "email": "another@example.com",
            "password": "secret-password",
        },
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "username_taken"


def test_duplicate_email_is_case_insensitive(client) -> None:
    register(client, username="first", email="Same@Example.com")
    other = new_client()
    response = other.post(
        "/api/auth/register",
        json={
            "username": "second",
            "email": "same@example.com",
            "password": "secret-password",
        },
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_register_validation_errors(client) -> None:
    short_password = client.post(
        "/api/auth/register",
        json={"username": "player", "email": "p@example.com", "password": "short"},
        headers=CSRF_HEADERS,
    )
    assert short_password.status_code == 422
    assert short_password.json()["code"] == "validation_error"

    bad_username = client.post(
        "/api/auth/register",
        json={
            "username": "no spaces",
            "email": "q@example.com",
            "password": "secret-password",
        },
        headers=CSRF_HEADERS,
    )
    assert bad_username.status_code == 422

    bad_email = client.post(
        "/api/auth/register",
        json={
            "username": "player",
            "email": "not-an-email",
            "password": "secret-password",
        },
        headers=CSRF_HEADERS,
    )
    assert bad_email.status_code == 422


def test_login_wrong_password(client) -> None:
    register(client, email="who@example.com")
    client.post("/api/auth/logout", headers=CSRF_HEADERS)

    response = client.post(
        "/api/auth/login",
        json={"login": "who@example.com", "password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


def test_login_by_username_is_case_insensitive(client) -> None:
    register(client, username="RiffWizard", email="wizard@example.com")
    client.post("/api/auth/logout", headers=CSRF_HEADERS)

    response = client.post(
        "/api/auth/login",
        json={"login": "riffwizard", "password": "secret-password"},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["username"] == "RiffWizard"
    assert client.get("/api/auth/me").json()["username"] == "RiffWizard"


def test_login_by_username_uses_the_password(client) -> None:
    register(client, username="RiffWizard", email="wizard@example.com")
    client.post("/api/auth/logout", headers=CSRF_HEADERS)

    response = client.post(
        "/api/auth/login",
        json={"login": "RiffWizard", "password": "wrong-password"},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"


def test_login_with_unknown_identifier(client) -> None:
    response = client.post(
        "/api/auth/login",
        json={"login": "ghost", "password": "secret-password"},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 401
    assert response.json()["code"] == "invalid_credentials"

    email_like = client.post(
        "/api/auth/login",
        json={"login": "ghost@example.com", "password": "secret-password"},
        headers=CSRF_HEADERS,
    )
    assert email_like.status_code == 401


def test_logout_invalidates_session(client) -> None:
    register(client)
    assert client.get("/api/auth/me").status_code == 200

    logout = client.post("/api/auth/logout", headers=CSRF_HEADERS)
    assert logout.status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    # Logging out twice is harmless.
    assert client.post("/api/auth/logout", headers=CSRF_HEADERS).status_code == 204


def test_login_restores_session(client) -> None:
    register(client, email="alice@example.com")
    client.post("/api/auth/logout", headers=CSRF_HEADERS)

    response = client.post(
        "/api/auth/login",
        json={"login": "ALICE@example.com", "password": "secret-password"},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_me_requires_session(client) -> None:
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_mutating_requests_require_csrf_header(client) -> None:
    response = client.post(
        "/api/auth/register",
        json={
            "username": "nosrf",
            "email": "no@example.com",
            "password": "secret-password",
        },
    )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_session_cookie_is_httponly(client) -> None:
    register(client)
    cookie_header = client.post("/api/auth/logout", headers=CSRF_HEADERS).headers.get(
        "set-cookie", ""
    )
    lowered = cookie_header.lower().replace(" ", "")
    assert "ff_session" in lowered
    assert "httponly" in lowered
    assert "samesite=lax" in lowered


def _expire_session(db, token: str) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.id == token)
        .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    )
    db.commit()


def test_expired_session_is_rejected_without_deleting_itself(client, db) -> None:
    register(client)
    token = client.cookies.get("ff_session")
    _expire_session(db, token)

    assert client.get("/api/auth/me").status_code == 401
    # The request owns no transaction: its delete would roll back. The row
    # goes away with the startup sweep, not here.
    db.expire_all()
    assert db.get(UserSession, token) is not None


def test_startup_sweep_removes_expired_sessions(client, db) -> None:
    register(client)
    token = client.cookies.get("ff_session")
    _expire_session(db, token)

    # Entering the context runs the lifespan sweep and commits it.
    with TestClient(create_app()):
        pass

    db.expire_all()
    assert db.get(UserSession, token) is None
