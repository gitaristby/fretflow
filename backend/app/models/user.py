"""User account."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from ..core.time import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .import_draft import ImportDraft
    from .track import Track

# A regular account, and the account that may open the admin panel. The role is
# not editable through the API: the first admin is written into the database by
# hand, so the two values only need one place in the code (`docs/data-model.md`).
ROLE_USER = "user"
ROLE_ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Display form keeps the original casing; the lowered copy enforces
    # case-insensitive uniqueness with a portable unique constraint.
    username: Mapped[str] = mapped_column(String(32), nullable=False)
    username_lower: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, index=True
    )
    email: Mapped[str] = mapped_column(
        String(254), nullable=False, unique=True, index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ROLE_USER, server_default=ROLE_USER
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    # One relationship for every kind: the base row carries the owner.
    tracks: Mapped[list["Track"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )
    import_drafts: Mapped[list["ImportDraft"]] = relationship(
        back_populates="owner", cascade="all, delete-orphan"
    )

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN

    @property
    def display_initial(self) -> str:
        return self.username[:1].upper() if self.username else "?"
