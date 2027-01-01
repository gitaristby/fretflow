"""GuitarPro 5 export of a stored MIDI file.

TuxGuitar 2.x imports GuitarPro 3/4/5 (`.gp3`, `.gp4`, `.gp5`) and GuitarPro
7/8 (`.gp`), but its MusicXML plugin only exports there, and its MIDI import
drops dotted durations (pitfall 17 of the generator). `.gp5` is the oldest
format TuxGuitar both reads and writes, so the hub writes that one: the reader
there is battle-tested, and the reference export of the same MIDI opens with
the bars the generator wrote.

The notation itself (bars, values, ties) comes from `midi_score`, the string
and fret of every note from `layout` (the same service the layout API serves),
and this module only speaks the GuitarPro model. Writing the binary format is left to `PyGuitarPro` — a second
implementation of a proprietary format would be a source of silent corruption.
"""

from __future__ import annotations

import io
import unicodedata
from collections.abc import Sequence

import guitarpro as gp

from . import fretboard, layout, midi_score
from .generator.core.score import clean_track_name

# Fifths → `KeySignature` of the major key with that many accidentals.
KEYS: dict[int, gp.KeySignature] = {
    -7: gp.KeySignature.CMajorFlat,
    -6: gp.KeySignature.GMajorFlat,
    -5: gp.KeySignature.DMajorFlat,
    -4: gp.KeySignature.AMajorFlat,
    -3: gp.KeySignature.EMajorFlat,
    -2: gp.KeySignature.BMajorFlat,
    -1: gp.KeySignature.FMajor,
    0: gp.KeySignature.CMajor,
    1: gp.KeySignature.GMajor,
    2: gp.KeySignature.DMajor,
    3: gp.KeySignature.AMajor,
    4: gp.KeySignature.EMajor,
    5: gp.KeySignature.BMajor,
    6: gp.KeySignature.FMajorSharp,
    7: gp.KeySignature.CMajorSharp,
}

# GP5 strings are 8-bit, and GuitarPro writes them in a Windows charset.
GP_ENCODING = "cp1252"

# Latin spelling of a Cyrillic title: the hub is Russian and English, and a
# transliterated title reads better than a row of question marks.
CYRILLIC = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "e",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "kh",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "shch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
}
CYRILLIC.update(
    {letter.upper(): value.capitalize() for letter, value in list(CYRILLIC.items())}
)

# A beat of the tablature: absolute ticks, played notes and whether each of
# them only continues an earlier one (a tie).
_Beat = tuple[int, int, list[tuple[int, int, bool]]]


def to_gp5(data: bytes, *, title: str | None = None) -> bytes:
    """Convert MIDI bytes into a GuitarPro 5 file."""
    # Off-grid boundaries (old staccato, DAW imports, swing) are moved onto
    # ticks a value can name before the notation is laid out.
    score = midi_score.snap(midi_score.read(data), tuplets=True)
    song = gp.Song(versionTuple=(5, 0, 0))
    song.title = _text(title or "")
    if score.tempo:
        song.tempo = max(1, round(60_000_000 / score.tempo))
    song.key = _key(score.bars[0].fifths)
    song.measureHeaders = []
    start = gp.Duration.quarterTime
    for index, bar in enumerate(score.bars):
        numerator, denominator = bar.signature
        header = gp.MeasureHeader(
            number=index + 1,
            start=start,
            timeSignature=gp.TimeSignature(numerator, gp.Duration(denominator)),
            keySignature=_key(bar.fifths),
        )
        song.addMeasureHeader(header)
        start += header.length

    song.tracks = []
    for number, raw in enumerate(_sounding(score.tracks), start=1):
        song.tracks.append(_build_track(song, number, raw, score))
    _apply_tempo_changes(song, score)

    buffer = io.BytesIO()
    gp.write(song, buffer, version=(5, 0, 0))
    return buffer.getvalue()


def _sounding(tracks: Sequence[midi_score.Track]) -> list[midi_score.Track]:
    """Tracks with notes: a conductor track of a MIDI file is not an instrument."""
    sounding = [track for track in tracks if track.notes]
    return sounding or tracks[:1]


