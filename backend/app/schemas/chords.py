"""Response of `GET /api/chords`: guitar fingerings of the requested chords.

`frets` and `fingers` are aligned with the six strings, low E to high E:
`frets` holds `None` for a muted string and `0` for an open one, `fingers`
holds `None` where no left-hand finger is placed and `1..4` otherwise.
"""

from __future__ import annotations

from pydantic import BaseModel


class ChordVoicingOut(BaseModel):
    """One guitar voicing of a chord."""

    frets: list[int | None]
    fingers: list[int | None]


class ChordsOut(BaseModel):
    """Found chords keyed by the exact symbol the client asked for."""

    chords: dict[str, list[ChordVoicingOut]]
