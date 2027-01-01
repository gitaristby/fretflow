"""In-process sliding-window limiter for cheap social actions.

The hub runs as a single process, so a per-process window is enough to stop a
script from toggling a like thousands of times a minute. The state is dropped on
restart: limits here are anti-spam, not a durable quota (unlike imports, whose
rows keep their quota across restarts).
"""

from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

_hits: dict[str, deque[float]] = defaultdict(deque)
# Last moment a key may still matter: its newest hit plus the window. A
# periodic sweep drops idle buckets, so the dict follows active users instead
# of growing with every user who ever acted.
_deadlines: dict[str, float] = {}
_lock = Lock()
_SWEEP_EVERY = 256
_ops = 0


def _sweep(now: float) -> None:
    """Drop buckets whose whole window has passed (caller holds the lock)."""
    for key, deadline in list(_deadlines.items()):
        if deadline <= now:
            _deadlines.pop(key, None)
            _hits.pop(key, None)


def hit(key: str, *, limit: int, window_seconds: float) -> float:
    """Record an attempt and return the wait in seconds, or `0.0` if allowed."""
    if limit <= 0:
        return 0.0

    global _ops
    now = monotonic()
    cutoff = now - window_seconds
    with _lock:
        _ops += 1
        if _ops % _SWEEP_EVERY == 0:
            _sweep(now)
        bucket = _hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return max(0.0, bucket[0] + window_seconds - now)
        bucket.append(now)
        _deadlines[key] = now + window_seconds
        return 0.0


def reset() -> None:
    """Drop every window (tests start from a clean limiter)."""
    global _ops
    with _lock:
        _hits.clear()
        _deadlines.clear()
        _ops = 0
