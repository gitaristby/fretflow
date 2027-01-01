"""What the swarm sends: generator parameters, identities and titles.

The hub's own whitelist is the single source of truth: parameters are built
from `app.services.generator.choices()` and validated by its
`normalize_params`, so the swarm never drifts from the generator registry.
"""

from __future__ import annotations

import random
import re
import sys
from typing import Any

from faker import Faker

from .config import (
    BACKEND,
    BARS_CHOICES,
    BOT_MAX_BPM,
    BOT_MIN_BPM,
    BOT_PREFIX,
    USERNAME_MAX,
)

_generator_module: Any = None

# Weights of a rolled track. They mirror the fresh sketch of the generator web
# form, so the catalog keeps the same mix of plain and coloured material.
BORROWED_WEIGHTS = {"off": 60, "auto": 40}
# `auto` keeps `n16` at `None`; the other bands roll an explicit density.
DENSITY_WEIGHTS = {"auto": 60, "low": 25, "high": 15}
# Upper bound of the `low` density band as a share of the cap (`4 × bars`).
N16_LOW_SHARE = 0.6


def generator_module() -> Any:
    """Import `app.services.generator` (whitelist, bounds) lazily."""
    global _generator_module
    if _generator_module is None:
        if str(BACKEND) not in sys.path:
            sys.path.insert(0, str(BACKEND))
        from app.services import generator  # noqa: PLC0415 - deferred on purpose

        _generator_module = generator
    return _generator_module


def _weighted(rng: random.Random, options: list[tuple[str, int]]) -> str:
    """Picks a value by integer weights (the form uses the same tables)."""
    return rng.choices(
        [value for value, _ in options],
        weights=[weight for _, weight in options],
        k=1,
    )[0]


def _random_borrowed(rng: random.Random, domain: list[str]) -> str:
    """`borrowed` by the form's weights; a new domain value gets weight 1."""
    return _weighted(rng, [(value, BORROWED_WEIGHTS.get(value, 1)) for value in domain])


def _random_instruments(rng: random.Random, domain: list[str]) -> list[str] | None:
    """Explicit subset (canonical order) or `None` for the automatic roll."""
    if rng.random() < 0.7:
        return None
    picked = [key for key in domain if rng.random() < 0.25]
    return picked


def _random_n16(rng: random.Random, bars: int) -> int | None:
    """Density by the form's weights; `None` is the generator's "auto".

    The hub caps the density at `4 × bars`; the `low` band ends at 60 % of the
    cap and the `high` band starts right after it, so every value keeps its
    chance.
    """
    band = _weighted(rng, list(DENSITY_WEIGHTS.items()))
    if band == "auto":
        return None
    cap = 4 * bars
    split = int(cap * N16_LOW_SHARE)
    return rng.randint(0, split) if band == "low" else rng.randint(split + 1, cap)


def random_params(rng: random.Random) -> dict[str, Any]:
    """A random point of the generator whitelist, validated by the hub's own rule."""
    generator = generator_module()
    domains = generator.choices()
    seed_min, seed_max = generator.seed_bounds()
    for _ in range(40):
        bars = rng.choice(BARS_CHOICES)
        raw: dict[str, Any] = {
            "bpm": rng.randint(BOT_MIN_BPM, min(generator.MAX_BPM, BOT_MAX_BPM)),
            "key": rng.choice(domains["keys"]),
            "mode": rng.choice(domains["modes"]),
            "form": rng.choice(domains["forms"]),
            "bars": bars,
            "strings": rng.choice(domains["strings"]),
            "borrowed": _random_borrowed(rng, domains["borrowed"]),
            "n16": _random_n16(rng, bars),
            "extra_instruments": _random_instruments(rng, domains["instruments"]),
            # An `int` is fine here: `normalize_params` accepts it and the
            # action serializes it to the decimal string the API expects.
            "seed": rng.randint(seed_min, seed_max),
        }
        # The payload is written by hand, so it must track the registry: a
        # missing parameter would silently fall back to its default.
        missing = set(generator.PARAM_FIELDS) - set(raw)
        if missing:
            raise RuntimeError(f"random_params does not send {sorted(missing)}")
        try:
            return generator.normalize_params(raw)
        except generator.ApiError as exc:
            # A drawn form may not fit the drawn bar count; anything else is a
            # bug here and must surface instead of looping 40 times.
            details = exc.details or []
            if any(item.get("field") == "form" for item in details):
                continue
            raise RuntimeError(
                f"random_params sends parameters the hub rejects: {details!r}"
            ) from exc
    raise RuntimeError("could not build valid generator parameters")


# --------------------------------------------------------------------------
def make_identity(faker: Faker, index: int, attempt: int = 0) -> tuple[str, str]:
    """A meaningful `bot_<first>_<last>_<nn>` name and a matching e-mail.

    The hub accepts 3..32 chars of `[A-Za-z0-9_]`, so punctuation and
    non-ASCII names from faker are squeezed into a slug. The numeric suffix
    keeps the swarm unique without turning names into noise; `attempt` is only
    used when a name or address is already taken by someone else.

    The identity is seeded from `(index, attempt)` on a private faker, so the
    same slot always names the same account across runs and a restart logs into
    the previous one instead of registering a duplicate. The shared faker stays
    unseeded, so titles keep their randomness. Different `attempt` values must
    yield different names, otherwise `open_bot()` cannot find a free slot.
    """
    identity = Faker(faker.locales[0])
    identity.seed_instance(index * 1000 + attempt)
    stem = f"{identity.first_name()}_{identity.last_name()}"
    slug = re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_") or "player"
    tail = "" if attempt == 0 else str(attempt)
    suffix = f"_{index:02d}{tail}"
    slug = slug[: USERNAME_MAX - len(BOT_PREFIX) - len(suffix)]
    username = f"{BOT_PREFIX}{slug}{suffix}"
    local, _, domain = identity.free_email().partition("@")
    local = re.sub(r"[^a-z0-9._+-]+", ".", local.lower()).strip(".") or "player"
    email = f"{local[:24]}.{index:02d}{tail}@{domain}"
    return username, email


def random_title(faker: Faker, rng: random.Random) -> str:
    """One to three meaningful words, as the product copy asks for."""
    words = [faker.word() for _ in range(rng.randint(1, 3))]
    title = " ".join(words)
    return title[:120]
