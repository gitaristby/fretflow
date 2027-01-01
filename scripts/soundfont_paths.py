"""Where the SoundFont library lives, shared by the provisioning tools.

The defaults mirror `app.core.config.Settings.soundfont_dir` and
`soundfont_bank` (`FRETFLOW_SOUNDFONT_DIR`, `FRETFLOW_SOUNDFONT_BANK`), but the
tools stay importable without the backend installed: they only read the
environment and resolve relative paths against the repository root, so they work
from any cwd.

The library holds every full bank as a plain file; the hub derives `gen` from
the configured one at startup, so nothing here builds anything.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_DIR = "data/soundfonts"
BANKS_SUBDIR = "banks"
DERIVED_SUBDIR = "derived"


def _resolve(path: Path) -> Path:
    path = path.expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def soundfont_dir() -> Path:
    return _resolve(Path(os.environ.get("FRETFLOW_SOUNDFONT_DIR", DEFAULT_DIR)))


def library_dir() -> Path:
    """Where the full banks live: `<FRETFLOW_SOUNDFONT_DIR>/banks/`."""
    return soundfont_dir() / BANKS_SUBDIR


def derived_dir() -> Path:
    """Where the hub writes the gen banks it builds at startup."""
    return soundfont_dir() / DERIVED_SUBDIR


def bank_path(filename: str, override: str | Path | None = None) -> Path:
    """Explicit target of a tool, else `<library>/<filename>`."""
    if override is not None:
        return _resolve(Path(override))
    return library_dir() / filename


__all__ = [
    "BANKS_SUBDIR",
    "DEFAULT_DIR",
    "DERIVED_SUBDIR",
    "ROOT",
    "bank_path",
    "derived_dir",
    "library_dir",
    "soundfont_dir",
]
