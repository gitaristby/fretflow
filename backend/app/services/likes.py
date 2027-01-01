"""Likes on a library track of either kind.

`likes` names a row of `tracks`, so this module no longer maps a kind onto one
of two foreign keys: one track id is the whole target. Nothing here commits:
the router owns the transaction.
"""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as OrmSession

from ..core.db import insert_or_find
from ..models.like import Like


def states(
    db: OrmSession, track_ids: list[str], viewer_id: int | None
) -> dict[str, tuple[int, bool]]:
    """Like count and viewer state for a page of tracks in two queries."""
    if not track_ids:
        return {}

    counts = {
        track_id: int(total)
        for track_id, total in db.execute(
            select(Like.track_id, func.count())
            .where(Like.track_id.in_(track_ids))
            .group_by(Like.track_id)
        ).all()
    }

    liked: set[str] = set()
    if viewer_id is not None:
        liked = set(
            db.scalars(
                select(Like.track_id).where(
                    Like.user_id == viewer_id,
                    Like.track_id.in_(track_ids),
                )
            )
        )

    return {
        track_id: (counts.get(track_id, 0), track_id in liked) for track_id in track_ids
    }


def count(db: OrmSession, track_id: str) -> int:
    """Number of likes on one track."""
    return (
        db.scalar(
            select(func.count()).select_from(Like).where(Like.track_id == track_id)
        )
        or 0
    )


def add(db: OrmSession, *, user_id: int, track_id: str) -> tuple[bool, int]:
    """Like a track; returns `(created, likes_count)`.

    A repeated like is not an error: the unique constraint is the source of
    truth, and a concurrent insert is reported as "already liked". The caller
    commits, so the new row and whatever else it wrote land together.
    """
    like = Like(user_id=user_id, track_id=track_id)
    created, _found = insert_or_find(
        db,
        like,
        find=lambda: db.scalar(
            select(Like.id).where(
                Like.user_id == user_id,
                Like.track_id == track_id,
            )
        ),
    )
    return created, count(db, track_id)


def remove(db: OrmSession, *, user_id: int, track_id: str) -> bool:
    """Remove a like if present; returns whether a row was deleted.

    No commit: the caller owns the transaction.
    """
    result = db.execute(
        delete(Like).where(
            Like.user_id == user_id,
            Like.track_id == track_id,
        )
    )
    return bool(result.rowcount)
