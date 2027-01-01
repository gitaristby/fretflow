"""Every `code` the JSON API returns.

The table in `docs/api.md` is the source of truth for the code itself and its
HTTP status; this enum names them so a typo becomes an import error instead of
a wrong payload. `tests/test_error_codes.py` keeps both sides in sync.

`http_error` and `method_not_allowed` have no call site: `core/errors.py` falls
back to them for HTTP errors that carry no domain code.
"""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    # 400 — an argument is outside the documented domain.
    UNSUPPORTED_SCOPE = "unsupported_scope"
    UNSUPPORTED_FILTER = "unsupported_filter"
    UNSUPPORTED_KIND = "unsupported_kind"
    UNSUPPORTED_OFFSET = "unsupported_offset"
    # 401
    UNAUTHORIZED = "unauthorized"
    INVALID_CREDENTIALS = "invalid_credentials"
    # 403
    FORBIDDEN = "forbidden"
    IMPORT_QUOTA = "import_quota"
    DISK_QUOTA = "disk_quota"
    # 404
    TRACK_NOT_FOUND = "track_not_found"
    USER_NOT_FOUND = "user_not_found"
    MIDI_NOT_FOUND = "midi_not_found"
    NOT_FOUND = "not_found"
    IMPORT_FILE_LOST = "import_file_lost"
    # 409
    USERNAME_TAKEN = "username_taken"
    EMAIL_TAKEN = "email_taken"
    CONFLICT = "conflict"
    # 410
    IMPORT_EXPIRED = "import_expired"
    # 413
    FILE_TOO_LARGE = "file_too_large"
    # 422
    VALIDATION_ERROR = "validation_error"
    BAD_MIDI = "bad_midi"
    MIDI_FORMAT_UNSUPPORTED = "midi_format_unsupported"
    MIDI_NO_NOTES = "midi_no_notes"
    TOO_MANY_NOTES = "too_many_notes"
    TOO_MANY_TRACKS = "too_many_tracks"
    TOO_LONG = "too_long"
    TEMPO_MAP_VARIABLE = "tempo_map_variable"
    IMPORT_INVALID_SELECTION = "import_invalid_selection"
    # 429
    LIKE_RATE_LIMITED = "like_rate_limited"
    IMPORT_RATE_LIMITED = "import_rate_limited"
    GENERATION_RATE_LIMITED = "generation_rate_limited"
    # 502 — the generator run failed.
    GENERATOR_FAILED = "generator_failed"
    # Fallbacks for HTTP errors that carry no domain code (405 and 500 mostly).
    METHOD_NOT_ALLOWED = "method_not_allowed"
    HTTP_ERROR = "http_error"


__all__ = ["ErrorCode"]
