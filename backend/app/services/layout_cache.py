"""Disk cache of the fret layout answer (`GET /api/tracks/{id}/layout`).

The layout is derived from the stored MIDI file, which never changes for a
given track id (copies and imports get a new id). Recomputing it for every
practice page open is expensive, so the JSON answer is kept next to the MIDI
in `<data_dir>/layout/{id}.json`.

The cache entry carries the fingerprint `(mtime_ns, size)` of the MIDI file it
was built from: a replaced file makes the entry stale and the answer is built
again. A missing or unreadable cache file is a miss, never an error — the
cache only speeds the route up.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from ..core.config import get_settings

logger = logging.getLogger(__name__)

Fingerprint = tuple[int, int]
# Bumped when the on-disk JSON shape changes; older entries become a miss.
CACHE_VERSION = 1


def cache_dir() -> Path:
    """Flat directory of layout entries, created on demand."""
    directory = get_settings().data_dir / "layout"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _entry_path(track_id: str) -> Path:
    return cache_dir() / f"{track_id}.json"


def fingerprint(midi_path: Path) -> Fingerprint:
    """Identity of the stored MIDI the layout was computed from."""
    stat = midi_path.stat()
    return stat.st_mtime_ns, stat.st_size


def load(track_id: str, stamp: Fingerprint) -> dict[str, Any] | None:
    """The cached layout payload, or `None` when missing or stale."""
    path = _entry_path(track_id)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("unreadable layout cache entry %s", path, exc_info=True)
        return None
    if not isinstance(raw, dict):
        return None
    if raw.get("version") != CACHE_VERSION or raw.get("fingerprint") != list(stamp):
        return None
    payload = raw.get("layout")
    return payload if isinstance(payload, dict) else None


def store(track_id: str, stamp: Fingerprint, payload: dict[str, Any]) -> None:
    """Write the payload atomically; a cache write failure is only logged."""
    path = _entry_path(track_id)
    entry = {
        "version": CACHE_VERSION,
        "fingerprint": list(stamp),
        "layout": payload,
    }
    try:
        handle, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".part")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(entry, file, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp_name, path)
        except BaseException:
            Path(tmp_name).unlink(missing_ok=True)
            raise
    except OSError:
        logger.warning("cannot write layout cache entry %s", path, exc_info=True)


def remove(track_id: str) -> None:
    """Drop the entry of a deleted track; failures are logged, never raised."""
    try:
        _entry_path(track_id).unlink(missing_ok=True)
    except OSError:
        logger.warning("cannot remove layout cache entry %s", track_id, exc_info=True)


__all__ = [
    "CACHE_VERSION",
    "Fingerprint",
    "cache_dir",
    "fingerprint",
    "load",
    "remove",
    "store",
]
