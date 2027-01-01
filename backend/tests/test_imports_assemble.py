"""Voice selection, assembly and the imported track (contracts B and D)."""

from __future__ import annotations

import io
import uuid

import mido
from sqlalchemy import select

from app.models.imported_track import ImportedTrack
from app.services import imports as imports_service

from .conftest import register
from .midi_builders import (
    confirm,
    meta_track,
    midi_bytes,
    realistic_voice,
    trainer_tracks,
    two_voice_file,
    upload,
    voice_track,
)


def test_confirm_assembles_selected_voices(authed_client) -> None:
    draft = upload(authed_client, two_voice_file()).json()
    response = confirm(authed_client, draft["id"], ["1:0", "2:1"], "1:0")
    assert response.status_code == 201, response.text
    track = response.json()

    assert track["kind"] == "imported"
    assert track["title"] == "My Song"
    assert track["import"]["original_name"] == "My Song.mid"
    assert track["import"]["source_voices"] == 2
    assert track["import"]["included_voices"] == 2
    assert track["import"]["display_index"] == 1
    assert track["import"]["time_signature"] == "4/4"
    assert track["bpm"] == 120
    assert track["notes_count"] == 3
    assert track["soundfont_url"] is None

    # Draft is consumed: the file is gone and the draft no longer opens.
    assert authed_client.get(f"/api/imports/{draft['id']}").status_code == 410
    assert authed_client.get(f"/api/imports/{draft['id']}/midi").status_code == 410

    download = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assert download.status_code == 200
    assembled = mido.MidiFile(file=io.BytesIO(download.content))
    # Conductor track plus one track per selected voice.
    assert len(assembled.tracks) == 3
    voice_channels = {
        message.channel
        for message in assembled.tracks[1]
        if getattr(message, "channel", None) is not None
    }
    assert voice_channels == {0}
    second_channels = {
        message.channel
        for message in assembled.tracks[2]
        if getattr(message, "channel", None) is not None
    }
    assert second_channels == {1}
    # Meta events survive in the conductor track.
    meta_types = {message.type for message in assembled.tracks[0] if message.is_meta}
    assert {"set_tempo", "time_signature"} <= meta_types


def test_assembled_file_keeps_one_parsed_track_per_voice() -> None:
    """Contract B: one file track = one `@tonejs/midi` track, program first.

    The trainer counts `?track=` in its own parser's list, so this is the
    invariant `assemble()` exists to keep: it breaks as soon as a voice track
    carries a second program change, starts with a CC event or keeps a sysex.
    The file is built from a GM-shaped upload (CC and sysex before the program),
    which is exactly the shape that used to create a split.
    """
    data = midi_bytes(
        meta_track(),
        realistic_voice(0, [64, 66], name="Lead"),
        realistic_voice(1, [40], name="Bass", program=33),
    )
    parsed = imports_service.parse_bytes(data)
    selection = imports_service.validate_selection(parsed, ["1:0", "2:1"], "2:1")
    assembled = mido.MidiFile(
        file=io.BytesIO(imports_service.assemble(parsed, selection))
    )

    # The first track is the conductor: meta only, no channel events at all.
    conductor = assembled.tracks[0]
    assert all(message.is_meta for message in conductor)
    assert {"set_tempo", "time_signature"} <= {message.type for message in conductor}

    # One file track per selected voice, in file order, holding one (track,
    # channel) pair and exactly one program change, first and at time 0.
    assert len(assembled.tracks) == 1 + len(selection.voices)
    for file_track, voice in zip(assembled.tracks[1:], selection.voices, strict=True):
        channel_events = [
            message
            for message in file_track
            if getattr(message, "channel", None) is not None
        ]
        assert {message.channel for message in channel_events} == {voice.channel}
        assert [message.type for message in channel_events].count("program_change") == 1
        assert channel_events[0].type == "program_change"
        assert channel_events[0].time == 0
        assert not any(message.type == "sysex" for message in file_track)

    # What the trainer's parser makes of it: no split, so one track per voice.
    assert len(trainer_tracks(assembled)) == len(selection.voices)


def test_assembled_voices_keep_the_trainer_track_index(authed_client) -> None:
    """`display_index - 1` has to be the voice the trainer shows."""
    data = midi_bytes(
        meta_track(),
        realistic_voice(0, [64, 66], name="Lead"),
        realistic_voice(1, [40], name="Bass", program=33),
    )
    draft = upload(authed_client, data).json()
    track = confirm(authed_client, draft["id"], ["1:0", "2:1"], "2:1").json()
    assert track["import"]["display_index"] == 2

    download = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assembled = mido.MidiFile(file=io.BytesIO(download.content))

    for voice_track_file in assembled.tracks[1:]:
        programs = [m for m in voice_track_file if m.type == "program_change"]
        # One program per voice, set before any CC: @tonejs/midi then keeps the
        # voice in one track instead of splitting it and shifting the indices.
        assert len(programs) == 1
        assert programs[0].time == 0
        first_channel = next(
            m for m in voice_track_file if getattr(m, "channel", None) is not None
        )
        assert first_channel.type == "program_change"
        # Sysex belongs to no channel and would break the per-voice filter.
        assert not any(m.type == "sysex" for m in voice_track_file)

    parsed = trainer_tracks(assembled)
    assert len(parsed) == 2
    chosen = parsed[track["import"]["display_index"] - 1]
    chosen_channels = {
        m.channel for m in chosen if getattr(m, "channel", None) is not None
    }
    assert chosen_channels == {1}
    assert any(m.type == "note_on" for m in chosen)


