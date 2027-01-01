"""Which accounts sit outside the per-user limits.

The dev swarm's only mark is the name prefix (see docs/bots.md); there is no
column and no flag on the row.
"""

from __future__ import annotations

from ...models.user import User
from .. import app_settings

BOT_PREFIX = "bot_"


def is_bot(user: User) -> bool:
    return user.username_lower.startswith(BOT_PREFIX)


def limits_exempt(user: User) -> bool:
    """Whether this account is currently outside the per-user limits."""
    return app_settings.current().limits_exempt_bots and is_bot(user)


__all__ = ["BOT_PREFIX", "is_bot", "limits_exempt"]
