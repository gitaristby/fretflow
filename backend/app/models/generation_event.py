"""One recorded generation of the caller; the source of the rate limits.

A preview row is replaced by the next generation and a library row can be
deleted, so neither table keeps a history the hourly and daily limits could be
counted from. This log does: it is appended once per created track and pruned
after the longest window, so its size follows the active users instead of the
whole history of the hub.

Rows are policy data, not content: nothing joins to them and they carry no
title, file or parameters. A bot is exempt from the limits (development), so
its generations are deliberately not recorded at all.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer
from sqlalchemy.orm import Mapped, mapped_column

from ..core.db import Base
from ..core.time import utcnow


class GenerationEvent(Base):
    __tablename__ = "generation_events"
    __table_args__ = (
        # Both windows are counted for one owner over a time range.
        Index("ix_generation_events_owner_created", "owner_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


__all__ = ["GenerationEvent"]
