"""MusicXML export: dotted values, ties, rests, drums and the download route."""

from __future__ import annotations

import io
from xml.etree import ElementTree as ET

import mido
import pytest

from app.services import midi_score, musicxml
from app.services.generator.core.score import clean_track_name
from app.services.midi_score.reader import fifths_of_key

from .conftest import CSRF_HEADERS, DATA_DIR

TICKS = 480


def _midi(
    notes: list[tuple[int, int, int, int]],
    *,
    signature: tuple[int, int] = (4, 4),
    tempo: int = 500_000,
    key: str | None = None,
    channel: int = 0,
    name: str = "Guitar",
    program: int = 25,
) -> bytes:
    """A one-track file from ``(start, duration, pitch, velocity)`` notes."""
    midi = mido.MidiFile(type=1, ticks_per_beat=TICKS)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name=name, time=0))
    track.append(
        mido.Message("program_change", channel=channel, program=program, time=0)
    )
    track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
    track.append(
        mido.MetaMessage(
            "time_signature",
            numerator=signature[0],
            denominator=signature[1],
            time=0,
        )
    )
    if key is not None:
        track.append(mido.MetaMessage("key_signature", key=key, time=0))

    # Phase orders events sharing a tick: releases of earlier notes, attacks,
    # then releases of zero-length notes (so they close straight away).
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

    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def _multi_midi(
    parts: list[tuple[str, int, int, list[tuple[int, int, int, int]]]],
    *,
    tempo: int = 500_000,
) -> bytes:
    """A file with one MIDI track per part and no conductor track."""
    midi = mido.MidiFile(type=1, ticks_per_beat=TICKS)
    for index, (name, channel, program, notes) in enumerate(parts):
        track = mido.MidiTrack()
        midi.tracks.append(track)
        track.append(mido.MetaMessage("track_name", name=name, time=0))
        track.append(
            mido.Message("program_change", channel=channel, program=program, time=0)
        )
        if index == 0:
            track.append(mido.MetaMessage("set_tempo", tempo=tempo, time=0))
            track.append(
                mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0)
            )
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
        track.append(mido.MetaMessage("end_of_track", time=0))
    buffer = io.BytesIO()
    midi.save(file=buffer)
    return buffer.getvalue()


def _attack_pitches(part: ET.Element) -> list[int]:
    """Sounding MIDI pitches of a part's attacks (tie continuations skipped)."""
    steps = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    pitches: list[int] = []
    for note in part.findall("./measure/note"):
        if note.find("rest") is not None:
            continue
        if any(tie.get("type") == "stop" for tie in note.findall("tie")):
            continue
        pitch = note.find("pitch")
        if pitch is None:
            continue
        step = pitch.findtext("step") or "C"
        alter = int(pitch.findtext("alter") or 0)
        octave = int(pitch.findtext("octave") or 0)
        pitches.append(12 * (octave + 1) + steps[step] + alter)
    return sorted(pitches)


def _measure_durations(measure: ET.Element) -> list[int]:
    return [int(note.findtext("duration")) for note in measure.findall("note")]


def test_dotted_sixteenth_is_written_with_a_dot() -> None:
    """3/16 is a dotted eighth, and the rest of the bar is filled with rests."""
    root = ET.fromstring(musicxml.to_musicxml(_midi([(0, 360, 69, 100)])))
    measure = root.find(".//part/measure")
    assert measure is not None
    first = measure.find("note")
    assert first is not None
    assert first.findtext("duration") == "360"
    assert first.findtext("type") == "eighth"
    assert first.find("dot") is not None
    # The bar still adds up: 360 + rests = 4/4 at 480 ticks.
    assert sum(_measure_durations(measure)) == 4 * TICKS


def test_note_across_a_barline_is_tied() -> None:
    root = ET.fromstring(
        musicxml.to_musicxml(_midi([(1680, 480, 72, 90)]), title="Tie")
    )
    measures = root.findall(".//part/measure")
    ending = measures[0].findall("note")[-1]
    starting = measures[1].find("note")
    assert ending is not None and starting is not None
    assert ending.find("tie").get("type") == "start"  # type: ignore[union-attr]
    assert starting.find("tie").get("type") == "stop"  # type: ignore[union-attr]
    assert ending.find("notations/tied").get("type") == "start"  # type: ignore[union-attr]
    assert starting.find("notations/tied").get("type") == "stop"  # type: ignore[union-attr]


def test_staccato_eighth_pulse_is_marked() -> None:
    """1/32 sounding with a 1/16 gap reads as an articulated short note."""
    root = ET.fromstring(
        musicxml.to_musicxml(_midi([(0, 60, 69, 100), (180, 60, 71, 100)]))
    )
    first = root.find(".//part/measure/note")
    assert first is not None
    assert first.findtext("type") == "32nd"
    assert first.find("notations/articulations/staccato") is not None


