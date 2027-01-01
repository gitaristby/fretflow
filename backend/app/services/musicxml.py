"""MusicXML export of a stored MIDI file.

The hub keeps one file per track, and that file is the only source of truth:
MIDI cannot express dotted durations, so a notation editor that imports it has
to guess them back (TuxGuitar 2.x turns 3/16 into 1/8 — pitfall 17 of the
generator). MusicXML carries the duration and the dot explicitly, so the same
song opens with the right bars.

The conversion is deliberately generic: it reads the bytes the hub already
serves and works for generated and imported tracks alike. The MIDI read itself
lives in ``midi_score`` and is shared with the GuitarPro export; only ``mido``
and the standard library are involved — no notation dependency, no copy of the
generator's internals (package boundaries, see ``docs/architecture.md``).
"""

from __future__ import annotations

from functools import lru_cache
from xml.etree import ElementTree as ET

from . import midi_score
from .generator.core.score import clean_track_name

# Pitch spelling: MIDI carries sounding pitches only, so the letter and the
# accidental are a choice — but not a free one. A file in seven flats spelled by
# a sharp table prints sharps and naturals on almost every note (the reader of
# the score sees the accidentals, not the reason). So the table is built per key
# signature: for every pitch class it keeps the spelling that prints the fewest
# accidentals against the key.
_LETTERS = ("C", "D", "E", "F", "G", "A", "B")
_NATURAL_PITCH = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SHARP_ORDER = "FCGDAEB"  # the order the accidentals are added in
_FLAT_ORDER = "BEADGCF"
_ALTER_RANGE = range(-2, 3)  # doubles are a last resort, never a preference

# The top staff of a grand staff takes middle C and everything above it.
_GRAND_SPLIT = 60
# GM programs 1-8: the piano family. A piano part spans both staves, a guitar
# melody sits on one, so the program — not the register — decides.
_PIANO_PROGRAMS = range(0, 8)


@lru_cache(maxsize=64)
def _spellings(fifths: int) -> tuple[tuple[str, int], ...]:
    """Pitch class → (step, alter) with the fewest accidentals in `fifths`."""
    key_alters = dict.fromkeys(_LETTERS, 0)
    step = 1 if fifths > 0 else -1
    for letter in (_SHARP_ORDER if fifths > 0 else _FLAT_ORDER)[: abs(fifths)]:
        key_alters[letter] = step

    sharps = fifths >= 0
    table: list[tuple[str, int]] = []
    for pitch_class in range(12):
        best: tuple[tuple[int, int, int, int], str, int] | None = None
        for order, letter in enumerate(_LETTERS):
            for alter in _ALTER_RANGE:
                if (_NATURAL_PITCH[letter] + alter) % 12 != pitch_class:
                    continue
                # What the renderer prints: the difference with the key.
                signs = abs(alter - key_alters[letter])
                # A tied choice follows the key: sharps in sharp keys, flats in
                # flat ones, and naturals before either.
                direction = 0 if alter == 0 else int((alter > 0) != sharps)
                cost = (signs, abs(alter), direction, order)
                if best is None or cost < best[0]:
                    best = (cost, letter, alter)
        if best is not None:
            table.append((best[1], best[2]))
    return tuple(table)


_DRUM_NAMES: dict[int, str] = {
    35: "Acoustic Bass Drum",
    36: "Bass Drum 1",
    37: "Side Stick",
    38: "Acoustic Snare",
    39: "Hand Clap",
    40: "Electric Snare",
    41: "Low Floor Tom",
    42: "Closed Hi-Hat",
    43: "High Floor Tom",
    44: "Pedal Hi-Hat",
    45: "Low Tom",
    46: "Open Hi-Hat",
    47: "Low-Mid Tom",
    48: "Hi-Mid Tom",
    49: "Crash Cymbal 1",
    50: "High Tom",
    51: "Ride Cymbal 1",
    52: "Chinese Cymbal",
    53: "Ride Bell",
    54: "Tambourine",
    55: "Splash Cymbal",
    56: "Cowbell",
    57: "Crash Cymbal 2",
    58: "Vibraslap",
    59: "Ride Cymbal 2",
    60: "Hi Bongo",
    61: "Low Bongo",
    62: "Mute Hi Conga",
    63: "Open Hi Conga",
    64: "Low Conga",
    65: "High Timbale",
    66: "Low Timbale",
    67: "High Agogo",
    68: "Low Agogo",
    69: "Cabasa",
    70: "Maracas",
    71: "Short Whistle",
    72: "Long Whistle",
    73: "Short Guiro",
    74: "Long Guiro",
    75: "Claves",
    76: "Hi Wood Block",
    77: "Low Wood Block",
    78: "Mute Cuica",
    79: "Open Cuica",
    80: "Mute Triangle",
    81: "Open Triangle",
}

