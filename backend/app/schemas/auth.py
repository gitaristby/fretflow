"""Auth request/response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .common import UtcDateTime

USERNAME_PATTERN = r"^[A-Za-z0-9_]{3,32}$"
# Upper bound of a valid e-mail address (RFC 5321).
LOGIN_MAX = 254


class RegisterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(pattern=USERNAME_PATTERN)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    """`login` is either an e-mail address or a username."""

    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=LOGIN_MAX)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    """The account as its owner sees it: never somebody else's view.

    `admin_path` is the random address of the admin panel (`core/admin.py`).
    It is served to admins only, so the link never reaches a stranger's page.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: EmailStr
    created_at: UtcDateTime
    role: Literal["user", "admin"]
    admin_path: str | None = None