def test_drum_channel_is_unpitched_with_a_gm_instrument() -> None:
    root = ET.fromstring(
        musicxml.to_musicxml(
            _midi(
                [(0, 0, 42, 100), (0, 0, 35, 100)],
                channel=9,
                name="Drums",
            )
        )
    )
    part = root.find(".//part")
    assert part is not None
    assert part.find(".//unpitched") is not None
    assert root.find(".//score-instrument[@id='P1-I42']") is not None
    assert root.find(".//note/instrument[@id='P1-I42']") is not None
    # A zero-length percussion hit is still written, on the 16th grid.
    assert root.find(".//note/duration").text == "120"  # type: ignore[union-attr]


def test_tempo_and_key_come_from_the_midi_meta() -> None:
    root = ET.fromstring(musicxml.to_musicxml(_midi([(0, TICKS, 69, 100)], key="Am")))
    sound = root.find(".//sound[@tempo]")
    assert sound is not None
    assert sound.get("tempo") == "120"
    assert root.findtext(".//key/fifths") == "0"  # A minor == C major


# The 30 keys a MIDI file can name, in circle-of-fifths order: the hub's table
# is written by hand, so the names are listed here a second time. `mido` is the
# arbiter of the spelling, this list of the accidental count.
KEYS = [
    (-7, "Cb"),
    (-6, "Gb"),
    (-5, "Db"),
    (-4, "Ab"),
    (-3, "Eb"),
    (-2, "Bb"),
    (-1, "F"),
    (0, "C"),
    (1, "G"),
    (2, "D"),
    (3, "A"),
    (4, "E"),
    (5, "B"),
    (6, "F#"),
    (7, "C#"),
    (-7, "Abm"),
    (-6, "Ebm"),
    (-5, "Bbm"),
    (-4, "Fm"),
    (-3, "Cm"),
    (-2, "Gm"),
    (-1, "Dm"),
    (0, "Am"),
    (1, "Em"),
    (2, "Bm"),
    (3, "F#m"),
    (4, "C#m"),
    (5, "G#m"),
    (6, "D#m"),
    (7, "A#m"),
]


@pytest.mark.parametrize(("fifths", "key"), KEYS)
def test_every_key_of_a_midi_file_keeps_its_accidentals(fifths: int, key: str) -> None:
    """`Abm` lost its seven flats once: one typo silences a whole key."""
    assert mido.MetaMessage("key_signature", key=key).key == key  # mido's spelling
    assert fifths_of_key(key) == fifths
    assert fifths_of_key("H") == 0  # an unknown name is C major, not an error


def test_seven_flats_reach_the_score() -> None:
    root = ET.fromstring(musicxml.to_musicxml(_midi([(0, TICKS, 68, 100)], key="Abm")))
    assert root.findtext(".//key/fifths") == "-7"


def _first_part_spellings(root: ET.Element) -> list[tuple[str, int]]:
    """`(step, alter)` of every written pitch, in order."""
    return [
        (pitch.findtext("step") or "", int(pitch.findtext("alter") or 0))
        for pitch in root.findall("./part[1]/measure/note/pitch")
    ]


def test_flat_key_spells_notes_with_flats() -> None:
    """Seven flats and a sharp table printed `D#` and `A#` next to the key."""
    notes = [(0, TICKS, 63, 100), (TICKS, TICKS, 68, 100), (2 * TICKS, TICKS, 70, 100)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, key="Abm")))
    assert _first_part_spellings(root) == [("E", -1), ("A", -1), ("B", -1)]


def test_sharp_key_spells_notes_with_sharps() -> None:
    notes = [(0, TICKS, 66, 100), (TICKS, TICKS, 61, 100)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, key="D")))
    assert _first_part_spellings(root) == [("F", 1), ("C", 1)]


def test_neutral_key_still_prefers_sharps() -> None:
    """No accidentals in the key: the old spelling is kept, no double signs."""
    root = ET.fromstring(musicxml.to_musicxml(_midi([(0, TICKS, 61, 100)])))
    assert _first_part_spellings(root) == [("C", 1)]


def test_chromatic_run_in_a_flat_key_prints_naturals() -> None:
    """Every pitch class of a seven-flat key: no sharp reaches the score."""
    notes = [(index * TICKS, TICKS, 60 + index, 100) for index in range(12)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, key="Abm")))
    alters = [alter for _, alter in _first_part_spellings(root)]
    assert alters == [0, -1, 0, -1, -1, 0, -1, 0, -1, 0, -1, -1]