# GM percussion → where the hit sits on the percussion staff: (step, octave,
# notehead). Positions follow the drum key every method book prints: bass drum
# on the bottom space, snare on the third space, hats and cymbals above the
# staff with an `x` head, toms climbing between the snare and the top. Schools
# differ in the exact tom lines (two toms or three, floor toms high or low), so
# these are the pitch-ordered ones; the sound itself is named by
# `<midi-unpitched>` in the score-part, which is what an editor imports.
_DRUM_LAYOUT: dict[int, tuple[str, int, str | None]] = {
    35: ("F", 4, None),  # acoustic bass drum
    36: ("F", 4, None),  # bass drum 1
    37: ("C", 5, "x"),  # side stick
    38: ("C", 5, None),  # acoustic snare
    39: ("C", 5, "x"),  # hand clap
    40: ("C", 5, None),  # electric snare
    41: ("E", 4, None),  # low floor tom
    42: ("G", 5, "x"),  # closed hi-hat
    43: ("G", 4, None),  # high floor tom
    44: ("D", 4, "x"),  # pedal hi-hat
    45: ("A", 4, None),  # low tom
    46: ("G", 5, "circle-x"),  # open hi-hat
    47: ("B", 4, None),  # low-mid tom
    48: ("D", 5, None),  # hi-mid tom
    49: ("A", 5, "x"),  # crash cymbal 1
    50: ("E", 5, None),  # high tom
    51: ("F", 5, "x"),  # ride cymbal 1
    52: ("B", 5, "x"),  # chinese cymbal
    53: ("F", 5, "diamond"),  # ride bell
    54: ("B", 5, "diamond"),  # tambourine
    55: ("A", 5, "x"),  # splash cymbal
    56: ("B", 4, "triangle"),  # cowbell
    57: ("A", 5, "x"),  # crash cymbal 2
    59: ("F", 5, "x"),  # ride cymbal 2
    81: ("B", 5, "triangle"),  # open triangle
}
_DRUM_DEFAULT = ("C", 5, None)  # anything unlisted keeps the old middle position

_MUSICXML_DOCTYPE = (
    '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
    '"http://www.musicxml.org/dtds/partwise.dtd">'
)
_Note = midi_score.Note
_Track = midi_score.Track
_Bar = midi_score.Bar
_Score = midi_score.Score


def to_musicxml(data: bytes, *, title: str | None = None) -> bytes:
    """Convert MIDI bytes into an uncompressed MusicXML 4.0 document."""
    score = midi_score.read(data)
    root = ET.Element("score-partwise", {"version": "4.0"})
    if title:
        work = ET.SubElement(root, "work")
        ET.SubElement(work, "work-title").text = title
    identification = ET.SubElement(root, "identification")
    encoding = ET.SubElement(identification, "encoding")
    ET.SubElement(encoding, "software").text = "FretFlow"

    part_list = ET.SubElement(root, "part-list")
    for number, track in enumerate(score.tracks, start=1):
        _append_score_part(part_list, f"P{number}", track)

    for number, track in enumerate(score.tracks, start=1):
        part = ET.SubElement(root, "part", {"id": f"P{number}"})
        _append_part(part, track, score, tempo=number == 1)

    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode")
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n{_MUSICXML_DOCTYPE}\n{body}\n'
    ).encode("utf-8")


