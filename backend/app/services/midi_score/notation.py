"""Standard note values: naming, decomposition and bar-line snapping.

A notation writer has to spell a span of ticks as note values. That is the
whole job of this module: which values exist, how a span splits into them,
which ticks a staccato of the old generator (86) or a late DAW import (15) may
be moved to, and how a polyphonic track splits into monophonic voices.

This is also the only place that knows a value's name in an export format:
`value_name` gives the MusicXML `<type>` and `value_gp` the GuitarPro duration,
both derived from a `Value`. `NOTE_VALUES`/`TRIPLET_VALUES` stay the only list
of values, so a new value or tuplet is one edit and no writer keeps a second
table that can drift.
"""

from __future__ import annotations

import bisect
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache

from .models import DEFAULT_SIGNATURE, Bar, Note, Score, Track, Value

# Standard note values in quarter-note units, longest first, with the number of
# dots. A greedy decomposition walks this list, so a dotted value is chosen
# before the plain one it contains (3/16 is a dotted eighth, not two tied
# sixteenths).
NOTE_VALUES: tuple[Value, ...] = (
    Value(Fraction(6), 1),
    Value(Fraction(4)),
    Value(Fraction(3), 1),
    Value(Fraction(2)),
    Value(Fraction(3, 2), 1),
    Value(Fraction(1)),
    Value(Fraction(3, 4), 1),
    Value(Fraction(1, 2)),
    Value(Fraction(3, 8), 1),
    Value(Fraction(1, 4)),
    Value(Fraction(3, 16), 1),
    Value(Fraction(1, 8)),
    Value(Fraction(3, 32), 1),
    Value(Fraction(1, 16)),
)

# The 3:2 family: triplet quarter (2/3), eighth (1/3), sixteenth (1/6),
# thirty-second (1/12) and sixty-fourth (1/24). A swing rhythm lands on 2/3
# and 1/3 of a quarter; a triplet sixteenth is 1/6 of it.
TRIPLET_VALUES: tuple[Value, ...] = (
    Value(Fraction(2, 3), 0, (3, 2)),
    Value(Fraction(1, 3), 0, (3, 2)),
    Value(Fraction(1, 6), 0, (3, 2)),
    Value(Fraction(1, 12), 0, (3, 2)),
    Value(Fraction(1, 24), 0, (3, 2)),
)

# MusicXML `<type>` of a plain (undotted) value, by its quarter-note length.
# The table is the MusicXML vocabulary, not a list of note values: which values
# exist stays in `NOTE_VALUES`/`TRIPLET_VALUES`, and the writers derive their
# code from a `Value` instead of keeping a second copy of the list.
_MUSICXML_NAMES: dict[Fraction, str] = {
    Fraction(4): "whole",
    Fraction(2): "half",
    Fraction(1): "quarter",
    Fraction(1, 2): "eighth",
    Fraction(1, 4): "16th",
    Fraction(1, 8): "32nd",
    Fraction(1, 16): "64th",
}

# GuitarPro 5 `Duration.value` of a plain (undotted) value: the code is
# ``4 / quarters``, so a quarter is 4 and a sixteenth is 16.
_GP_BASE = Fraction(4)


def value_base(value: Value) -> Fraction:
    """Quarter length of the value ``value`` is written as, dots and tuplet off.

    A dotted value is written as its plain value plus dots (a dotted eighth is
    an eighth), and a 3:2 value is written as the value it takes the time of
    (a triplet eighth is an eighth). Both formats name values this way, so the
    writers ask this function instead of carrying their own tables.
    """
    if value.tuplet is not None:
        enters, times = value.tuplet
        return value.quarters * Fraction(enters, times)
    if value.dots:
        # The dot factor is 2 - 2**-dots (1.5 for one dot), so 3/16 is an
        # eighth: 3/16 / 1.5 = 1/2.
        return value.quarters * Fraction(2**value.dots, 2 ** (value.dots + 1) - 1)
    return value.quarters


def value_name(value: Value) -> str:
    """The MusicXML `<type>` of ``value``: `whole`, `half`, `quarter`, ...

    Dots are not part of the name — the writer emits one `<dot>` per
    ``value.dots``. Tuplets are not written to MusicXML at all (the export is
    built binary, see `musicxml`), so a triplet only reports the value it is
    written as.
    """
    return _MUSICXML_NAMES[value_base(value)]


def value_gp(value: Value) -> tuple[int, bool, tuple[int, int] | None]:
    """GuitarPro 5 duration of ``value``: code, dotted flag and tuplet.

    One formula covers binary and dotted values: the code of the value they are
    written as, `4 / base` — a whole is 1, a quarter is 4, a dotted quarter is
    6 because its base is 1 and the dot is reported separately, a sixteenth is
    16. The 3:2 family carries the base of the value it takes the time of (a
    triplet eighth is an eighth) plus the tuplet itself.
    """
    number = int(_GP_BASE / value_base(value))
    return number, value.dots > 0, value.tuplet


