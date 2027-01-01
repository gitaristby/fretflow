"""Shared serialization of track rows for the JSON API.

Every listing (library, catalog, profile, feed) returns the same `TrackOut`
union plus the viewer's like state; keeping it in one place means the SoundFont
bank rule and the counter lookup cannot drift between routers. The kind comes
from the row itself (`tracks.kind`), so callers no longer carry it alongside.
"""

from __future__ import annotations

from sqlalchemy.orm import Session as OrmSession

from ..core import admin as admin_address
from ..models.track import KIND_GENERATED, Track
from ..models.user import User
from ..schemas.auth import UserOut
from ..schemas.track import (
    GeneratedTrackOut,
    ImportedTrackOut,
    TrackOut,
    TrackPage,
)
from ..services import likes as likes_service
from ..services import soundfonts


def user_out(user: User) -> UserOut:
    """The self-view of an account: the panel address goes to admins only.

    `UserOut` is returned by register, login and `/api/auth/me` — all of them
    describe the caller, so the role and the address never describe a third
    party (the public profile has neither, `schemas/user.py`).
    """
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        created_at=user.created_at,
        role=user.role,
        admin_path=admin_address.path() if user.is_admin else None,
    )


def track_out(
    row: Track,
    *,
    likes_count: int = 0,
    liked: bool = False,
) -> TrackOut:
    """Validate a row into the response model of its kind.

    The SoundFont bank follows the kind (`services.soundfonts.bank_url_for`):
    generated tracks follow the generator's timbre, uploaded files may use any
    instrument. `None` means no bank at all: listening is then unavailable,
    which the page says out loud instead of serving silence.
    """
    if row.kind == KIND_GENERATED:
        out: TrackOut = GeneratedTrackOut.model_validate(row)
        out.soundfont_url = soundfonts.bank_url_for("generated")
    else:
        out = ImportedTrackOut.model_validate(row)
        out.soundfont_url = soundfonts.bank_url_for("imported")
    out.likes_count = likes_count
    out.liked = liked
    return out


def track_outs(
    db: OrmSession, rows: list[Track], *, viewer: User | None
) -> list[tuple[Track, TrackOut]]:
    """Rows paired with their `TrackOut`, using one grouped state query."""
    views = likes_service.states(
        db,
        [row.id for row in rows],
        viewer.id if viewer is not None else None,
    )
    pairs: list[tuple[Track, TrackOut]] = []
    for row in rows:
        count, liked = views.get(row.id, (0, False))
        pairs.append((row, track_out(row, likes_count=count, liked=liked)))
    return pairs


def track_out_with_state(db: OrmSession, row: Track, viewer: User | None) -> TrackOut:
    """One row plus its like counters from the viewer's point of view."""
    return track_outs(db, [row], viewer=viewer)[0][1]


def track_page(
    db: OrmSession,
    rows: list[Track],
    *,
    viewer: User | None,
    total: int,
    limit: int,
    offset: int,
) -> TrackPage:
    """A page of rows with one grouped counting and one state query."""
    items = [out for _row, out in track_outs(db, rows, viewer=viewer)]
    return TrackPage(items=items, total=total, limit=limit, offset=offset)
