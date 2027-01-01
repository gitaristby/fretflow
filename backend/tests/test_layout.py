"""Layout service and the `GET /api/tracks/{id}/layout` route (contract B).

The positions are shared with the `.gp5` export, so these tests check two
things: the service answers in the order of the file (that is what the trainer
matches notes by) and the route serves exactly that answer.
"""

from __future__ import annotations

import io
import os

import guitarpro
import mido

from app.services import fretboard, layout, midi_score
from app.services import guitarpro as exporter

from .conftest import DATA_DIR, new_client
from .midi_builders import (
    TICKS,
    confirm,
    meta_track,
    midi_bytes,
    trainer_tracks,
    upload,
    voice_track,
)
from .test_musicxml import _generate, _midi

# One attack of a melody the layout keeps under one hand: the string/fret of
# the shortest path, the same tab the trainer draws for these pitches.
HAND_MELODY = [75, 75, 75, 73, 70, 68, 70, 65, 63, 65]
HAND_MELODY_TAB = [
    (1, 11),
    (1, 11),
    (1, 11),
    (1, 9),
    (1, 6),
    (1, 4),
    (1, 6),
    (2, 6),
    (2, 4),
    (2, 6),
]


def _track(*notes: tuple[int, int, int, int]) -> midi_score.Track:
    """The single track of a synthetic file: `(start, duration, pitch, velocity)`."""
    return midi_score.read(_midi(list(notes))).tracks[0]


def test_events_group_a_chord() -> None:
    """Notes that start and end together are one attack, in file order."""
    track = _track((0, 480, 64, 80), (0, 480, 67, 80), (480, 480, 69, 80))

    attacks = layout.events(track.notes)

    assert [(event.start, event.pitches) for event in attacks] == [
        (0, (64, 67)),
        (480, (69,)),
    ]
    # Indices point back into `track.notes`, so an answer can be put back.
    assert attacks[0].notes == (0, 1)


def test_overlaps_sees_a_note_that_is_still_ringing() -> None:
    ringing = _track((0, 960, 64, 80), (480, 480, 67, 80))
    sequential = _track((0, 480, 64, 80), (480, 480, 67, 80))

    assert layout.overlaps(layout.events(ringing.notes))
    assert not layout.overlaps(layout.events(sequential.notes))


def test_positions_answer_in_the_order_of_the_file() -> None:
    """Every note gets the string and fret that sound its own pitch."""
    track = _track((0, 480, 64, 80), (0, 480, 67, 80), (480, 480, 69, 80))

    positions = layout.positions(track)

    assert len(positions) == len(track.notes)
    for note, spot in zip(track.notes, positions):
        assert spot is not None
        string, fret = spot
        assert fretboard.STANDARD_TUNING[string - 1] + fret == note.pitch


def test_a_playable_line_keeps_the_hand_in_place() -> None:
    """The shared layout is the shortest path, not the lowest fret of each note."""
    track = _track(
        *((index * TICKS, TICKS, pitch, 80) for index, pitch in enumerate(HAND_MELODY))
    )

    assert layout.positions(track) == HAND_MELODY_TAB


def test_ringing_note_moves_to_a_free_string() -> None:
    """One string holds one note: a ringing one forces the next note elsewhere."""
    track = _track((0, 960, 64, 80), (480, 480, 64, 80))

    positions = layout.positions(track)

    assert positions[0] is not None and positions[1] is not None
    assert positions[0][0] != positions[1][0]


def test_tracks_are_numbered_as_the_trainer_parses_them() -> None:
    """The index is the one `@tonejs/midi` gives the same track (contract B).

    The assembled import keeps an empty conductor track first and may keep an
    empty part in the middle: both keep their number, and the trainer looks a
    track up by that number, never by position in the answer.
    """
    data = midi_bytes(
        meta_track(),
        voice_track(0, [64, 66], name="Lead"),
        mido.MidiTrack(),
        voice_track(1, [48], name="Bass", program=33),
    )
    score = midi_score.read(data)
    parsed = trainer_tracks(mido.MidiFile(file=io.BytesIO(data)))

    indices = [index for index, _track in layout.tracks(score)]

    # The trainer sees [Lead, empty, Bass]: the conductor is gone, the empty
    # middle track is not.
    assert len(parsed) == 3
    assert indices == [0, 2]


def test_drums_get_no_layout() -> None:
    score = midi_score.read(
        midi_bytes(meta_track(), voice_track(0, [64]), voice_track(9, [36]))
    )

    assert [index for index, _track in layout.tracks(score)] == [0]


def test_layout_download(authed_client) -> None:
    track = _generate(authed_client)
    assert track["layout_url"] == f"/api/tracks/{track['id']}/layout"

    response = authed_client.get(track["layout_url"])

    assert response.status_code == 200
    body = response.json()
    # The generator writes base guitar/piano plus 2–4 accompaniment tracks;
    # all of them have notes and none is a drum kit, so every track of the
    # file has a fretboard layout.
    data = (DATA_DIR / "midi" / f"{track['id']}.mid").read_bytes()
    score = midi_score.read(data)
    assert 4 <= len(score.tracks) <= 6
    assert [item["index"] for item in body["tracks"]] == list(range(len(score.tracks)))
    for item in body["tracks"]:
        assert item["notes"]
        for note in item["notes"]:
            assert 1 <= note["string"] <= 7
            assert 0 <= note["fret"] <= fretboard.MAX_FRET