def min_length(divisions: int, *, drums: bool = False) -> int:
    """Written length of a note that MIDI releases the tick it starts.

    The generator writes percussion as zero-length note on/off pairs (the
    sample pads the sound itself), and a file may release a pitched note the
    same tick it starts. Such a note has no interior to write, so it gets the
    grid the part lives on instead of disappearing from the score: a 16th for
    drums, a 32nd for a melodic line.
    """
    divisor = 4 if drums else 8
    return max(1, divisions // divisor)


def build_bars(
    total: int,
    divisions: int,
    signatures: list[tuple[int, int, int]],
    keys: list[tuple[int, int]],
) -> list[Bar]:
    """Measures from tick zero to the end of the last sounding note.

    A signature or key change is applied at the next bar line: MIDI may place
    it mid-measure, but a measure has one `<time>` and one `<key>` here.
    """
    changes = sorted(signatures)
    if not changes or changes[0][0] != 0:
        changes.insert(0, (0, *DEFAULT_SIGNATURE))
    key_changes = sorted(keys)

    def signature_at(tick: int) -> tuple[int, int]:
        numerator, denominator = DEFAULT_SIGNATURE
        for start, num, den in changes:
            if start > tick:
                break
            numerator, denominator = num, den
        return numerator, denominator

    def fifths_at(tick: int) -> int:
        fifths = 0
        for start, value in key_changes:
            if start > tick:
                break
            fifths = value
        return fifths

    bars: list[Bar] = []
    tick = 0
    while tick < total or not bars:
        numerator, denominator = signature_at(tick)
        length = max(1, numerator * divisions * 4 // denominator)
        bars.append(
            Bar(
                start=tick,
                length=length,
                signature=(numerator, denominator),
                fifths=fifths_at(tick),
            )
        )
        tick += length
    return bars


def bar_index(tick: int, starts: list[int]) -> int:
    return max(0, min(bisect.bisect_right(starts, tick) - 1, len(starts) - 1))


def split_note(
    start: int,
    end: int,
    bars: list[Bar],
    starts: list[int],
    divisions: int,
    *,
    tuplets: bool = False,
) -> list[tuple[int, int]]:
    """Cut a note at bar lines and into standard note values."""
    pieces: list[tuple[int, int]] = []
    first = bar_index(start, starts)
    last = bar_index(max(start, end - 1), starts)
    for index in range(first, last + 1):
        bar = bars[index]
        piece_start = max(start, bar.start)
        piece_end = min(end, bar.start + bar.length)
        if piece_end <= piece_start:
            continue
        pieces.extend(decompose(piece_start, piece_end, divisions, tuplets=tuplets))
    return pieces


def decompose(
    start: int, end: int, divisions: int, *, tuplets: bool = False
) -> list[tuple[int, int]]:
    """Split a span into sounds that have a standard note value.

    The default split is the historical greedy one: the longest binary value
    that fits. ``tuplets=True`` also allows the 3:2 family and never leaves a
    remainder no value can name: it takes the longest value after which the
    rest of the span still decomposes. Wherever the binary split finished
    exactly, both modes pick the same values, so existing exports do not
    change.
    """
    if tuplets:
        mixed = _decompose_with_tuplets(start, end, divisions)
        if mixed is not None:
            return mixed
    pieces: list[tuple[int, int]] = []
    cursor = start
    while cursor < end:
        size = value_ticks(end - cursor, divisions)
        if size <= 0:
            size = end - cursor
        pieces.append((cursor, cursor + size))
        cursor += size
    return pieces


def _decompose_with_tuplets(
    start: int, end: int, divisions: int
) -> list[tuple[int, int]] | None:
    """Binary and 3:2 values that cover the span exactly, or ``None``."""
    span = end - start
    if span <= 0:
        return []
    feasible = _reachable(span, divisions)
    if not feasible[span]:
        # Not even a mix of values names this span; the caller's invariant
        # reports it instead of a silent cut.
        return None
    pieces: list[tuple[int, int]] = []
    cursor = start
    remaining = span
    while remaining:
        for length, _value in _tick_values(divisions, tuplets=True):
            if length <= remaining and feasible[remaining - length]:
                pieces.append((cursor, cursor + length))
                cursor += length
                remaining -= length
                break
        else:  # pragma: no cover - ``feasible[span]`` guarantees a step
            return None
    return pieces


@lru_cache(maxsize=64)
def _tick_values(divisions: int, tuplets: bool) -> tuple[tuple[int, Value], ...]:
    """``(ticks, value)`` pairs, longest first, binary before a triplet tie.

    A value whose length is not a whole number of ticks at this division
    cannot occur in the file and is dropped: a dotted 64th at 48 ticks per
    quarter is 4.5 ticks, and writing it for a 4-tick beat would make the
    GuitarPro time of the beat disagree with the MIDI it came from.
    """
    values = NOTE_VALUES + TRIPLET_VALUES if tuplets else NOTE_VALUES
    pairs = {
        (int(value.quarters * divisions), value)
        for value in values
        if (value.quarters * divisions).denominator == 1
    }
    return tuple(sorted(pairs, key=lambda pair: (-pair[0], pair[1].tuplet is not None)))


@lru_cache(maxsize=256)
def _reachable(span: int, divisions: int) -> bytes:
    """Which lengths up to ``span`` a sum of standard values can reach."""
    lengths = [
        length
        for length, _value in _tick_values(divisions, tuplets=True)
        if length <= span
    ]
    reachable = bytearray(span + 1)
    reachable[0] = 1
    for length in range(1, span + 1):
        for value in lengths:
            if value > length:
                continue
            if reachable[length - value]:
                reachable[length] = 1
                break
    return bytes(reachable)


def _value_for(ticks: int, divisions: int, *, tuplets: bool = False) -> Value | None:
    """Standard value whose written length is exactly ``ticks``."""
    for length, value in _tick_values(divisions, tuplets):
        if length == ticks:
            return value
    return None


def value_at(ticks: int, divisions: int, *, tuplets: bool = False) -> Value | None:
    """The standard value of ``ticks``, or ``None`` for anything else."""
    return _value_for(ticks, divisions, tuplets=tuplets)


def can_spell(ticks: int, divisions: int) -> bool:
    """Whether a sum of standard values (binary and 3:2) covers ``ticks``."""
    if ticks < 0:
        return False
    return bool(_reachable(ticks, divisions)[ticks])


def value_ticks(remaining: int, divisions: int) -> int:
    """Longest standard binary value that still fits into ``remaining`` ticks."""
    for ticks, _value in _tick_values(divisions, tuplets=False):
        if 0 < ticks <= remaining:
            return ticks
    return 0


def snap(score: Score, *, tuplets: bool = False) -> Score:
    """Move every note boundary onto a tick standard values can reach.

    A staccato of the old generator ends 86 ticks after its start, a DAW
    import may start a note 15 ticks late: no value names such a boundary, so
    a single-note rounding is not enough. The mapping is built once per bar
    over all tracks (neighbours share a boundary, so rounding them apart would
    open overlaps), stays monotone, and keeps the bar lines, whose length is
    always reachable. A file already on the grid maps to itself, which is why
    its export is unchanged.
    """
    if not tuplets:
        return score
    starts = [bar.start for bar in score.bars]
    offsets: list[set[int]] = [set() for _ in score.bars]
    for track in score.tracks:
        for note in track.notes:
            for tick in (note.start, note.end):
                index = bar_index(tick, starts)
                offset = tick - score.bars[index].start
                if 0 < offset < score.bars[index].length:
                    offsets[index].add(offset)

    maps = [
        _snap_bar(offsets[index], bar.length, score.divisions)
        for index, bar in enumerate(score.bars)
    ]

    def moved(tick: int) -> int:
        index = bar_index(tick, starts)
        bar = score.bars[index]
        return bar.start + maps[index].get(tick - bar.start, tick - bar.start)

    tracks = [
        Track(
            name=track.name,
            notes=[
                moved_note
                for moved_note in (
                    replace(note, start=moved(note.start), end=moved(note.end))
                    for note in track.notes
                )
                # A boundary pair that collapsed has no interior left to write.
                if moved_note.end > moved_note.start
            ],
            drums=track.drums,
            program=track.program,
            channel=track.channel,
        )
        for track in score.tracks
    ]
    return replace(score, tracks=tracks)


def _snap_bar(offsets: set[int], length: int, divisions: int) -> dict[int, int]:
    """Map the boundaries of one bar onto reachable ticks, keeping the order."""
    reachable = _reachable(length, divisions)
    if not reachable[length]:
        # A bar line itself out of reach: leave the bar alone and let the
        # writer's invariant report it.
        return {offset: offset for offset in offsets}
    mapping: dict[int, int] = {}
    previous = 0
    for offset in sorted(offsets):
        if not 0 < offset < length:
            continue
        picked = _nearest(offset, previous, length, reachable)
        mapping[offset] = picked
        previous = picked
    return mapping


def _nearest(offset: int, previous: int, length: int, reachable: bytes) -> int:
    """Closest reachable tick after ``previous`` that still completes the bar."""
    for distance in range(length + 1):
        for candidate in (offset - distance, offset + distance):
            if candidate <= previous or candidate > length:
                continue
            if reachable[candidate - previous] and reachable[length - candidate]:
                return candidate
    # No position keeps the bar spellable: collapse onto the previous one.
    return previous


def assign_voices(notes: list[Note]) -> list[list[Note]]:
    """Split a polyphonic track into monophonic voices.

    A voice takes a note when its previous note has already ended, so every
    voice can be written as a single line. Notes that start together become
    separate voices rather than chords: the sound is identical and the reader
    needs no chord handling.
    """
    voices: list[list[Note]] = []
    for note in sorted(notes, key=lambda item: (item.start, -item.end, item.pitch)):
        for voice in voices:
            if voice[-1].end <= note.start:
                voice.append(note)
                break
        else:
            voices.append([note])
    return voices
