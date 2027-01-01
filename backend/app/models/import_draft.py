"""A user MIDI upload waiting for the import page's voice selection.

The file itself lives in `data/imports/{id}.mid` and is readable only by its
owner; nothing is published until the import page confirms a selection. Rows stay
for a week after the bytes are gone so the hourly upload limit cannot be reset
by cancelling a draft.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from ..core.time import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .user import User

# Lifecycle of a draft row.
STATE_DRAFT = "draft"
STATE_USED = "used"
STATE_EXPIRED = "expired"


class ImportDraft(Base):
    __tablename__ = "import_drafts"
    __table_args__ = (
        # Uploads per hour are counted for one owner over a time window.
        Index("ix_import_drafts_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Display-safe base name of the upload (the future track title).
    stem: Mapped[str] = mapped_column(String(120), nullable=False)
    original_name: Mapped[str] = mapped_column(String(120), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default=STATE_DRAFT)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    owner: Mapped["User"] = relationship(back_populates="import_drafts")

    @property
    def src(self) -> str:
        return f"/api/imports/{self.id}/midi"


__all__ = ["ImportDraft", "STATE_DRAFT", "STATE_EXPIRED", "STATE_USED"]