def _append_score_part(parent: ET.Element, part_id: str, track: _Track) -> None:
    score_part = ET.SubElement(parent, "score-part", {"id": part_id})
    name = clean_track_name(track.name)
    ET.SubElement(score_part, "part-name").text = name
    drum_notes = [note for note in track.notes if note.drums]
    if not drum_notes:
        _append_melodic_instrument(score_part, part_id, track)
        return
    for pitch in sorted({note.pitch for note in drum_notes}):
        instrument_id = f"{part_id}-I{pitch}"
        instrument = ET.SubElement(
            score_part, "score-instrument", {"id": instrument_id}
        )
        ET.SubElement(instrument, "instrument-name").text = _DRUM_NAMES.get(
            pitch, f"Percussion {pitch}"
        )
        midi = ET.SubElement(score_part, "midi-instrument", {"id": instrument_id})
        ET.SubElement(midi, "midi-channel").text = "10"
        ET.SubElement(midi, "midi-unpitched").text = str(pitch + 1)


def _append_melodic_instrument(
    score_part: ET.Element, part_id: str, track: _Track
) -> None:
    """Name and General MIDI program of a melodic part.

    MusicXML numbers channels and programs from 1, while MIDI (and the stored
    file) starts at 0, so both are shifted by one here.
    """
    instrument_id = f"{part_id}-I1"
    instrument = ET.SubElement(score_part, "score-instrument", {"id": instrument_id})
    ET.SubElement(instrument, "instrument-name").text = clean_track_name(track.name)
    midi = ET.SubElement(score_part, "midi-instrument", {"id": instrument_id})
    ET.SubElement(midi, "midi-channel").text = str(track.channel + 1)
    ET.SubElement(midi, "midi-program").text = str(track.program + 1)


def _append_part(
    part: ET.Element,
    track: _Track,
    score: _Score,
    *,
    tempo: bool,
) -> None:
    part_id = part.get("id", "P1")
    staves = 2 if _is_grand_staff(track) else 1
    lines = _lines(track.notes, score, staves, part_id=part_id)

    for index, bar in enumerate(score.bars):
        measure = ET.SubElement(part, "measure", {"number": str(index + 1)})
        previous = score.bars[index - 1] if index > 0 else None
        _append_attributes(measure, bar, previous, score, track.drums, staves)
        if tempo and index == 0 and score.tempo:
            _append_tempo(measure, score.tempo)

        # One line after another: a backup to the start of the bar between them
        # rewinds the cursor, which is how voices and staves share a measure.
        # A line that is silent for the whole bar is left out: a full-bar rest
        # for a voice nobody plays only makes the score harder to read.
        sounding = [bars for bars in lines if _has_notes(bars.get(index, []))]
        written = sounding or lines[:1]
        for position, bars in enumerate(written):
            for element in bars.get(index, []):
                measure.append(element)
            if position < len(written) - 1:
                backup = ET.SubElement(measure, "backup")
                ET.SubElement(backup, "duration").text = str(bar.length)


def _has_notes(elements: list[ET.Element]) -> bool:
    """True when the line plays in this bar, not just fills it with rests."""
    return any(element.find("rest") is None for element in elements)


def _is_grand_staff(track: _Track) -> bool:
    """A piano part belongs on two staves; a guitar melody on one."""
    if track.drums or track.program not in _PIANO_PROGRAMS:
        return False
    low = sum(1 for note in track.notes if note.pitch < _GRAND_SPLIT)
    return 0 < low < len(track.notes)


def _lines(
    notes: list[_Note],
    score: _Score,
    staves: int,
    *,
    part_id: str,
) -> list[dict[int, list[ET.Element]]]:
    """Every voice of the part, top staff first.

    Voices are numbered the way notation editors expect them: 1-4 on the top
    staff, 5-8 on the bottom one, so a reader of the XML does not have to guess
    which staff a voice belongs to.
    """
    lines: list[dict[int, list[ET.Element]]] = []
    for staff, staff_notes in _staff_groups(notes, staves):
        voice_number = 1 + (staff - 1) * 4
        for voice_notes in midi_score.assign_voices(staff_notes):
            lines.append(
                _render_voice(
                    voice_notes,
                    score,
                    voice_number,
                    part_id=part_id,
                    staff=staff if staves > 1 else None,
                )
            )
            voice_number += 1
    if not lines:
        lines.append(
            {
                index: _rest_elements(bar.start, bar.start + bar.length, 1, score)
                for index, bar in enumerate(score.bars)
            }
        )
    return lines


