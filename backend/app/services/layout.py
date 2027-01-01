"""Fret layout of a MIDI track: the one place strings and frets are chosen.

Two consumers need the same answer: the `.gp5` export writes a tablature from
the stored MIDI, and `GET /api/tracks/{id}/layout` hands the same positions to
the trainer. Keeping the choice here means a change of the heuristic is one
edit instead of a Python and a JavaScript copy that have to be kept in step.

The rules themselves live in `fretboard`: `layout_sequence` solves a whole line
at once (the left hand stays in place), `layout` places a single beat and
respects the strings still ringing. This module only decides which of the two
applies and puts the answer back in the order of the file.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass

from . import fretboard, midi_score

# `(string, fret)` for a melodic note, `(line, pitch)` for a drum hit.
Placed = tuple[int, int]
# Positions for one attack, in the order of its pitches; `taken` holds the
# strings of the notes still ringing from an earlier attack.
BeatPlacer = Callable[[Sequence[int], Collection[int]], list[Placed]]


@dataclass(frozen=True)
class Event:
    """One attack: the notes that start and end together.

    `notes` holds indices into `track.notes`, so a consumer can put the answer
    back into the order of the file; `pitches` is the same group for the
    placement itself.
    """

    start: int
    end: int
    pitches: tuple[int, ...]
    notes: tuple[int, ...]


def events(notes: Sequence[midi_score.Note]) -> list[Event]:
    """Attacks of a track in time order; notes of a chord are one attack."""
    buckets: dict[tuple[int, int], list[int]] = {}
    for index, note in enumerate(notes):
        buckets.setdefault((note.start, note.end), []).append(index)
    return [
        Event(
            start,
            end,
            tuple(notes[index].pitch for index in indices),
            tuple(indices),
        )
        for (start, end), indices in sorted(buckets.items())
    ]


def overlaps(events: Sequence[Event]) -> bool:
    """Whether a note is still ringing when the next attack starts."""
    sounding_until = -1
    for event in events:
        if event.start < sounding_until:
            return True
        sounding_until = max(sounding_until, event.end)
    return False


def active_spans(events: Sequence[Event]) -> Iterator[tuple[int, int, list[int]]]:
    """Sweep attacks in time order, yielding the notes sounding in each span.

    Every span starts at an attack start or a release and ends at the next such
    point, so the set of active notes cannot change inside it. Consumers that
    need only the active set (`_by_beat`) and those that also need the span
    (`guitarpro._timeline`) share one traversal instead of copying it.
    """
    points = sorted({event.start for event in events} | {event.end for event in events})
    order = sorted(range(len(events)), key=lambda index: events[index].start)
    pointer = 0
    active: list[int] = []
    for position in range(len(points) - 1):
        start, end = points[position], points[position + 1]
        active = [index for index in active if events[index].end > start]
        while pointer < len(order) and events[order[pointer]].start <= start:
            active.append(order[pointer])
            pointer += 1
        if active:
            yield start, end, active


def place(
    track: midi_score.Track,
    attacks: Sequence[Event] | None = None,
) -> list[list[Placed | None]]:
    """Positions for every attack of the track, in `events()` order.

    A melodic track with nothing ringing is solved as one line: the shortest
    path through the hand positions, which is what makes a tab playable. A
    track with overlaps, and a drum kit, are placed beat by beat: only then is
    it known which strings a still-ringing note holds.
    """
    evts = list(attacks) if attacks is not None else events(track.notes)
    if track.drums:
        return _by_beat(evts, _drum_beat)

    tuning = fretboard.tuning_for([note.pitch for note in track.notes])
    if not overlaps(evts):
        return [
            list(voicing)
            for voicing in fretboard.layout_sequence(
                [event.pitches for event in evts], tuning
            )
        ]
    return _by_beat(
        evts, lambda pitches, taken: fretboard.layout(pitches, tuning, taken)
    )


def positions(
    track: midi_score.Track,
    attacks: Sequence[Event] | None = None,
) -> list[Placed | None]:
    """`(string, fret)` per note of `track.notes`, in that order.

    A note the neck cannot hold at all stays `None`: the caller decides whether
    to spell it as "out of range" or to drop it.
    """
    evts = list(attacks) if attacks is not None else events(track.notes)
    placed = place(track, evts)
    result: list[Placed | None] = [None] * len(track.notes)
    for event, spots in zip(evts, placed):
        for index, spot in zip(event.notes, spots):
            result[index] = spot
    return result


def tracks(score: midi_score.Score) -> list[tuple[int, midi_score.Track]]:
    """`(index, track)` for every melodic track that has notes.

    `index` is the number the trainer's parser (`@tonejs/midi`) gives the same
    track: it drops the first track of a format 1 file when that track has no
    notes, and nothing else. Drums and empty parts are left out but keep their
    number, so a gap in the answer is expected and the client looks tracks up
    by `index`, never by position.
    """
    offset = 1 if score.tracks and not score.tracks[0].notes else 0
    return [
        (index - offset, track)
        for index, track in enumerate(score.tracks)
        if track.notes and not track.drums
    ]


def _by_beat(
    events: Sequence[Event],
    place_beat: BeatPlacer,
) -> list[list[Placed | None]]:
    """Sweep the attacks in time order, placing each with the strings in use.

    `layout` sees one beat, so it needs to know which strings a note that is
    still ringing holds: two notes on one string cannot be spelled in a
    tablature.
    """
    placed: list[list[Placed | None] | None] = [None] * len(events)
    for start, _end, active in active_spans(events):
        for index in active:
            if placed[index] is not None:
                continue
            ringing = {
                spot[0]
                for other in active
                if other != index and events[other].end > events[index].start
                for spot in placed[other] or ()
            }
            placed[index] = place_beat(events[index].pitches, ringing)
    return [spots or [] for spots in placed]


def _drum_beat(pitches: Sequence[int], taken: Collection[int]) -> list[Placed]:
    """A drum hit is drawn on a staff line, and a line holds one hit per beat.

    Two instruments sharing a line would desync the file, so a taken line moves
    to the first free one.
    """
    used = set(taken)
    placed: list[Placed] = []
    for pitch in pitches:
        line = fretboard.drum_line(pitch)
        if line in used:
            line = next((free for free in range(1, 7) if free not in used), line)
        used.add(line)
        placed.append((line, pitch))
    return placed


__all__ = [
    "BeatPlacer",
    "Event",
    "Placed",
    "active_spans",
    "events",
    "overlaps",
    "place",
    "positions",
    "tracks",
]
