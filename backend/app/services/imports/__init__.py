"""User MIDI uploads: reading, validation, voice selection and assembly.

The package is split by responsibility:
`parse` turns untrusted bytes into voices, `assemble` turns the selected voices
into the stored file, `drafts` owns the draft files and their TTL, `publish`
turns an upload into a draft row and a confirmation into a track, `identity`
owns the deduplication hash and its lookup. Upload quotas are hub-wide and live in
`services/limits/`.

The public names are re-exported here, so callers keep importing
`app.services.imports` and never reach into the submodules.
"""

from __future__ import annotations

from .assemble import Selection, assemble, store_assembled, validate_selection
from .drafts import (
    DRAFT_BYTES_TTL,
    DRAFT_ROW_TTL,
    cleanup_drafts,
    draft_path,
    mark_used,
    remove_draft_file,
    write_draft,
)
from .parse import (
    MAX_NOTE_EVENTS,
    MAX_SECONDS,
    ParsedMidi,
    VoiceInfo,
    clean_original_name,
    clean_text,
    parse_bytes,
    read_limited,
    stem_from_name,
)
from .publish import create_draft, publish
from .identity import build_import_hash, find_duplicate

__all__ = [
    "DRAFT_BYTES_TTL",
    "DRAFT_ROW_TTL",
    "MAX_NOTE_EVENTS",
    "MAX_SECONDS",
    "ParsedMidi",
    "Selection",
    "VoiceInfo",
    "assemble",
    "build_import_hash",
    "clean_original_name",
    "clean_text",
    "cleanup_drafts",
    "create_draft",
    "draft_path",
    "find_duplicate",
    "mark_used",
    "parse_bytes",
    "publish",
    "read_limited",
    "remove_draft_file",
    "stem_from_name",
    "store_assembled",
    "validate_selection",
    "write_draft",
]