def _staff_groups(notes: list[_Note], staves: int) -> list[tuple[int, list[_Note]]]:
    """Notes per staff, split at middle C when the part has two of them."""
    if staves == 1:
        return [(1, list(notes))]
    low = [note for note in notes if note.pitch < _GRAND_SPLIT]
    high = [note for note in notes if note.pitch >= _GRAND_SPLIT]
    return [(1, high), (2, low)]


def _append_attributes(
    measure: ET.Element,
    bar: _Bar,
    previous: _Bar | None,
    score: _Score,
    drums: bool,
    staves: int,
) -> None:
    if previous is not None and (
        previous.signature == bar.signature and previous.fifths == bar.fifths
    ):
        return
    attributes = ET.SubElement(measure, "attributes")
    if previous is None:
        ET.SubElement(attributes, "divisions").text = str(score.divisions)
    ET.SubElement(attributes, "key").append(_fifths(bar.fifths))
    time = ET.SubElement(attributes, "time")
    ET.SubElement(time, "beats").text = str(bar.signature[0])
    ET.SubElement(time, "beat-type").text = str(bar.signature[1])
    if previous is not None:
        return
    if staves > 1:
        ET.SubElement(attributes, "staves").text = str(staves)
    if drums:
        _append_clef(attributes, "percussion", 2, None)
    elif staves > 1:
        _append_clef(attributes, "G", 2, 1)
        _append_clef(attributes, "F", 4, 2)
    else:
        _append_clef(attributes, "G", 2, None)


def _append_clef(
    attributes: ET.Element, sign: str, line: int, number: int | None
) -> None:
    """One clef; numbered when the part has more than one staff."""
    clef = ET.SubElement(
        attributes, "clef", {} if number is None else {"number": str(number)}
    )
    ET.SubElement(clef, "sign").text = sign
    ET.SubElement(clef, "line").text = str(line)


def _fifths(value: int) -> ET.Element:
    element = ET.Element("fifths")
    element.text = str(value)
    return element


def _append_tempo(measure: ET.Element, tempo: int) -> None:
    bpm = _number(60_000_000 / tempo)
    direction = ET.SubElement(measure, "direction", {"placement": "above"})
    direction_type = ET.SubElement(direction, "direction-type")
    metronome = ET.SubElement(direction_type, "metronome")
    ET.SubElement(metronome, "beat-unit").text = "quarter"
    ET.SubElement(metronome, "per-minute").text = bpm
    ET.SubElement(direction, "sound", {"tempo": bpm})


def _number(value: float) -> str:
    """Integers without a decimal part, fractions with a short one."""
    rounded = round(value, 3)
    if rounded == int(rounded):
        return str(int(rounded))
    return str(rounded)


def _render_voice(
    notes: list[_Note],
    score: _Score,
    voice_number: int,
    *,
    part_id: str,
    staff: int | None = None,
) -> dict[int, list[ET.Element]]:
    """One monophonic line, distributed across measures."""
    bars = score.bars
    starts = [bar.start for bar in bars]
    short_note = score.divisions / 8
    gap_after_short = score.divisions / 4

    per_bar: dict[int, list[tuple[int, int, ET.Element]]] = {}
    for position, note in enumerate(notes):
        following = notes[position + 1] if position + 1 < len(notes) else None
        staccato = (
            following is not None
            and note.end - note.start == short_note
            and following.start - note.end == gap_after_short
        )

        pieces = midi_score.split_note(
            note.start, note.end, bars, starts, score.divisions
        )
        last = len(pieces) - 1
        for index, (start, end) in enumerate(pieces):
            bar = midi_score.bar_index(start, starts)
            element = _note_element(
                start,
                end,
                note,
                voice=voice_number,
                tie_start=index < last,
                tie_stop=index > 0,
                drums=note.drums,
                part_id=part_id,
                staccato=staccato and index == last,
                fifths=bars[bar].fifths,
                staff=staff,
                score=score,
            )
            per_bar.setdefault(bar, []).append((start, end, element))

    result: dict[int, list[ET.Element]] = {}
    for index, bar in enumerate(bars):
        elements: list[ET.Element] = []
        cursor = bar.start
        for start, end, element in sorted(
            per_bar.get(index, []), key=lambda item: (item[0], item[1])
        ):
            if start > cursor:
                elements.extend(
                    _rest_elements(cursor, start, voice_number, score, staff=staff)
                )
            elements.append(element)
            cursor = max(cursor, end)
        if cursor < bar.start + bar.length:
            elements.extend(
                _rest_elements(
                    cursor,
                    bar.start + bar.length,
                    voice_number,
                    score,
                    staff=staff,
                )
            )
        result[index] = elements
    return result


