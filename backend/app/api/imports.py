"""Uploading user MIDI and confirming the import page's voice selection.

A draft is private to its owner until the import page confirms a selection: only
then is a file assembled from the chosen voices and published as a regular
`imported_tracks` row. The router owns the request and the transaction; the
assembly itself lives in `services/imports/publish.py`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as OrmSession

from ..core.db import get_db
from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..models.import_draft import STATE_DRAFT, ImportDraft
from ..models.user import User
from ..schemas.imports import ImportDraftOut, ImportSelectionIn
from ..schemas.track import ImportedTrackOut, TrackOut
from ..services import access
from ..services import app_settings
from ..services import imports as imports_service
from ..services import limits
from ..services import soundfonts, storage
from .deps import get_current_user
from .serializers import track_out_with_state

router = APIRouter(prefix="/imports", tags=["imports"])


def _draft_out(draft: ImportDraft) -> ImportDraftOut:
    return ImportDraftOut(
        id=draft.id,
        src=draft.src,
        title=draft.stem,
        original_name=draft.original_name,
        bytes=draft.bytes,
        created_at=draft.created_at,
        sf=soundfonts.bank_url_for("import"),
    )


def _draft_file(draft: ImportDraft) -> Path:
    """Bytes of a live draft, or `404` when the file was swept early."""
    path = imports_service.draft_path(draft.id)
    if not path.is_file():
        raise ApiError(404, ErrorCode.IMPORT_FILE_LOST)
    return path


@router.post("", response_model=ImportDraftOut, status_code=201)
async def create_import(
    file: Annotated[UploadFile, File()],
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ImportDraftOut:
    # The sweep is its own transaction: the upload below awaits the file body,
    # and a write transaction must not stay open across an await.
    imports_service.cleanup_drafts(db)
    db.commit()
    limits.check_upload_allowed(db, user.id)

    limit = app_settings.current().import_max_bytes
    data = await imports_service.read_limited(file, limit)
    # Structure first, then musical content: nothing is written to disk unless
    # both passes accept the file.
    imports_service.parse_bytes(data)

    original_name = imports_service.clean_original_name(file.filename)
    draft = imports_service.create_draft(
        db, user=user, data=data, original_name=original_name
    )
    try:
        db.commit()
    except BaseException:
        imports_service.remove_draft_file(draft.id)
        raise
    db.refresh(draft)
    return _draft_out(draft)


@router.get("/{draft_id}", response_model=ImportDraftOut)
def read_import(
    draft_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> ImportDraftOut:
    draft = access.active_draft(db, draft_id, user)
    return _draft_out(draft)


@router.get("/{draft_id}/midi")
def read_import_midi(
    draft_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> FileResponse:
    draft = access.active_draft(db, draft_id, user)
    path = _draft_file(draft)
    return FileResponse(
        path,
        media_type="audio/midi",
        filename=draft.original_name,
        content_disposition_type="attachment",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{draft_id}", status_code=204)
def cancel_import(
    draft_id: str,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    draft = access.owned_draft(db, draft_id, user)
    if draft.state == STATE_DRAFT:
        # The row stays for a week: the hourly limit is counted from rows, so
        # cancelling an upload must not hand back a fresh quota.
        imports_service.mark_used(draft)
        db.commit()
    return Response(status_code=204)


@router.post("/{draft_id}/confirm", response_model=ImportedTrackOut, status_code=201)
def confirm_import(
    draft_id: str,
    payload: ImportSelectionIn,
    response: Response,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> TrackOut:
    draft = access.active_draft(db, draft_id, user)
    path = _draft_file(draft)
    parsed = imports_service.parse_bytes(path.read_bytes())

    track, created = imports_service.publish(
        db,
        user=user,
        draft=draft,
        parsed=parsed,
        include=payload.include,
        display=payload.display,
    )
    try:
        db.commit()
    except BaseException:
        if created:
            storage.remove(track.id)
        raise
    if not created:
        # Already imported: the stored row and `200` instead of `201`.
        response.status_code = 200
        return track_out_with_state(db, track, user)
    db.refresh(track)
    return track_out_with_state(db, track, user)


__all__ = ["router"]
