"""Time helpers: UTC "now" and the SQLite read fix.

`models`, `schemas` and `services` all need the same two rules, and a schema
must not import an ORM model to get them, so the helpers live in `core`.
"""

from __future__ import annotations

from datetime import datetime, timezone


def now() -> datetime:
    """Timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def utcnow() -> datetime:
    """`now()` under the name the column defaults read naturally with."""
    return now()


def as_utc(moment: datetime) -> datetime:
    """SQLite drops tzinfo on read; treat naive values as UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment


__all__ = ["as_utc", "now", "utcnow"]