def test_imported_download_keeps_the_file_tempo(authed_client) -> None:
    """The uploaded tempo already lives in the file; the hub must not rewrite it."""
    data = midi_bytes(meta_track(tempo=400_000), voice_track(0, [64]))
    draft = upload(authed_client, data).json()
    track = confirm(authed_client, draft["id"], ["1:0"], "1:0").json()

    download = authed_client.get(f"/api/tracks/{track['id']}/midi")
    parsed = mido.MidiFile(file=io.BytesIO(download.content))
    tempos = [m.tempo for m in parsed if m.type == "set_tempo"]
    assert tempos == [400_000]


def test_confirm_drops_unselected_voices(authed_client) -> None:
    draft = upload(authed_client, two_voice_file()).json()
    track = confirm(authed_client, draft["id"], ["2:1"], "2:1").json()

    # Display index counts the conductor track, so the only voice is 1.
    assert track["import"]["display_index"] == 1
    assert track["import"]["included_voices"] == 1
    assert track["import"]["source_voices"] == 2
    assert track["notes_count"] == 1

    download = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assembled = mido.MidiFile(file=io.BytesIO(download.content))
    assert len(assembled.tracks) == 2
    channels = {
        message.channel
        for track in assembled.tracks
        for message in track
        if getattr(message, "channel", None) is not None
    }
    assert channels == {1}


def test_repeated_import_returns_the_stored_track(authed_client) -> None:
    data = two_voice_file()
    first = confirm(
        authed_client, upload(authed_client, data).json()["id"], ["1:0"], "1:0"
    )
    assert first.status_code == 201

    second = confirm(
        authed_client, upload(authed_client, data).json()["id"], ["1:0"], "1:0"
    )
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]

    # A different selection is a different import.
    third = confirm(
        authed_client, upload(authed_client, data).json()["id"], ["1:0", "2:1"], "2:1"
    )
    assert third.status_code == 201
    assert third.json()["id"] != first.json()["id"]


def test_invalid_selection_is_rejected(authed_client) -> None:
    draft = upload(authed_client, two_voice_file()).json()

    unknown = confirm(authed_client, draft["id"], ["9:9"], "9:9")
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "import_invalid_selection"

    empty = confirm(authed_client, draft["id"], [], "1:0")
    assert empty.status_code == 422
    assert empty.json()["code"] == "import_invalid_selection"

    display_outside = confirm(authed_client, draft["id"], ["0:1"], "1:1")
    assert display_outside.json()["code"] == "import_invalid_selection"

    drums = midi_bytes(meta_track(), voice_track(9, [36], program=0))
    drum_draft = upload(authed_client, drums).json()
    drum_display = confirm(authed_client, drum_draft["id"], ["1:9"], "1:9")
    assert drum_display.json()["code"] == "import_invalid_selection"


def test_imported_track_is_public_and_stays_in_the_library(authed_client, db) -> None:
    draft = upload(authed_client, two_voice_file()).json()
    track = confirm(authed_client, draft["id"], ["1:0", "2:1"], "2:1").json()
    assert db.scalar(select(ImportedTrack).where(ImportedTrack.id == track["id"]))

    page = authed_client.get("/api/tracks?scope=mine").json()
    assert [item["id"] for item in page["items"]] == [track["id"]]
    assert page["items"][0]["kind"] == "imported"
    assert page["items"][0]["import"]["included_voices"] == 2

    # Any signed-in visitor can fetch the public MIDI file.
    register(authed_client, username="visitor", email="visitor@example.com")
    download = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assert download.status_code == 200
    assert download.content[:4] == b"MThd"


def test_import_hash_is_order_insensitive() -> None:
    sha = uuid.uuid4().hex
    assert imports_service.build_import_hash(
        sha, ["1:0", "2:1"], "2:1"
    ) == imports_service.build_import_hash(sha, ["2:1", "1:0"], "2:1")
    # The display voice is part of the identity: same voices, other fretboard.
    assert imports_service.build_import_hash(
        sha, ["1:0", "2:1"], "1:0"
    ) != imports_service.build_import_hash(sha, ["1:0", "2:1"], "2:1")
