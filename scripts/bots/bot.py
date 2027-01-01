"""One bot's session and request wrapper.

`Bot.call` is the only way the swarm talks to the hub: it sends the request,
checks the status and the body shape and raises `Failure` when the hub
misbehaves. Nothing is written to disk: stdout is the only log.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from faker import Faker

from .config import Config
from .errors import Failure


@dataclass
class Bot:
    """One account: its own cookie jar, its own like budget and track memory."""

    index: int
    name: str
    email: str
    client: httpx.Client
    like_hits: deque[float] = field(default_factory=deque)
    tracks: list[str] = field(default_factory=list)
    next_at: float = 0.0
    action: str = "startup"

    def call(
        self,
        method: str,
        path: str,
        *,
        expect: set[int],
        check: Callable[[httpx.Response], None] | None = None,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> httpx.Response:
        """Perform one authenticated request; raise `Failure` unless it is expected."""
        try:
            response = self.client.request(
                method,
                path,
                params=params,
                json=json,
            )
        except httpx.HTTPError as exc:
            raise Failure(f"{method} {path}: {exc!r}") from exc

        problem = ""
        if response.status_code not in expect:
            problem = f"status {response.status_code} not in {sorted(expect)}"
        elif check is not None:
            try:
                check(response)
            except Failure as exc:
                problem = str(exc)
            except Exception as exc:  # noqa: BLE001 - a probe bug, not a hub error
                problem = f"check crashed: {exc!r}"

        if problem:
            body = response.text[:300].replace("\n", " ")
            raise Failure(f"{method} {path}: {problem} body={body}")

        return response


@dataclass
class Swarm:
    cfg: Config
    faker: Faker
    bots: list[Bot] = field(default_factory=list)
    anon: httpx.Client | None = None


def _body(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise Failure(f"body is not JSON: {response.text[:120]!r}") from exc
    if not isinstance(payload, dict):
        raise Failure(f"body is not an object: {type(payload).__name__}")
    return payload


def _code(response: httpx.Response) -> str:
    return str(_body(response).get("code", ""))