def _written_attacks(
    song: guitarpro.Song, part: int, divisions: int
) -> dict[int, list[tuple[int, int]]]:
    """Positions the tablature wrote, grouped by the tick each note starts on.

    A tie repeats a note that is already sounding, so only fresh notes count:
    they are exactly the attacks the layout placed.
    """
    tick = 0
    written: dict[int, list[tuple[int, int]]] = {}
    for measure in song.tracks[part].measures:
        for beat in measure.voices[0].beats:
            for note in beat.notes:
                if note.type != guitarpro.NoteType.tie:
                    written.setdefault(tick, []).append((note.string, note.value))
            tick += beat.duration.time * divisions // guitarpro.Duration.quarterTime
    return written


def test_layout_download_is_the_tablature_of_the_export(authed_client) -> None:
    """Practice and a `.gp5` editor put a note on the same string and fret.

    The answer is also the file's own timeline: every attack it lists carries a
    tick and a pitch of `midi_score` (the earlier `..._matches_the_stored_file`
    compared the same two lists and was folded into this one).
    """
    track = _generate(authed_client)
    data = (DATA_DIR / "midi" / f"{track['id']}.mid").read_bytes()
    score = midi_score.read(data)
    body = authed_client.get(track["layout_url"]).json()

    song = guitarpro.parse(io.BytesIO(exporter.to_gp5(data)))
    sounding = [part for part in score.tracks if part.notes]

    for item in body["tracks"]:
        stored = score.tracks[item["index"]]
        # The answer is the file's own timeline, in the order of `midi_score`.
        assert [(note["ticks"], note["pitch"]) for note in item["notes"]] == [
            (note.start, note.pitch) for note in stored.notes
        ]
        spots = [(note["string"], note["fret"]) for note in item["notes"]]
        # Two attacks can start on the same tick when their notes end
        # differently: the tablature writes them as one beat, so they merge.
        expected: dict[int, list[tuple[int, int]]] = {}
        for event in layout.events(stored.notes):
            expected.setdefault(event.start, []).extend(
                spots[index] for index in event.notes
            )
        written = _written_attacks(song, sounding.index(stored), score.divisions)
        assert {tick: sorted(notes) for tick, notes in written.items()} == {
            tick: sorted(notes) for tick, notes in expected.items()
        }


def test_layout_is_public(authed_client) -> None:
    track = _generate(authed_client)

    response = new_client().get(track["layout_url"])

    assert response.status_code == 200


def test_layout_missing_file_is_404(authed_client) -> None:
    track = _generate(authed_client)
    (DATA_DIR / "midi" / f"{track['id']}.mid").unlink()

    response = authed_client.get(track["layout_url"])

    assert response.status_code == 404
    assert response.json()["code"] == "midi_not_found"


def test_layout_unknown_track_is_404(authed_client) -> None:
    response = authed_client.get(
        "/api/tracks/00000000-0000-0000-0000-000000000000/layout"
    )

    assert response.status_code == 404
    assert response.json()["code"] == "track_not_found"


def test_layout_of_an_import_skips_the_conductor(authed_client) -> None:
    """An assembled import has an empty conductor: it is not a voice."""
    draft = upload(
        authed_client,
        midi_bytes(
            meta_track(),
            voice_track(0, [64, 66], name="Lead"),
            voice_track(1, [48], name="Bass", program=33),
        ),
    ).json()
    track = confirm(authed_client, draft["id"], ["1:0", "2:1"], "1:0").json()

    body = authed_client.get(track["layout_url"]).json()

    assert [item["index"] for item in body["tracks"]] == [0, 1]


def test_layout_of_old_two_track_file_keeps_both_parts() -> None:
    """A legacy guitar+piano file still gets layouts for both tracks in order."""
    data = midi_bytes(
        voice_track(0, [64, 67], name="Guitar"),
        voice_track(1, [48, 52], name="Piano", program=0),
    )
    score = midi_score.read(data)

    assert [index for index, _track in layout.tracks(score)] == [0, 1]
    for _index, stored in layout.tracks(score):
        spots = layout.positions(stored)
        assert len(spots) == len(stored.notes)
        assert all(spot is not None for spot in spots)


def test_layout_is_cached_on_disk_and_rebuilt_when_the_file_changes(
    authed_client, monkeypatch
) -> None:
    """The first request builds the layout; the next one reads the JSON entry.

    The cache entry is tied to the stored file's fingerprint: replacing the
    file makes the next request rebuild instead of serving a stale layout.
    """
    track = _generate(authed_client)
    calls = 0
    real_read = midi_score.read

    def counting_read(data):
        nonlocal calls
        calls += 1
        return real_read(data)

    monkeypatch.setattr(midi_score, "read", counting_read)

    first = authed_client.get(track["layout_url"])
    assert first.status_code == 200
    assert first.headers["cache-control"] == "public, max-age=86400"
    assert (DATA_DIR / "layout" / f"{track['id']}.json").is_file()
    assert calls == 1

    second = authed_client.get(track["layout_url"])
    assert second.status_code == 200
    assert second.json() == first.json()
    assert calls == 1

    midi_path = DATA_DIR / "midi" / f"{track['id']}.mid"
    stat = midi_path.stat()
    os.utime(midi_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    third = authed_client.get(track["layout_url"])
    assert third.status_code == 200
    assert third.json() == first.json()
    assert calls == 2
