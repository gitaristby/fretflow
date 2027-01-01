"""Guitar chord voicings served to the practice page.

The committed file under `backend/app/data/` is the compact derived
dictionary (see `scripts/build_chord_data.py`): fresh exports are piped through
the script instead of being read at runtime. It is loaded once per process and
every request returns only the symbols it asked for.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path

CHORDS_PATH = Path(__file__).resolve().parent.parent / "data" / "chords.json"


@lru_cache(maxsize=1)
def catalog() -> dict[str, tuple[dict, ...]]:
    """The whole dictionary, immutable after the first read."""
    raw = json.loads(CHORDS_PATH.read_text(encoding="utf-8"))
    chords = raw.get("chords") if isinstance(raw, dict) else None
    if not isinstance(chords, dict):
        raise RuntimeError(f"{CHORDS_PATH}: missing chords object")
    return {str(symbol): tuple(voicings) for symbol, voicings in chords.items()}


def voicings(symbols: Iterable[str]) -> dict[str, list[dict]]:
    """Voicings of the known symbols in the requested order, duplicates dropped."""
    known = catalog()
    found: dict[str, list[dict]] = {}
    for symbol in symbols:
        if symbol in found:
            continue
        entries = known.get(symbol)
        if entries is None:
            continue
        found[symbol] = [dict(voicing) for voicing in entries]
    return found


__all__ = ["CHORDS_PATH", "catalog", "voicings"]
