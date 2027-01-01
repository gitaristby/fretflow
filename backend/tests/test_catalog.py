"""Public catalog of generated tracks: random sample, filters and facets."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import event

from app.core.db import engine
from app.models.generated_track import GeneratedTrack
from app.models.imported_track import ImportedTrack

from .conftest import CSRF_HEADERS, DATA_DIR, new_client, register

BASE = {"bpm": 96, "key": "C", "mode": "major", "bars": 8, "seed": 1}


def _generate(client, **overrides):
    payload = {**BASE, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    # A generation is a preview; the catalog is about saved tracks.
    saved = client.post(
        f"/api/tracks/{response.json()['id']}/save", headers=CSRF_HEADERS
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _catalog(client, query: str = "") -> dict:
    suffix = f"&{query}" if query else ""
    response = client.get(f"/api/tracks?scope=catalog{suffix}")
    assert response.status_code == 200, response.text
    return response.json()


def _add_imported(db, owner_id: int, title: str = "Imported") -> ImportedTrack:
    track = ImportedTrack(
        id=str(uuid.uuid4()),
        owner_id=owner_id,
        title=title,
        visibility="public",
        original_name="imported.mid",
        sha256="a" * 64,
        selection_json=json.dumps({"include": ["0:0"], "display": "0:0"}),
        display_index=1,
        source_voices=1,
        bpm=120.0,
        time_signature="4/4",
        notes_count=10,
        secs=12.0,
        import_hash="b" * 64,
        created_at=datetime.now(timezone.utc),
    )
    db.add(track)
    db.commit()
    db.refresh(track)
    return track


def test_catalog_is_public_and_shows_only_generated(authed_client, db) -> None:
    created = _generate(authed_client, seed=11)
    _generate(authed_client, seed=12)
    me = authed_client.get("/api/auth/me").json()
    _add_imported(db, me["id"])

    guest = new_client()
    page = _catalog(guest, "limit=1")

    assert page["total"] == 2
    assert page["limit"] == 1
    assert page["offset"] == 0
    assert len(page["items"]) == 1
    assert page["items"][0]["kind"] == "generated"
    assert created["id"] in {
        item["id"] for item in _catalog(guest, "limit=100")["items"]
    }


def test_catalog_filters_combine(authed_client) -> None:
    _generate(authed_client, seed=21, key="A", mode="minor", bpm=60, strings=4)
    _generate(authed_client, seed=22, key="C", mode="major", bpm=96, strings=3)
    _generate(authed_client, seed=23, key="A", mode="major", bpm=140, strings=4)
    _generate(authed_client, seed=24, key="A", mode="minor", bpm=100, strings=3)

    assert _catalog(authed_client, "key=A")["total"] == 3
    assert _catalog(authed_client, "mode=minor")["total"] == 2
    assert _catalog(authed_client, "strings=3")["total"] == 2
    assert _catalog(authed_client, "strings=3&strings=4")["total"] == 4
    assert _catalog(authed_client, "bpm_min=80&bpm_max=119")["total"] == 2

    narrowed = _catalog(
        authed_client,
        "key=A&mode=minor&bpm_min=80&bpm_max=119",
    )
    assert narrowed["total"] == 1
    assert narrowed["items"][0]["bpm"] == 100


def test_catalog_rejects_invalid_queries(authed_client) -> None:
    bad_range = authed_client.get("/api/tracks?scope=catalog&bpm_min=120&bpm_max=80")
    assert bad_range.status_code == 422
    assert bad_range.json()["code"] == "validation_error"

    bad_bounds = authed_client.get("/api/tracks?scope=catalog&bpm_min=10")
    assert bad_bounds.status_code == 422

    offset = authed_client.get("/api/tracks?scope=catalog&offset=1")
    assert offset.status_code == 400
    assert offset.json()["code"] == "unsupported_offset"

    filters_with_mine = authed_client.get("/api/tracks?scope=mine&key=A")
    assert filters_with_mine.status_code == 400
    assert filters_with_mine.json()["code"] == "unsupported_filter"

    guest = new_client()
    mine = guest.get("/api/tracks?scope=mine")
    assert mine.status_code == 401
    assert mine.json()["code"] == "unauthorized"


def test_catalog_facets_use_existing_values(authed_client) -> None:
    _generate(authed_client, seed=31, key="A", mode="minor", strings=4)
    _generate(authed_client, seed=32, key="C", mode="major", strings=3)

    guest = new_client()
    facets = guest.get("/api/tracks/catalog/facets")
    assert facets.status_code == 200, facets.text
    body = facets.json()

    assert body["keys"] == ["A", "C"]
    assert body["modes"] == ["major", "minor"]
    assert body["strings"] == [3, 4]


def test_catalog_carries_like_state(authed_client) -> None:
    track = _generate(authed_client, seed=41)

    other = new_client()
    register(other, username="listener", email="listener@example.com")
    liked = other.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert liked.status_code == 201, liked.text

    owner_view = _catalog(authed_client)
    assert owner_view["items"][0]["likes_count"] == 1
    assert owner_view["items"][0]["liked"] is False

    listener_view = _catalog(other)
    assert listener_view["items"][0]["likes_count"] == 1
    assert listener_view["items"][0]["liked"] is True


def test_take_of_a_track_without_a_file_creates_no_row(authed_client) -> None:
    """The copy owns its file; a lost source is an error, not an empty row."""
    track = _generate(authed_client, seed=53)
    (DATA_DIR / "midi" / f"{track['id']}.mid").unlink()

    taker = new_client()
    register(taker, username="taker", email="taker@example.com")
    response = taker.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert response.status_code == 404
    assert response.json()["code"] == "midi_not_found"
    assert taker.get("/api/tracks?scope=mine").json()["items"] == []


def test_catalog_loads_authors_in_one_query(client) -> None:
    """One `SELECT ... FROM users` per page, not per row (N+1 guard)."""
    for index in range(4):
        author = new_client()
        register(author, username=f"author{index}")
        _generate(author, seed=index + 1)

    statements: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        body = _catalog(client)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len(body["items"]) == 4
    author_queries = [sql for sql in statements if "FROM users" in sql]
    assert len(author_queries) == 1


def test_take_copies_a_catalog_track_into_the_library(authed_client) -> None:
    track = _generate(authed_client, seed=51)
    generated_title = track["title"]
    # The author may rename their row; the copy gets the generator title.
    renamed = authed_client.patch(
        f"/api/tracks/{track['id']}",
        json={"title": "Author's take"},
        headers=CSRF_HEADERS,
    )
    assert renamed.status_code == 200, renamed.text

    taker = new_client()
    register(taker, username="taker", email="taker@example.com")
    response = taker.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    copy = response.json()

    assert copy["id"] != track["id"]
    assert copy["owner"]["username"] == "taker"
    # The song itself is the same, only the owner differs.
    assert copy["title"] == generated_title
    assert copy["title"] != renamed.json()["title"]
    assert copy["seed"] == track["seed"]

    # It landed in the taker's library only.
    assert [
        item["id"] for item in taker.get("/api/tracks?scope=mine").json()["items"]
    ] == [copy["id"]]
    assert [
        item["id"]
        for item in authed_client.get("/api/tracks?scope=mine").json()["items"]
    ] == [track["id"]]

    # The copy owns its file and plays independently of the author's row.
    assert taker.get(f"/api/tracks/{copy['id']}/midi").status_code == 200


def test_take_is_idempotent_and_keeps_likes_apart(authed_client) -> None:
    track = _generate(authed_client, seed=52)

    taker = new_client()
    register(taker, username="taker", email="taker@example.com")
    liked = taker.post(f"/api/tracks/{track['id']}/like", headers=CSRF_HEADERS)
    assert liked.status_code == 201, liked.text

    first = taker.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert first.status_code == 201, first.text
    copy = first.json()
    # A copy starts with no likes of its own.
    assert copy["likes_count"] == 0
    assert copy["liked"] is False

    # A renamed copy is refreshed on re-take: generator title and a new date,
    # so the library (ordered by `created_at`) shows it on top again.
    renamed = taker.patch(
        f"/api/tracks/{copy['id']}",
        json={"title": "my own name"},
        headers=CSRF_HEADERS,
    )
    assert renamed.status_code == 200, renamed.text

    again = taker.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert again.status_code == 200, again.text
    refreshed = again.json()
    assert refreshed["id"] == copy["id"]
    assert refreshed["title"] == track["title"]
    assert refreshed["title"] != "my own name"
    assert datetime.fromisoformat(refreshed["created_at"]) > datetime.fromisoformat(
        copy["created_at"]
    )
    library = taker.get("/api/tracks?scope=mine").json()["items"]
    assert library[0]["id"] == copy["id"]

    # Generating the same song also returns the copy instead of a second row.
    same = taker.post("/api/tracks", json={**BASE, "seed": "52"}, headers=CSRF_HEADERS)
    assert same.status_code == 200, same.text
    assert same.json()["id"] == copy["id"]


def test_take_copies_every_generated_column(authed_client, db) -> None:
    """The copy inherits the source row, not a hand-written field list.

    A new column on `generated_tracks` must reach the copy without anyone
    touching the take endpoint. This test locks that: the only differences
    between the source row and its copy are identity, owner and title.
    """
    track = _generate(authed_client, seed=54)

    taker = new_client()
    register(taker, username="taker", email="taker@example.com")
    taken = taker.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert taken.status_code == 201, taken.text

    source = db.get(GeneratedTrack, track["id"])
    copy = db.get(GeneratedTrack, taken.json()["id"])
    assert source is not None and copy is not None

    own_columns = {"id", "owner_id", "title", "created_at"}
    # The mapper spans the base `tracks` row and the generator detail, so a
    # column added to either table reaches the copy.
    inherited = [
        column.key
        for column in GeneratedTrack.__mapper__.columns
        if column.key not in own_columns
    ]
    assert inherited, "the model has no inherited columns: nothing is proven"
    for name in inherited:
        assert getattr(copy, name) == getattr(source, name), name

    assert copy.id != source.id
    assert copy.owner_id != source.owner_id


def test_take_rejects_guests_own_and_imported_tracks(authed_client, db) -> None:
    track = _generate(authed_client, seed=53)

    guest = new_client()
    unauthorized = guest.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert unauthorized.status_code == 401
    assert unauthorized.json()["code"] == "unauthorized"

    own = authed_client.post(f"/api/tracks/{track['id']}/take", headers=CSRF_HEADERS)
    assert own.status_code == 200, own.text
    assert own.json()["id"] == track["id"]

    me = authed_client.get("/api/auth/me").json()
    imported = _add_imported(db, me["id"])
    not_copied = authed_client.post(
        f"/api/tracks/{imported.id}/take", headers=CSRF_HEADERS
    )
    assert not_copied.status_code == 400
    assert not_copied.json()["code"] == "unsupported_kind"
