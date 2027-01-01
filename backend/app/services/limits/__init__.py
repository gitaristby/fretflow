"""Per-user usage limits: generation windows, disk budget and import quotas.

Hub policy, not a feature of a package, so the checks live here and the routers
only call them before writing anything. Every function is read-only except
`record_generation` and `prune_events`, which add/delete log rows; the caller
owns the commit.

The dev bot swarm (`scripts/bots/`, accounts `bot_*`) generates around the
clock and would hit the hour limit at once. While `limits_exempt_bots` is on
(the default during development) such an account is not checked and its
generations are not logged; turning the flag off gives the bots the same limits
as everyone else.
"""

from __future__ import annotations

from .bots import BOT_PREFIX, is_bot, limits_exempt
from .disk import check_disk, used_bytes
from .generation import check_generation, prune_events, record_generation
from .imports import check_upload_allowed
from .report import UsageSnapshot, snapshot

__all__ = [
    "BOT_PREFIX",
    "UsageSnapshot",
    "check_disk",
    "check_generation",
    "check_upload_allowed",
    "is_bot",
    "limits_exempt",
    "prune_events",
    "record_generation",
    "snapshot",
    "used_bytes",
]
