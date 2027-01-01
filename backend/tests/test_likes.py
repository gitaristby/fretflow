"""Like/unlike toggles, counters and the anti-spam guard."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session as OrmSession

from app.core.config import get_settings
from app.core.time import utcnow
from app.models.imported_track import ImportedTrack

from .conftest import CSRF_HEADERS, new_client, register

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": 4242}


def _generate(client, **overrides):
    payload = {**PARAMS, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    # A generation is a preview and previews are not likeable; save it first.
    saved = client.post(
        f"/api/tracks/{response.json()['id']}/save", headers=CSRF_HEADERS
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _owner_id(client) -> int:
    return client.get("/api/auth/me").json()["id"]


def _seed_imported(db: OrmSession, owner_id: int) -> ImportedTrack:
    row = ImportedTrack(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        title="Uploaded tune",
        original_name="Uploaded tune.mid",
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        selection_json='{"include": ["0:0"], "display": "0:0"}',
        display_index=0,
        source_voices=1,
        bpm=120.5,
        time_signature="4/4",
        notes_count=42,
        secs=31.5,
        import_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        created_at=utcnow(),
    )
    db.add(row)
    db.commit()
    return row


def test_like_roundtrip(authed_client) -> None:
    track = _generate(authed_client)
    assert track["likes_count"] == 0
    assert track["liked"] is False

    liked = authed_client.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert liked.status_code == 201, liked.text
    assert liked.json() == {"liked": True, "likes_count": 1}

    fetched = authed_client.get(f"/api/tracks/{track['id']}").json()
    assert fetched["likes_count"] == 1
    assert fetched["liked"] is True

    # The second POST is idempotent: 200 and the same state.
    again = authed_client.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert again.status_code == 200, again.text
    assert again.json() == {"liked": True, "likes_count": 1}

    listing = authed_client.get("/api/tracks?scope=mine").json()
    assert listing["items"][0]["likes_count"] == 1
    assert listing["items"][0]["liked"] is True

    # DELETE has no body (205) and is idempotent too.
    removed = authed_client.delete(
        f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
    )
    assert removed.status_code == 205
    assert removed.content == b""

    fetched = authed_client.get(f"/api/tracks/{track['id']}").json()
    assert fetched["likes_count"] == 0
    assert fetched["liked"] is False

    removed = authed_client.delete(
        f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
    )
    assert removed.status_code == 205


def test_like_is_per_viewer_but_the_count_is_shared(authed_client) -> None:
    track = _generate(authed_client)
    authed_client.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)

    other = new_client()
    register(other, username="other", email="other@example.com")

    # Anonymous readers see the public count but never `liked`.
    guest = new_client()
    card = guest.get(f"/api/tracks/{track['id']}").json()
    assert card["likes_count"] == 1
    assert card["liked"] is False

    liked = other.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert liked.status_code == 201
    assert liked.json() == {"liked": True, "likes_count": 2}

    owner_view = authed_client.get(f"/api/tracks/{track['id']}").json()
    other_view = other.get(f"/api/tracks/{track['id']}").json()
    assert owner_view["likes_count"] == other_view["likes_count"] == 2
    assert owner_view["liked"] is other_view["liked"] is True

    other.delete(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert authed_client.get(f"/api/tracks/{track['id']}").json()["likes_count"] == 1


def test_imported_tracks_are_likeable(authed_client, db) -> None:
    imported = _seed_imported(db, _owner_id(authed_client))

    liked = authed_client.post(f"/api/tracks/{imported.id}/like", headers=CSRF_HEADERS)
    assert liked.status_code == 201, liked.text
    assert liked.json()["likes_count"] == 1

    card = authed_client.get(f"/api/tracks/{imported.id}").json()
    assert card["kind"] == "imported"
    assert card["likes_count"] == 1
    assert card["liked"] is True

    assert (
        authed_client.delete(
            f"/api/tracks/{imported.id}/like", headers=CSRF_HEADERS
        ).status_code
        == 205
    )


def test_like_requires_authentication(authed_client) -> None:
    track = _generate(authed_client)

    guest = new_client()
    like = guest.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert like.status_code == 401
    assert like.json()["code"] == "unauthorized"

    unlike = guest.delete(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert unlike.status_code == 401


def test_like_rejects_unknown_tracks(authed_client) -> None:
    missing = str(uuid.uuid4())
    for method in (authed_client.post, authed_client.delete):
        response = method(f"/api/tracks/{missing}/like", headers=CSRF_HEADERS)
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "track_not_found"


def test_like_rate_limit(authed_client, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "like_max_per_minute", 2)
    track = _generate(authed_client)

    assert (
        authed_client.post(
            f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
        ).status_code
        == 201
    )
    assert (
        authed_client.delete(
            f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
        ).status_code
        == 205
    )

    blocked = authed_client.post(
        f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
    )
    assert blocked.status_code == 429
    payload = blocked.json()
    assert payload["code"] == "like_rate_limited"
    assert payload["details"]["retry_after"] >= 1


def _like(client, track_id: str) -> None:
    response = client.post(f"/api/tracks/{track_id}/like", headers=CSRF_HEADERS)
    assert response.status_code in (200, 201), response.text


def test_liked_scope_requires_authentication() -> None:
    guest = new_client()
    response = guest.get("/api/tracks?scope=liked")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_liked_scope_rejects_filters(authed_client) -> None:
    """The liked list is paged and private; filters belong to the catalog."""
    for query in ("key=C", "mode=major", "bpm_min=80", "strings=4"):
        response = authed_client.get(f"/api/tracks?scope=liked&{query}")
        assert response.status_code == 400, (query, response.text)
        assert response.json()["code"] == "unsupported_filter"


def test_liked_scope_orders_by_like_time(authed_client) -> None:
    """An old track liked last comes first: the list is about likes, not tracks."""
    older = _generate(authed_client, seed=1)
    newer = _generate(authed_client, seed=2)

    _like(authed_client, newer["id"])
    _like(authed_client, older["id"])

    page = authed_client.get("/api/tracks?scope=liked").json()
    assert page["total"] == 2
    assert [item["id"] for item in page["items"]] == [older["id"], newer["id"]]
    assert all(item["liked"] for item in page["items"])


def test_liked_scope_mixes_own_and_foreign_tracks(authed_client) -> None:
    mine = _generate(authed_client)
    other = new_client()
    register(other, username="other", email="other@example.com")
    foreign = _generate(other)

    _like(authed_client, foreign["id"])
    _like(authed_client, mine["id"])

    page = authed_client.get("/api/tracks?scope=liked").json()
    assert {item["id"] for item in page["items"]} == {mine["id"], foreign["id"]}

    # Likes are per viewer: the other user has liked nothing, and the foreign
    # track is not in this user's own library either.
    assert other.get("/api/tracks?scope=liked").json()["items"] == []
    own = authed_client.get("/api/tracks?scope=mine").json()["items"]
    assert [item["id"] for item in own] == [mine["id"]]


def test_liked_scope_pagination(authed_client) -> None:
    tracks = [_generate(authed_client, seed=seed) for seed in (1, 2, 3)]
    for track in tracks:
        _like(authed_client, track["id"])

    first = authed_client.get("/api/tracks?scope=liked&limit=2&offset=0").json()
    rest = authed_client.get("/api/tracks?scope=liked&limit=2&offset=2").json()

    assert first["total"] == rest["total"] == 3
    assert len(first["items"]) == 2
    assert len(rest["items"]) == 1
    assert [item["id"] for item in first["items"]] == [
        tracks[2]["id"],
        tracks[1]["id"],
    ]
    assert {item["id"] for item in first["items"]} & {
        item["id"] for item in rest["items"]
    } == set()


def test_unliked_track_leaves_the_liked_scope(authed_client) -> None:
    track = _generate(authed_client)
    _like(authed_client, track["id"])

    removed = authed_client.delete(
        f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS
    )
    assert removed.status_code == 205

    page = authed_client.get("/api/tracks?scope=liked").json()
    assert page["items"] == []
    assert page["total"] == 0
