"""Neutral shape of a MIDI file: notes in ticks, bars and the score itself.

Nothing here is notation-specific: a value is a quarter-note fraction plus a
dot count and an optional tuplet, and the bar grid carries the signatures and
keys of the file. The readers (`reader.py`) and the notation writers
(`notation.py`) only meet on these dataclasses, so the two exporters cannot
drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

# General MIDI percussion channel (zero-based): those notes are unpitched.
DRUM_CHANNEL = 9
DEFAULT_SIGNATURE = (4, 4)
DEFAULT_TICKS_PER_BEAT = 480


@dataclass(frozen=True)
class Value:
    """A standard note value: quarter length, dots and an optional tuplet.

    ``tuplet`` is ``(enters, times)`` the way GuitarPro spells it: a 3:2
    tuplet takes three values in the time of two, so a triplet eighth is a
    third of a quarter. Binary values keep it ``None``.
    """

    quarters: Fraction
    dots: int = 0
    tuplet: tuple[int, int] | None = None


@dataclass(frozen=True)
class Note:
    """One sounding note in absolute ticks."""

    start: int
    end: int
    pitch: int
    velocity: int
    drums: bool = False


@dataclass
class Track:
    """One MIDI track: an instrument (or a drum kit) and its notes."""

    name: str
    notes: list[Note] = field(default_factory=list)
    drums: bool = False
    program: int = 25
    channel: int = 0


@dataclass(frozen=True)
class Bar:
    """A measure: where it starts, how long it is and its notation context."""

    start: int
    length: int
    signature: tuple[int, int]
    fifths: int


@dataclass(frozen=True)
class Score:
    """A MIDI file as a whole."""

    divisions: int
    tempo: int | None
    bars: list[Bar]
    tracks: list[Track]
    # (tick, microseconds per quarter) for every `set_tempo` after the first.
    tempo_changes: list[tuple[int, int]] = field(default_factory=list)
    # (tick, text) marker events in chronological order.
    markers: list[tuple[int, str]] = field(default_factory=list)
