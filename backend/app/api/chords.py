"""Guitar chord voicings for the practice page (see docs/api.md).

The dictionary is static public data, so the answer is explicitly cacheable:
`ApiNoStoreMiddleware` leaves an existing `Cache-Control` alone.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from ..schemas.chords import ChordVoicingOut, ChordsOut
from ..services import chords as chords_service

router = APIRouter(tags=["chords"])

CACHE_CONTROL = "public, max-age=86400"
MAX_QUERY_CHARS = 2048


@router.get("/chords", response_model=ChordsOut)
def read_chords(
    response: Response,
    symbols: Annotated[str, Query(max_length=MAX_QUERY_CHARS)] = "",
) -> ChordsOut:
    """Return the voicings of the requested comma-separated chord symbols.

    Unknown symbols are simply omitted, so a track with a marker outside the
    dictionary still gets the rest in one answer.
    """
    requested = [token.strip() for token in symbols.split(",") if token.strip()]
    found = chords_service.voicings(requested)
    response.headers["Cache-Control"] = CACHE_CONTROL
    return ChordsOut(
        chords={
            symbol: [ChordVoicingOut(**voicing) for voicing in entries]
            for symbol, entries in found.items()
        }
    )


__all__ = ["router"]