def _value_name(ticks: int, score: _Score) -> tuple[str, int] | None:
    """`<type>` name and dot count of a span, or `None` off the value grid.

    Only binary values: this export is built with `snap(tuplets=False)`, so a
    3:2 value never reaches here (tuplets in MusicXML are a separate decision).
    """
    value = midi_score.value_at(ticks, score.divisions)
    if value is None:
        return None
    return midi_score.value_name(value), value.dots


def _note_element(
    start: int,
    end: int,
    note: _Note,
    *,
    voice: int,
    tie_start: bool,
    tie_stop: bool,
    drums: bool,
    part_id: str,
    staccato: bool,
    fifths: int,
    staff: int | None,
    score: _Score,
) -> ET.Element:
    element = ET.Element("note")
    notehead: str | None = None
    if drums:
        step, octave, notehead = _DRUM_LAYOUT.get(note.pitch, _DRUM_DEFAULT)
        unpitched = ET.SubElement(element, "unpitched")
        ET.SubElement(unpitched, "display-step").text = step
        ET.SubElement(unpitched, "display-octave").text = str(octave)
    else:
        pitch = ET.SubElement(element, "pitch")
        step, alter = _spelling(note.pitch, fifths)
        ET.SubElement(pitch, "step").text = step
        if alter:
            ET.SubElement(pitch, "alter").text = str(alter)
        ET.SubElement(pitch, "octave").text = str(note.pitch // 12 - 1)

    duration = end - start
    ET.SubElement(element, "duration").text = str(duration)
    if tie_stop:
        ET.SubElement(element, "tie", {"type": "stop"})
    if tie_start:
        ET.SubElement(element, "tie", {"type": "start"})
    if drums:
        ET.SubElement(element, "instrument", {"id": f"{part_id}-I{note.pitch}"})

    ET.SubElement(element, "voice").text = str(voice)
    value = _value_name(duration, score)
    if value is not None:
        name, dots = value
        ET.SubElement(element, "type").text = name
        for _ in range(dots):
            ET.SubElement(element, "dot")
    if notehead is not None:
        ET.SubElement(element, "notehead").text = notehead
    if staff is not None:
        ET.SubElement(element, "staff").text = str(staff)

    if tie_start or tie_stop or staccato:
        notations = ET.SubElement(element, "notations")
        if tie_stop:
            ET.SubElement(notations, "tied", {"type": "stop"})
        if tie_start:
            ET.SubElement(notations, "tied", {"type": "start"})
        if staccato:
            articulations = ET.SubElement(notations, "articulations")
            ET.SubElement(articulations, "staccato")

    ET.SubElement(
        element,
        "sound",
        {"dynamics": _number(round(note.velocity * 100 / 127))},
    )
    return element


def _spelling(pitch: int, fifths: int = 0) -> tuple[str, int]:
    return _spellings(fifths)[pitch % 12]


def _rest_elements(
    start: int,
    end: int,
    voice: int,
    score: _Score,
    *,
    staff: int | None = None,
) -> list[ET.Element]:
    elements: list[ET.Element] = []
    for piece_start, piece_end in midi_score.decompose(start, end, score.divisions):
        element = ET.Element("note")
        ET.SubElement(element, "rest")
        ET.SubElement(element, "duration").text = str(piece_end - piece_start)
        ET.SubElement(element, "voice").text = str(voice)
        value = _value_name(piece_end - piece_start, score)
        if value is not None:
            name, dots = value
            ET.SubElement(element, "type").text = name
            for _ in range(dots):
                ET.SubElement(element, "dot")
        if staff is not None:
            ET.SubElement(element, "staff").text = str(staff)
        elements.append(element)
    return elements
