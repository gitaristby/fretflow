"""Turning an upload into a draft row and a confirmed draft into a track.

Both functions do the work and leave the transaction to the router: the
response status (`201`/`200`) and the file compensation on a failed commit
belong to the HTTP layer.
"""

from __future__ import annotations

import hashlib
import json
import uuid

from sqlalchemy.orm import Session as OrmSession

from ...models.import_draft import STATE_DRAFT, ImportDraft
from ...models.imported_track import ImportedTrack
from ...models.user import User
from .. import publishing
from ..limits import check_disk
from .assemble import assemble, store_assembled, validate_selection
from .drafts import mark_used, write_draft
from .parse import ParsedMidi, stem_from_name
from .identity import build_import_hash, find_duplicate


def create_draft(
    db: OrmSession,
    *,
    user: User,
    data: bytes,
    original_name: str,
) -> ImportDraft:
    """Store the upload as a draft row plus its file; the caller commits.

    `original_name` is already cleaned by the router (`clean_original_name`).
    A failed commit leaves the file behind, so the caller removes it.
    """
    draft = ImportDraft(
        id=str(uuid.uuid4()),
        owner_id=user.id,
        stem=stem_from_name(original_name),
        original_name=original_name,
        sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        state=STATE_DRAFT,
    )
    write_draft(draft.id, data)
    db.add(draft)
    return draft


def publish(
    db: OrmSession,
    *,
    user: User,
    draft: ImportDraft,
    parsed: ParsedMidi,
    include: list[str],
    display: str,
) -> tuple[ImportedTrack, bool]:
    """Publish a selection of a draft as a library track; the caller commits.

    Returns the row and whether this call wrote its file. A repeated
    confirmation resolves to the stored row; the file written for a lost race
    is deleted here, so the caller only compensates a failed commit.
    """
    selection = validate_selection(parsed, include, display)
    import_hash = build_import_hash(draft.sha256, selection.include, display)

    # Same file and same selection already imported: hand back the stored row.
    existing = find_duplicate(db, user.id, import_hash)
    if existing is not None:
        mark_used(draft)
        return existing, False

    assembled = assemble(parsed, selection)
    size = len(assembled)
    check_disk(db, user, size)
    track_id = str(uuid.uuid4())
    track = ImportedTrack(
        id=track_id,
        owner_id=user.id,
        title=draft.stem,
        original_name=draft.original_name,
        sha256=draft.sha256,
        selection_json=json.dumps(
            {"include": selection.include, "display": display},
            sort_keys=True,
            ensure_ascii=True,
        ),
        display_index=selection.display_index,
        source_voices=len(parsed.voices),
        bpm=parsed.bpm,
        time_signature=parsed.time_signature,
        notes_count=sum(voice.notes for voice in selection.voices),
        secs=parsed.secs,
        bytes=size,
        import_hash=import_hash,
    )
    # Concurrent confirm of the same selection resolves to the stored row; the
    # draft is used up either way, in the same commit as the track. The insert
    # is the first write of the transaction, so its rollback leaves nothing,
    # and the helper drops the assembled file the losing request wrote.
    _created, found = publishing.publish(
        db,
        track,
        write_file=lambda: store_assembled(assembled, track_id),
        find=lambda: find_duplicate(db, user.id, import_hash),
    )
    mark_used(draft)
    if found is not None:
        return found, False
    return track, True


__all__ = ["create_draft", "publish"]
