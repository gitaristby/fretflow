"""Admin panel settings: the whitelist, its storage and the panel's API address.

The panel is the only writer of `app_settings`, so its API is reachable only
through the random segment `core/admin.py` gives the page: a wrong token is the
same `404` as any unknown `/api/...` path, and a right one still needs an admin
session. What these tests pin down: the gates, that an override really changes
a request handler, that a reset returns the key to `.env`, and that a damaged
row degrades to the env value instead of breaking the panel.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core import admin
from app.core.config import get_settings
from app.models.app_settings import AppSettings
from app.schemas.app_settings import AdminSettingsPatch
from app.services import app_settings as app_settings_service
from app.services import soundfonts

from .conftest import CSRF_HEADERS, new_client, register
from .test_admin import promote

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": "4242"}


def panel_url() -> str:
    """The settings endpoint of this process: `/api/{token}/settings`."""
    return f"/api{admin.path()}/settings"


def as_admin(client: TestClient, db) -> None:
    register(client)
    promote("guitarist", db)


def _generate(client: TestClient, seed: str):
    return client.post(
        "/api/tracks", json={**PARAMS, "seed": seed}, headers=CSRF_HEADERS
    )


def _rows(db) -> list[AppSettings]:
    db.expire_all()
    return list(db.scalars(select(AppSettings)).all())


def _sha8(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()[:8]


def test_a_wrong_token_is_the_ordinary_404(client: TestClient, db) -> None:
    as_admin(client, db)

    response = client.get("/api/not-the-panel/settings")
    assert response.status_code == 404
    assert response.json() == {"code": "not_found"}
    # The same answer a path that never existed gives.
    assert new_client().get("/api/nothing/here").json() == response.json()


def test_the_right_token_still_needs_a_session(client: TestClient) -> None:
    assert client.get(panel_url()).status_code == 401
    assert client.get(panel_url()).json()["code"] == "unauthorized"


def test_a_regular_user_is_forbidden(client: TestClient) -> None:
    register(client)

    read = client.get(panel_url())
    assert read.status_code == 403
    assert read.json()["code"] == "forbidden"

    write = client.put(
        panel_url(), json={"like_max_per_minute": 1}, headers=CSRF_HEADERS
    )
    assert write.status_code == 403


def test_admin_reads_env_defaults(client: TestClient, db) -> None:
    as_admin(client, db)
    settings = get_settings()

    response = client.get(panel_url())
    assert response.status_code == 200
    body = response.json()

    assert body["overridden"] == []
    for spec in app_settings_service.SPECS:
        assert body["values"][spec.key] == getattr(settings, spec.key)
        assert body["defaults"][spec.key] == getattr(settings, spec.key)
    assert set(body["values"]) == {spec.key for spec in app_settings_service.SPECS}

    # The form is described by the service, not by a second list in the SPA.
    described = {
        field["key"]: field for group in body["groups"] for field in group["fields"]
    }
    assert set(described) == {spec.key for spec in app_settings_service.SPECS}
    assert described["disk_max_bytes_per_user"]["unit"] == "mib"

    # Paths and protocol constants stay in the env and are shown read-only.
    assert body["readonly"]["data_dir"] == str(settings.data_dir)
    assert "session_cookie" not in body["readonly"]
    assert settings.soundfont_bank in body["bank_options"]


def test_the_bank_override_reaches_the_soundfont_resolver(
    client: TestClient, db, tmp_path, monkeypatch
) -> None:
    """A bank saved in the panel is the one `soundfonts` serves.

    The resolver used to read `get_settings()` directly, so the row existed but
    a restart still sounded with the env bank.
    """
    as_admin(client, db)
    directory = tmp_path / "soundfonts"
    (directory / soundfonts.BANKS_SUBDIR).mkdir(parents=True)
    default_bytes = b"RIFF\x00\x00\x00\x00sfbk" + b"default" * 8
    other_bytes = b"RIFF\x00\x00\x00\x00sfbk" + b"other" * 8
    (directory / soundfonts.BANKS_SUBDIR / "ChaosBank.sf2").write_bytes(default_bytes)
    # Banks in the wild are spelled `.sf2` and `.SF2`; both must be offered.
    (directory / soundfonts.BANKS_SUBDIR / "MagicSFver2.SF2").write_bytes(other_bytes)
    monkeypatch.setattr(get_settings(), "soundfont_dir", directory, raising=False)
    soundfonts._sha_cache.clear()
    try:
        assert client.get(panel_url()).json()["bank_options"] == [
            "ChaosBank.sf2",
            "MagicSFver2.SF2",
        ]
        assert soundfonts.bank_url("full") == (
            f"/soundfont/full-{_sha8(default_bytes)}.sf2"
        )

        saved = client.put(
            panel_url(),
            json={"soundfont_bank": "MagicSFver2.SF2"},
            headers=CSRF_HEADERS,
        )
        assert saved.status_code == 200
        assert saved.json()["values"]["soundfont_bank"] == "MagicSFver2.SF2"
        assert soundfonts.bank_filename() == "MagicSFver2.SF2"
        assert soundfonts.bank_url("full") == (
            f"/soundfont/full-{_sha8(other_bytes)}.sf2"
        )
    finally:
        soundfonts._sha_cache.clear()


def test_an_override_changes_the_request_handler(client: TestClient, db) -> None:
    as_admin(client, db)

    saved = client.put(
        panel_url(),
        json={"generation_max_per_hour": 1},
        headers=CSRF_HEADERS,
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["values"]["generation_max_per_hour"] == 1
    assert body["overridden"] == ["generation_max_per_hour"]
    assert body["changes"]["generation_max_per_hour"]["by"] == "guitarist"

    assert _generate(client, "1").status_code == 201
    limited = _generate(client, "2")
    assert limited.status_code == 429
    assert limited.json() == {
        "code": "generation_rate_limited",
        "details": {"window": "hour"},
    }

    rows = _rows(db)
    assert [(row.key, row.value) for row in rows] == [("generation_max_per_hour", "1")]


def test_startup_drops_rows_equal_to_the_env(client: TestClient, db) -> None:
    """Rows written by the whole-form bug go away on the next start."""
    as_admin(client, db)
    default = get_settings().like_max_per_minute
    db.add(AppSettings(key="like_max_per_minute", value=json.dumps(default)))
    db.add(AppSettings(key="generation_max_per_hour", value="1"))
    db.commit()

    with new_client():
        pass

    assert [row.key for row in _rows(db)] == ["generation_max_per_hour"]


def test_saving_the_effective_value_leaves_no_row(client: TestClient, db) -> None:
    """A whole-form body must not mark every key as changed by the last admin."""
    as_admin(client, db)
    default = get_settings().like_max_per_minute

    response = client.put(
        panel_url(),
        json={"like_max_per_minute": default},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["overridden"] == []
    assert response.json()["changes"] == {}
    assert _rows(db) == []


def test_reset_returns_the_key_to_the_env(client: TestClient, db) -> None:
    as_admin(client, db)
    default = get_settings().generation_max_per_day

    client.put(panel_url(), json={"generation_max_per_day": 5}, headers=CSRF_HEADERS)
    assert len(_rows(db)) == 1

    response = client.put(
        panel_url(),
        json={"reset": ["generation_max_per_day"]},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["values"]["generation_max_per_day"] == default
    assert response.json()["overridden"] == []
    assert _rows(db) == []
    assert app_settings_service.current().generation_max_per_day == default


def test_bounds_and_unknown_keys_are_rejected(client: TestClient, db) -> None:
    as_admin(client, db)

    zero = client.put(
        panel_url(), json={"generation_max_per_hour": 0}, headers=CSRF_HEADERS
    )
    assert zero.status_code == 422
    assert zero.json()["code"] == "validation_error"
    assert {"field": "generation_max_per_hour"} in [
        {"field": item["field"]} for item in zero.json()["details"]
    ]

    unknown = client.put(panel_url(), json={"nope": 1}, headers=CSRF_HEADERS)
    assert unknown.status_code == 422

    unknown_reset = client.put(
        panel_url(), json={"reset": ["nope"]}, headers=CSRF_HEADERS
    )
    assert unknown_reset.status_code == 422
    assert unknown_reset.json()["details"][0]["field"] == "reset"

    # The bank is a file name inside the library, never a path.
    traversal = client.put(
        panel_url(), json={"soundfont_bank": "../../.ssh/id_rsa"}, headers=CSRF_HEADERS
    )
    assert traversal.status_code == 422
    assert _rows(db) == []


def test_a_damaged_row_falls_back_to_the_env(client: TestClient, db) -> None:
    as_admin(client, db)
    db.add(AppSettings(key="generation_max_per_hour", value='"many"'))
    db.add(AppSettings(key="limits_exempt_bots", value='"yes"'))
    db.add(AppSettings(key="not_a_setting", value="1"))
    db.commit()
    # A fresh process would run this at startup; direct writes do not reach the
    # cache of a running one.
    app_settings_service.load(db)

    assert app_settings_service.current().generation_max_per_hour == (
        get_settings().generation_max_per_hour
    )
    assert app_settings_service.current().limits_exempt_bots is (
        get_settings().limits_exempt_bots
    )

    body = client.get(panel_url()).json()
    assert body["overridden"] == []
    assert body["values"]["generation_max_per_hour"] == (
        get_settings().generation_max_per_hour
    )


def test_a_flag_override_applies(client: TestClient, db) -> None:
    as_admin(client, db)
    response = client.put(
        panel_url(), json={"limits_exempt_bots": False}, headers=CSRF_HEADERS
    )
    assert response.status_code == 200
    assert response.json()["values"]["limits_exempt_bots"] is False
    assert app_settings_service.current().limits_exempt_bots is False


@pytest.mark.parametrize("spec", app_settings_service.SPECS)
def test_patch_bounds_match_the_service_specs(spec) -> None:
    """The HTTP body must not allow what the service would refuse."""
    if spec.kind != "int":
        return
    field = AdminSettingsPatch.model_fields[spec.key]
    ge = next(
        (
            getattr(item, "ge")
            for item in field.metadata
            if getattr(item, "ge", None) is not None
        ),
        None,
    )
    le = next(
        (
            getattr(item, "le")
            for item in field.metadata
            if getattr(item, "le", None) is not None
        ),
        None,
    )
    assert (ge, le) == (spec.minimum, spec.maximum)


def test_generator_defaults_match_the_core_tuning(client: TestClient, db) -> None:
    """Env defaults stay byte-identical to the generator baseline."""
    from app.services.generator import core, run

    assert run.tuning_from_settings() == core.DEFAULT_TUNING


def test_generator_override_reaches_generation(
    client: TestClient, db, tmp_path
) -> None:
    as_admin(client, db)
    saved = client.put(
        panel_url(),
        json={
            "generator_guitar_base_vel": 50,
            "generator_volume_flute": 100,
            "generator_pan_min": 100,
            "generator_pan_max": 10,
        },
        headers=CSRF_HEADERS,
    )
    assert saved.status_code == 200
    assert saved.json()["values"]["generator_guitar_base_vel"] == 50

    from app.services.generator import core, run

    tuning = run.tuning_from_settings()
    assert tuning.guitar_base_vel == 50
    assert tuning.instrument_volume["flute"] == 1.0
    assert (tuning.pan_min, tuning.pan_max) == (10, 100)

    default = core.generate(outdir=str(tmp_path / "default"), seed=1)
    tuned = core.generate(outdir=str(tmp_path / "tuned"), seed=1, tuning=tuning)
    assert Path(default["path"]).read_bytes() != Path(tuned["path"]).read_bytes()


def test_generator_tuning_cache_follows_settings_changes(
    client: TestClient, db
) -> None:
    """The cached Tuning is rebuilt on save and reset, not per generation."""
    as_admin(client, db)
    from app.services.generator import run

    assert run.tuning_from_settings().guitar_base_vel == (
        run.core.DEFAULT_TUNING.guitar_base_vel
    )

    client.put(
        panel_url(),
        json={"generator_guitar_base_vel": 50},
        headers=CSRF_HEADERS,
    )
    assert run.tuning_from_settings().guitar_base_vel == 50

    client.put(
        panel_url(),
        json={"generator_guitar_base_vel": 60},
        headers=CSRF_HEADERS,
    )
    assert run.tuning_from_settings().guitar_base_vel == 60

    client.put(
        panel_url(),
        json={"reset": ["generator_guitar_base_vel"]},
        headers=CSRF_HEADERS,
    )
    assert run.tuning_from_settings() == run.core.DEFAULT_TUNING


def test_trainer_settings_need_a_session(client: TestClient) -> None:
    """Practice is login-only, so its settings endpoint is too."""
    response = client.get("/api/trainer/settings")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_trainer_metronome_volume_override_reaches_the_endpoint(
    client: TestClient, db
) -> None:
    as_admin(client, db)
    assert client.get("/api/trainer/settings").json() == {"metronome_volume": 100}

    saved = client.put(
        panel_url(),
        json={"trainer_metronome_volume": 40},
        headers=CSRF_HEADERS,
    )
    assert saved.status_code == 200
    assert saved.json()["values"]["trainer_metronome_volume"] == 40
    assert client.get("/api/trainer/settings").json() == {"metronome_volume": 40}

    client.put(
        panel_url(),
        json={"reset": ["trainer_metronome_volume"]},
        headers=CSRF_HEADERS,
    )
    assert client.get("/api/trainer/settings").json() == {"metronome_volume": 100}
