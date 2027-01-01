"""Downloads of one stored track: MIDI, fret layout, MusicXML, GuitarPro 5.

The stored file is the only source of truth: every export is built from the
same bytes a player downloads, tempo included, and nothing is rewritten.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import Depends, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as OrmSession

from ...core.db import get_db
from ...models.user import User
from ...schemas.layout import LayoutNote, LayoutTrack, TrackLayout
from ...services import access, guitarpro, layout_cache, midi_score, musicxml
from ...services import layout
from ...services import tracks as tracks_service
from ..deps import get_optional_user
from ._router import router
from .http import _attachment


@router.get("/{track_id}/midi")
def download_midi(
    track_id: str,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    row = access.visible(db, track_id, viewer)
    path = access.stored_midi(row)

    filename = tracks_service.download_name(row)
    return FileResponse(
        path,
        media_type="application/octet-stream",
        headers=_attachment(filename),
    )


@router.get("/{track_id}/midi/download")
def download_midi_clean(
    track_id: str,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    """User download of the stored MIDI with the internal track marker removed.

    The stored file keeps `[FF-MELODY]` for the practice page, which reads it
    from `/midi`; the downloaded copy is rewritten in memory and never stored.
    """
    row = access.visible(db, track_id, viewer)
    data = access.stored_midi(row).read_bytes()

    filename = tracks_service.download_name(row)
    return Response(
        content=midi_score.clean_track_names(data),
        media_type="application/octet-stream",
        headers=_attachment(filename),
    )


LAYOUT_CACHE_CONTROL_PUBLIC = "public, max-age=86400"
LAYOUT_CACHE_CONTROL_PRIVATE = "private, max-age=86400"


def _build_layout(path: Path) -> dict:
    """Compute the layout payload from the stored MIDI file."""
    score = midi_score.read(path.read_bytes())
    tracks: list[LayoutTrack] = []
    for index, track in layout.tracks(score):
        positions = layout.positions(track)
        tracks.append(
            LayoutTrack(
                index=index,
                notes=[
                    LayoutNote(
                        ticks=note.start,
                        pitch=note.pitch,
                        string=None if spot is None else spot[0],
                        fret=None if spot is None else spot[1],
                    )
                    for note, spot in zip(track.notes, positions)
                ],
            )
        )
    return TrackLayout(tracks=tracks).model_dump()


@router.get("/{track_id}/layout", response_model=TrackLayout)
def download_layout(
    track_id: str,
    response: Response,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> TrackLayout:
    """String and fret of every note: what the trainer draws on the fretboard.

    The positions come from the same service the `.gp5` export uses, so the
    practice screen and a tablature editor put a note on the same string. The
    file is read as stored, without the tempo patch: the layout depends on
    ticks only, and those are the ticks `/midi` serves.

    The answer is cached on disk against the stored file's fingerprint: the
    MIDI of a track never changes, so a repeated request reads JSON instead of
    parsing the file and solving the neck again. A saved track is immutable
    and public, so the browser may keep it for a day; a preview stays private.
    """
    row = access.visible(db, track_id, viewer)
    path = access.stored_midi(row)
    stamp = layout_cache.fingerprint(path)

    payload = layout_cache.load(track_id, stamp)
    if payload is None:
        payload = _build_layout(path)
        layout_cache.store(track_id, stamp, payload)

    response.headers["Cache-Control"] = (
        LAYOUT_CACHE_CONTROL_PUBLIC if row.saved else LAYOUT_CACHE_CONTROL_PRIVATE
    )
    return TrackLayout.model_validate(payload)


@router.get("/{track_id}/musicxml")
def download_musicxml(
    track_id: str,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    """Notated export of the stored MIDI: the file is the only source of truth.

    The stored file already carries the track's own tempo, so `<sound tempo>`
    matches what the player plays.
    """
    row = access.visible(db, track_id, viewer)
    data = access.stored_midi(row).read_bytes()

    filename = tracks_service.download_name(row, ext="musicxml")
    return Response(
        content=musicxml.to_musicxml(data, title=row.title),
        media_type="application/vnd.recordare.musicxml+xml",
        headers=_attachment(filename),
    )


@router.get("/{track_id}/gp")
def download_gp5(
    track_id: str,
    viewer: User | None = Depends(get_optional_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    """GuitarPro 5 export of the stored MIDI: tablature with string and fret.

    `.gp5` is the format TuxGuitar both reads and writes, so a melody lands in
    the editor as bars instead of being re-quantized on import.
    """
    row = access.visible(db, track_id, viewer)
    data = access.stored_midi(row).read_bytes()

    filename = tracks_service.download_name(row, ext="gp5")
    return Response(
        content=guitarpro.to_gp5(data, title=row.title),
        media_type="application/x-guitar-pro",
        headers=_attachment(filename),
    )
