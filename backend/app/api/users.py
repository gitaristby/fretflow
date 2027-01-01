"""Public user pages: profile header, track list and activity feed.

Usernames are matched case-insensitively through `username_lower`, so a link
typed by hand works; an unknown name answers `404 user_not_found`. Everything
here is readable without a session; the viewer only affects the like state of
the returned tracks.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session as OrmSession

from ..core.db import get_db
from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..models.user import User
from ..schemas.track import TrackPage
from ..schemas.user import FeedEventOut, FeedPage, ProfileOut, UsageOut
from ..services import accounts
from ..services import feed as feed_service
from ..services import limits
from ..services import tracks as tracks_service
from .deps import get_optional_user
from .serializers import track_outs, track_page

router = APIRouter(prefix="/users", tags=["users"])

Username = Annotated[str, Path(min_length=1, max_length=32)]


def _require_user(db: OrmSession, username: str) -> User:
    user = accounts.find_by_username(db, username)
    if user is None:
        raise ApiError(404, ErrorCode.USER_NOT_FOUND)
    return user


@router.get("/{username}/tracks", response_model=TrackPage)
def list_user_tracks(
    username: Username,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> TrackPage:
    """Tracks of the profile owner: generated and imported, newest first.

    Same reader as `scope=mine`: the base table does not care whether the
    owner is the viewer.
    """
    user = _require_user(db, username)
    rows, total = tracks_service.list_mine(
        db, owner_id=user.id, limit=limit, offset=offset
    )
    return track_page(db, rows, viewer=viewer, total=total, limit=limit, offset=offset)


@router.get("/{username}/feed", response_model=FeedPage)
def list_user_feed(
    username: Username,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> FeedPage:
    """Creation and like events of one user, newest first.

    Events are derived from the tracks and likes themselves, so a deleted
    track (or a removed like) cannot stay in the feed.
    """
    user = _require_user(db, username)
    events, total = feed_service.list_events(
        db, user_id=user.id, limit=limit, offset=offset
    )
    outs = track_outs(db, [event.track for event in events], viewer=viewer)
    items = [
        FeedEventOut(
            id=event.id,
            action=event.action,
            created_at=event.created_at,
            track=out,
        )
        for event, (_row, out) in zip(events, outs)
    ]
    return FeedPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/{username}", response_model=ProfileOut)
def get_profile(
    username: Username,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> ProfileOut:
    """Public header of `/u/{username}`.

    The usage block is part of the owner's own page only: a guest or another
    user gets `usage: null`, because how much of a budget somebody spent is not
    public information.
    """
    user = _require_user(db, username)
    usage = None
    if viewer is not None and viewer.id == user.id:
        snapshot = limits.snapshot(db, user)
        usage = UsageOut(
            generations_hour=snapshot.generations_hour,
            generations_day=snapshot.generations_day,
            generations_hour_limit=snapshot.generations_hour_limit,
            generations_day_limit=snapshot.generations_day_limit,
            disk_bytes=snapshot.disk_bytes,
            disk_limit_bytes=snapshot.disk_limit_bytes,
            exempt=snapshot.exempt,
        )
    return ProfileOut(
        id=user.id,
        username=user.username,
        created_at=user.created_at,
        tracks_count=tracks_service.count_owned(db, user.id),
        usage=usage,
    )
