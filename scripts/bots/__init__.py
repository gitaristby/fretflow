"""Bot swarm: a separate dev process that fills a running hub over HTTP.

Why
---
Hand-driven clicks cover the happy path and nothing else. A swarm of accounts
that generates tracks and likes them around the clock shakes out the failures
that only show up under repeated traffic: stale viewer state in listings,
broken pagination counters, `likes_count` drift and the like rate limiter.

How
---
* `--count` (default 100) accounts are provisioned once per run with
  `POST /api/auth/register`; a name that already exists is reused through
  `POST /api/auth/login`, so restarts do not pile up duplicates.
* The loop is single-threaded and sequential: every bot has its own next turn,
  drawn uniformly from `[--delay-min, --delay-max]` seconds (5..15 by
  default), and performs exactly one random action. Missed turns are not
  replayed - the swarm is a background noise generator, not a load test.
* Bots talk only to the HTTP API (cookie session + `X-Requested-With: fetch`),
  exactly like the SPA, so the actions cover routing, schemas, serializers and
  middleware rather than the Python services behind them.
* Every action and every error is one stdout line and the swarm writes no
  files. Bots only add data: they generate tracks, rename them and toggle
  likes; nothing is deleted except a like being taken back.

Success and failure
-------------------
An action fails on anything outside the expected 2xx: a transport error, an
unexpected status, a broken body shape or a violated invariant such as
`liked` after a like.

Environment (the package's own, not `backend/app/core/config.py`)
-----------------------------------------------------------------
FRETFLOW_BOTS_BASE_URL   hub address, default http://127.0.0.1:8000
FRETFLOW_BOTS_COUNT      number of bots, default 100
FRETFLOW_BOTS_MIN_DELAY  lower bound of a bot's pause, seconds, default 5
FRETFLOW_BOTS_MAX_DELAY  upper bound of a bot's pause, seconds, default 15
FRETFLOW_BOTS_PASSWORD   shared password of bot accounts
FRETFLOW_BOTS_LOCALE     faker locale for names, e-mail and titles, default en_US
FRETFLOW_LIKE_MAX_PER_MINUTE  same window as the backend, default 30

Layout
------
`config` - constants, `Config`, argument/env parsing;
`errors` - `Failure` / `StartupError`;
`domain` - generator whitelist parameters, identities, titles;
`bot` - one bot's session and log, the request wrapper, the swarm;
`checks` - body-shape checks of hub answers;
`actions` - traffic (create, like);
`runner` - provisioning, the loop, the entry point.

Run it next to a started hub, from the repository root:

    ./run.sh --api-only                     # terminal 1
    python -m scripts.bots                  # terminal 2
    python -m scripts.bots --once --count 5  # smoke check, exit 1 on failure

This module re-exports the small surface the unit tests and external callers
use, so `from scripts.bots import random_params` keeps working while the
implementation lives in the submodules.
"""

from __future__ import annotations

from faker import Faker

from .actions import prune_like_hits
from .bot import Bot, Swarm
from .config import BOT_MAX_BPM, BOT_MIN_BPM, Config, parse_args
from .domain import generator_module, make_identity, random_params, random_title
from .errors import Failure, StartupError
from .runner import ACTIONS, main

__all__ = [
    "ACTIONS",
    "BOT_MAX_BPM",
    "BOT_MIN_BPM",
    "Bot",
    "Config",
    "Failure",
    "Faker",
    "StartupError",
    "Swarm",
    "generator_module",
    "main",
    "make_identity",
    "parse_args",
    "prune_like_hits",
    "random_params",
    "random_title",
]
