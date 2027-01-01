"""Process configuration: constants, `Config` and command-line/environment parsing.

Env names here belong to the swarm alone and never reach
`backend/app/core/config.py`; the one shared value is
`FRETFLOW_LIKE_MAX_PER_MINUTE`, which must match the backend.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_PASSWORD = "bot-password-123"
DEFAULT_LOCALE = "en_US"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "fetch"
LIKE_WINDOW_SECONDS = 60.0
MIDI_MAGIC = b"MThd"
USERNAME_MAX = 32
BOT_PREFIX = "bot_"
BARS_CHOICES = (8, 16, 24, 32, 40, 48, 56, 64)
# The hub accepts 40..160 BPM from people; the swarm stays inside a musical
# band so generated tracks remain plausible listening material.
BOT_MIN_BPM = 50
BOT_MAX_BPM = 160
HTTP_TIMEOUT = 30.0


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------


@dataclass
class Config:
    base_url: str
    count: int
    delay_min: float
    delay_max: float
    password: str
    locale: str
    like_limit: int
    once: bool


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def parse_args(argv: list[str] | None = None) -> Config:
    parser = argparse.ArgumentParser(
        description="Bot swarm: generate tracks and like them to fill the hub.",
    )
    parser.add_argument(
        "--base-url", default=_env("FRETFLOW_BOTS_BASE_URL", DEFAULT_BASE_URL)
    )
    parser.add_argument(
        "--count", type=int, default=int(_env("FRETFLOW_BOTS_COUNT", "100"))
    )
    parser.add_argument(
        "--delay-min",
        type=float,
        default=float(_env("FRETFLOW_BOTS_MIN_DELAY", "5")),
    )
    parser.add_argument(
        "--delay-max",
        type=float,
        default=float(_env("FRETFLOW_BOTS_MAX_DELAY", "15")),
    )
    parser.add_argument(
        "--password", default=_env("FRETFLOW_BOTS_PASSWORD", DEFAULT_PASSWORD)
    )
    parser.add_argument(
        "--locale", default=_env("FRETFLOW_BOTS_LOCALE", DEFAULT_LOCALE)
    )
    parser.add_argument(
        "--like-limit",
        type=int,
        default=int(_env("FRETFLOW_LIKE_MAX_PER_MINUTE", "30")),
        help="must match the backend's FRETFLOW_LIKE_MAX_PER_MINUTE",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="one action per bot and exit (1 if anything failed)",
    )
    args = parser.parse_args(argv)

    if args.count < 1:
        parser.error("--count must be at least 1")
    if args.delay_min < 1:
        parser.error("--delay-min must be at least 1 second")
    if args.delay_max < args.delay_min:
        parser.error("--delay-max must be >= --delay-min")
    if args.like_limit < 1:
        parser.error("--like-limit must be at least 1")

    return Config(
        base_url=args.base_url.rstrip("/"),
        count=args.count,
        delay_min=args.delay_min,
        delay_max=args.delay_max,
        password=args.password,
        locale=args.locale,
        like_limit=args.like_limit,
        once=args.once,
    )
