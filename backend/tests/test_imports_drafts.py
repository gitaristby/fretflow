"""Draft ownership and TTL lifecycle: cancel, expiry, forgetting."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.time import utcnow
from app.models.import_draft import STATE_DRAFT, ImportDraft
from app.services import imports as imports_service

from .conftest import CSRF_HEADERS, register
from .midi_builders import confirm, two_voice_file, upload


def test_draft_is_owner_scoped(authed_client, client) -> None:
    draft = upload(authed_client, two_voice_file()).json()
    register(client, username="stranger", email="stranger@example.com")

    assert client.get(f"/api/imports/{draft['id']}").status_code == 404
    assert client.get(f"/api/imports/{draft['id']}/midi").status_code == 404
    assert confirm(client, draft["id"], ["1:0"], "1:0").status_code == 404
    assert (
        client.delete(f"/api/imports/{draft['id']}", headers=CSRF_HEADERS).status_code
        == 404
    )


def test_cancel_keeps_the_rate_limit_row(authed_client, db) -> None:
    draft = upload(authed_client, two_voice_file()).json()
    assert (
        authed_client.delete(
            f"/api/imports/{draft['id']}", headers=CSRF_HEADERS
        ).status_code
        == 204
    )
    assert authed_client.get(f"/api/imports/{draft['id']}").status_code == 410

    rows = db.scalars(select(ImportDraft)).all()
    assert len(rows) == 1
    assert rows[0].state != STATE_DRAFT
    assert not imports_service.draft_path(draft["id"]).is_file()


def test_cleanup_expires_old_drafts(authed_client, db) -> None:
    old = upload(authed_client, two_voice_file()).json()
    row = db.get(ImportDraft, old["id"])
    row.created_at = utcnow() - timedelta(hours=25)
    db.commit()

    upload(authed_client, two_voice_file())

    db.expire_all()
    expired = db.get(ImportDraft, old["id"])
    assert expired is not None
    assert expired.state == "expired"
    assert not imports_service.draft_path(old["id"]).is_file()
    assert authed_client.get(f"/api/imports/{old['id']}").status_code == 410


def test_cleanup_forgets_old_rows(authed_client, db) -> None:
    old = upload(authed_client, two_voice_file()).json()
    row = db.get(ImportDraft, old["id"])
    row.created_at = utcnow() - timedelta(days=8)
    db.commit()

    upload(authed_client, two_voice_file())

    db.expire_all()
    assert db.get(ImportDraft, old["id"]) is None
    assert authed_client.get(f"/api/imports/{old['id']}").status_code == 404
