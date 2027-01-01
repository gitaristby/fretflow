"""Normal traffic: generate a track and like one."""

from __future__ import annotations

import random
import time
from typing import Any

from .bot import Bot, Swarm, _body
from .checks import (
    _check_generated_owned,
    _check_like,
    _check_midi,
    _check_page,
    _check_track,
)
from .config import LIKE_WINDOW_SECONDS
from .domain import random_params, random_title
from .errors import Failure


def action_create(swarm: Swarm, bot: Bot, rng: random.Random) -> str:
    params = random_params(rng)
    # `params` is normalized (the seed is an int); the contract wants the
    # decimal string on the wire.
    payload = {**params, "seed": str(params["seed"])}
    response = bot.call(
        "POST",
        "/api/tracks",
        expect={200, 201},
        json=payload,
        check=_check_generated_owned(bot),
    )
    track = _body(response)
    # A generation is only a preview: the swarm fills the catalog, so the track
    # goes into the library right away. A repeated generation (`200`) returns
    # the row as it is, and a saved one needs nothing.
    if not track["saved"]:
        bot.call(
            "POST",
            f"/api/tracks/{track['id']}/save",
            expect={200},
            check=_check_generated_owned(bot),
        )
    if response.status_code == 201:
        bot.call(
            "PATCH",
            f"/api/tracks/{track['id']}",
            expect={200},
            json={"title": random_title(swarm.faker, rng)},
            check=_check_track,
        )
    bot.call(
        "GET",
        f"/api/tracks/{track['id']}/midi",
        expect={200},
        check=_check_midi,
    )
    bot.tracks.append(track["id"])
    del bot.tracks[:-100]
    return f"track={track['id']} status={response.status_code}"


def prune_like_hits(bot: Bot) -> None:
    cutoff = time.monotonic() - LIKE_WINDOW_SECONDS
    while bot.like_hits and bot.like_hits[0] <= cutoff:
        bot.like_hits.popleft()


def _catalog_items(bot: Bot) -> list[dict[str, Any]]:
    response = bot.call(
        "GET",
        "/api/tracks",
        expect={200},
        params={"scope": "catalog", "limit": 20},
        check=_check_page,
    )
    return _body(response)["items"]


def _pick_target(bot: Bot, rng: random.Random) -> dict[str, Any] | None:
    items = _catalog_items(bot)
    if items:
        return rng.choice(items)
    if bot.tracks:
        response = bot.call(
            "GET",
            f"/api/tracks/{rng.choice(bot.tracks)}",
            expect={200},
            check=_check_track,
        )
        return _body(response)
    return None


def action_like(swarm: Swarm, bot: Bot, rng: random.Random) -> str:
    prune_like_hits(bot)
    if len(bot.like_hits) >= swarm.cfg.like_limit:
        return "skipped: like budget of this minute is spent"
    target = _pick_target(bot, rng)
    if target is None:
        return "skipped: no tracks around"

    track_id = target["id"]
    was_liked = bool(target.get("liked"))
    count_before = int(target.get("likes_count", 0))
    bot.like_hits.append(time.monotonic())
    if was_liked:
        bot.call("DELETE", f"/api/tracks/{track_id}/like", expect={205})
    else:
        bot.call(
            "POST",
            f"/api/tracks/{track_id}/like",
            expect={200, 201},
            check=_check_like,
        )

    after = _body(
        bot.call("GET", f"/api/tracks/{track_id}", expect={200}, check=_check_track)
    )
    if after["liked"] is was_liked:
        raise Failure(f"liked did not flip: was {was_liked}, now {after['liked']}")
    if not was_liked and after["likes_count"] < count_before:
        raise Failure(
            "likes_count dropped after a like: "
            f"{count_before} -> {after['likes_count']}"
        )
    return f"track={track_id} liked={after['liked']} count={after['likes_count']}"
