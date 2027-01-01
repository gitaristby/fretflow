"""Body-shape checks: what a well-formed answer of the hub must look like.

These run inside `Bot.call` after the status is accepted, so a 2xx with a
broken contract still counts as a failure.
"""

from __future__ import annotations

from collections.abc import Callable

import httpx

from .bot import Bot, _body
from .config import MIDI_MAGIC
from .errors import Failure


def _check_track(response: httpx.Response) -> None:
    body = _body(response)
    if not isinstance(body.get("id"), str) or not body["id"]:
        raise Failure("track without an id")
    if body.get("kind") not in {"generated", "imported"}:
        raise Failure(f"unknown track kind {body.get('kind')!r}")
    count = body.get("likes_count")
    if not isinstance(count, int) or count < 0:
        raise Failure(f"likes_count is not a non-negative int: {count!r}")
    if not isinstance(body.get("liked"), bool):
        raise Failure("liked is not a bool")
    if not isinstance(body.get("saved"), bool):
        raise Failure("saved is not a bool")
    owner = body.get("owner")
    if not isinstance(owner, dict) or not isinstance(owner.get("username"), str):
        raise Failure("track owner is missing")
    if not isinstance(body.get("bpm"), (int, float)):
        raise Failure("bpm is not a number")


def _check_generated_owned(bot: Bot) -> Callable[[httpx.Response], None]:
    def check(response: httpx.Response) -> None:
        _check_track(response)
        body = _body(response)
        if body["kind"] != "generated":
            raise Failure(f"expected a generated track, got {body['kind']!r}")
        if body["owner"]["username"] != bot.name:
            raise Failure(
                f"track owner {body['owner']['username']!r}, expected {bot.name!r}"
            )
        if not isinstance(body.get("midi_url"), str) or not body["midi_url"]:
            raise Failure("track has no midi_url")
        if not isinstance(body.get("seed"), str):
            raise Failure("generated track has no decimal string seed")

    return check


def _check_like(response: httpx.Response) -> None:
    body = _body(response)
    if body.get("liked") is not True:
        raise Failure("like did not set liked=true")
    count = body.get("likes_count")
    if not isinstance(count, int) or count < 1:
        raise Failure(f"likes_count after a like is {count!r}")


def _check_page(response: httpx.Response) -> None:
    body = _body(response)
    items = body.get("items")
    if not isinstance(items, list):
        raise Failure("page has no items list")
    total = body.get("total")
    if not isinstance(total, int) or total < len(items):
        raise Failure(f"page total {total!r} is smaller than {len(items)} items")
    for name in ("limit", "offset"):
        if not isinstance(body.get(name), int):
            raise Failure(f"page {name} is not an int")
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise Failure("page item without an id")
        if item.get("kind") not in {"generated", "imported"}:
            raise Failure(f"page item kind {item.get('kind')!r}")
        if not isinstance(item.get("likes_count"), int):
            raise Failure("page item without likes_count")


def _check_midi(response: httpx.Response) -> None:
    if not response.content.startswith(MIDI_MAGIC):
        raise Failure("MIDI download does not start with MThd")
