"""Fretboard layout of sounding pitches for the GP5 export.

A MIDI file carries pitches, a tablature needs a string and a fret. The rules
here mirror what TuxGuitar itself does when it exports a MIDI file to `.gp5`
(the reference files in `data/temp`): standard tuning, a seventh low string
when a note sits below the low E instead of moving it an octave, and a staff
line per percussion instrument.

The layout is deterministic: the same file always exports the same tab.
`layout` still handles a single beat (and a note still ringing from an earlier
one); `layout_sequence` solves a whole line at once so the left hand does not
run up and down the neck for one low note.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from statistics import median

# Open pitches of the six strings, GP numbering: 1 is the thinnest (high E).
STANDARD_TUNING: tuple[int, ...] = (64, 59, 55, 50, 45, 40)
# TuxGuitar adds a low B instead of transposing a low note up an octave.
LOW_STRING = 35
MAX_FRET = 24

# Cost of a line. Movement between the hand positions of two onsets is the
# main term: a path that drops to the first fret for one note and comes back
# is expensive even though its frets are low. The fret number only breaks ties
# inside a position, an open string is free for the left hand, and a wide
# chord pays for its stretch.
MOVE_COST = 1.0
FRET_COST = 0.05
OPEN_BONUS = 0.8
HIGH_FRET = 12
HIGH_FRET_COST = 1.5
SPAN_COST = 0.2

# General MIDI percussion pitch → staff line (the `string` field of the note).
# The line only decides where the hit is drawn: the sounding pitch is stored in
# the note value, so an unknown instrument still plays correctly.
DRUM_LINES: dict[int, int] = {}
for _line, _pitches in (
    (1, (49, 51, 52, 53, 55, 57)),  # cymbals
    (2, (42, 44, 46, 54, 56, 69, 70, 81, 82)),  # hi-hat and small percussion
    (3, (48, 50, 60, 61, 62, 63, 64, 65, 66, 67, 68)),  # high toms, congas
    (4, (37, 38, 39, 40, 47)),  # snare group
    (5, (41, 43, 45, 58)),  # floor and low toms
    (6, (35, 36)),  # bass drum
):
    for _pitch in _pitches:
        DRUM_LINES[_pitch] = _line
del _line, _pitches, _pitch

DEFAULT_DRUM_LINE = 4


def drum_line(pitch: int) -> int:
    """Staff line a percussion hit is drawn on."""
    return DRUM_LINES.get(pitch, DEFAULT_DRUM_LINE)


def tuning_for(pitches: Sequence[int]) -> tuple[int, ...]:
    """Open pitches to use for a track: six strings, plus the low B if needed."""
    lowest = min(pitches) if pitches else STANDARD_TUNING[-1]
    if lowest < STANDARD_TUNING[-1]:
        return STANDARD_TUNING + (LOW_STRING,)
    return STANDARD_TUNING


def layout(
    pitches: Sequence[int],
    tuning: Sequence[int] = STANDARD_TUNING,
    taken: Collection[int] = (),
) -> list[tuple[int, int]]:
    """Place every pitch of one beat: `(string, fret)` in the same order.

    Notes of a chord take different strings, highest pitch on the thinnest
    free string, and each note gets the lowest fret it can have. A pitch the
    neck cannot hold at all is moved by octaves until it fits — losing it would
    silence a note of the song, an octave is the smallest possible lie.

    ``taken`` holds the strings of the notes still ringing from an earlier
    beat: a new note should not land on one of them, because one string holds
    one note per beat. If every string of the pitch is ringing, the pitch is
    moved by an octave; the format cannot spell a second note on that string.
    """
    strings = _strings(tuning)
    used: set[int] = set(taken)
    placement: dict[int, tuple[int, int]] = {}
    for pitch in sorted(set(pitches), reverse=True):
        position = _position(_fit(pitch, tuning), strings, used)
        used.add(position[0])
        placement[pitch] = position
    return [placement[pitch] for pitch in pitches]


@dataclass(frozen=True)
class _Voicing:
    """One way to put an onset group on the neck."""

    positions: tuple[tuple[int, int] | None, ...]
    hand: float | None
    cost: float


def layout_sequence(
    groups: Sequence[Sequence[int]],
    tuning: Sequence[int] = STANDARD_TUNING,
) -> list[list[tuple[int, int] | None]]:
    """Place a whole line at once, keeping the left hand in one place.

    `layout` sees one beat and picks the lowest fret for every note, so a
    melody played around the sixth fret can still drop to the first for one
    note and climb back. Here every onset is a state of a shortest path over
    the whole line: a note pays for the distance from the previous hand
    position, and the fret number only breaks ties. The result is the same
    deterministic tab for the same file, just a playable one.

    Returns `(string, fret)` per pitch, in the order of each group.
    """
    strings = _strings(tuning)
    prepared = [_voicings(group, tuning, strings) for group in groups]
    path = _best_path(prepared)
    return [
        list(prepared[index][choice].positions) for index, choice in enumerate(path)
    ]


def _voicings(
    group: Sequence[int],
    tuning: Sequence[int],
    strings: list[tuple[int, int]],
) -> list[_Voicing]:
    """Every playable assignment of one onset group."""
    notes = [(index, _fit(pitch, tuning)) for index, pitch in enumerate(group)]
    # Highest pitch first, as `layout` places a chord.
    notes.sort(key=lambda item: (-item[1], item[0]))
    items = []
    for index, fitted in notes:
        options = _candidates(fitted, strings)
        if not options:
            # `_fit` put the pitch in range, so this is only a safety net.
            number, fret = _position(fitted, strings, set())
            options = [(fret, number)]
        items.append((index, options))

    positions: list[tuple[int, int] | None] = [None] * len(group)
    voicings: list[_Voicing] = []

    def visit(item_index: int, used: set[int]) -> None:
        if item_index >= len(items):
            voicings.append(_make_voicing(positions))
            return
        index, options = items[item_index]
        for fret, number in options:
            if number in used:
                continue
            used.add(number)
            positions[index] = (number, fret)
            visit(item_index + 1, used)
            used.remove(number)
        positions[index] = None

    visit(0, set())
    if voicings:
        return voicings
    # More notes than strings: keep every note, as `layout` does, instead of
    # dropping one.
    for index, options in items:
        fret, number = options[0]
        positions[index] = (number, fret)
    return [_make_voicing(positions)]


def _make_voicing(positions: Sequence[tuple[int, int] | None]) -> _Voicing:
    """Measure a voicing: where the hand sits and what it costs."""
    frets = [
        position[1]
        for position in positions
        if position is not None and position[1] > 0
    ]
    hand = median(frets) if frets else None
    cost = sum(
        _note_cost(position[1]) for position in positions if position is not None
    )
    if frets:
        cost += (max(frets) - min(frets)) * SPAN_COST
    return _Voicing(tuple(positions), hand, cost)


def _note_cost(fret: int) -> float:
    """Tie-break cost of one note: low frets, open strings, no dusty end."""
    return (
        fret * FRET_COST
        - (OPEN_BONUS if fret == 0 else 0.0)
        + (HIGH_FRET_COST if fret > HIGH_FRET else 0.0)
    )


def _best_path(voicings: Sequence[Sequence[_Voicing]]) -> list[int]:
    """Shortest path through the voicings: the least hand movement wins."""
    states: dict[float | None, float] = {None: 0.0}
    layers: list[dict[float | None, tuple[float, float | None, int]]] = []
    for options in voicings:
        layer: dict[float | None, tuple[float, float | None, int]] = {}
        for hand, cost in states.items():
            for index, option in enumerate(options):
                next_hand = hand if option.hand is None else option.hand
                move = (
                    0.0 if hand is None or next_hand is None else abs(next_hand - hand)
                )
                total = cost + move * MOVE_COST + option.cost
                best = layer.get(next_hand)
                if best is None or total < best[0]:
                    layer[next_hand] = (total, hand, index)
        layers.append(layer)
        states = {hand: entry[0] for hand, entry in layer.items()}

    best_hand = min(
        states,
        key=lambda hand: (states[hand], -1.0 if hand is None else hand),
    )
    path: list[int] = []
    for layer in reversed(layers):
        _total, previous, index = layer[best_hand]
        path.append(index)
        best_hand = previous
    path.reverse()
    return path


def _strings(tuning: Sequence[int]) -> list[tuple[int, int]]:
    """`(string number, open pitch)` from the thinnest to the thickest."""
    return [(index + 1, open_pitch) for index, open_pitch in enumerate(tuning)]


def _fit(pitch: int, tuning: Sequence[int]) -> int:
    """Move a pitch by octaves into the range the tuning can play."""
    lowest = tuning[-1]
    highest = tuning[0] + MAX_FRET
    while pitch < lowest:
        pitch += 12
    while pitch > highest:
        pitch -= 12
    return pitch


def _position(
    pitch: int,
    strings: list[tuple[int, int]],
    taken: set[int],
) -> tuple[int, int]:
    """Lowest fret that plays `pitch` on a string that is still free."""
    candidates = _candidates(pitch, strings)
    free = [item for item in candidates if item[1] not in taken]
    if not free:
        # Every string that holds this pitch is still ringing. An octave is the
        # smallest lie, and two notes on one string corrupt a `.gp5` (the
        # format stores one note per string): move the note, not the ring.
        free = _octave_free(pitch, strings, taken)
    # Lowest fret wins; on a tie the thinner string keeps the shape narrow.
    fret, number = min(free or candidates)
    return number, fret


def _candidates(pitch: int, strings: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """`(fret, string)` where this pitch can be played, lowest fret first."""
    return sorted(
        (fret, number)
        for number, open_pitch in strings
        if (fret := pitch - open_pitch) >= 0 and fret <= MAX_FRET
    )


def _octave_free(
    pitch: int, strings: list[tuple[int, int]], taken: set[int]
) -> list[tuple[int, int]]:
    """Candidates for `pitch` moved by octaves onto a string that is free."""
    lowest = strings[-1][1]
    highest = strings[0][1] + MAX_FRET
    for shift in (12, -12, 24, -24, 36, -36, 48, -48):
        shifted = pitch + shift
        if not lowest <= shifted <= highest:
            continue
        free = [item for item in _candidates(shifted, strings) if item[1] not in taken]
        if free:
            return free
    return []


__all__ = [
    "DEFAULT_DRUM_LINE",
    "DRUM_LINES",
    "LOW_STRING",
    "MAX_FRET",
    "STANDARD_TUNING",
    "drum_line",
    "layout",
    "layout_sequence",
    "tuning_for",
]
