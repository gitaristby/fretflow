"""Delivery of the SoundFont banks (see docs/soundfonts.md).

The URL carries the content hash, so it can be cached forever: a replaced bank
file or a rebuilt derived bank gets a new name instead of silently serving stale
audio. Only `full` and `gen` are reachable, the hash must match the file on
disk, and the path never leaves the bank library of
`FRETFLOW_SOUNDFONT_DIR`.
"""

from __future__ import annotations

import hmac
import re

from fastapi import APIRouter
from fastapi.responses import FileResponse

from ..core.error_codes import ErrorCode
from ..core.errors import ApiError
from ..services import soundfonts

router = APIRouter(prefix="/soundfont", tags=["soundfonts"])

# Audio is the reason these files exist and the type is registered with IANA.
MEDIA_TYPE = "audio/soundfont"
# The URL is content-addressed, so a client never has to revalidate it.
CACHE_CONTROL = "public, max-age=31536000, immutable"

_SHA8 = re.compile(r"\A[0-9a-f]{8}\Z")


@router.api_route(
    "/{name}-{sha8}.sf2", methods=["GET", "HEAD"], include_in_schema=False
)
def get_bank(name: str, sha8: str) -> FileResponse:
    """Serve a bank whose name and hash both match the provisioned file."""
    if name not in soundfonts.SERVED_BANKS or not _SHA8.match(sha8):
        raise ApiError(404, ErrorCode.NOT_FOUND)

    path = soundfonts.bank_path(name)
    if path is None or not path.is_file():
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if not hmac.compare_digest(soundfonts.bank_sha8(path), sha8):
        raise ApiError(404, ErrorCode.NOT_FOUND)

    return FileResponse(
        path,
        media_type=MEDIA_TYPE,
        headers={
            "Cache-Control": CACHE_CONTROL,
            # The bank is binary data: never let a browser re-sniff it.
            "X-Content-Type-Options": "nosniff",
        },
    )


__all__ = ["router"]
