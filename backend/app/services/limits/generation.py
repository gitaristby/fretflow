"""Generation windows: 100 an hour, 1000 a day, one event per created track.

The track rows cannot be counted: a preview is replaced by the next generation
and saved tracks can be deleted, so the history would silently shrink. The
`generation_events` log holds one row per created track and is pruned after the
longest window (a day), which is housekeeping, not policy.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session as OrmSession

from ...core.error_codes import ErrorCode
from ...core.errors import ApiError
from ...core.time import now
from ...models.generation_event import GenerationEvent
from ...models.user import User
from .. import app_settings
from .bots import limits_exempt
from .window import count_since

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def check_generation(db: OrmSession, user: User) -> None:
    """Refuse a new generation when the hourly or daily window is full.

    Called before the generator runs, so a limited account does not spend CPU
    on a melody it cannot keep. The windows are rolling: the hour never empties
    at once, it frees one slot per event that leaves the range.
    """
    if limits_exempt(user):
        return

    settings = app_settings.current()
    current = now()
    hour = count_since(
        db,
        GenerationEvent,
        GenerationEvent.created_at,
        current - HOUR,
        GenerationEvent.owner_id == user.id,
    )
    if hour >= settings.generation_max_per_hour:
        raise ApiError(
            429,
            ErrorCode.GENERATION_RATE_LIMITED,
            details={"window": "hour"},
        )
    day = count_since(
        db,
        GenerationEvent,
        GenerationEvent.created_at,
        current - DAY,
        GenerationEvent.owner_id == user.id,
    )
    if day >= settings.generation_max_per_day:
        raise ApiError(
            429,
            ErrorCode.GENERATION_RATE_LIMITED,
            details={"window": "day"},
        )


def record_generation(db: OrmSession, user: User) -> None:
    """Log a created track and drop the owner's events outside the day window.

    Only a created row is logged: a repeated request that resolves to an
    existing track (same parameters and seed) writes nothing and spends no
    quota. An exempt bot is not logged at all, so enabling the limits later
    starts it from a clean window.
    """
    if limits_exempt(user):
        return
    db.add(GenerationEvent(owner_id=user.id))
    prune_events(db, owner_id=user.id)


def prune_events(db: OrmSession, *, owner_id: int | None = None) -> int:
    """Delete generation events older than the longest window (caller commits).

    Without `owner_id` the whole log is swept; the startup sweep uses that, the
    per-generation call keeps the table proportional to active accounts.
    """
    cutoff = now() - DAY
    statement = delete(GenerationEvent).where(GenerationEvent.created_at < cutoff)
    if owner_id is not None:
        statement = statement.where(GenerationEvent.owner_id == owner_id)
    return db.execute(statement).rowcount or 0


__all__ = ["DAY", "HOUR", "check_generation", "prune_events", "record_generation"]
