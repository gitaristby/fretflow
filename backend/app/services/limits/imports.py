"""Import quotas: imported tracks per user and uploads per hour.

Both limits are hub policy, not of a package: they are checked before an upload
is read. Cancelling a draft does not reset the hourly rate, because
the rate is counted from draft rows, not from live draft files.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession

from ...core.error_codes import ErrorCode
from ...core.errors import fail
from ...core.time import now
from ...models.import_draft import ImportDraft
from ...models.imported_track import ImportedTrack
from .. import app_settings
from .window import count_since

RATE_WINDOW = timedelta(hours=1)


def check_upload_allowed(db: OrmSession, user_id: int) -> None:
    """Track quota and hourly upload limit, both per user."""
    settings = app_settings.current()
    imported = (
        db.scalar(
            select(func.count())
            .select_from(ImportedTrack)
            .where(ImportedTrack.owner_id == user_id)
        )
        or 0
    )
    if imported >= settings.import_max_tracks_per_user:
        raise fail(403, ErrorCode.IMPORT_QUOTA)

    recent = count_since(
        db,
        ImportDraft,
        ImportDraft.created_at,
        now() - RATE_WINDOW,
        ImportDraft.owner_id == user_id,
    )
    if recent >= settings.import_max_per_hour:
        raise fail(429, ErrorCode.IMPORT_RATE_LIMITED)


__all__ = ["check_upload_allowed"]
