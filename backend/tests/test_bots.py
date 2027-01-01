"""Unit checks of the bot swarm's pure helpers.

The swarm itself is a separate process against a live hub (see
`scripts/bots/`); here we only guard the pieces that decide what it sends:
identities that satisfy the hub's username rule and stay deterministic by
`(index, attempt)` so a restart reuses its account, generator parameters that
the hub's own whitelist accepts, titles of one to three words, the expected
status logic of `Bot.call` and the local like-rate window.

The table of actions and its weights are not pinned: they are tuning knobs,
and a test that restates them can only go red on a deliberate edit.
"""

from __future__ import annotations

import random
import re
import sys
import time
from pathlib import Path

import httpx
import pytest

pytest.importorskip("faker")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.bots as bots  # noqa: E402 - needs the repository root on sys.path

USERNAME_RULE = re.compile(r"^bot_[a-z0-9_]+_\d{2,}$")


def test_identity_fits_the_username_rule() -> None:
    faker = bots.Faker("en_US")
    username, email = bots.make_identity(faker, 7)

    assert USERNAME_RULE.match(username)
    assert len(username) <= 32
    # The hub rejects anything outside this alphabet; a faker name with a
    # hyphen or an accent must not slip through.
    assert re.match(r"^[A-Za-z0-9_]{3,32}$", username)
    local, _, domain = email.partition("@")
    assert local and "." in domain


def test_identity_is_stable_for_the_same_slot() -> None:
    first = bots.make_identity(bots.Faker("en_US"), 7)
    again = bots.make_identity(bots.Faker("en_US"), 7)

    # A restart must log into the account left by the previous run, so the
    # same (index, attempt) names the same account in every process.
    assert first == again


def test_identity_differs_per_index_and_attempt() -> None:
    faker = bots.Faker("en_US")
    usernames = {
        bots.make_identity(faker, index, attempt)[0]
        for index in range(1, 21)
        for attempt in range(3)
    }

    # `open_bot()` walks `attempt` until it finds a free name inside one swarm.
    assert len(usernames) == 20 * 3
    assert bots.make_identity(faker, 7)[0] != bots.make_identity(faker, 8)[0]
    assert bots.make_identity(faker, 7)[0] != bots.make_identity(faker, 7, 1)[0]


def test_identity_retry_changes_both_parts() -> None:
    faker = bots.Faker("en_US")
    first = bots.make_identity(faker, 7)
    retry = bots.make_identity(faker, 7, attempt=2)

    assert first[0] != retry[0]
    assert first[1] != retry[1]
    assert re.match(r"^[A-Za-z0-9_]{3,32}$", retry[0])


def test_random_params_pass_the_hub_whitelist() -> None:
    generator = bots.generator_module()
    params = bots.random_params(random.Random(5))

    # Idempotent: the hub's own normalizer accepts what the swarm sends.
    assert generator.normalize_params(params) == params
    assert bots.BOT_MIN_BPM <= params["bpm"] <= bots.BOT_MAX_BPM
    assert generator.MIN_BARS <= params["bars"] <= generator.MAX_BARS
    assert params["bars"] % generator.BARS_STEP == 0
    seed_min, seed_max = generator.seed_bounds()
    assert seed_min <= params["seed"] <= seed_max
    assert params["form"] in generator.choices()["forms"]


def test_random_title_is_one_to_three_words() -> None:
    faker = bots.Faker("en_US")
    for seed in range(20):
        title = bots.random_title(faker, random.Random(seed))
        assert 1 <= len(title.split()) <= 3
        assert 1 <= len(title) <= 120


def test_expected_status_logic() -> None:
    def make_bot(status: int) -> object:
        transport = httpx.MockTransport(
            lambda request: httpx.Response(status, json={"code": "validation_error"})
        )
        return bots.Bot(
            index=1,
            name="bot_test_01",
            email="bot@example.com",
            client=httpx.Client(base_url="http://hub", transport=transport),
        )

    # A status listed in `expect` is the pass, whatever the body says.
    make_bot(422).call("POST", "/api/tracks", expect={422})
    # A 2xx where a rejection was expected is a validation hole.
    with pytest.raises(bots.Failure):
        make_bot(201).call("POST", "/api/tracks", expect={422})
    # A normal action dies on any non-2xx.
    with pytest.raises(bots.Failure):
        make_bot(500).call("GET", "/api/health", expect={200})


def test_like_window_drops_old_hits() -> None:
    bot = bots.Bot(
        index=1,
        name="bot_test_01",
        email="bot@example.com",
        client=httpx.Client(),
    )
    try:
        now = time.monotonic()
        bot.like_hits.extend([now - 120, now - 90, now])
        bots.prune_like_hits(bot)
        assert len(bot.like_hits) == 1
    finally:
        bot.client.close()
