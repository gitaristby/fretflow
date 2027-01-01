"""Public activity feed of one user, derived from existing rows.

There is no event table: "created" events are the rows of `tracks` a user owns
and "liked" events are that user's rows in `likes` joined to the track they
point at. This read model keeps the feed in sync for free — deleting a track
removes both its creation event and every like event on it through the
foreign-key cascade, and an unliked track stops being reported. The feed
therefore shows the current state, not a history of undone actions.

Ordering is `(created_at DESC, track_id DESC)` by event time; a like event is
dated by `likes.created_at`, a creation event by the track's own timestamp.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import func, literal, select, union_all
from sqlalchemy.orm import Session as OrmSession

from ..models.like import Like
from ..models.track import Track
from ..models.visibility import VISIBILITY_PUBLIC
from .tracks import fetch_rows

FeedAction = Literal["created", "liked"]


@dataclass(frozen=True)
class FeedEvent:
    """One feed entry: what the user did and the track it happened to."""

    # Stable key for the UI: one creation event and one like per track, so
    # `action:track_id` is unique inside a user's feed.
    id: str
    action: FeedAction
    created_at: datetime
    track: Track


def _events(user_id: int):
    """Union of the two sources with the columns the feed needs.

    The like branch joins its target, so a like whose track is gone (foreign
    keys disabled, manual cleanup) never reaches the response.
    """
    created = select(
        literal("created").label("action"),
        Track.id.label("track_id"),
        Track.created_at.label("created_at"),
    ).where(
        Track.owner_id == user_id,
        Track.visibility == VISIBILITY_PUBLIC,
    )
    liked = (
        select(
            literal("liked").label("action"),
            Track.id.label("track_id"),
            Like.created_at.label("created_at"),
        )
        .select_from(Like)
        .join(Track, Track.id == Like.track_id)
        .where(
            Like.user_id == user_id,
            Track.visibility == VISIBILITY_PUBLIC,
        )
    )
    return union_all(created, liked).subquery()


def list_events(
    db: OrmSession,
    *,
    user_id: int,
    limit: int,
    offset: int = 0,
) -> tuple[list[FeedEvent], int]:
    """One user's feed page, newest first, plus the total number of events."""
    events = _events(user_id)
    total = db.scalar(select(func.count()).select_from(events)) or 0
    rows = db.execute(
        select(
            events.c.action,
            events.c.track_id,
            events.c.created_at,
        )
        .order_by(events.c.created_at.desc(), events.c.track_id.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    found = fetch_rows(db, (row.track_id for row in rows))
    items: list[FeedEvent] = []
    for row in rows:
        track = found.get(row.track_id)
        if track is None:
            continue
        items.append(
            FeedEvent(
                id=f"{row.action}:{row.track_id}",
                action=row.action,
                created_at=row.created_at,
                track=track,
            )
        )
    return items, int(total)
