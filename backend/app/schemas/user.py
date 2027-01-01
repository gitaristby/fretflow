"""Public profile and the user activity feed.

The feed is a read model over tracks and likes (see `services/feed.py`), so
its events are not stored; `FeedEventOut` is the shape the profile page reads.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .common import UtcDateTime
from .track import TrackOut


class UsageOut(BaseModel):
    """Current usage of the profile owner; only the owner receives it.

    `exempt` is true for an account outside the limits (the dev bot swarm), so
    the page can say that the numbers are advisory instead of a budget.
    """

    generations_hour: int
    generations_day: int
    generations_hour_limit: int
    generations_day_limit: int
    disk_bytes: int
    disk_limit_bytes: int
    exempt: bool


class ProfileOut(BaseModel):
    """Header of the public page `/u/{username}`."""

    id: int
    username: str
    created_at: UtcDateTime
    # Tracks of both kinds; imported files are part of the user's page too.
    tracks_count: int
    # Present only for the profile owner: usage is not public information.
    usage: UsageOut | None = None


class FeedEventOut(BaseModel):
    """One entry of the feed: a track the user created or liked."""

    # `action:track_id`; unique because a user has at most one like per track.
    id: str
    action: Literal["created", "liked"]
    created_at: UtcDateTime
    track: TrackOut


class FeedPage(BaseModel):
    items: list[FeedEventOut]
    total: int
    limit: int
    offset: int