def test_drums_sit_on_the_percussion_staff() -> None:
    """Every GM sound gets its own drum-key position, not the middle line."""
    hits = [35, 38, 42, 46, 45, 47, 50, 49, 51]
    notes = [(index * TICKS, TICKS, pitch, 100) for index, pitch in enumerate(hits)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, channel=9, name="Drums")))
    written = [
        (
            note.findtext("unpitched/display-step"),
            note.findtext("unpitched/display-octave"),
            note.findtext("notehead"),
        )
        for note in root.iter("note")
        if note.find("unpitched") is not None
    ]
    assert written == [
        ("F", "4", None),  # bass drum: the bottom space
        ("C", "5", None),  # snare: the third space
        ("G", "5", "x"),  # closed hi-hat: above the staff
        ("G", "5", "circle-x"),  # open hi-hat: the same line, its own head
        ("A", "4", None),  # low tom
        ("B", "4", None),  # low-mid tom
        ("E", "5", None),  # high tom
        ("A", "5", "x"),  # crash cymbal
        ("F", "5", "x"),  # ride cymbal
    ]
    # Two sounds never share a position: a reader would hear one drum.
    assert len({(step, octave) for step, octave, _ in written}) == 8


def test_piano_part_gets_a_grand_staff() -> None:
    """A piano accompaniment spans both staves; bass notes need no ledger lines."""
    notes = [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, program=0, name="Piano")))
    attributes = root.find("./part/measure/attributes")
    assert attributes is not None
    assert attributes.findtext("staves") == "2"
    clefs = [
        (clef.get("number"), clef.findtext("sign"), clef.findtext("line"))
        for clef in attributes.findall("clef")
    ]
    assert clefs == [("1", "G", "2"), ("2", "F", "4")]
    staff_of = {
        (note.findtext("pitch/step"), note.findtext("pitch/octave")): note.findtext(
            "staff"
        )
        for note in root.iter("note")
        if note.find("rest") is None
    }
    assert staff_of == {("C", "5"): "1", ("C", "3"): "2"}


def test_guitar_melody_keeps_one_staff() -> None:
    """The same register on a guitar program stays on one treble staff."""
    notes = [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes)))
    part = root.find("./part")
    assert part is not None
    assert part.find("./measure/attributes/staves") is None
    assert part.find(".//note/staff") is None
    clefs = part.findall("./measure/attributes/clef")
    assert [(clef.get("number"), clef.findtext("sign")) for clef in clefs] == [
        (None, "G")
    ]


def test_grand_staff_bars_are_complete() -> None:
    """Both staves fill the bar: a backup rewinds to its start, nothing overlaps."""
    notes = [
        (0, TICKS, 48, 100),
        (TICKS, 2 * TICKS, 72, 100),
        (4 * TICKS, TICKS, 60, 100),
    ]
    root = ET.fromstring(musicxml.to_musicxml(_midi(notes, program=0, name="Piano")))
    measures = root.findall("./part/measure")
    assert len(measures) == 2
    for measure in measures:
        segments = [0]
        for element in measure:
            if element.tag == "backup":
                segments.append(0)
            elif element.tag == "note":
                segments[-1] += int(element.findtext("duration") or 0)
        assert set(segments) == {4 * TICKS}, measure.get("number")


