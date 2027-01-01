"""GP5 export: tuning, ties, dots, drums, tempo changes and the download route.

The format is binary and PyGuitarPro reads it back, so every check here goes
through a real file: the exporter writes bytes, the reader parses them, and the
test looks at the score the way TuxGuitar would.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from fractions import Fraction

import guitarpro
import mido
import pytest

from app.services import fretboard, midi_score
from app.services import guitarpro as exporter
from app.services.generator.core.score import clean_track_name

from .conftest import DATA_DIR, new_client
from .test_musicxml import TICKS, _generate, _midi


def _song(data: bytes, *, title: str | None = None) -> guitarpro.Song:
    return guitarpro.parse(io.BytesIO(exporter.to_gp5(data, title=title)))


def _notes(song: guitarpro.Song, track_index: int = 0) -> list[guitarpro.Note]:
    track = song.tracks[track_index]
    return [
        note
        for measure in track.measures
        for voice in measure.voices[:1]
        for beat in voice.beats
        for note in beat.notes
    ]


def _pitches(song: guitarpro.Song, track_index: int = 0) -> list[tuple[int, int, int]]:
    """`(string, fret)` of every note with the pitch it actually sounds."""
    track = song.tracks[track_index]
    tuning = [string.value for string in track.strings]
    return [
        (note.string, note.value, tuning[note.string - 1] + note.value)
        for note in _notes(song, track_index)
    ]


def _attacks(song: guitarpro.Song, track_index: int = 0) -> list[tuple[int, int, int]]:
    """`(string, fret, pitch)` of every attack: a tie continuation is not one.

    A note that outlives its beat is written as a chain of tied beats, so
    `_pitches` repeats it once per fragment. The layout is pinned per attack.
    """
    track = song.tracks[track_index]
    tuning = [string.value for string in track.strings]
    return [
        (note.string, note.value, tuning[note.string - 1] + note.value)
        for measure in track.measures
        for voice in measure.voices[:1]
        for beat in voice.beats
        for note in beat.notes
        if note.type == guitarpro.NoteType.normal
    ]


def test_dotted_value_keeps_its_dot() -> None:
    """A 3/16 note is written as a dotted eighth, not as a tie chain."""
    song = _song(_midi([(0, 360, 69, 100)]))
    beat = song.tracks[0].measures[0].voices[0].beats[0]
    assert beat.duration.value == 8
    assert beat.duration.isDotted is True
    assert beat.duration.time == 720


def test_pitches_land_on_the_standard_tuning() -> None:
    """The same sounding pitches come back, on the string a guitarist expects."""
    song = _song(_midi([(0, 480, 64, 100)]))
    assert _pitches(song)[0][:2] == (1, 0)  # E4 is the open high E
    assert _pitches(song)[0][2] == 64

    song = _song(_midi([(0, 480, 44, 100)]))
    assert _pitches(song)[0][:2] == (6, 4)  # G#2 is the fourth fret of the low E


def test_low_note_gets_the_seventh_string() -> None:
    """A note below the low E is played on a low B string, not moved an octave."""
    song = _song(_midi([(0, 480, 38, 100)]))
    track = song.tracks[0]
    assert len(track.strings) == 7
    assert track.strings[-1].value == 35
    string, fret, pitch = _pitches(song)[0]
    assert (string, fret) == (7, 3)
    assert pitch == 38


def test_notes_starting_together_share_a_beat() -> None:
    song = _song(_midi([(0, 480, 64, 100), (0, 480, 59, 100)]))
    beats = [beat for beat in song.tracks[0].measures[0].voices[0].beats if beat.notes]
    assert len(beats) == 1
    assert len({note.string for note in beats[0].notes}) == 2


def test_note_that_outlives_the_chord_is_tied() -> None:
    """A chord has one duration in GP5, so the longer note continues as a tie."""
    song = _song(_midi([(0, 960, 60, 100), (0, 480, 64, 100)]))
    notes = _notes(song)
    assert any(note.type == guitarpro.NoteType.tie for note in notes)
    lengths = [
        beat.duration.time for beat in song.tracks[0].measures[0].voices[0].beats
    ]
    assert sum(lengths) == 3840


def test_drums_become_a_percussion_track() -> None:
    data = _midi(
        [(0, 120, 42, 100), (120, 120, 38, 100), (240, 120, 36, 100)],
        channel=9,
        name="Drums",
    )
    song = _song(data)
    track = song.tracks[0]
    assert track.isPercussionTrack is True
    assert track.channel.channel == 9
    assert [string.value for string in track.strings] == [0] * 6
    # A percussion note keeps its General MIDI pitch in `value`.
    assert {note.value for note in _notes(song)} == {42, 38, 36}


def _duet_midi() -> bytes:
    """A guitar line and a piano accompaniment, each with its own program."""
    midi = mido.MidiFile(type=1, ticks_per_beat=TICKS)
    for name, program, channel in (("Guitar", 25, 0), ("Piano", 0, 1)):
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name=name, time=0))
        track.append(
            mido.Message("program_change", program=program, channel=channel, time=0)
        )
        track.append(
            mido.Message("note_on", note=64, velocity=90, channel=channel, time=0)
        )
        track.append(
            mido.Message("note_off", note=64, velocity=0, channel=channel, time=TICKS)
        )
        track.append(mido.MetaMessage("end_of_track", time=0))
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def test_piano_track_keeps_its_own_instrument() -> None:
    """An accompaniment stays a piano instead of turning into a guitar.

    GP5 stores MIDI channels for the whole song, and PyGuitarPro fills a slot
    with the first track matching it by channel *or effect channel*: a shared
    effect channel would give the piano track the guitar's program.
    """
    song = _song(_duet_midi())
    assert len(song.tracks) == 2
    assert [track.name for track in song.tracks] == ["Guitar", "Piano"]
    guitar, piano = song.tracks
    assert guitar.channel.instrument == 25
    assert piano.channel.instrument == 0
    assert piano.isPercussionTrack is False
    assert piano.channel.channel != guitar.channel.channel
    # Every track owns its effect channel too, so no slot is ambiguous.
    assert piano.channel.effectChannel == piano.channel.channel
    assert guitar.channel.effectChannel == guitar.channel.channel


def _tempo_change_midi() -> bytes:
    """Four bars of 4/4 with the tempo going up at the third bar line."""
    midi = mido.MidiFile(type=1, ticks_per_beat=TICKS)
    meta = mido.MidiTrack()
    midi.tracks.append(meta)
    meta.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(90), time=0))
    meta.append(
        mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(140), time=2 * 4 * TICKS)
    )
    meta.append(mido.MetaMessage("end_of_track", time=0))
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name="Lead", time=0))
    for _bar in range(4):
        # Every bar starts where the previous note was released.
        track.append(mido.Message("note_on", note=64, velocity=90, time=0))
        track.append(mido.Message("note_off", note=64, velocity=0, time=4 * TICKS))
    track.append(mido.MetaMessage("end_of_track", time=0))
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def test_seven_flats_reach_every_bar() -> None:
    """A minor key is written as its accidentals: GP5 has no other way."""
    song = _song(_midi([(0, TICKS, 68, 100), (TICKS, TICKS, 75, 100)], key="Abm"))
    assert song.key == guitarpro.KeySignature.CMajorFlat
    assert [header.keySignature for header in song.measureHeaders] == [
        guitarpro.KeySignature.CMajorFlat
    ] * len(song.measureHeaders)


def test_tempo_change_lands_on_its_bar() -> None:
    song = _song(_tempo_change_midi())
    assert song.tempo == 90
    assert len(song.measureHeaders) == 4
    # A conductor track is not an instrument: one MIDI track, one GP5 track.
    assert len(song.tracks) == 1
    change = song.tracks[0].measures[2].voices[0].beats[0].effect.mixTableChange
    assert change is not None
    assert change.tempo is not None
    assert change.tempo.value == 140
    first = song.tracks[0].measures[0].voices[0].beats[0].effect.mixTableChange
    assert first is None or first.tempo is None


def test_title_is_transliterated_into_the_eight_bit_string() -> None:
    song = _song(_midi([(0, TICKS, 69, 100)]), title="Тест")
    assert song.title == "Test"


def _sounded(measure: guitarpro.Measure) -> list[guitarpro.Beat]:
    return [beat for beat in measure.voices[0].beats if beat.notes]


def _full_bars(song: guitarpro.Song, track_index: int = 0) -> int:
    """Check every bar against its header, return how many carry notes."""
    filled = 0
    for index, measure in enumerate(song.tracks[track_index].measures):
        beats = measure.voices[0].beats
        total = sum(beat.duration.time for beat in beats)
        length = song.measureHeaders[index].length
        assert total <= length
        if any(beat.notes for beat in beats):
            assert total == length
            filled += 1
    return filled


def test_tuplet_family_is_spelled_with_tuplets() -> None:
    """A span off the binary grid is one value of the 3:2 family."""
    for ticks, quarters in (
        (20, Fraction(1, 24)),
        (40, Fraction(1, 12)),
        (80, Fraction(1, 6)),
        (160, Fraction(1, 3)),
        (320, Fraction(2, 3)),
    ):
        assert midi_score.decompose(0, ticks, TICKS, tuplets=True) == [(0, ticks)]
        value = midi_score.value_at(ticks, TICKS, tuplets=True)
        assert value == midi_score.Value(quarters, 0, (3, 2))


def test_non_integral_value_does_not_round_onto_the_grid() -> None:
    """A dotted 64th is 4.5 ticks at 48, so no standard value names 4 ticks."""
    assert midi_score.value_ticks(4, 48) == 3
    assert midi_score.value_at(4, 48) is None


def test_tuplets_keep_the_binary_split_where_it_fitted() -> None:
    """The mixed split is the old one whenever the old one was complete."""
    for span in (30, 60, 90, 120, 180, 240, 360, 480, 720, 960, 1440, 1920):
        assert midi_score.decompose(0, span, TICKS, tuplets=True) == (
            midi_score.decompose(0, span, TICKS)
        )


def test_triplet_note_becomes_a_tuplet_beat() -> None:
    for ticks in (80, 160):
        song = _song(_midi([(0, ticks, 69, 100)]))
        sounded = _sounded(song.tracks[0].measures[0])
        assert len(sounded) == 1
        duration = sounded[0].duration
        assert duration.tuplet.enters == 3
        assert duration.tuplet.times == 2
        # GP5 counts 960 units per quarter, the file has 480 per quarter.
        assert duration.time == ticks * 2
        _full_bars(song)


def test_mixed_bar_sums_to_the_measure_length() -> None:
    data = _midi([(0, 80, 69, 100), (80, 240, 64, 100), (320, 160, 67, 100)])
    song = _song(data)
    measure = song.tracks[0].measures[0]
    assert any(beat.duration.tuplet.enters == 3 for beat in _sounded(measure))
    assert any(beat.duration.tuplet.enters == 1 for beat in _sounded(measure))
    assert _full_bars(song) == 1


def test_off_grid_staccato_is_snapped() -> None:
    """86-tick staccato of the old generator (a 16th minus 34) has no value."""
    data = _midi(
        [
            (start, 86, pitch, 100)
            for start, pitch in ((0, 69), (120, 64), (240, 67), (360, 62))
        ]
    )
    song = _song(data)
    assert {pitch for _string, _fret, pitch in _pitches(song)} == {62, 64, 67, 69}
    assert _full_bars(song) == 1


def test_swing_drums_keep_their_tuplets() -> None:
    """Drum hits on the triplet 16th grid stay triplets, not even 16ths."""
    data = _midi(
        [(0, 160, 42, 100), (160, 160, 38, 100), (320, 160, 36, 100)],
        channel=9,
        name="Drums",
    )
    song = _song(data)
    sounded = _sounded(song.tracks[0].measures[0])
    assert [beat.duration.tuplet.enters for beat in sounded] == [3, 3, 3]
    assert _full_bars(song) == 1


def test_ringing_string_moves_the_note_by_an_octave() -> None:
    """E2 only fits the low E; with that string ringing the note moves up."""
    assert fretboard.layout([40], fretboard.STANDARD_TUNING, {6}) == [(4, 2)]


def test_layout_sequence_keeps_the_hand_still() -> None:
    """F4 near frets 4-6 stays on the B string instead of dropping to fret 1."""
    groups = [[73], [70], [68], [70], [65], [63], [65]]
    assert fretboard.layout_sequence(groups) == [
        [(1, 9)],
        [(1, 6)],
        [(1, 4)],
        [(1, 6)],
        [(2, 6)],
        [(2, 4)],
        [(2, 6)],
    ]


def test_high_passage_does_not_pull_the_next_bar_up() -> None:
    """The line is solved whole: a high ending does not drag the next bar up."""
    data = _midi(
        [
            (0, 120, 75, 100),
            (120, 120, 75, 100),
            (240, 120, 75, 100),
            (480, 120, 73, 100),
            (960, 120, 70, 100),
            (1080, 120, 68, 100),
            (1200, 120, 70, 100),
            (1320, 120, 65, 100),
            (1680, 120, 63, 100),
            (1920, 120, 65, 100),
        ]
    )
    positions = [
        (string, fret) for string, fret, pitch in _pitches(_song(data)) if pitch == 65
    ]
    assert positions == [(2, 6), (2, 6)]


def test_gp_download_of_off_grid_midi(authed_client) -> None:
    """A stored import with 2- and 15-tick notes downloads instead of 500."""
    track = _generate(authed_client)
    (DATA_DIR / "midi" / f"{track['id']}.mid").write_bytes(
        _midi([(0, 2, 69, 100), (2, 15, 64, 100)])
    )
    response = authed_client.get(f"/api/tracks/{track['id']}/gp")
    assert response.status_code == 200
    song = guitarpro.parse(io.BytesIO(response.content))
    assert {pitch for _string, _fret, pitch in _pitches(song)} == {64, 69}


def test_gp_download(authed_client) -> None:
    track = _generate(authed_client)
    assert track["gp_url"] == f"/api/tracks/{track['id']}/gp"

    response = authed_client.get(f"/api/tracks/{track['id']}/gp")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/x-guitar-pro"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith('.gp5"')

    song = guitarpro.parse(io.BytesIO(response.content))
    assert song.title == track["title"]
    # The stored MIDI already carries the track's own tempo.
    assert song.tempo == round(track["bpm"])
    assert len(song.tracks) >= 1
    # The export is notated: measures with notes, not just bytes.
    assert any(_notes(song))


def test_gp_is_public(authed_client) -> None:
    track = _generate(authed_client)
    guest = new_client()
    response = guest.get(f"/api/tracks/{track['id']}/gp")
    assert response.status_code == 200


def test_gp_missing_file_is_404(authed_client) -> None:
    track = _generate(authed_client)
    (DATA_DIR / "midi" / f"{track['id']}.mid").unlink()

    response = authed_client.get(f"/api/tracks/{track['id']}/gp")
    assert response.status_code == 404
    assert response.json()["code"] == "midi_not_found"


# The real library lives outside git (`data/` is ignored), and the `data/` reset
# of `0001_initial` removed the three files this check was pinned to. The shapes
# that broke the export are built here instead — a generated three-part song, an
# import with overlaps and an import with drums — so the guard runs in CI. The
# pins are semantic (string, fret and sounding pitch per note), not a hash of
# the `.gp5`: PyGuitarPro's serialization is not ours to pin, and its next
# release would turn a hash red while the tablature stayed the same.


def _part(
    name: str,
    channel: int,
    program: int | None,
    notes: Sequence[tuple[int, int, int, int]],
) -> mido.MidiTrack:
    """One MIDI track from ``(start, duration, pitch, velocity)`` notes."""
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("track_name", name=name, time=0))
    if program is not None:
        track.append(
            mido.Message("program_change", channel=channel, program=program, time=0)
        )
    # Releases of earlier notes come before the attacks of a tick, releases of
    # zero-length notes after them, so a repeated pitch keeps its own pair.
    events: list[tuple[int, int, int, int, int]] = []
    for start, duration, pitch, velocity in notes:
        events.append((start, 1, 1, pitch, velocity))
        events.append((start + duration, 0 if duration > 0 else 2, 0, pitch, 0))
    events.sort()
    tick = 0
    for at, _phase, kind, pitch, velocity in events:
        track.append(
            mido.Message(
                "note_on" if kind else "note_off",
                channel=channel,
                note=pitch,
                velocity=velocity,
                time=at - tick,
            )
        )
        tick = at
    return track


def _song_file(*parts: mido.MidiTrack, tempo: int = 500_000) -> bytes:
    """A format 1 file with a conductor track and the given parts."""
    midi = mido.MidiFile(type=1, ticks_per_beat=TICKS)
    conductor = mido.MidiTrack()
    conductor.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    conductor.append(
        mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0)
    )
    midi.tracks.append(conductor)
    midi.tracks.extend(parts)
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


# A generated song: melody, bass and drums, with a chord in the second bar.
GENERATED_SONG = _song_file(
    _part(
        "Melody",
        0,
        25,
        [
            (0, TICKS, 69, 100),
            (TICKS, TICKS, 72, 100),
            (2 * TICKS, TICKS, 76, 100),
            (3 * TICKS, TICKS, 74, 100),
            (4 * TICKS, TICKS, 64, 100),
            (4 * TICKS, TICKS, 69, 100),
            (5 * TICKS, TICKS, 71, 100),
            (6 * TICKS, 2 * TICKS, 67, 100),
        ],
    ),
    _part(
        "Bass",
        1,
        33,
        [
            (0, 2 * TICKS, 45, 100),
            (2 * TICKS, 2 * TICKS, 43, 100),
            (4 * TICKS, 2 * TICKS, 41, 100),
            (6 * TICKS, 2 * TICKS, 40, 100),
        ],
    ),
    _part(
        "Drums",
        9,
        None,
        [
            (0, 160, 42, 100),
            (160, 160, 38, 100),
            (320, 160, 36, 100),
            (TICKS, 160, 42, 100),
            (TICKS, 160, 38, 100),
            (4 * TICKS, TICKS, 36, 100),
            (5 * TICKS, TICKS, 38, 100),
        ],
    ),
)

# An import with a note ringing under the next attacks, a repeated pitch and
# the 86-tick staccato of the old generator.
OVERLAPPING_IMPORT = _song_file(
    _part(
        "Piano",
        0,
        0,
        [
            (0, 2 * TICKS, 60, 90),
            (TICKS // 2, TICKS, 64, 90),
            (TICKS, TICKS, 60, 90),
            (3 * TICKS // 2, 86, 67, 90),
            (2 * TICKS, 2 * TICKS, 62, 90),
            (5 * TICKS // 2, TICKS // 2, 65, 90),
        ],
    ),
    _part(
        "Guitar",
        3,
        25,
        [(TICKS, 2 * TICKS, 48, 80), (3 * TICKS, TICKS, 52, 80)],
    ),
)

# An import of a drum part: swing hits and two cymbals on the same staff line.
DRUM_IMPORT = _song_file(
    _part(
        "Drums",
        9,
        None,
        [
            (0, 160, 42, 100),
            (160, 160, 38, 100),
            (320, 160, 36, 100),
            (TICKS, 160, 42, 100),
            (TICKS + 160, 160, 38, 100),
            (TICKS + 320, 160, 36, 100),
            (4 * TICKS, TICKS, 49, 100),
            (4 * TICKS, TICKS, 57, 100),
        ],
    ),
)

# Expected `(string, fret, pitch)` per track, in the order of the file. A drum
# hit's "pitch" is its instrument: the line it is drawn on is the string.
GOLDEN: dict[str, tuple[bytes, list[list[tuple[int, int, int]]]]] = {
    "generated song": (
        GENERATED_SONG,
        [
            [
                (3, 14, 69),
                (2, 13, 72),
                (1, 12, 76),
                (1, 10, 74),
                (1, 0, 64),
                (2, 10, 69),
                (2, 12, 71),
                (3, 12, 67),
            ],
            [(5, 0, 45), (6, 3, 43), (6, 1, 41), (6, 0, 40)],
            [
                (2, 42, 42),
                (4, 38, 38),
                (6, 36, 36),
                (2, 42, 42),
                (4, 38, 38),
                (6, 36, 36),
                (4, 38, 38),
            ],
        ],
    ),
    "overlapping import": (
        OVERLAPPING_IMPORT,
        [
            [(2, 1, 60), (1, 0, 64), (3, 5, 60), (1, 3, 67), (2, 3, 62), (1, 1, 65)],
            [(5, 3, 48), (4, 2, 52)],
        ],
    ),
    "drum import": (
        DRUM_IMPORT,
        [
            [
                (2, 42, 42),
                (4, 38, 38),
                (6, 36, 36),
                (2, 42, 42),
                (4, 38, 38),
                (6, 36, 36),
                (1, 49, 49),
                (2, 57, 57),
            ]
        ],
    ),
}


@pytest.mark.parametrize("name", GOLDEN)
def test_export_pins_the_tablature(name: str) -> None:
    """A layout change is a deliberate edit, never a side effect.

    One export per pinned song answers both questions: where every attack was
    written (the pins) and whether it still sounds the file's own pitch (the
    source `note_on`s). They used to be two parametrized tests over the same
    songs, so each song was exported twice.
    """
    data, expected = GOLDEN[name]
    song = _song(data)
    assert len(song.tracks) == len(expected)
    for index, pins in enumerate(expected):
        assert _attacks(song, index) == pins, f"{name}: track {index} moved"
        _full_bars(song, index)
        for measure in song.tracks[index].measures:
            for beat in measure.voices[0].beats:
                strings = [note.string for note in beat.notes]
                assert len(set(strings)) == len(strings), (
                    f"{name}: two notes on one string"
                )

    # A note may move across strings and frets, never in pitch.
    source = mido.MidiFile(file=io.BytesIO(data))
    sounded = [
        sorted(message.note for message in track if message.type == "note_on")
        for track in source.tracks
    ]
    assert [sorted(pitch for _string, _fret, pitch in pins) for pins in expected] == [
        pitches for pitches in sounded if pitches
    ]


def _with_markers(
    data: bytes,
    markers: Sequence[tuple[int, str]],
    *,
    track_index: int = 0,
) -> bytes:
    """Insert marker events into one track of an existing MIDI file."""
    midi = mido.MidiFile(file=io.BytesIO(data))
    events: list[tuple[int, int, int, mido.Message | mido.MetaMessage]] = []
    tick = 0
    for index, message in enumerate(midi.tracks[track_index]):
        tick += message.time
        events.append((tick, 0, index, message))
    for index, (at, text) in enumerate(markers):
        events.append((at, -1, index, mido.MetaMessage("marker", text=text)))
    events.sort(key=lambda item: (item[0], item[1], item[2]))
    track = mido.MidiTrack()
    current = 0
    for at, _order, _index, message in events:
        track.append(message.copy(time=at - current))
        current = at
    midi.tracks[track_index] = track
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def _structure(song: guitarpro.Song) -> list[list[tuple[object, ...]]]:
    """Everything about notes and durations, ignoring beat texts."""
    return [
        [
            (
                beat.duration.time,
                beat.duration.value,
                beat.duration.isDotted,
                (beat.duration.tuplet.enters, beat.duration.tuplet.times),
                str(beat.status),
                tuple(
                    sorted(
                        (note.string, note.value, str(note.type)) for note in beat.notes
                    )
                ),
            )
            for beat in measure.voices[0].beats
        ]
        for track in song.tracks
        for measure in track.measures
    ]


def _beat_texts(song: guitarpro.Song, track_index: int = 0) -> list[str | None]:
    return [
        beat.text
        for measure in song.tracks[track_index].measures
        for beat in measure.voices[0].beats
    ]


def test_reader_collects_chord_markers_in_tick_order() -> None:
    data = _with_markers(
        _midi([(0, TICKS, 69, 100), (2 * TICKS, TICKS, 64, 100)]),
        [(0, "C"), (2 * TICKS, "Am")],
    )
    score = midi_score.read(data)
    assert score.markers == [(0, "C"), (2 * TICKS, "Am")]


def test_reader_sorts_markers_across_tracks() -> None:
    data = _with_markers(_midi([(0, TICKS, 69, 100)]), [(TICKS, "G")], track_index=0)
    midi = mido.MidiFile(file=io.BytesIO(data))
    extra = mido.MidiTrack()
    extra.append(mido.MetaMessage("marker", text="C", time=0))
    extra.append(mido.MetaMessage("end_of_track", time=0))
    midi.tracks.append(extra)
    buffer = io.BytesIO()
    midi.save(file=buffer)
    assert midi_score.read(buffer.getvalue()).markers == [(0, "C"), (TICKS, "G")]


def test_reader_without_markers_has_empty_list() -> None:
    assert midi_score.read(_midi([(0, TICKS, 69, 100)])).markers == []


def test_chord_markers_become_beat_texts() -> None:
    data = _with_markers(
        _midi([(0, TICKS, 64, 100), (2 * TICKS, TICKS, 67, 100)]),
        [(0, "C"), (2 * TICKS, "Am")],
    )
    song = _song(data)
    texts = _beat_texts(song)
    assert texts[:4] == ["C", None, "Am", None]


def test_marker_between_beats_goes_to_nearest_in_its_half_bar() -> None:
    data = _with_markers(
        _midi([(0, TICKS, 64, 100)]),
        [(700, "Am7")],
    )
    song = _song(data)
    # Beats start at 0 (the note) and 480 (a rest to the bar line); 700 is
    # nearer to 480 than to 0 and still belongs to the first half of the bar.
    assert _beat_texts(song) == [None, "Am7"]


def test_empty_bar_with_markers_gets_two_half_rests() -> None:
    """An empty bar with chords must carry them on drawn beats, not `empty`.

    TuxGuitar only paints beat text of normal and rest beats, so the silent
    first bar of an intro is split into two half-bar rests: one anchor per
    half of the half-bar marker grid.
    """
    data = _with_markers(
        _midi([(4 * TICKS, TICKS, 64, 100)]),
        [(0, "C"), (2 * TICKS, "G")],
    )
    song = _song(data)
    beats = song.tracks[0].measures[0].voices[0].beats
    assert [beat.status for beat in beats] == [
        guitarpro.BeatStatus.rest,
        guitarpro.BeatStatus.rest,
    ]
    assert [beat.text for beat in beats] == ["C", "G"]
    assert sum(beat.duration.time for beat in beats) == song.measureHeaders[0].length


def test_empty_bar_without_markers_stays_a_single_empty_beat() -> None:
    song = _song(_midi([(4 * TICKS, TICKS, 64, 100)]))
    beats = song.tracks[0].measures[0].voices[0].beats
    assert len(beats) == 1
    assert beats[0].status == guitarpro.BeatStatus.empty
    assert beats[0].text is None
    assert beats[0].duration.time == song.measureHeaders[0].length


def test_empty_bar_with_markers_follows_the_time_signature() -> None:
    """A 3/4 silent bar is split into two dotted-quarter rests, not halves."""
    data = _with_markers(
        _midi([(3 * TICKS, TICKS, 64, 100)], signature=(3, 4)),
        [(0, "C"), (2 * TICKS, "G")],
    )
    song = _song(data)
    beats = song.tracks[0].measures[0].voices[0].beats
    assert [beat.status for beat in beats] == [
        guitarpro.BeatStatus.rest,
        guitarpro.BeatStatus.rest,
    ]
    assert [beat.text for beat in beats] == ["C", "G"]
    assert [beat.duration.time for beat in beats] == [1440, 1440]  # dotted quarters
    assert sum(beat.duration.time for beat in beats) == song.measureHeaders[0].length


def test_markers_in_one_half_bar_join_on_one_rest() -> None:
    data = _with_markers(
        _midi([(4 * TICKS, TICKS, 64, 100)]),
        [(0, "C"), (TICKS, "G")],
    )
    song = _song(data)
    beats = song.tracks[0].measures[0].voices[0].beats
    assert [beat.text for beat in beats] == ["C G", None]


def test_arbitrary_marker_is_written_as_is() -> None:
    data = _with_markers(
        _midi([(0, TICKS, 64, 100)]),
        [(0, "Intro"), (TICKS, "")],
    )
    song = _song(data)
    assert _beat_texts(song) == ["Intro", None]


def test_no_markers_leaves_beats_without_text() -> None:
    song = _song(_midi([(0, TICKS, 64, 100)]))
    assert all(text is None for text in _beat_texts(song))


def test_markers_do_not_change_notes_or_durations() -> None:
    plain = _midi([(0, TICKS, 64, 100), (2 * TICKS, TICKS, 67, 100)])
    marked = _with_markers(plain, [(0, "C"), (2 * TICKS, "G")])
    assert _structure(_song(plain)) == _structure(_song(marked))


def test_markers_stay_on_the_first_track() -> None:
    data = _with_markers(_duet_midi(), [(0, "C")], track_index=0)
    song = _song(data)
    assert _beat_texts(song, 0) == ["C", None]
    assert all(text is None for text in _beat_texts(song, 1))


def test_generated_midi_chords_round_trip(authed_client) -> None:
    track = _generate(authed_client)
    data = (DATA_DIR / "midi" / f"{track['id']}.mid").read_bytes()
    score = midi_score.read(data)
    assert score.markers
    song = _song(data)
    tokens = [
        token
        for measure in song.tracks[0].measures
        for beat in measure.voices[0].beats
        if beat.text
        for token in beat.text.split()
    ]
    assert tokens == [text for _tick, text in score.markers]


def test_generated_export_contains_all_tracks(authed_client) -> None:
    """Every generated 4-6 track part keeps its name, program and attacks."""
    track = _generate(authed_client)
    data = (DATA_DIR / "midi" / f"{track['id']}.mid").read_bytes()
    score = midi_score.read(data)

    response = authed_client.get(f"/api/tracks/{track['id']}/gp")
    assert response.status_code == 200
    song = guitarpro.parse(io.BytesIO(response.content))

    assert 4 <= len(score.tracks) <= 6
    assert len(song.tracks) == len(score.tracks)
    assert [part.name for part in song.tracks] == [
        clean_track_name(part.name) for part in score.tracks
    ]
    assert song.tracks[0].name == "Guitar"
    assert [part.channel.instrument for part in song.tracks] == [
        part.program for part in score.tracks
    ]
    for index, stored in enumerate(score.tracks):
        attacks = _attacks(song, index)
        assert len(attacks) == len(stored.notes)
        assert sorted(pitch for _string, _fret, pitch in attacks) == sorted(
            note.pitch for note in stored.notes
        )
        _full_bars(song, index)

    tokens = [
        token
        for measure in song.tracks[0].measures
        for beat in measure.voices[0].beats
        if beat.text
        for token in beat.text.split()
    ]
    assert tokens == [text for _tick, text in score.markers]
    assert "[FF-MELODY]" not in tokens


def test_all_instrument_families_export_as_tracks() -> None:
    """Guitars, pianos, bass, strings and winds all reach one GP5 file."""
    names = [
        "Guitar [FF-MELODY]",
        "Piano",
        "Electric Piano",
        "Bass",
        "Strings",
        "Flute",
    ]
    exported_names = [
        "Guitar",
        "Piano",
        "Electric Piano",
        "Bass",
        "Strings",
        "Flute",
    ]
    programs = [25, 0, 4, 33, 48, 73]
    data = _song_file(
        _part(
            "Guitar [FF-MELODY]",
            0,
            25,
            [(0, TICKS, 64, 100), (TICKS, TICKS, 67, 100)],
        ),
        _part(
            "Piano",
            1,
            0,
            [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)],
        ),
        _part(
            "Electric Piano",
            2,
            4,
            [(0, TICKS, 60, 100), (TICKS, TICKS, 64, 100)],
        ),
        _part(
            "Bass",
            3,
            33,
            [(0, TICKS, 40, 100), (TICKS, TICKS, 43, 100)],
        ),
        _part(
            "Strings",
            4,
            48,
            [(0, TICKS, 60, 100), (TICKS, TICKS, 64, 100)],
        ),
        _part(
            "Flute",
            5,
            73,
            [(0, TICKS, 72, 100), (TICKS, TICKS, 76, 100)],
        ),
    )
    song = _song(data)

    assert len(song.tracks) == len(names)
    assert [part.name for part in song.tracks] == exported_names
    assert [part.channel.instrument for part in song.tracks] == programs
    for index in range(len(names)):
        assert len(_attacks(song, index)) == 2
        _full_bars(song, index)


def test_melody_track_name_marker_is_not_a_beat_text() -> None:
    song = _song(_midi([(0, TICKS, 69, 100)], name="Guitar [FF-MELODY]"))

    assert song.tracks[0].name == "Guitar"
    assert all(text is None for text in _beat_texts(song))