def _build_track(
    song: gp.Song,
    number: int,
    raw: midi_score.Track,
    score: midi_score.Score,
) -> gp.Track:
    """One MIDI track as a GP5 track: tuning, channel and all measures."""
    track = gp.Track(song, number=number)
    track.name = _text(clean_track_name(raw.name) or f"Track {number}")
    _setup(track, number, raw)
    events = layout.events(raw.notes)
    beats = _timeline(events, layout.place(raw, events), score)
    starts = [bar.start for bar in score.bars]
    markers_by_bar: dict[int, list[tuple[int, str]]] = {}
    if number == 1:
        for tick, raw in score.markers:
            text = _marker_text(raw)
            if text is None:
                continue
            markers_by_bar.setdefault(midi_score.bar_index(tick, starts), []).append(
                (tick, text)
            )
    for index, measure in enumerate(track.measures):
        bar = score.bars[index]
        markers = markers_by_bar.get(index, ())
        placed = _fill(
            measure.voices[0], bar, beats, score, starts, has_markers=bool(markers)
        )
        _attach_markers(placed, markers, bar)
        # The second voice stays empty, as in a TuxGuitar export.
        measure.voices[1].beats.append(
            gp.Beat(
                voice=measure.voices[1],
                duration=gp.Duration(4),
                status=gp.BeatStatus.empty,
            )
        )
    return track


def _setup(track: gp.Track, number: int, raw: midi_score.Track) -> None:
    """Fix the tuning, the channel and the percussion flag of the track.

    The strings table must match what `layout` assumes: the same tuning, and a
    zeroed table for a kit, which the reader expects.
    """
    if raw.drums:
        track.isPercussionTrack = True
        # Percussion has no tuning; the reader expects a zeroed strings table.
        track.strings = [gp.GuitarString(index, 0) for index in range(1, 7)]
        # A drum kit has no General MIDI program of its own.
        track.channel = _midi_channel(midi_score.DRUM_CHANNEL, 0)
        return

    tuning = fretboard.tuning_for([note.pitch for note in raw.notes])
    track.strings = [
        gp.GuitarString(index + 1, value) for index, value in enumerate(tuning)
    ]
    track.channel = _midi_channel(_channel(number), raw.program)


def _midi_channel(channel: int, instrument: int) -> gp.MidiChannel:
    """A track's own MIDI channel, with its General MIDI program.

    The effect channel repeats the main one on purpose. GP5 keeps a song-wide
    table of 16 channels, and PyGuitarPro fills a slot with the first track
    matching it by *either* channel: leaving the default effect channel (1)
    would give the track that sits on channel 1 the program of the first
    track, so a piano accompaniment would come back as a steel guitar.
    """
    return gp.MidiChannel(channel=channel, effectChannel=channel, instrument=instrument)


def _channel(number: int) -> int:
    """MIDI channel of a melodic track, never the percussion one."""
    channel = (number - 1) % 16
    return 15 if channel == midi_score.DRUM_CHANNEL else channel


def _timeline(
    events: Sequence[layout.Event],
    placements: Sequence[Sequence[layout.Placed | None]],
    score: midi_score.Score,
) -> list[_Beat]:
    """Every beat of the track, with ties where a note outlives its attack.

    A GuitarPro beat has one duration for all of its notes, so a chord whose
    notes have different lengths becomes several beats: the ones still ringing
    are repeated as tied notes, exactly how TuxGuitar writes such a chord.
    """
    # A pitch the neck cannot hold has no place to be written; the layout keeps
    # it as `None` for the API, and the tablature simply has no such note.
    spots = [[spot for spot in placed if spot is not None] for placed in placements]
    beats: list[_Beat] = []
    starts = [bar.start for bar in score.bars]
    for start, end, active in layout.active_spans(events):
        notes = [
            (string, value, events[index].start < start)
            for index in active
            for string, value in spots[index]
        ]
        notes = _one_note_per_string(notes)
        first = True
        for piece_start, piece_end in _split_span(start, end, score, starts):
            beats.append(
                (
                    piece_start,
                    piece_end,
                    [
                        (string, value, tied or not first)
                        for string, value, tied in notes
                    ],
                )
            )
            first = False
    return beats


def _one_note_per_string(
    notes: Sequence[tuple[int, int, bool]],
) -> list[tuple[int, int, bool]]:
    """Keep one note per string: GP5 writes a string bitmask per beat.

    Two notes on one string would write two notes against one bit and shift
    every following byte of the file. Placement already avoids the clash; this
    is the last guarantee that a dense chord cannot corrupt the export. An
    attack wins over a tie, because the tie only continues a sound that has
    already been heard.
    """
    chosen: dict[int, tuple[int, int, bool]] = {}
    for note in notes:
        string, _value, tied = note
        current = chosen.get(string)
        if current is None or (current[2] and not tied):
            chosen[string] = note
    return list(chosen.values())


