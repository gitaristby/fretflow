"""Draft files and their TTL-based lifecycle.

Draft bytes live a day, rows a week: the hourly upload limit is counted from
rows, so cancelling a draft must not reset it.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session as OrmSession

from ...core.config import get_settings
from ...core.time import utcnow
from ...models.import_draft import STATE_DRAFT, STATE_EXPIRED, STATE_USED, ImportDraft

DRAFT_BYTES_TTL = timedelta(hours=24)
DRAFT_ROW_TTL = timedelta(days=7)


def draft_path(draft_id: str) -> Path:
    directory = get_settings().imports_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{draft_id}.mid"


def write_draft(draft_id: str, data: bytes) -> None:
    draft_path(draft_id).write_bytes(data)


def remove_draft_file(draft_id: str) -> None:
    draft_path(draft_id).unlink(missing_ok=True)


def cleanup_drafts(db: OrmSession) -> None:
    """Expire old draft bytes and forget rows that no longer matter.

    Called on upload and at application start; a failure there must never take
    the whole app down, so the caller handles exceptions. No commit either: the
    caller commits, because upload writes its draft in the same transaction.
    """
    now = utcnow()
    file_cutoff = now - DRAFT_BYTES_TTL

    # Drop the bytes of every draft older than a day, including rows that are
    # about to be forgotten entirely.
    stale_ids = db.scalars(
        select(ImportDraft.id).where(
            ImportDraft.state == STATE_DRAFT,
            ImportDraft.created_at < file_cutoff,
        )
    ).all()
    for draft_id in stale_ids:
        remove_draft_file(draft_id)

    # Bulk statements keep the session out of the time comparison: matching
    # rows in the identity map against a Python datetime would compare naive
    # (SQLite read-back) and aware values.
    db.execute(
        update(ImportDraft)
        .where(
            ImportDraft.state == STATE_DRAFT,
            ImportDraft.created_at < file_cutoff,
        )
        .values(state=STATE_EXPIRED)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        delete(ImportDraft)
        .where(ImportDraft.created_at < now - DRAFT_ROW_TTL)
        .execution_options(synchronize_session=False)
    )


def mark_used(draft: ImportDraft) -> None:
    """Consume a draft: the file is gone, the row keeps counting for a week.

    No commit: the caller commits together with the track it confirms.
    """
    remove_draft_file(draft.id)
    draft.state = STATE_USED
