"""Creating a preview, saving it, taking a copy, rename and delete.

A generation writes a *preview*: the row and its file exist, so the card can
play, practise, rename and download it, but `visibility='draft'` keeps it out of
every listing and out of social actions. `POST /api/tracks/{id}/save` moves the
same row into the owner's library; a draft is readable only by its owner.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ...core.db import get_db
from ...core.error_codes import ErrorCode
from ...core.errors import ApiError, validation_detail
from ...core.time import utcnow
from ...models.generated_track import GeneratedTrack
from ...models.track import KIND_GENERATED
from ...models.user import User
from ...models.visibility import VISIBILITY_DRAFT, VISIBILITY_PUBLIC
from ...schemas.track import TrackGenerateIn, TrackOut, TrackRenameIn
from ...services import access, generator, limits, publishing, storage
from ...services import tracks as tracks_service
from ..deps import get_current_user
from ..serializers import track_out_with_state
from ._router import router


def _find_duplicate(db: OrmSession, user: User, chash: str) -> GeneratedTrack | None:
    return db.scalar(
        select(GeneratedTrack).where(
            GeneratedTrack.owner_id == user.id,
            GeneratedTrack.config_hash == chash,
        )
    )


def _row_params(row: GeneratedTrack) -> dict[str, Any]:
    """Generator parameters of a stored row, read from its own columns."""
    return {spec.name: getattr(row, spec.name) for spec in generator.PARAM_SPEC}


def _take_title(row: GeneratedTrack) -> str:
    """The name the generator would give this song, not the author's rename."""
    return tracks_service.default_title(_row_params(row))


# Columns a taken copy does not inherit: its own identity, owner and title.
_COPY_OWN_COLUMNS = frozenset({"id", "owner_id", "title", "created_at"})


def _copy_for_take(source: GeneratedTrack, user: User) -> GeneratedTrack:
    """A new row of the same song for another owner.

    Everything that is not the copy's own identity comes from the source row,
    column by column, so a generator parameter added to the model is inherited
    here the day it is added. A hand-written field list would drop it silently:
    the copy would just look like a track generated with the defaults.
    """
    # `mapper.columns` spans both tables of the joined inheritance: the base
    # row (visibility, counts, hashes) and the generator detail.
    inherited = {
        column.key: getattr(source, column.key)
        for column in GeneratedTrack.__mapper__.columns
        if column.key not in _COPY_OWN_COLUMNS
    }
    return GeneratedTrack(
        **inherited,
        id=str(uuid.uuid4()),
        owner_id=user.id,
        title=_take_title(source),
    )


def _refresh_taken(existing: GeneratedTrack) -> None:
    """Re-take of a song already in the library: fresh date and default title.

    The library is ordered by `created_at`, so bumping it puts the copy back on
    top where the caller expects it after taking the track from the catalog.
    The caller commits: the router owns the transaction.
    """
    existing.title = _take_title(existing)
    existing.created_at = utcnow()


