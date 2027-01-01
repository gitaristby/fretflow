"""Reading MIDI bytes into the neutral shape the notation writers start from.

The hub keeps one file per track and that file is the only source of truth, so
every notated export (MusicXML, GuitarPro) reads the same bytes through the
same function: notes with absolute ticks, the tempo, the bar grid with its
signatures and keys.

Only ``mido`` and the standard library are involved — no notation dependency,
no copy of the generator's internals (package boundaries, see
``docs/architecture.md``).
"""

from __future__ import annotations

import io

import mido

from .models import DEFAULT_TICKS_PER_BEAT, DRUM_CHANNEL, Note, Score, Track
from .notation import build_bars, min_length

# Fifths per key name as `mido` spells them, with a trailing "m" for minor.
_FIFTHS_BY_KEY: dict[str, int] = {
    "C": 0,
    "G": 1,
    "D": 2,
    "A": 3,
    "E": 4,
    "B": 5,
    "F#": 6,
    "C#": 7,
    "F": -1,
    "Bb": -2,
    "Eb": -3,
    "Ab": -4,
    "Db": -5,
    "Gb": -6,
    "Cb": -7,
    "Am": 0,
    "Em": 1,
    "Bm": 2,
    "F#m": 3,
    "C#m": 4,
    "G#m": 5,
    "D#m": 6,
    "A#m": 7,
    "Dm": -1,
    "Gm": -2,
    "Cm": -3,
    "Fm": -4,
    "Bbm": -5,
    "Ebm": -6,
    "Abm": -7,
}


def fifths_of_key(name: str) -> int:
    """How many fifths a `key_signature` message means; 0 when unknown."""
    return _FIFTHS_BY_KEY.get(name, 0)


def read(data: bytes) -> Score:
    """Read MIDI bytes into notes, tempo and bar structure."""
    midi = mido.MidiFile(file=io.BytesIO(data), clip=True)
    divisions = midi.ticks_per_beat or DEFAULT_TICKS_PER_BEAT
    tempo: int | None = None
    tempo_changes: list[tuple[int, int]] = []
    signatures: list[tuple[int, int, int]] = []
    keys: list[tuple[int, int]] = []
    markers: list[tuple[int, str]] = []
    tracks: list[Track] = []
    total = 0

    for index, raw_track in enumerate(midi.tracks):
        default_name = f"Track {index + 1}"
        name = default_name
        program = 25
        channel: int | None = None
        notes: list[Note] = []
        has_drums = False
        tick = 0
        # (channel, note) → stack of (start tick, velocity); a MIDI file may
        # repeat the same pitch before the first one is released.
        open_notes: dict[tuple[int, int], list[tuple[int, int]]] = {}

        for message in raw_track:
            tick += message.time
            if message.is_meta:
                if message.type == "track_name" and message.name:
                    name = message.name
                elif message.type == "set_tempo":
                    value = int(message.tempo)
                    if tempo is None:
                        tempo = value
                    else:
                        # Only real changes matter for the notation writers.
                        last = tempo_changes[-1][1] if tempo_changes else tempo
                        if value != last:
                            tempo_changes.append((tick, value))
                elif message.type == "time_signature":
                    signatures.append(
                        (tick, int(message.numerator), int(message.denominator))
                    )
                elif message.type == "key_signature":
                    keys.append((tick, fifths_of_key(message.key)))
                elif message.type == "marker":
                    markers.append((tick, str(message.text)))
                continue

            if message.type == "program_change":
                program = int(message.program)
                channel = int(message.channel)
            elif message.type == "note_on" and message.velocity > 0:
                if channel is None:
                    channel = int(message.channel)
                if message.channel == DRUM_CHANNEL:
                    has_drums = True
                key = (message.channel, message.note)
                open_notes.setdefault(key, []).append((tick, message.velocity))
            elif message.type in {"note_off", "note_on"}:
                stack = open_notes.get((message.channel, message.note))
                if stack:
                    start, velocity = stack.pop()
                    drums = message.channel == DRUM_CHANNEL
                    end = max(tick, start + min_length(divisions, drums=drums))
                    notes.append(Note(start, end, message.note, velocity, drums=drums))
                    total = max(total, end, tick)

        # A file may end before every note is released; close them at the end
        # of their own track instead of dropping the notes.
        for (channel, note), stack in open_notes.items():
            for start, velocity in stack:
                drums = channel == DRUM_CHANNEL
                end = max(tick, start + min_length(divisions, drums=drums))
                notes.append(Note(start, end, note, velocity, drums=drums))
                total = max(total, end, tick)

        total = max(total, tick)
        if name == default_name and has_drums:
            name = "Drums"
        notes.sort(key=lambda item: (item.start, item.end, item.pitch))
        tracks.append(
            Track(
                name=name,
                notes=notes,
                drums=has_drums,
                program=program,
                channel=channel if channel is not None else 0,
            )
        )

    # A file without sounding tracks still has to be a valid score: keep one
    # empty part rather than a part-list nobody references.
    if not any(track.notes for track in tracks):
        tracks = tracks[:1] or [Track(name="Track 1")]

    # A change on the same tick as the file starts is the initial tempo.
    tempo_changes = [item for item in tempo_changes if item[0] > 0]
    # Markers may sit in any track (a conductor track of an import, the first
    # track of a generated file); the export wants one chronological stream.
    markers.sort(key=lambda item: item[0])
    bars = build_bars(total, divisions, signatures, keys)
    return Score(
        divisions=divisions,
        tempo=tempo,
        bars=bars,
        tracks=tracks,
        tempo_changes=tempo_changes,
        markers=markers,
    )