def _split_span(
    start: int, end: int, score: midi_score.Score, starts: list[int]
) -> list[tuple[int, int]]:
    """Split a sounding span, keeping every piece spellable inside its bar.

    The whole span is split first: that is the split the binary export used,
    so files that already build keep their beats. A beat may land just across
    a bar line, though, and its one-tick tail has no value. Only then the span
    is cut at the bar lines before splitting, so both parts stay spellable.
    """
    pieces = midi_score.decompose(start, end, score.divisions, tuplets=True)
    if all(
        midi_score.can_spell(
            piece_end - score.bars[midi_score.bar_index(piece_end, starts)].start,
            score.divisions,
        )
        for _piece_start, piece_end in pieces
    ):
        return pieces
    return midi_score.split_note(
        start, end, score.bars, starts, score.divisions, tuplets=True
    )


def _fill(
    voice: gp.Voice,
    bar: midi_score.Bar,
    beats: Sequence[_Beat],
    score: midi_score.Score,
    starts: list[int],
    *,
    has_markers: bool = False,
) -> list[tuple[int, gp.Beat]]:
    """Lay the beats of the track over one measure, filling the gaps.

    Returns every written beat with its start tick so chord hints can find
    the beat that owns the marker's position. An empty measure is usually a
    single service beat, but one that carries chord markers is split into
    rests: readers do not draw the text of an `empty` beat.
    """
    pieces: list[tuple[int, int, list[tuple[int, int, bool]]]] = []
    for start, end, notes in beats:
        for index, (piece_start, piece_end) in enumerate(
            midi_score.split_note(
                start, end, score.bars, starts, score.divisions, tuplets=True
            )
        ):
            if bar.start <= piece_start < bar.start + bar.length:
                pieces.append(
                    (
                        piece_start,
                        piece_end,
                        [
                            (string, value, tied or index > 0)
                            for string, value, tied in notes
                        ],
                    )
                )

    if not pieces:
        # An empty measure is still written, and its beat must span the whole
        # bar: a shorter rest makes readers repartition the following beats,
        # which shifts every note of a track that starts with silent bars.
        if has_markers:
            middle = bar.start + bar.length // 2
            first, second = middle - bar.start, bar.start + bar.length - middle
            if midi_score.can_spell(first, score.divisions) and midi_score.can_spell(
                second, score.divisions
            ):
                return _rests(voice, bar.start, middle, score) + _rests(
                    voice, middle, bar.start + bar.length, score
                )
            beat = gp.Beat(
                voice=voice,
                duration=_duration(bar.length, score),
                status=gp.BeatStatus.rest,
            )
            voice.beats.append(beat)
            return [(bar.start, beat)]
        beat = gp.Beat(
            voice=voice,
            duration=_duration(bar.length, score),
            status=gp.BeatStatus.empty,
        )
        voice.beats.append(beat)
        return [(bar.start, beat)]

    placed: list[tuple[int, gp.Beat]] = []
    cursor = bar.start
    for piece_start, piece_end, notes in sorted(pieces):
        if piece_end <= cursor:
            continue
        if piece_start > cursor:
            placed.extend(_rests(voice, cursor, piece_start, score))
        beat = _notes_beat(voice, piece_end - piece_start, notes, score)
        placed.append((piece_start, beat))
        cursor = piece_end
    if cursor < bar.start + bar.length:
        placed.extend(_rests(voice, cursor, bar.start + bar.length, score))
    return placed


def _marker_text(raw: str) -> str | None:
    """GP5-safe marker text, or `None` for an empty marker."""
    if not raw or not raw.strip():
        return None
    text = _text(raw)
    return text or None


