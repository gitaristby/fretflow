"""Per-user usage limits: generation windows, disk quota, bots and the profile.

The limits are hub policy (100 generations an hour, 1000 a day, 20 MB of stored
MIDI), so they are checked through the same API the SPA and the bots use. The
bot accounts of the dev swarm are exempt while `limits_exempt_bots` is on.
"""

from __future__ import annotations

import pytest

from app.core.config import get_settings

from .conftest import CSRF_HEADERS, new_client, register
from .midi_builders import confirm, two_voice_file, upload

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": "4242"}


@pytest.fixture
def settings_override(monkeypatch):
    """Mutate the cached settings object for a single test."""
    settings = get_settings()

    def apply(**values):
        for key, value in values.items():
            monkeypatch.setattr(settings, key, value, raising=False)

    return apply


def _generate(client, seed: str = "1"):
    return client.post(
        "/api/tracks", json={**PARAMS, "seed": seed}, headers=CSRF_HEADERS
    )


def _save(client, track_id: str) -> None:
    response = client.post(f"/api/tracks/{track_id}/save", headers=CSRF_HEADERS)
    assert response.status_code == 200, response.text


def test_hourly_generation_limit(authed_client, settings_override) -> None:
    settings_override(generation_max_per_hour=1, generation_max_per_day=100)

    assert _generate(authed_client, "1").status_code == 201

    response = _generate(authed_client, "2")
    assert response.status_code == 429
    assert response.json() == {
        "code": "generation_rate_limited",
        "details": {"window": "hour"},
    }


def test_daily_generation_limit(authed_client, settings_override) -> None:
    settings_override(generation_max_per_hour=100, generation_max_per_day=1)

    assert _generate(authed_client, "1").status_code == 201

    response = _generate(authed_client, "2")
    assert response.status_code == 429
    assert response.json()["code"] == "generation_rate_limited"
    assert response.json()["details"] == {"window": "day"}


def test_repeated_request_spends_no_quota(authed_client, settings_override) -> None:
    settings_override(generation_max_per_hour=2, generation_max_per_day=100)

    first = _generate(authed_client, "1")
    assert first.status_code == 201
    # Same parameters and seed: the stored track comes back, nothing is written.
    repeat = _generate(authed_client, "1")
    assert repeat.status_code == 200
    assert repeat.json()["id"] == first.json()["id"]

    # The repeat spent no slot: one more new seed fits, the next one is refused.
    assert _generate(authed_client, "2").status_code == 201
    assert _generate(authed_client, "3").status_code == 429

    profile = authed_client.get("/api/users/guitarist").json()
    assert profile["usage"]["generations_hour"] == 2


def test_disk_quota_blocks_generation(authed_client, settings_override) -> None:
    settings_override(disk_max_bytes_per_user=1)

    response = _generate(authed_client)
    assert response.status_code == 403
    assert response.json()["code"] == "disk_quota"


def test_disk_quota_blocks_take(authed_client, settings_override) -> None:
    other = new_client()
    register(other, username="bob", email="bob@example.com")
    generated = _generate(other)
    assert generated.status_code == 201
    _save(other, generated.json()["id"])

    settings_override(disk_max_bytes_per_user=1)
    response = authed_client.post(
        f"/api/tracks/{generated.json()['id']}/take", headers=CSRF_HEADERS
    )
    assert response.status_code == 403
    assert response.json()["code"] == "disk_quota"


def test_disk_quota_blocks_import_confirm(authed_client, settings_override) -> None:
    draft = upload(authed_client, two_voice_file())
    assert draft.status_code == 201, draft.text

    # The draft itself is temporary and does not spend the library budget.
    settings_override(disk_max_bytes_per_user=1)
    response = confirm(authed_client, draft.json()["id"], ["1:0"], "1:0")
    assert response.status_code == 403
    assert response.json()["code"] == "disk_quota"


def test_bots_are_exempt_until_the_flag_is_turned_off(
    settings_override,
) -> None:
    bot = new_client()
    register(
        bot,
        username="bot_ada_lovelace_01",
        email="bot_ada@example.com",
    )
    settings_override(
        generation_max_per_hour=1,
        generation_max_per_day=1,
        limits_exempt_bots=True,
    )

    assert _generate(bot, "1").status_code == 201
    assert _generate(bot, "2").status_code == 201

    profile = bot.get("/api/users/bot_ada_lovelace_01").json()
    assert profile["usage"]["exempt"] is True

    # Turning the development switch off applies the same limits to the bot.
    settings_override(limits_exempt_bots=False)
    assert _generate(bot, "3").status_code == 201
    assert _generate(bot, "4").status_code == 429


def test_profile_shows_usage_only_to_the_owner(authed_client) -> None:
    assert _generate(authed_client).status_code == 201

    own = authed_client.get("/api/users/guitarist").json()
    usage = own["usage"]
    assert usage["generations_hour"] == 1
    assert usage["generations_day"] == 1
    assert usage["generations_hour_limit"] == 100
    assert usage["generations_day_limit"] == 1000
    assert usage["disk_bytes"] > 0
    assert usage["disk_limit_bytes"] == 20 * 1024 * 1024
    assert usage["exempt"] is False

    guest = new_client()
    assert guest.get("/api/users/guitarist").json()["usage"] is None

    other = new_client()
    register(other, username="bob", email="bob@example.com")
    assert other.get("/api/users/guitarist").json()["usage"] is None
