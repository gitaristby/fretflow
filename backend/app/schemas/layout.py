"""Response of `GET /api/tracks/{id}/layout`: the tablature positions.

The positions are the ones the `.gp5` export writes (see `services/layout`), so
a note lands on the same string and fret in the practice screen and in a
tablature editor. The trainer draws them and keeps its own approximate layout
only as a fallback for a missing or unusable answer.
"""

from __future__ import annotations

from pydantic import BaseModel


class LayoutNote(BaseModel):
    """One attack: the tick it starts on and where the neck holds it."""

    # Tick in the file's own time base, the same one `/midi` serves.
    ticks: int
    pitch: int
    # `None` for a pitch the neck cannot hold at all (the export drops it).
    string: int | None = None
    fret: int | None = None


class LayoutTrack(BaseModel):
    """Positions of one melodic track, in the order of `midi_score` notes."""

    # Number the trainer's parser gives the same track. Drums and empty parts
    # are left out but keep their number, so a gap is expected: the client
    # looks a track up by `index`, never by position in this list.
    index: int
    notes: list[LayoutNote]


class TrackLayout(BaseModel):
    tracks: list[LayoutTrack]
