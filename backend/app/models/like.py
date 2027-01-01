"""Like on a library track.

One row names one track in `tracks`, whatever its kind: the foreign key with
`ON DELETE CASCADE` and the unique constraint `(user_id, track_id)` are what a
polymorphic `target_type/target_id` pair cannot give the database, and a third
kind of content no longer needs another pair of columns.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from ..core.time import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .track import Track
    from .user import User


class Like(Base):
    __tablename__ = "likes"
    __table_args__ = (
        UniqueConstraint("user_id", "track_id", name="uq_likes_user_track"),
        Index("ix_likes_track_id", "track_id"),
        Index("ix_likes_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    track_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("tracks.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    user: Mapped["User"] = relationship()
    track: Mapped["Track"] = relationship()
