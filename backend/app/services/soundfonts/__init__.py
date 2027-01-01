"""The SoundFont library and the two banks the hub serves.

See `docs/packages.md` and `docs/soundfonts.md`.

The hub does not ship binaries. Every full bank is a plain file in
`<soundfont_dir>/banks/`, and the setting `soundfont_bank` names the one the
server sounds with. That setting is a panel key (`services/app_settings.py`)
layered over `FRETFLOW_SOUNDFONT_BANK`, so it is read through `current()`, not
from the env directly: a change saved in the panel applies to the next request,
and `report()` rebuilds the derived bank right away. Two stable names are served
under `/soundfont/{name}-{sha8}.sf2`:

- `full` — the configured file untouched: imported material may use any
  instrument, so it cannot be trimmed;
- `gen` — a bank derived from the same file at startup (`build.py`) with only
  the presets the generator can write (its instrument pool); generated tracks
  use it, so they do not download a whole library.

The URL carries the content hash, so a client may cache it forever: another
file, another address. The derived bank's name carries the hash of its source,
so a changed setting or a replaced file is never served from a stale build.

Resolution lives in one place so the route, the startup build and the question
"which URL should the app load" cannot disagree; `bank_url_for` holds the choice
itself, so the consumers cannot drift apart again.

A missing bank is not an error: the import and practice pages explain that
listening is unavailable instead of failing.
"""

from __future__ import annotations

import hashlib
import logging
import time
from pathlib import Path
from typing import Literal

from ...core.config import get_settings
from .build import BankError, build_gen_bank, write_atomic

logger = logging.getLogger(__name__)

BankName = Literal["full", "gen"]
# The names the route serves; everything else in the library stays private.
SERVED_BANKS: tuple[BankName, ...] = ("full", "gen")
# What a bank is chosen for: the kinds must stay in sync with `bank_url_for`.
ContentKind = Literal["generated", "imported", "import"]

BANKS_SUBDIR = "banks"
DERIVED_SUBDIR = "derived"
DERIVED_PREFIX = "gen-"

# sha256 is expensive for a bank of tens of megabytes; the file rarely changes,
# so hash once per process and key it by size+mtime to notice a re-provisioned
# bank. Hashing is streamed: a bank can be several hundred MB.
_sha_cache: dict[str, tuple[int, int, str]] = {}
_HASH_CHUNK = 1 << 20


def _resolve(path: Path) -> Path:
    """Settings paths are relative to the working directory (repo root)."""
    expanded = path.expanduser()
    if not expanded.is_absolute():
        expanded = Path.cwd() / expanded
    return expanded.resolve()


def library_dir() -> Path:
    """Where the full banks live: `<soundfont_dir>/banks/`."""
    return _resolve(get_settings().soundfont_dir) / BANKS_SUBDIR


def derived_dir() -> Path:
    """Where the built gen banks live: `<soundfont_dir>/derived/`."""
    return _resolve(get_settings().soundfont_dir) / DERIVED_SUBDIR


def configured_bank() -> str:
    """Effective bank setting: the panel value over `FRETFLOW_SOUNDFONT_BANK`.

    The import is local because `services/app_settings.py` imports this package
    for the library paths; resolving the name is what has to come back the other
    way, and only at call time.
    """
    from .. import app_settings

    return app_settings.current().soundfont_bank


def bank_filename() -> str | None:
    """The configured bank file name, or `None` when the setting is unusable.

    The value is a file name inside `library_dir()`, never a path: a setting
    that could escape the library would let a typo serve `../../.ssh/id_rsa`
    under a public URL.
    """
    name = configured_bank().strip()
    if not name or name != Path(name).name or name in {".", ".."}:
        return None
    return name


def active_bank_path() -> Path | None:
    """File the hub sounds with; may be missing, or `None` when misconfigured."""
    name = bank_filename()
    return None if name is None else library_dir() / name


def bank_sha8(path: Path) -> str:
    """First 8 hex digits of the bank hash, cached by size and mtime."""
    stat = path.stat()
    cached = _sha_cache.get(str(path))
    if (
        cached is not None
        and cached[0] == stat.st_size
        and cached[1] == stat.st_mtime_ns
    ):
        return cached[2]
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_HASH_CHUNK), b""):
            digest.update(block)
    value = digest.hexdigest()[:8]
    _sha_cache[str(path)] = (stat.st_size, stat.st_mtime_ns, value)
    return value


