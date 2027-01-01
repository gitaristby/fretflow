"""Joined track rows (base + detail), the shared listing and `likes`."""

from __future__ import annotations

import io
import uuid
from datetime import timedelta
from pathlib import Path

import mido
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.time import utcnow
from app.models.generated_track import GeneratedTrack
from app.models.imported_track import ImportedTrack
from app.models.like import Like
from app.models.track import KIND_GENERATED, KIND_IMPORTED, Track
from app.models.user import User
from app.services import storage
from app.services import tracks as tracks_service

from .conftest import CSRF_HEADERS, register

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": 4242}


def _generate(client, **overrides):
    payload = {**PARAMS, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    # A generation is a preview; the listings below hold saved tracks only.
    saved = client.post(
        f"/api/tracks/{response.json()['id']}/save", headers=CSRF_HEADERS
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _owner_id(client) -> int:
    return client.get("/api/auth/me").json()["id"]


def _seed_imported(
    db,
    owner_id: int,
    *,
    title: str = "Uploaded tune",
    created_at=None,
    track_id: str | None = None,
    selection_json: str = '{"include": ["0:0"], "display": "0:0"}',
) -> ImportedTrack:
    """Insert an imported row the way the import task will."""
    row = ImportedTrack(
        id=track_id or str(uuid.uuid4()),
        owner_id=owner_id,
        title=title,
        original_name=f"{title}.mid",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        selection_json=selection_json,
        display_index=0,
        source_voices=1,
        bpm=120.5,
        time_signature="4/4",
        notes_count=42,
        secs=31.5,
        import_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        created_at=created_at or utcnow(),
    )
    db.add(row)
    db.commit()
    return row


def _write_midi(track_id: str) -> Path:
    path = storage.midi_dir() / f"{track_id}.mid"
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    track = mido.MidiTrack()
    midi.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name="Guitar", time=0))
    track.append(mido.MetaMessage("end_of_track", time=0))
    buffer = io.BytesIO()
    midi.save(file=buffer)
    path.write_bytes(buffer.getvalue())
    return path


