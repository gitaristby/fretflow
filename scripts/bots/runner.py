"""Provisioning, the sequential loop and the process entry point.

One turn = one random action weighted by `ACTIONS`; a bot that is not due
waits for its own `next_at`, so the swarm stays a background noise generator.
"""

from __future__ import annotations

import random
import time
import traceback
from collections import Counter
from collections.abc import Callable

import httpx
from faker import Faker

from .actions import action_create, action_like
from .bot import Bot, Swarm, _code
from .config import CSRF_HEADER, CSRF_VALUE, HTTP_TIMEOUT, Config, parse_args
from .domain import make_identity, random_params
from .errors import Failure, StartupError

ACTIONS: tuple[tuple[str, Callable[[Swarm, Bot, random.Random], str], float], ...] = (
    ("create", action_create, 0.45),
    ("like", action_like, 0.55),
)


# --------------------------------------------------------------------------
# Provisioning and the loop
# --------------------------------------------------------------------------


def open_bot(cfg: Config, index: int, swarm: Swarm, used: set[str]) -> Bot:
    username, email = make_identity(swarm.faker, index)
    # faker can repeat a name inside one swarm; two bots must not share a jar.
    for attempt in range(1, 8):
        if username.lower() not in used:
            break
        username, email = make_identity(swarm.faker, index, attempt=attempt)
    used.add(username.lower())
    client = httpx.Client(
        base_url=cfg.base_url,
        timeout=HTTP_TIMEOUT,
        headers={CSRF_HEADER: CSRF_VALUE},
    )
    return Bot(
        index=index,
        name=username,
        email=email,
        client=client,
    )


def ensure_account(bot: Bot, cfg: Config, swarm: Swarm) -> None:
    """Register the account, or log into one left by a previous run."""
    username, email = bot.name, bot.email
    for attempt in range(8):
        response = bot.call(
            "POST",
            "/api/auth/register",
            expect={201, 409},
            json={"username": username, "email": email, "password": cfg.password},
        )
        if response.status_code == 201:
            bot.name, bot.email = username, email
            return

        code = _code(response)
        if code == "username_taken":
            # Same name and the shared password: an account from the previous
            # run, no duplicate to create.
            login = bot.call(
                "POST",
                "/api/auth/login",
                expect={200, 401},
                json={"login": username, "password": cfg.password},
            )
            if login.status_code == 200:
                bot.name, bot.email = username, email
                return
        elif code != "email_taken":
            raise StartupError(f"register answered {response.status_code} {code!r}")

        username, email = make_identity(swarm.faker, bot.index, attempt=attempt + 1)
    raise StartupError(f"could not provision bot #{bot.index}: names keep colliding")


def provision(cfg: Config, swarm: Swarm) -> list[Bot]:
    used: set[str] = set()
    for index in range(1, cfg.count + 1):
        bot = open_bot(cfg, index, swarm, used)
        # Append before registering: a half-provisioned bot must still be
        # closed (log file, clients) if a later registration fails.
        swarm.bots.append(bot)
        ensure_account(bot, cfg, swarm)
        if index % 25 == 0 or index == cfg.count:
            print(f"[bots] provisioned {index}/{cfg.count}", flush=True)
    return swarm.bots


def _outcome(note: str) -> tuple[str, str]:
    """Split an action note into its stdout mark and the human part.

    An idle turn passes without a request (spent like budget, no tracks yet)
    but still counts as a successful turn, so the mark tells it from a 2xx.
    """
    prefix = "skipped: "
    if note.startswith(prefix):
        return "skip", note[len(prefix) :]
    return "ok", note


def run_action(swarm: Swarm, bot: Bot, rng: random.Random, stats: Counter[str]) -> None:
    name, action, _weight = rng.choices(ACTIONS, weights=[a[2] for a in ACTIONS])[0]
    bot.action = name
    try:
        note = action(swarm, bot, rng)
        stats[name] += 1
        mark, detail = _outcome(note)
        print(f"[bots] {bot.name}: {name} {mark} {detail}".rstrip(), flush=True)
    except Failure as exc:
        stats["errors"] += 1
        print(f"[bots] ERROR bot={bot.name} action={name}: {exc}", flush=True)
    except Exception as exc:  # noqa: BLE001 - keep the swarm alive, log the bug
        stats["errors"] += 1
        print(
            f"[bots] ERROR bot={bot.name} action={name}: probe crashed: {exc!r}",
            flush=True,
        )
        traceback.print_exc()


def check_health(cfg: Config, client: httpx.Client) -> None:
    try:
        response = client.get("/api/health", timeout=5.0)
    except httpx.HTTPError as exc:
        raise StartupError(
            f"hub is not answering at {cfg.base_url}: {exc!r}; start it with ./run.sh"
        ) from exc
    if response.status_code != 200:
        raise StartupError(
            f"/api/health answered {response.status_code} at {cfg.base_url}"
        )


def main(argv: list[str] | None = None) -> int:
    cfg = parse_args(argv)
    rng = random.Random()
    swarm = Swarm(cfg=cfg, faker=Faker(cfg.locale))
    swarm.anon = httpx.Client(
        base_url=cfg.base_url,
        timeout=HTTP_TIMEOUT,
        headers={CSRF_HEADER: CSRF_VALUE},
    )
    stats: Counter[str] = Counter()

    print(
        f"[bots] hub={cfg.base_url} bots={cfg.count} "
        f"delay={cfg.delay_min:.0f}..{cfg.delay_max:.0f}s",
        flush=True,
    )
    try:
        check_health(cfg, swarm.anon)
        # Surface a missing backend import before creating accounts.
        random_params(rng)
        provision(cfg, swarm)
    except (StartupError, RuntimeError) as exc:
        print(f"[bots] startup failed: {exc}", flush=True)
        close_swarm(swarm)
        return 2
    except KeyboardInterrupt:
        print("[bots] interrupted during startup", flush=True)
        close_swarm(swarm)
        return 130

    now = time.monotonic()
    for bot in swarm.bots:
        # Stagger the first turn so a hundred bots do not fire on the same tick.
        bot.next_at = now + rng.uniform(0, cfg.delay_max)

    try:
        if cfg.once:
            for bot in swarm.bots:
                run_action(swarm, bot, rng, stats)
        else:
            while True:
                now = time.monotonic()
                due = [bot for bot in swarm.bots if bot.next_at <= now]
                if not due:
                    time.sleep(
                        max(
                            0.05,
                            min(1.0, min(bot.next_at for bot in swarm.bots) - now),
                        )
                    )
                    continue
                rng.shuffle(due)
                for bot in due:
                    run_action(swarm, bot, rng, stats)
                    bot.next_at = time.monotonic() + rng.uniform(
                        cfg.delay_min, cfg.delay_max
                    )
    except KeyboardInterrupt:
        print("[bots] interrupted", flush=True)
    finally:
        close_swarm(swarm)

    print(f"[bots] done: {summarize(stats)}", flush=True)
    if cfg.once and stats["errors"]:
        return 1
    return 0


def summarize(stats: Counter[str]) -> str:
    parts = [f"{name}={count}" for name, count in sorted(stats.items())]
    return " ".join(parts) or "no actions"


def close_swarm(swarm: Swarm) -> None:
    for bot in swarm.bots:
        bot.client.close()
    if swarm.anon is not None:
        swarm.anon.close()