def derived_path(source: Path) -> Path:
    """Where the gen bank of `<source>` is built (or already is)."""
    return derived_dir() / f"{DERIVED_PREFIX}{bank_sha8(source)}.sf2"


def gen_path() -> Path | None:
    """The derived bank of the configured file, `None` while it is not built."""
    source = active_bank_path()
    if source is None or not source.is_file():
        return None
    target = derived_path(source)
    return target if target.is_file() else None


def bank_path(name: BankName) -> Path | None:
    """File behind a served name; `None` when that bank is not available."""
    return active_bank_path() if name == "full" else gen_path()


def bank_url(name: BankName) -> str | None:
    """Versioned URL of an available bank, or `None` when it is missing."""
    path = bank_path(name)
    if path is None or not path.is_file():
        return None
    return f"/soundfont/{name}-{bank_sha8(path)}.sf2"


def bank_url_for(content: ContentKind) -> str | None:
    """URL of the bank for some content; `None` when no bank is available.

    Generated tracks follow the generator's instrument pool, so they take the
    gen bank derived from the configured file; until that is built (or when the
    file lacks a preset) they fall back to the full bank. Imported material may
    use any instrument, so it always asks for the full bank.
    """
    if content == "generated":
        return bank_url("gen") or bank_url("full")
    return bank_url("full")


def prune_derived(keep: Path | None) -> list[Path]:
    """Delete derived banks of other sources: one configured file, one build."""
    removed: list[Path] = []
    directory = derived_dir()
    if not directory.is_dir():
        return removed
    # Every derived file is named `<name>-<sha8>.sf2`; sweeping all of them also
    # removes leftovers of an older name such as `small-*`.
    for path in directory.glob("*.sf2"):
        if keep is not None and path == keep:
            continue
        path.unlink(missing_ok=True)
        removed.append(path)
    return removed


def report() -> None:
    """Build the derived bank for the configured file and report both of them.

    Called at startup and after the panel changes `soundfont_bank`. The derived
    bank is keyed by its source hash, so this is one build after a change of the
    setting (or of the file behind it) and a cheap cache hit otherwise. Nothing
    here raises: a missing or unusable bank is a warning, generated tracks fall
    back to the full bank.
    """
    source = active_bank_path()
    if source is None:
        logger.warning(
            "soundfont bank %r is not a file name inside %s: nothing is served "
            "(fix the soundfont_bank setting)",
            configured_bank(),
            library_dir(),
        )
        return
    if not source.is_file():
        logger.warning(
            "soundfont bank is missing at %s: listening will be unavailable for "
            "the material that needs it (run scripts/fetch_soundfonts.py)",
            source,
        )
        return

    logger.info("soundfont full bank: %s", source)
    started = time.perf_counter()
    try:
        gen, built = ensure_gen()
    except Exception:  # noqa: BLE001 - generated tracks fall back to `full`
        logger.warning(
            "could not derive the gen bank from %s: generated tracks will use "
            "the full one",
            source,
            exc_info=True,
        )
        return
    if built:
        logger.info(
            "soundfont gen bank built from %s in %.1f s: %s",
            source.name,
            time.perf_counter() - started,
            gen,
        )
    else:
        logger.info("soundfont gen bank: %s", gen)


def ensure_gen() -> tuple[Path, bool]:
    """Make sure the derived bank of the configured file exists.

    Returns (path, built): `built` is `False` when a previous build was reused.
    Raises `build.BankError` when the source lacks the generator's presets,
    which is a warning at startup: generated tracks then use the full bank.
    """
    source = active_bank_path()
    if source is None or not source.is_file():
        raise FileNotFoundError("no SoundFont bank is configured or provisioned")
    target = derived_path(source)
    if target.is_file():
        prune_derived(target)
        return target, False
    data, _ = build_gen_bank(source)
    write_atomic(target, data)
    prune_derived(target)
    return target, True


__all__ = [
    "BANKS_SUBDIR",
    "BankError",
    "BankName",
    "ContentKind",
    "DERIVED_PREFIX",
    "DERIVED_SUBDIR",
    "SERVED_BANKS",
    "active_bank_path",
    "bank_filename",
    "bank_path",
    "bank_sha8",
    "bank_url",
    "bank_url_for",
    "configured_bank",
    "derived_dir",
    "derived_path",
    "ensure_gen",
    "library_dir",
    "prune_derived",
    "report",
    "gen_path",
]
