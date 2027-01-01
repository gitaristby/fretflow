"""Likes of a library track: add and remove one like of the current user.

Only library tracks are social: a preview is not likeable even by its owner
and answers `404`. A repeated like is `200`, a missing unlike is still `205`.
"""

from __future__ import annotations

import math

from fastapi import Depends, Response
from sqlalchemy.orm import Session as OrmSession

from ...core.db import get_db
from ...core.error_codes import ErrorCode
from ...core.errors import ApiError
from ...core.rate_limit import hit as rate_limit_hit
from ...models.user import User
from ...schemas.track import LikeState
from ...services import access
from ...services import app_settings
from ...services import likes as likes_service
from ..deps import get_current_user
from ._router import router


def _check_like_rate(user: User) -> None:
    """Cheap anti-spam guard shared by like and unlike."""
    wait = rate_limit_hit(
        f"like:{user.id}",
        limit=app_settings.current().like_max_per_minute,
        window_seconds=60,
    )
    if wait > 0:
        raise ApiError(
            429,
            ErrorCode.LIKE_RATE_LIMITED,
            details={"retry_after": math.ceil(wait)},
        )


@router.post("/{track_id}/like", response_model=LikeState, status_code=201)
def like_track(
    track_id: str,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> LikeState:
    """Like a track; a repeated like answers `200` instead of `201`."""
    _check_like_rate(user)
    access.public(db, track_id)
    created, likes_count = likes_service.add(db, user_id=user.id, track_id=track_id)
    db.commit()
    if not created:
        response.status_code = 200
    return LikeState(liked=True, likes_count=likes_count)


@router.delete("/{track_id}/like", status_code=205)
def unlike_track(
    track_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    """Remove a like; idempotent, so `205` even when nothing was there."""
    _check_like_rate(user)
    access.public(db, track_id)
    likes_service.remove(db, user_id=user.id, track_id=track_id)
    db.commit()
    return Response(status_code=205)


__all__ = ["like_track", "unlike_track"]
