"""A MIDI file read into the neutral shape notation writers need.

Three layers, one job each: `models.py` holds the dataclasses and the shared
constants, `reader.py` turns bytes into a `Score`, `notation.py` spells ticks
as note values (decomposition, tuplet snapping, voices). Callers keep using
this package root, so the split is invisible to `guitarpro.py`, `musicxml.py`
and the API.
"""

from __future__ import annotations

from .models import (
    DEFAULT_SIGNATURE,
    DEFAULT_TICKS_PER_BEAT,
    DRUM_CHANNEL,
    Bar,
    Note,
    Score,
    Track,
    Value,
)
from .notation import (
    NOTE_VALUES,
    TRIPLET_VALUES,
    assign_voices,
    bar_index,
    build_bars,
    can_spell,
    decompose,
    min_length,
    snap,
    split_note,
    value_at,
    value_base,
    value_gp,
    value_name,
    value_ticks,
)
from .reader import fifths_of_key, read
from .rewrite import clean_track_names

__all__ = [
    "Bar",
    "DEFAULT_SIGNATURE",
    "DEFAULT_TICKS_PER_BEAT",
    "DRUM_CHANNEL",
    "NOTE_VALUES",
    "TRIPLET_VALUES",
    "Note",
    "Score",
    "Track",
    "Value",
    "assign_voices",
    "bar_index",
    "clean_track_names",
    "build_bars",
    "can_spell",
    "decompose",
    "fifths_of_key",
    "min_length",
    "read",
    "snap",
    "split_note",
    "value_at",
    "value_base",
    "value_gp",
    "value_name",
    "value_ticks",
]
