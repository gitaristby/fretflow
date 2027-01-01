"""Hub settings stored in the database (admin panel sections).

One row per overridden key: the table holds only what an admin changed, so an
absent row means "use the env default" and the defaults stay visible in
`core/config.py` and `.env.example`. Values are JSON scalars; the whitelist,
ranges and units live in `services/app_settings.py`, not in the table, so a new
editable setting is a schema change plus a spec entry — a hand-edited row for
an unknown key is ignored, never applied.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.db import Base
from ..core.time import utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .user import User


class AppSettings(Base):
    __tablename__ = "app_settings"

    # Env-style name of the setting (`generation_max_per_hour`, ...).
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    # JSON scalar; the service re-validates it on every load.
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    # Who changed it; the row outlives the account (the panel shows the key
    # without a name after a delete).
    updated_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    user: Mapped["User | None"] = relationship()