def test_listing_mixes_both_kinds_in_creation_order(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    first = _generate(authed_client, seed=1)
    imported = _seed_imported(
        db, owner_id, title="Upload", created_at=utcnow() + timedelta(seconds=5)
    )
    last = _generate(authed_client, seed=2)

    page = authed_client.get("/api/tracks?scope=mine&limit=10").json()
    assert [item["id"] for item in page["items"]] == [
        imported.id,
        last["id"],
        first["id"],
    ]
    assert [item["kind"] for item in page["items"]] == [
        "imported",
        "generated",
        "generated",
    ]
    assert page["total"] == 3

    # Imported rows report their own payload instead of generator parameters.
    imported_out = page["items"][0]
    assert imported_out["import"]["original_name"] == "Upload.mid"
    assert imported_out["import"]["source_voices"] == 1
    assert imported_out["bpm"] == 120.5
    assert "seed" not in imported_out
    assert page["items"][1]["seed"] == "2"


def test_listing_pagination_keeps_the_union_order(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    generated_a = _generate(authed_client, seed=1)
    imported = _seed_imported(db, owner_id, created_at=utcnow() + timedelta(seconds=5))
    generated_b = _generate(authed_client, seed=2)

    first = authed_client.get("/api/tracks?scope=mine&limit=2&offset=0").json()
    rest = authed_client.get("/api/tracks?scope=mine&limit=2&offset=2").json()

    seen = [item["id"] for item in first["items"] + rest["items"]]
    assert seen == [imported.id, generated_b["id"], generated_a["id"]]
    assert len(set(seen)) == 3
    assert first["total"] == rest["total"] == 3


def test_find_any_returns_the_concrete_kind(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    generated = _generate(authed_client)
    imported = _seed_imported(db, owner_id)

    row = tracks_service.find_any(db, generated["id"])
    assert isinstance(row, GeneratedTrack)
    assert row.kind == KIND_GENERATED

    row = tracks_service.find_any(db, imported.id)
    assert isinstance(row, ImportedTrack)
    assert row.kind == KIND_IMPORTED

    assert tracks_service.find_any(db, str(uuid.uuid4())) is None


def test_deleting_a_row_removes_the_base_and_detail(authed_client, db) -> None:
    """The joined hierarchy deletes both rows, so no orphan detail is left."""
    generated = _generate(authed_client)

    row = db.get(Track, generated["id"])
    assert row is not None
    db.delete(row)
    db.commit()

    assert db.get(Track, generated["id"]) is None
    detail = GeneratedTrack.__table__
    remaining = db.scalar(
        select(func.count()).select_from(detail).where(detail.c.id == generated["id"])
    )
    assert remaining == 0


def test_deleting_a_row_removes_its_midi_file(authed_client, db) -> None:
    """The listener lives in `services.storage`, so importing it is enough."""
    generated = _generate(authed_client)
    path = storage.midi_path(generated["id"])
    assert path.is_file()

    row = db.get(Track, generated["id"])
    assert row is not None
    db.delete(row)
    db.commit()

    assert not path.is_file()


def test_deleting_the_owner_removes_the_files(authed_client, db) -> None:
    """A cascade from `users` reaches the track listener, so files go too."""
    owner_id = _owner_id(authed_client)
    generated = _generate(authed_client)
    imported = _seed_imported(db, owner_id)
    _write_midi(generated["id"])
    _write_midi(imported.id)

    user = db.get(User, owner_id)
    db.delete(user)
    db.commit()

    assert db.get(Track, generated["id"]) is None
    assert not storage.midi_path(generated["id"]).is_file()
    assert not storage.midi_path(imported.id).is_file()


def test_damaged_selection_reports_no_included_voices(authed_client, db) -> None:
    """A row damaged on disk must not turn the whole listing into a `500`."""
    owner_id = _owner_id(authed_client)
    imported = _seed_imported(db, owner_id, selection_json="{not json")
    _write_midi(imported.id)

    card = authed_client.get(f"/api/tracks/{imported.id}")
    assert card.status_code == 200, card.text
    summary = card.json()["import"]
    assert summary["included_voices"] == 0
    assert summary["source_voices"] == 1

    page = authed_client.get("/api/tracks?scope=mine&limit=10")
    assert page.status_code == 200, page.text
    listed = [item for item in page.json()["items"] if item["id"] == imported.id]
    assert listed[0]["import"]["included_voices"] == 0


def test_imported_track_is_public_and_mutable(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    imported = _seed_imported(db, owner_id, title="Recording")
    _write_midi(imported.id)

    card = authed_client.get(f"/api/tracks/{imported.id}")
    assert card.status_code == 200
    assert card.json()["kind"] == "imported"
    assert card.json()["midi_url"] == f"/api/tracks/{imported.id}/midi/download"

    renamed = authed_client.patch(
        f"/api/tracks/{imported.id}",
        json={"title": "  Better name  "},
        headers=CSRF_HEADERS,
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Better name"
    assert renamed.json()["import"]["original_name"] == "Recording.mid"

    midi = authed_client.get(f"/api/tracks/{imported.id}/midi/download")
    assert midi.status_code == 200
    assert midi.content[:4] == b"MThd"
    assert midi.headers["content-disposition"].endswith('"Better_name.mid"')

    other = authed_client.delete(f"/api/tracks/{imported.id}", headers=CSRF_HEADERS)
    assert other.status_code == 204
    assert authed_client.get(f"/api/tracks/{imported.id}").status_code == 404


def test_imported_track_is_owner_scoped(authed_client, db, client) -> None:
    owner_id = _owner_id(authed_client)
    imported = _seed_imported(db, owner_id)

    register(client, username="stranger", email="stranger@example.com")
    rename = client.patch(
        f"/api/tracks/{imported.id}",
        json={"title": "Mine now"},
        headers=CSRF_HEADERS,
    )
    assert rename.status_code == 403
    assert client.get(f"/api/tracks/{imported.id}").status_code == 200


def _like(user_id: int, track_id: str) -> Like:
    return Like(user_id=user_id, track_id=track_id)


def test_likes_point_at_one_track_row(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)

    # A like without a track, and a like on a track that does not exist, are
    # both rejected by the database, whatever the track kind.
    db.add(Like(user_id=owner_id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(_like(owner_id, str(uuid.uuid4())))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_likes_are_unique_per_user_and_target(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    generated = _generate(authed_client)
    imported = _seed_imported(db, owner_id)

    db.add(_like(owner_id, generated["id"]))
    db.add(_like(owner_id, imported.id))
    db.commit()

    db.add(_like(owner_id, generated["id"]))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    db.add(_like(owner_id, imported.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_deleting_a_track_cascades_to_likes(authed_client, db) -> None:
    owner_id = _owner_id(authed_client)
    generated = _generate(authed_client)
    imported = _seed_imported(db, owner_id)
    db.add(_like(owner_id, generated["id"]))
    db.add(_like(owner_id, imported.id))
    db.commit()
    assert db.scalar(select(func.count()).select_from(Like)) == 2

    assert (
        authed_client.delete(
            f"/api/tracks/{generated['id']}", headers=CSRF_HEADERS
        ).status_code
        == 204
    )
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Like)) == 1
    remaining = db.scalars(select(Like)).one()
    assert remaining.track_id == imported.id

    # The imported row is reachable through the shared delete endpoint too.
    assert (
        authed_client.delete(
            f"/api/tracks/{imported.id}", headers=CSRF_HEADERS
        ).status_code
        == 204
    )
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Like)) == 0