@router.post("", response_model=TrackOut, status_code=201)
def create_track(
    payload: TrackGenerateIn,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    """Generate one melody as a preview (`visibility='draft'`).

    The row and the MIDI file are written right away, so the result card can be
    played, practised and downloaded, but nothing is added to a library until
    `POST /api/tracks/{id}/save`. The same parameters and seed still resolve to
    the existing row (`200`): a preview that was never saved comes back as a
    preview, a saved track comes back as a track.
    """
    # The limit is checked before the generator runs: a limited account should
    # not spend CPU on a melody it cannot keep.
    limits.check_generation(db, user)
    raw: dict[str, Any] = payload.model_dump()
    generated = generator.generate(raw)
    try:
        existing = _find_duplicate(db, user, generated.config_hash)
        if existing is not None:
            response.status_code = 200
            return track_out_with_state(db, existing, user)

        info = generated.info
        size = generated.midi_path.stat().st_size
        limits.check_disk(db, user, size)
        track_id = str(uuid.uuid4())
        selected = generated.params.get("extra_instruments")
        row_params = {
            key: value
            for key, value in generated.params.items()
            if key != "extra_instruments"
        }
        track = GeneratedTrack(
            **row_params,
            id=track_id,
            extra_instruments=(
                None if selected is None else json.dumps(list(selected))
            ),
            owner_id=user.id,
            title=tracks_service.default_title(generated.params),
            total_bars=int(info["total_bars"]),
            notes_count=int(info["notes"]),
            lo=str(info["lo"]),
            hi=str(info["hi"]),
            secs=float(info["secs"]),
            bytes=size,
            extra_instruments_json=json.dumps(list(info.get("extra_instruments", []))),
            config_hash=generated.config_hash,
            visibility=VISIBILITY_DRAFT,
        )
        # Concurrent duplicate resolves to the stored row; the file just written
        # for the losing request belongs to no row and is dropped by the helper.
        _created, found = publishing.publish(
            db,
            track,
            write_file=lambda: storage.store(generated.midi_path, track_id),
            find=lambda: _find_duplicate(db, user, generated.config_hash),
        )
        if found is not None:
            response.status_code = 200
            return track_out_with_state(db, found, user)
        # Logged only for a row that was really created; a repeated request
        # resolves to the stored track above and spends no quota.
        limits.record_generation(db, user)
        # Only the newest preview is kept: the previous one is unreachable now.
        tracks_service.discard_drafts(db, user.id, keep=track_id)
        db.commit()
        db.refresh(track)
        return track_out_with_state(db, track, user)
    finally:
        generated.cleanup()


@router.post("/{track_id}/save", response_model=TrackOut)
def save_track(
    track_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    """Move the caller's preview into their library.

    The row is not copied: the same id, file and likes become a library track,
    so a card the visitor is looking at keeps working. `created_at` is bumped to
    the moment of saving, because the library is ordered by it and the draft was
    skipped by every listing. Saving an already saved track answers `200` with
    it unchanged, so a repeated click is harmless. Imported tracks are always
    saved; a foreign draft stays `404`, the same as an unknown id.
    """
    row = access.owned(db, track_id, user)
    if row.kind != KIND_GENERATED:
        raise ApiError(400, ErrorCode.UNSUPPORTED_KIND)
    if not row.saved:
        row.visibility = VISIBILITY_PUBLIC
        row.created_at = utcnow()
        db.commit()
        db.refresh(row)
    return track_out_with_state(db, row, user)


@router.post("/{track_id}/take", response_model=TrackOut, status_code=201)
def take_track(
    track_id: str,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    """Copy a public generated track into the caller's library.

    The copy is a new row of the same song: identical parameters, seed and
    bytes, a file of its own, a new owner and its own likes. Its title is what
    the generator would name the song (the author may have renamed their row).
    Re-taking a song already in the library answers `200` and refreshes that
    row instead of adding a second one: default title
    plus a new `created_at`, so the copy surfaces on top of the library, which
    is ordered by creation date. The caller's own row is returned untouched.
    Imported tracks are not copied: they carry an uploaded file and a voice
    selection, not generator settings.
    """
    row = access.public(db, track_id)
    if row.kind != KIND_GENERATED:
        raise ApiError(400, ErrorCode.UNSUPPORTED_KIND)
    if row.owner_id == user.id:
        # Already in the caller's library; nothing to copy.
        response.status_code = 200
        return track_out_with_state(db, row, user)

    def _retake(existing: GeneratedTrack) -> TrackOut:
        """`200` with the row already in the library, refreshed."""
        response.status_code = 200
        _refresh_taken(existing)
        db.commit()
        db.refresh(existing)
        return track_out_with_state(db, existing, user)

    existing = _find_duplicate(db, user, row.config_hash)
    if existing is not None:
        return _retake(existing)

    # The copy owns a file of its own, so it needs the disk budget.
    limits.check_disk(db, user, row.bytes)
    copy = _copy_for_take(row, user)

    def _write_copy() -> None:
        """The copy owns its file: a later delete of either row leaves the
        other one playable. No source file means the row is not created."""
        if not storage.copy(row.id, copy.id):
            raise ApiError(404, ErrorCode.MIDI_NOT_FOUND)

    # Concurrent take of the same song: keep the row that won, and the helper
    # drops the file the losing copy just wrote.
    _created, found = publishing.publish(
        db,
        copy,
        write_file=_write_copy,
        find=lambda: _find_duplicate(db, user, row.config_hash),
    )
    if found is not None:
        return _retake(found)
    try:
        db.commit()
    except BaseException:
        storage.remove(copy.id)
        raise
    db.refresh(copy)
    return track_out_with_state(db, copy, user)


@router.patch("/{track_id}", response_model=TrackOut)
def rename_track(
    track_id: str,
    payload: TrackRenameIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    row = access.owned(db, track_id, user)
    title = payload.title.strip()
    if not title:
        raise ApiError(
            422,
            ErrorCode.VALIDATION_ERROR,
            details=[validation_detail("title", "empty")],
        )
    row.title = title
    db.commit()
    db.refresh(row)
    return track_out_with_state(db, row, user)


@router.delete("/{track_id}", status_code=204)
def delete_track(
    track_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    row = access.owned(db, track_id, user)
    # The mapper listener removes the file once the row is deleted; a missing
    # file or a failed `unlink` never turns the finished delete into a `500`.
    db.delete(row)
    db.commit()
    return Response(status_code=204)
