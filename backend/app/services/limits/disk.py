"""Stored MIDI of one owner: `SUM(tracks.bytes)` against the disk budget.

One query per check instead of a `stat` per file of the owner. The quota
covers library files only; a draft upload (`data/imports/`) is temporary and is
deleted by its TTL.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from ...core.error_codes import ErrorCode
from ...core.errors import ApiError
from ...models.track import Track
from ...models.user import User
from .. import app_settings
from .bots import limits_exempt


def used_bytes(db: OrmSession, owner_id: int) -> int:
    """Stored MIDI of one owner, in bytes."""
    return (
        db.scalar(
            select(func.coalesce(func.sum(Track.bytes), 0)).where(
                Track.owner_id == owner_id
            )
        )
        or 0
    )


def check_disk(db: OrmSession, user: User, extra_bytes: int) -> None:
    """Refuse a write that would push the owner over the disk budget.

    `extra_bytes` is the file the request is about to write: a generated or
    assembled MIDI, or the copy taken from another library.
    """
    if limits_exempt(user):
        return
    limit = app_settings.current().disk_max_bytes_per_user
    if used_bytes(db, user.id) + max(0, extra_bytes) > limit:
        raise ApiError(403, ErrorCode.DISK_QUOTA)


__all__ = ["check_disk", "used_bytes"]