def _generate(client, **overrides):
    payload = {
        "bpm": 96,
        "key": "A",
        "mode": "minor",
        "bars": 8,
        "seed": "4242",
        **overrides,
    }
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    # A generation is a preview; exports are public for saved tracks (the
    # layout and `.gp5` suites reuse this helper).
    saved = client.post(
        f"/api/tracks/{response.json()['id']}/save", headers=CSRF_HEADERS
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_musicxml_download(authed_client) -> None:
    track = _generate(authed_client)
    assert track["musicxml_url"] == f"/api/tracks/{track['id']}/musicxml"

    response = authed_client.get(f"/api/tracks/{track['id']}/musicxml")
    assert response.status_code == 200
    assert response.headers["content-type"] == (
        "application/vnd.recordare.musicxml+xml"
    )
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith('.musicxml"')

    root = ET.fromstring(response.content)
    assert root.tag == "score-partwise"
    # The stored MIDI already carries the track's own tempo.
    sound = root.find(".//sound[@tempo]")
    assert sound is not None
    assert sound.get("tempo") == "96"
    # The export is notated, not just bytes: every measure has note content.
    assert root.find(".//note/duration") is not None


def test_musicxml_is_public(authed_client) -> None:
    from .conftest import new_client

    track = _generate(authed_client)
    guest = new_client()
    response = guest.get(f"/api/tracks/{track['id']}/musicxml")
    assert response.status_code == 200


def test_musicxml_missing_file_is_404(authed_client) -> None:
    track = _generate(authed_client)
    (DATA_DIR / "midi" / f"{track['id']}.mid").unlink()

    response = authed_client.get(f"/api/tracks/{track['id']}/musicxml")
    assert response.status_code == 404
    assert response.json()["code"] == "midi_not_found"


def test_generated_song_exports_every_track_and_note(authed_client) -> None:
    """A generated 4-6 track song keeps every part, name, program and note."""
    track = _generate(authed_client)
    data = (DATA_DIR / "midi" / f"{track['id']}.mid").read_bytes()
    score = midi_score.read(data)

    root = ET.fromstring(musicxml.to_musicxml(data, title=track["title"]))
    score_parts = root.findall("./part-list/score-part")
    parts = root.findall("./part")

    assert 4 <= len(score.tracks) <= 6
    assert len(score_parts) == len(parts) == len(score.tracks)
    for stored, score_part, part in zip(score.tracks, score_parts, parts):
        assert score_part.findtext("part-name") == clean_track_name(stored.name)
        midi = score_part.find("midi-instrument")
        assert midi is not None
        assert midi.findtext("midi-channel") == str(stored.channel + 1)
        assert midi.findtext("midi-program") == str(stored.program + 1)
        assert _attack_pitches(part) == sorted(note.pitch for note in stored.notes)


def test_melody_track_name_marker_is_removed_from_musicxml() -> None:
    root = ET.fromstring(
        musicxml.to_musicxml(_midi([(0, TICKS, 64, 100)], name="Guitar [FF-MELODY]"))
    )
    score_part = root.find("./part-list/score-part")
    assert score_part is not None
    assert score_part.findtext("part-name") == "Guitar"
    assert score_part.findtext("score-instrument/instrument-name") == "Guitar"


@pytest.mark.parametrize("program", [0, 4])
def test_piano_family_programs_get_a_grand_staff(program: int) -> None:
    """Both acoustic piano (0) and electric piano (4) use two staves."""
    notes = [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)]
    root = ET.fromstring(
        musicxml.to_musicxml(_midi(notes, program=program, name="Keys", channel=1))
    )

    attributes = root.find("./part/measure/attributes")
    assert attributes is not None
    assert attributes.findtext("staves") == "2"
    clefs = [
        (clef.findtext("sign"), clef.findtext("line"))
        for clef in attributes.findall("clef")
    ]
    assert clefs == [("G", "2"), ("F", "4")]


@pytest.mark.parametrize("program", [24, 25, 33, 40, 48, 73])
def test_other_families_keep_one_staff(program: int) -> None:
    """Guitars, bass, strings and winds stay on a single treble staff."""
    notes = [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)]
    root = ET.fromstring(
        musicxml.to_musicxml(_midi(notes, program=program, name="Part", channel=2))
    )

    part = root.find("./part")
    assert part is not None
    assert part.find("./measure/attributes/staves") is None
    assert part.find(".//note/staff") is None
    clefs = part.findall("./measure/attributes/clef")
    assert [(clef.get("number"), clef.findtext("sign")) for clef in clefs] == [
        (None, "G")
    ]
    midi = root.find("./part-list/score-part/midi-instrument")
    assert midi is not None
    assert midi.findtext("midi-channel") == "3"
    assert midi.findtext("midi-program") == str(program + 1)


def test_two_track_file_keeps_both_parts() -> None:
    """An older guitar+piano file exports both parts as before."""
    data = _multi_midi(
        [
            (
                "Guitar",
                0,
                25,
                [(0, TICKS, 64, 100), (TICKS, TICKS, 67, 100)],
            ),
            (
                "Piano",
                1,
                0,
                [(0, TICKS, 48, 100), (TICKS, TICKS, 72, 100)],
            ),
        ]
    )
    score = midi_score.read(data)
    root = ET.fromstring(musicxml.to_musicxml(data))
    parts = root.findall("./part")

    assert [
        sp.findtext("part-name") for sp in root.findall("./part-list/score-part")
    ] == [
        "Guitar",
        "Piano",
    ]
    assert [
        mi.findtext("midi-program") for mi in root.findall(".//midi-instrument")
    ] == [
        "26",
        "1",
    ]
    for stored, part in zip(score.tracks, parts):
        assert _attack_pitches(part) == sorted(note.pitch for note in stored.notes)
    assert parts[0].find("./measure/attributes/staves") is None
    assert parts[1].findtext("./measure/attributes/staves") == "2"
