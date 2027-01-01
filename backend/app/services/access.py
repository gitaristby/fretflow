"""Who may read which row: the domain policy behind the API's `404`/`403`/`410`.

The rules are the same for every route that addresses a row by id, so they live
here instead of in the routers: a router asks for "the track this viewer may
see" and the answer already carries the status it refuses with. Moving a check
into a service changes which module raises the error, never the code or the
status.

A generated preview is not announced to anybody: a foreign draft answers `404`,
exactly like an unknown id. Drafts of imports are private to their owner in the
same way, and a used-up draft is `410` rather than `404`.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session as OrmSession

from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..models.import_draft import STATE_DRAFT, ImportDraft
from ..models.track import Track
from ..models.user import User
from . import storage
from . import tracks as tracks_service


def _track(db: OrmSession, track_id: str) -> Track:
    found = tracks_service.find_any(db, track_id)
    if found is None:
        raise ApiError(404, ErrorCode.TRACK_NOT_FOUND)
    return found


def _is_owner(row: Track, viewer: User | None) -> bool:
    return viewer is not None and row.owner_id == viewer.id


def visible(db: OrmSession, track_id: str, viewer: User | None) -> Track:
    """A track the viewer may read: a preview only exists for its owner.

    Public tracks are readable by anyone, drafts are what the generator page
    shows before saving. Somebody else's draft answers `404`, the same as a
    track that does not exist: a preview is not announced to anybody.
    """
    row = _track(db, track_id)
    if not row.saved and not _is_owner(row, viewer):
        raise ApiError(404, ErrorCode.TRACK_NOT_FOUND)
    return row


def public(db: OrmSession, track_id: str) -> Track:
    """A track that is in a library: previews are not social objects."""
    row = _track(db, track_id)
    if not row.saved:
        raise ApiError(404, ErrorCode.TRACK_NOT_FOUND)
    return row


def owned(db: OrmSession, track_id: str, user: User) -> Track:
    """The caller's own track; a foreign preview stays invisible."""
    row = visible(db, track_id, user)
    if row.owner_id != user.id:
        raise ApiError(403, ErrorCode.FORBIDDEN)
    return row


def owned_draft(db: OrmSession, draft_id: str, user: User) -> ImportDraft:
    """A draft is visible only to its owner; everyone else sees a 404."""
    draft = db.get(ImportDraft, draft_id)
    if draft is None or draft.owner_id != user.id:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return draft


def active_draft(db: OrmSession, draft_id: str, user: User) -> ImportDraft:
    """The caller's draft that is still waiting for a selection."""
    draft = owned_draft(db, draft_id, user)
    if draft.state != STATE_DRAFT:
        raise ApiError(410, ErrorCode.IMPORT_EXPIRED)
    return draft


def stored_midi(row: Track) -> Path:
    """The file on disk, or `404` when the row has no playable MIDI."""
    path = storage.midi_path(row.id)
    if not path.is_file():
        raise ApiError(404, ErrorCode.MIDI_NOT_FOUND)
    return path


__all__ = [
    "active_draft",
    "owned",
    "owned_draft",
    "public",
    "stored_midi",
    "visible",
]
