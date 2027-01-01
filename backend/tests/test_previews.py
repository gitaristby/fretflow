"""Generated previews: a melody before it is added to a library.

`POST /api/tracks` writes a draft: the row and the MIDI file exist, so the
result card plays, practises, renames and downloads the melody, but every
listing skips it and every social action refuses it. `POST
/api/tracks/{id}/save` turns the same row into a library track.

The rules under test: a preview belongs to its owner only, only the newest
preview of a user is kept, an old preview is swept with its file, and saving is
idempotent.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy.orm import Session as OrmSession

from app.core.time import utcnow
from app.models.imported_track import ImportedTrack
from app.services import storage
from app.services import tracks as tracks_service

from .conftest import CSRF_HEADERS, DATA_DIR, new_client, register

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": "4242"}


def _generate(client, **overrides) -> dict:
    payload = {**PARAMS, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def _save(client, track_id: str):
    return client.post(f"/api/tracks/{track_id}/save", headers=CSRF_HEADERS)


def _library(client) -> list[str]:
    items = client.get("/api/tracks?scope=mine&limit=100").json()["items"]
    return [item["id"] for item in items]


def _midi_file(track_id: str):
    return DATA_DIR / "midi" / f"{track_id}.mid"


def test_generation_is_a_preview(authed_client) -> None:
    track = _generate(authed_client)

    assert track["saved"] is False
    # The preview is complete: it can be played, practised and downloaded.
    assert _midi_file(track["id"]).is_file()
    assert authed_client.get(f"/api/tracks/{track['id']}").status_code == 200
    midi = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assert midi.status_code == 200
    assert midi.content[:4] == b"MThd"
    assert authed_client.get(f"/api/tracks/{track['id']}/layout").status_code == 200

    # ... but it is in no list and it is not social.
    assert _library(authed_client) == []
    assert authed_client.get("/api/tracks?scope=liked").json()["total"] == 0
    assert authed_client.get("/api/tracks?scope=catalog").json()["total"] == 0
    profile = authed_client.get("/api/users/guitarist").json()
    assert profile["tracks_count"] == 0
    feed = authed_client.get("/api/users/guitarist/feed").json()
    assert feed["total"] == 0

    like = authed_client.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert like.status_code == 404
    assert like.json()["code"] == "track_not_found"

    take = authed_client.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert take.status_code == 404


def test_a_preview_is_readable_by_its_owner_only(authed_client) -> None:
    track = _generate(authed_client)

    other = new_client()
    register(other, username="other", email="other@example.com")

    for suffix in ("", "/midi", "/midi/download", "/layout", "/musicxml", "/gp"):
        response = other.get(f"/api/tracks/{track['id']}{suffix}")
        assert response.status_code == 404, suffix
        assert response.json()["code"] == "track_not_found"

    # Somebody else's preview cannot be renamed, deleted, saved or taken.
    assert (
        other.patch(
            f"/api/tracks/{track['id']}",
            json={"title": "Mine now"},
            headers=CSRF_HEADERS,
        ).status_code
        == 404
    )
    assert (
        other.delete(f"/api/tracks/{track['id']}", headers=CSRF_HEADERS).status_code
        == 404
    )
    assert _save(other, track["id"]).status_code == 404
    assert (
        other.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS).status_code
        == 404
    )
    assert (
        other.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS).status_code
        == 404
    )


def test_save_moves_the_same_row_into_the_library(authed_client) -> None:
    track = _generate(authed_client)

    saved = _save(authed_client, track["id"])
    assert saved.status_code == 200, saved.text
    card = saved.json()
    assert card["id"] == track["id"]
    assert card["saved"] is True
    assert card["visibility"] == "public"
    # The library is ordered by `created_at`, so the saved track is on top.
    assert _library(authed_client) == [track["id"]]
    assert authed_client.get("/api/users/guitarist").json()["tracks_count"] == 1

    # The file is the same one: saving is not a copy.
    assert _midi_file(track["id"]).is_file()

    # A repeated save answers `200` with the row unchanged.
    again = _save(authed_client, track["id"])
    assert again.status_code == 200
    assert again.json()["created_at"] == card["created_at"]

    # A saved track is social: it is likeable and takeable (by somebody else).
    assert (
        authed_client.post(
            f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
        ).status_code
        == 201
    )


def test_rename_before_saving_keeps_the_title(authed_client) -> None:
    track = _generate(authed_client)
    renamed = authed_client.patch(
        f"/api/tracks/{track['id']}",
        json={"title": "Night riff"},
        headers=CSRF_HEADERS,
    )
    assert renamed.status_code == 200, renamed.text

    saved = _save(authed_client, track["id"]).json()
    assert saved["title"] == "Night riff"


def test_only_the_last_preview_is_kept(authed_client) -> None:
    first = _generate(authed_client, seed=1)
    second = _generate(authed_client, seed=2)

    assert first["id"] != second["id"]
    # The previous preview is unreachable, and its file went with the row.
    assert authed_client.get(f"/api/tracks/{first['id']}").status_code == 404
    assert not _midi_file(first["id"]).is_file()
    assert authed_client.get(f"/api/tracks/{second['id']}").status_code == 200
    assert _library(authed_client) == []


def test_saved_track_survives_the_next_generation(authed_client) -> None:
    saved = _generate(authed_client, seed=1)
    assert _save(authed_client, saved["id"]).status_code == 200

    _generate(authed_client, seed=2)

    assert _library(authed_client) == [saved["id"]]
    assert _midi_file(saved["id"]).is_file()


def test_same_parameters_return_the_existing_row(authed_client) -> None:
    first = _generate(authed_client)
    again = authed_client.post("/api/tracks", json={**PARAMS}, headers=CSRF_HEADERS)
    assert again.status_code == 200, again.text
    assert again.json()["id"] == first["id"]
    assert again.json()["saved"] is False

    _save(authed_client, first["id"])
    after = authed_client.post("/api/tracks", json={**PARAMS}, headers=CSRF_HEADERS)
    assert after.status_code == 200
    assert after.json()["id"] == first["id"]
    assert after.json()["saved"] is True


def test_stale_previews_are_swept_with_their_files(authed_client, db) -> None:
    track = _generate(authed_client)
    assert _midi_file(track["id"]).is_file()

    removed = tracks_service.cleanup_drafts(db, now=utcnow() + timedelta(hours=4))
    db.commit()

    assert removed == 1
    assert not storage.midi_path(track["id"]).is_file()
    assert authed_client.get(f"/api/tracks/{track['id']}").status_code == 404


def test_a_fresh_preview_is_not_swept(authed_client, db) -> None:
    track = _generate(authed_client)

    assert tracks_service.cleanup_drafts(db) == 0
    assert authed_client.get(f"/api/tracks/{track['id']}").status_code == 200


def test_save_rejects_an_imported_track(authed_client, db: OrmSession) -> None:
    me = authed_client.get("/api/auth/me").json()
    imported = ImportedTrack(
        id=str(uuid.uuid4()),
        owner_id=me["id"],
        title="Uploaded tune",
        original_name="uploaded.mid",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        selection_json=json.dumps({"include": ["0:0"], "display": "0:0"}),
        display_index=0,
        source_voices=1,
        bpm=120.0,
        time_signature="4/4",
        notes_count=10,
        secs=12.0,
        import_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        created_at=utcnow(),
    )
    db.add(imported)
    db.commit()

    response = _save(authed_client, imported.id)
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_kind"
