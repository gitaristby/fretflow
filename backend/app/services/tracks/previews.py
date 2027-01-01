"""Lifecycle of generated previews (`visibility='draft'`).

A preview is a real row plus its file, so the result card can play and practise
it, but it stays out of every listing until it is saved. Only the newest
preview of one owner is kept, and a preview nobody saved is dropped after
`DRAFT_TTL` by the start-up sweep.

Nothing here commits: the router owns the transaction. The delete listener in
`services/storage` removes the file with the row.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ...core.time import utcnow
from ...models.track import Track
from ...models.visibility import VISIBILITY_DRAFT

# How long an unsaved preview may sit on disk. A generation replaces the
# caller's previous draft, so this bound only matters for a preview abandoned
# without another generation; the sweep runs at application start.
DRAFT_TTL = timedelta(hours=3)


def _drafts(db: OrmSession, *conditions: Any) -> list[Track]:
    """Preview rows matching `conditions`, loaded so the delete listener runs."""
    return list(
        db.scalars(
            select(Track).where(Track.visibility == VISIBILITY_DRAFT, *conditions)
        )
    )


def discard_drafts(db: OrmSession, owner_id: int, *, keep: str | None = None) -> int:
    """Drop the owner's previous previews after a new one was inserted.

    Only the newest draft is kept, so a generation does not leave a trail of
    unreachable rows and files. `keep` is the row just written: it is in the
    session already and must survive the sweep. The caller commits.
    """
    stale = [row for row in _drafts(db, Track.owner_id == owner_id) if row.id != keep]
    for row in stale:
        db.delete(row)
    return len(stale)


def cleanup_drafts(db: OrmSession, *, now: datetime | None = None) -> int:
    """Drop previews older than `DRAFT_TTL`, files included; the caller commits.

    Called at application start, like the import draft sweep: a draft is only
    meant for the page that generated it, and nothing in the UI can reach it
    once that page is gone.
    """
    stale = _drafts(db, Track.created_at < (now or utcnow()) - DRAFT_TTL)
    for row in stale:
        db.delete(row)
    return len(stale)


__all__ = ["DRAFT_TTL", "cleanup_drafts", "discard_drafts"]