def _attach_markers(
    placed: Sequence[tuple[int, gp.Beat]],
    markers: Sequence[tuple[int, str]],
    bar: midi_score.Bar,
) -> None:
    """Write chord markers as beat texts, inside the marker's own half-bar.

    A beat is kept as it is (notes and durations must not move), so a marker
    that lands between beats goes to the nearest beat start in its half-bar;
    a whole-bar beat keeps the marker on the beat that covers it. Several
    markers on one beat are joined in chronological order.
    """
    for tick, text in markers:
        middle = bar.start + bar.length // 2
        if tick < middle:
            low, high = bar.start, middle
        else:
            low, high = middle, bar.start + bar.length
        candidates = [(start, beat) for start, beat in placed if low <= start < high]
        if candidates:
            beat = min(candidates, key=lambda item: (abs(item[0] - tick), item[0]))[1]
        else:
            beat = _covering_beat(placed, tick, bar)
        if beat.text is None:
            beat.text = text
        elif beat.text.split()[-1] != text:
            beat.text = f"{beat.text} {text}"


def _covering_beat(
    placed: Sequence[tuple[int, gp.Beat]], tick: int, bar: midi_score.Bar
) -> gp.Beat:
    """The beat whose span contains ``tick``, or the closest start."""
    for index, (start, beat) in enumerate(placed):
        end = (
            placed[index + 1][0] if index + 1 < len(placed) else bar.start + bar.length
        )
        if start <= tick < end:
            return beat
    return min(placed, key=lambda item: (abs(item[0] - tick), item[0]))[1]


def _notes_beat(
    voice: gp.Voice,
    ticks: int,
    notes: Sequence[tuple[int, int, bool]],
    score: midi_score.Score,
) -> gp.Beat:
    beat = gp.Beat(voice=voice, duration=_duration(ticks, score))
    beat.status = gp.BeatStatus.normal
    beat.notes = [
        gp.Note(
            beat=beat,
            string=string,
            value=value,
            type=gp.NoteType.tie if tied else gp.NoteType.normal,
            velocity=gp.Velocities.default,
        )
        for string, value, tied in notes
    ]
    voice.beats.append(beat)
    return beat


def _rests(
    voice: gp.Voice, start: int, end: int, score: midi_score.Score
) -> list[tuple[int, gp.Beat]]:
    placed: list[tuple[int, gp.Beat]] = []
    for piece_start, piece_end in midi_score.decompose(
        start, end, score.divisions, tuplets=True
    ):
        beat = gp.Beat(
            voice=voice,
            duration=_duration(piece_end - piece_start, score),
            status=gp.BeatStatus.rest,
        )
        voice.beats.append(beat)
        placed.append((piece_start, beat))
    return placed


def _duration(ticks: int, score: midi_score.Score) -> gp.Duration:
    value = midi_score.value_at(ticks, score.divisions, tuplets=True)
    if value is None:
        raise ValueError(f"no GuitarPro duration for {ticks} ticks")
    number, dotted, tuplet = midi_score.value_gp(value)
    return gp.Duration(
        value=number,
        isDotted=dotted,
        tuplet=gp.Tuplet(*tuplet) if tuplet else gp.Tuplet(),
    )


def _apply_tempo_changes(song: gp.Song, score: midi_score.Score) -> None:
    """Write a tempo change on the first beat of the bar it falls into.

    GP5 has no tempo in the measure header: the tempo of a bar is a mix table
    change on a beat, and TuxGuitar writes it on every track, so the reader
    sees it whichever track it looks at.
    """
    starts = [bar.start for bar in score.bars]
    previous = song.tempo
    for tick, microseconds in score.tempo_changes:
        bpm = max(1, round(60_000_000 / microseconds))
        if bpm == previous:
            continue
        previous = bpm
        index = midi_score.bar_index(tick, starts)
        for track in song.tracks:
            beats = track.measures[index].voices[0].beats
            if not beats:
                continue
            beats[0].effect = gp.BeatEffect(
                mixTableChange=gp.MixTableChange(
                    tempo=gp.MixTableItem(value=bpm),
                    hideTempo=False,
                )
            )


def _key(fifths: int) -> gp.KeySignature:
    return KEYS[max(-7, min(7, fifths))]


def _text(value: str) -> str:
    """Fit a title into the 8-bit strings of GP5.

    GuitarPro writes its strings in a single-byte charset, so a Cyrillic title
    would raise on encode. Such a title is transliterated instead of losing the
    whole export; ASCII titles and Latin-1 stay as they are.
    """
    try:
        value.encode(GP_ENCODING)
        return value
    except UnicodeEncodeError:
        pass
    transliterated = "".join(CYRILLIC.get(letter, letter) for letter in value)
    ascii_only = (
        unicodedata.normalize("NFKD", transliterated)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    return ascii_only.strip()


__all__ = ["to_gp5"]
