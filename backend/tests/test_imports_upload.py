"""Upload endpoint: reading, structural checks, limits and quotas."""

from __future__ import annotations

import mido
import pytest

from app.core.config import get_settings
from app.services import soundfonts

from .midi_builders import (
    TICKS,
    confirm,
    meta_track,
    midi_bytes,
    two_voice_file,
    upload,
    voice_track,
)


@pytest.fixture
def settings_override(monkeypatch):
    """Mutate the cached settings object for a single test."""
    settings = get_settings()

    def apply(**values):
        for key, value in values.items():
            monkeypatch.setattr(settings, key, value, raising=False)

    return apply


def test_upload_creates_private_draft(authed_client) -> None:
    response = upload(authed_client, two_voice_file())
    assert response.status_code == 201, response.text
    draft = response.json()
    assert draft["title"] == "My Song"
    assert draft["original_name"] == "My Song.mid"
    assert draft["src"] == f"/api/imports/{draft['id']}/midi"
    assert draft["bytes"] > 0
    # No bank provisioned in tests, so the import page must work without sound.
    assert draft["sf"] is None

    card = authed_client.get(f"/api/imports/{draft['id']}")
    assert card.status_code == 200
    assert card.json()["id"] == draft["id"]

    midi = authed_client.get(f"/api/imports/{draft['id']}/midi")
    assert midi.status_code == 200
    assert midi.headers["content-type"].startswith("audio/midi")
    assert midi.headers["x-content-type-options"] == "nosniff"
    assert midi.headers["cache-control"] == "private, no-store"
    assert midi.headers["content-disposition"].startswith("attachment")
    assert midi.content[:4] == b"MThd"


def test_upload_requires_auth(client) -> None:
    response = upload(client, two_voice_file())
    assert response.status_code == 401


def test_rejects_broken_uploads(authed_client) -> None:
    valid = two_voice_file()

    garbage = upload(authed_client, b"not a midi file at all")
    assert garbage.status_code == 422
    assert garbage.json()["code"] == "bad_midi"

    truncated = upload(authed_client, valid[:-3])
    assert truncated.json()["code"] == "bad_midi"

    type_two = bytearray(valid)
    type_two[8:10] = (2).to_bytes(2, "big")
    format_two = upload(authed_client, bytes(type_two))
    assert format_two.json()["code"] == "midi_format_unsupported"

    many = bytearray(valid)
    many[10:12] = (65).to_bytes(2, "big")
    too_many = upload(authed_client, bytes(many))
    assert too_many.json()["code"] == "too_many_tracks"

    # Only a program change: structure is fine, but there is nothing to play.
    silent = midi_bytes(meta_track(), voice_track(0, []))
    no_notes = upload(authed_client, silent)
    assert no_notes.json()["code"] == "midi_no_notes"


def test_rejects_variable_tempo(authed_client) -> None:
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("set_tempo", tempo=500_000, time=0))
    track.append(mido.Message("note_on", channel=0, note=64, velocity=80, time=0))
    track.append(mido.MetaMessage("set_tempo", tempo=400_000, time=0))
    track.append(mido.Message("note_off", channel=0, note=64, velocity=0, time=TICKS))

    response = upload(authed_client, midi_bytes(track))
    assert response.status_code == 422
    assert response.json()["code"] == "tempo_map_variable"


def test_rejects_too_long_files(authed_client) -> None:
    # 480 ticks per beat at 120 BPM is half a second per beat: three hours is
    # simply a big delta time on the closing note.
    track = mido.MidiTrack()
    track.append(mido.MetaMessage("set_tempo", tempo=500_000, time=0))
    track.append(mido.Message("note_on", channel=0, note=64, velocity=80, time=0))
    track.append(
        mido.Message(
            "note_off", channel=0, note=64, velocity=0, time=3 * 3600 * 2 * TICKS
        )
    )

    response = upload(authed_client, midi_bytes(track))
    assert response.status_code == 422
    assert response.json()["code"] == "too_long"


def test_file_size_limit_is_enforced_while_reading(
    authed_client, settings_override
) -> None:
    settings_override(import_max_bytes=64)
    response = upload(authed_client, two_voice_file())
    assert response.status_code == 413
    assert response.json()["code"] == "file_too_large"


def test_track_quota(authed_client, settings_override) -> None:
    settings_override(import_max_tracks_per_user=1)
    draft = upload(authed_client, two_voice_file()).json()
    assert confirm(authed_client, draft["id"], ["1:0"], "1:0").status_code == 201

    response = upload(authed_client, two_voice_file())
    assert response.status_code == 403
    assert response.json()["code"] == "import_quota"


def test_hourly_upload_limit(authed_client, settings_override) -> None:
    settings_override(import_max_per_hour=1)
    assert upload(authed_client, two_voice_file()).status_code == 201

    response = upload(authed_client, two_voice_file())
    assert response.status_code == 429
    assert response.json()["code"] == "import_rate_limited"


def test_draft_carries_soundfont_url_when_provisioned(
    authed_client, monkeypatch, tmp_path
) -> None:
    library = tmp_path / soundfonts.BANKS_SUBDIR
    library.mkdir()
    (library / "ChaosBank.sf2").write_bytes(b"RIFF-fake-full")
    monkeypatch.setattr(get_settings(), "soundfont_dir", tmp_path, raising=False)
    soundfonts._sha_cache.clear()

    draft = upload(authed_client, two_voice_file()).json()
    assert draft["sf"] is not None
    assert draft["sf"].startswith("/soundfont/full-")
    assert draft["sf"].endswith(".sf2")
    # The import screen may use any instrument, so it always asks for the full GM
    # bank, never the derived `gen` one.
    assert soundfonts.bank_url_for("import") == soundfonts.bank_url("full")
