"""Roles and the random address of the admin panel.

The role is data, not a startup rule: nothing promotes an account on boot, the
first admin is written into the database by hand (`docs/data-model.md`). What
the tests pin down is that a fresh account is a regular user, that only an admin
learns the panel's address, and that the address is a new one on every start.
"""

from __future__ import annotations

import importlib
import re

from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core import admin
from app.models.user import ROLE_ADMIN, ROLE_USER, User

from .conftest import CSRF_HEADERS, new_client, register

# `secrets.token_urlsafe(16)`: 22 URL-safe characters, no word inside.
ADDRESS = re.compile(r"^/[A-Za-z0-9_-]{22}$")


def promote(username: str, db) -> None:
    """What the operator does by hand for the first admin."""
    db.execute(
        update(User)
        .where(User.username_lower == username.lower())
        .values(role=ROLE_ADMIN)
    )
    db.commit()


def test_fresh_account_is_a_regular_user(client: TestClient) -> None:
    body = register(client)

    assert body["role"] == ROLE_USER
    assert body["admin_path"] is None

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["role"] == ROLE_USER
    assert me.json()["admin_path"] is None


def test_admin_learns_the_address(client: TestClient, db) -> None:
    register(client)
    promote("guitarist", db)

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["role"] == ROLE_ADMIN
    assert body["admin_path"] == admin.path()
    assert ADDRESS.match(body["admin_path"])
    assert "admin" not in body["admin_path"]
    assert admin.matches(body["admin_path"].lstrip("/"))


def test_admin_address_survives_a_new_login(client: TestClient, db) -> None:
    register(client)
    promote("guitarist", db)
    client.post("/api/auth/logout", headers=CSRF_HEADERS)

    login = client.post(
        "/api/auth/login",
        json={"login": "guitarist", "password": "secret-password"},
        headers=CSRF_HEADERS,
    )
    assert login.status_code == 200
    assert login.json()["role"] == ROLE_ADMIN
    assert login.json()["admin_path"] == admin.path()


def test_the_address_is_booked_for_admins_only(client: TestClient, db) -> None:
    register(client, username="admin_of_this_hub")
    promote("admin_of_this_hub", db)
    assert client.get("/api/auth/me").json()["admin_path"] == admin.path()

    # A second account, promoted or not, learns nothing about the address.
    other = new_client()
    register(other, username="listener")
    body = other.get("/api/auth/me").json()
    assert body["admin_path"] is None
    assert body["role"] == ROLE_USER

    guest = new_client()
    assert guest.get("/api/auth/me").status_code == 401
    profile = guest.get("/api/users/listener")
    assert profile.status_code == 200
    assert "role" not in profile.json()
    assert "admin_path" not in profile.json()


def test_address_is_regenerated_per_start(client: TestClient, db) -> None:
    """A restart is a new token: yesterday's link answers a 404 page.

    There is no server route to ask, so the only observable is the value the
    panel address is built from — a fresh module import is what a fresh process
    start does.
    """
    register(client)
    promote("guitarist", db)
    first = client.get("/api/auth/me").json()["admin_path"]
    assert first == admin.path()

    importlib.reload(admin)
    try:
        assert admin.token() != first.lstrip("/")
        assert admin.path() != first
        assert ADDRESS.match(admin.path())
        # The next `/auth/me` hands out the current process's address, so the
        # link in the header is always the live one.
        assert client.get("/api/auth/me").json()["admin_path"] == admin.path()
    finally:
        importlib.reload(admin)
