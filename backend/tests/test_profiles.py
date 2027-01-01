"""Public user pages: profile header, track list and the derived event feed."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session as OrmSession

from app.models.imported_track import ImportedTrack

from .conftest import CSRF_HEADERS, new_client, register

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": 4242}


def _generate(client, **overrides) -> dict:
    payload = {**PARAMS, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    # A generation is a preview; the profile lists saved tracks only.
    saved = client.post(
        f"/api/tracks/{response.json()['id']}/save", headers=CSRF_HEADERS
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _me(client) -> dict:
    return client.get("/api/auth/me").json()


def _add_imported(
    db: OrmSession,
    owner_id: int,
    *,
    title: str = "Imported tune",
    created_at: datetime | None = None,
) -> ImportedTrack:
    track = ImportedTrack(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        title=title,
        original_name=f"{title}.mid",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        selection_json=json.dumps({"include": ["0:0"], "display": "0:0"}),
        display_index=0,
        source_voices=1,
        bpm=120.0,
        time_signature="4/4",
        notes_count=10,
        secs=12.0,
        import_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        created_at=created_at or datetime.now(timezone.utc),
    )
    db.add(track)
    db.commit()
    db.refresh(track)
    return track


def _like(client, track_id: str) -> dict:
    response = client.post(f"/api/tracks/{track_id}/like", headers=CSRF_HEADERS)
    assert response.status_code in (200, 201), response.text
    return response.json()


def _feed(client, username: str, query: str = "") -> dict:
    suffix = f"?{query}" if query else ""
    response = client.get(f"/api/users/{username}/feed{suffix}")
    assert response.status_code == 200, response.text
    return response.json()


def _tracks(client, username: str, query: str = "") -> dict:
    suffix = f"?{query}" if query else ""
    response = client.get(f"/api/users/{username}/tracks{suffix}")
    assert response.status_code == 200, response.text
    return response.json()


def test_profile_is_public_case_insensitive_and_counts_both_kinds(
    authed_client, db
) -> None:
    me = _me(authed_client)
    _generate(authed_client)
    _add_imported(db, me["id"])

    guest = new_client()
    response = guest.get("/api/users/GUITARIST")
    assert response.status_code == 200, response.text
    profile = response.json()
    assert profile["username"] == "guitarist"
    assert profile["id"] == me["id"]
    assert profile["tracks_count"] == 2


def test_profile_unknown_user_is_404(client) -> None:
    response = client.get("/api/users/nobody")
    assert response.status_code == 404
    assert response.json()["code"] == "user_not_found"
    assert client.get("/api/users/nobody/feed").status_code == 404
    assert client.get("/api/users/nobody/tracks").status_code == 404


def test_user_tracks_include_generated_and_imported_newest_first(
    authed_client, db
) -> None:
    me = _me(authed_client)
    older = _generate(authed_client, seed=1)
    # An imported row dated in the past must sort after the fresh generation.
    imported = _add_imported(
        db,
        me["id"],
        title="Old upload",
        created_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )

    page = _tracks(authed_client, "guitarist")
    assert page["total"] == 2
    assert [item["kind"] for item in page["items"]] == ["generated", "imported"]
    assert page["items"][0]["id"] == older["id"]
    assert page["items"][1]["id"] == imported.id

    # Offset-based pagination keeps the same deterministic order.
    first = _tracks(authed_client, "guitarist", "limit=1&offset=0")
    second = _tracks(authed_client, "guitarist", "limit=1&offset=1")
    assert first["items"][0]["id"] == older["id"]
    assert second["items"][0]["id"] == imported.id
    assert first["total"] == second["total"] == 2


def test_guest_sees_user_tracks_without_like_state(authed_client) -> None:
    track = _generate(authed_client)
    _like(authed_client, track["id"])

    guest = new_client()
    page = _tracks(guest, "guitarist")
    assert page["items"][0]["likes_count"] == 1
    assert page["items"][0]["liked"] is False

    # The owner sees the same track marked as liked.
    own = _tracks(authed_client, "guitarist")
    assert own["items"][0]["liked"] is True


def test_feed_reports_creation_and_likes_newest_first(authed_client, db) -> None:
    # Another user's track, so the like event has a foreign owner.
    other = new_client()
    register(other, username="bob", email="bob@example.com")
    foreign = _generate(other)

    me = _me(authed_client)
    generated = _generate(authed_client, seed=7)
    _add_imported(
        db,
        me["id"],
        title="Old upload",
        created_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    _like(authed_client, foreign["id"])

    feed = _feed(authed_client, "guitarist")
    assert feed["total"] == 3
    assert [item["action"] for item in feed["items"]] == [
        "liked",
        "created",
        "created",
    ]
    # The imported track is the oldest event and carries its own payload.
    imported_event = feed["items"][2]
    assert imported_event["track"]["kind"] == "imported"
    assert imported_event["track"]["import"]["original_name"] == "Old upload.mid"
    assert "soundfont_url" in imported_event["track"]
    assert feed["items"][1]["track"]["id"] == generated["id"]

    like_event = feed["items"][0]
    assert like_event["id"] == f"liked:{foreign['id']}"
    assert like_event["track"]["owner"]["username"] == "bob"
    assert like_event["track"]["likes_count"] == 1
    assert like_event["track"]["liked"] is True

    # Event time is the like time, not the track's creation time.
    created_at = [item["created_at"] for item in feed["items"]]
    assert created_at == sorted(created_at, reverse=True)


def test_deleted_track_disappears_from_every_feed(authed_client) -> None:
    other = new_client()
    register(other, username="bob", email="bob@example.com")
    foreign = _generate(other)
    _like(authed_client, foreign["id"])

    assert _feed(authed_client, "guitarist")["items"][0]["action"] == "liked"
    assert _feed(authed_client, "bob")["items"][0]["action"] == "created"
    assert _feed(authed_client, "guitarist")["total"] == 1

    # Only the owner may delete the track.
    response = other.delete(f"/api/tracks/{foreign['id']}", headers=CSRF_HEADERS)
    assert response.status_code == 204

    # The like row cascades with the track, so both sides lose the event.
    assert _feed(authed_client, "guitarist")["total"] == 0
    assert _feed(authed_client, "bob")["total"] == 0


def test_unlike_removes_the_like_event(authed_client) -> None:
    other = new_client()
    register(other, username="bob", email="bob@example.com")
    foreign = _generate(other)
    _like(authed_client, foreign["id"])

    assert _feed(authed_client, "guitarist")["total"] == 1
    response = authed_client.delete(
        f"/api/tracks/{foreign['id']}/like", headers=CSRF_HEADERS
    )
    assert response.status_code == 205
    assert _feed(authed_client, "guitarist")["total"] == 0


def test_feed_is_paged_and_empty_for_a_quiet_user(authed_client) -> None:
    for seed in (1, 2, 3):
        _generate(authed_client, seed=seed)

    page = _feed(authed_client, "guitarist", "limit=2&offset=0")
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["limit"] == 2
    assert page["offset"] == 0

    tail = _feed(authed_client, "guitarist", "limit=2&offset=2")
    assert len(tail["items"]) == 1
    assert {item["id"] for item in page["items"]} & {
        item["id"] for item in tail["items"]
    } == set()

    quiet = new_client()
    register(quiet, username="quiet", email="quiet@example.com")
    assert _feed(quiet, "quiet") == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }
