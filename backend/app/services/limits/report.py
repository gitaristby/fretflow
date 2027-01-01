"""What the profile page shows: used budget, allowed budget, exemption."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.orm import Session as OrmSession

from ...core.time import now
from ...models.generation_event import GenerationEvent
from ...models.user import User
from .. import app_settings
from .bots import limits_exempt
from .disk import used_bytes
from .generation import DAY, HOUR
from .window import count_since


@dataclass(frozen=True)
class UsageSnapshot:
    """Used, allowed and whether limits apply to this account."""

    generations_hour: int
    generations_day: int
    generations_hour_limit: int
    generations_day_limit: int
    disk_bytes: int
    disk_limit_bytes: int
    exempt: bool


def snapshot(db: OrmSession, user: User) -> UsageSnapshot:
    """Current usage of one account for its own profile page."""
    settings = app_settings.current()
    current = now()

    def generations(window: timedelta) -> int:
        return count_since(
            db,
            GenerationEvent,
            GenerationEvent.created_at,
            current - window,
            GenerationEvent.owner_id == user.id,
        )

    return UsageSnapshot(
        generations_hour=generations(HOUR),
        generations_day=generations(DAY),
        generations_hour_limit=settings.generation_max_per_hour,
        generations_day_limit=settings.generation_max_per_day,
        disk_bytes=used_bytes(db, user.id),
        disk_limit_bytes=settings.disk_max_bytes_per_user,
        exempt=limits_exempt(user),
    )


__all__ = ["UsageSnapshot", "snapshot"]
