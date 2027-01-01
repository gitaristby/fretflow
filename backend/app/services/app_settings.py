"""Hub settings editable in the admin panel, layered over the env defaults.

`core/config.py` stays the source of defaults: an `app_settings` row overrides
one whitelisted key at runtime, and deleting the row returns the key to its
`FRETFLOW_*` value. Only the keys in `SPECS` are reachable — a row for anything
else is ignored, and every stored value is re-validated on load, so a
hand-edited database cannot inject a setting nobody checked.

The cache holds the overrides, not the values: `current()` reads the env each
time and applies them, so a changed `.env` (or a test monkeypatching the cached
`Settings`) still shows through for keys the panel never touched. The hub runs
as a single process (`scripts/run.py`, no reloader), so a write through the
panel updates the cache and every later request sees it; a multi-process
deployment would need a re-read.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..core.config import get_settings
from ..models.app_settings import AppSettings
from ..models.user import User
from . import soundfonts

Group = Literal["limits", "imports", "security", "sound", "trainer", "generator"]
Kind = Literal["int", "bool", "bank"]
Unit = Literal["count", "days", "kib", "mib", "bank", "percent", "level"]

GIB = 1024**3


@dataclass(frozen=True)
class Spec:
    """One editable key: where it is shown, how it is stored, its bounds.

    Bounds are in stored units (bytes for `disk_max_bytes_per_user` and
    `import_max_bytes`); the panel converts to MiB/KiB for the input.
    """

    key: str
    group: Group
    kind: Kind
    unit: Unit = "count"
    minimum: int | None = None
    maximum: int | None = None


# The whitelist of the panel. Everything else in `Settings` is a deployment
# path or a protocol constant: it must be known before the app is built.
SPECS: tuple[Spec, ...] = (
    Spec("generation_max_per_hour", "limits", "int", "count", 1, 100_000),
    Spec("generation_max_per_day", "limits", "int", "count", 1, 1_000_000),
    Spec("disk_max_bytes_per_user", "limits", "int", "mib", 1, 100 * GIB),
    Spec("limits_exempt_bots", "limits", "bool"),
    Spec("like_max_per_minute", "limits", "int", "count", 1, 10_000),
    Spec("import_max_per_hour", "imports", "int", "count", 1, 10_000),
    Spec("import_max_tracks_per_user", "imports", "int", "count", 1, 1_000_000),
    Spec("import_max_bytes", "imports", "int", "kib", 1, GIB),
    Spec("session_ttl_days", "security", "int", "days", 1, 3650),
    Spec("cookie_secure", "security", "bool"),
    Spec("soundfont_bank", "sound", "bank", "bank"),
    Spec("generator_accompaniment_min", "generator", "int", "count", 0, 8),
    Spec("generator_accompaniment_max", "generator", "int", "count", 0, 8),
    Spec("generator_instrument_max_repeats", "generator", "int", "count", 1, 8),
    Spec("generator_volume_piano", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_steel_guitar", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_nylon_guitar", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_clean_guitar", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_electric_piano", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_finger_bass", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_violin", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_cello", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_pizzicato", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_strings", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_flute", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_clarinet", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_tenor_sax", "generator", "int", "percent", 1, 100),
    Spec("generator_volume_trumpet", "generator", "int", "percent", 1, 100),
    Spec("generator_guitar_base_vel", "generator", "int", "level", 1, 127),
    Spec("generator_guitar_arc_vel", "generator", "int", "level", 0, 60),
    Spec("generator_guitar_arc_end", "generator", "int", "level", 0, 60),
    Spec("generator_piano_vel_scale", "generator", "int", "percent", 10, 300),
    Spec("generator_pan_min", "generator", "int", "level", 0, 127),
    Spec("generator_pan_max", "generator", "int", "level", 0, 127),
    Spec("generator_vel_ramp_start", "generator", "int", "percent", 1, 100),
    Spec("generator_vel_fade_end", "generator", "int", "percent", 1, 100),
    Spec("generator_intro_pickup_chance", "generator", "int", "percent", 0, 100),
    Spec("generator_half_chance", "generator", "int", "percent", 0, 100),
    Spec("trainer_metronome_volume", "trainer", "int", "percent", 1, 100),
)

BY_KEY: dict[str, Spec] = {spec.key: spec for spec in SPECS}
GROUPS: tuple[Group, ...] = (
    "limits",
    "imports",
    "security",
    "sound",
    "trainer",
    "generator",
)


@dataclass(frozen=True)
class Values:
    """Effective values of the whitelisted keys, typed for the call sites."""

    generation_max_per_hour: int
    generation_max_per_day: int
    disk_max_bytes_per_user: int
    limits_exempt_bots: bool
    like_max_per_minute: int
    import_max_per_hour: int
    import_max_tracks_per_user: int
    import_max_bytes: int
    session_ttl_days: int
    cookie_secure: bool
    soundfont_bank: str
    generator_accompaniment_min: int
    generator_accompaniment_max: int
    generator_instrument_max_repeats: int
    generator_volume_piano: int
    generator_volume_steel_guitar: int
    generator_volume_nylon_guitar: int
    generator_volume_clean_guitar: int
    generator_volume_electric_piano: int
    generator_volume_finger_bass: int
    generator_volume_violin: int
    generator_volume_cello: int
    generator_volume_pizzicato: int
    generator_volume_strings: int
    generator_volume_flute: int
    generator_volume_clarinet: int
    generator_volume_tenor_sax: int
    generator_volume_trumpet: int
    generator_guitar_base_vel: int
    generator_guitar_arc_vel: int
    generator_guitar_arc_end: int
    generator_piano_vel_scale: int
    generator_pan_min: int
    generator_pan_max: int
    generator_vel_ramp_start: int
    generator_vel_fade_end: int
    generator_intro_pickup_chance: int
    generator_half_chance: int
    trainer_metronome_volume: int


_overrides: dict[str, Any] = {}
# Bumped whenever the cached overrides change (load/save/reset). Derived
# values cached outside this module (the generator's `Tuning`) key on it.
_revision = 0


def safe_bank_name(name: str) -> bool:
    """A bank setting is a file name inside the library, never a path."""
    return bool(name) and name == Path(name).name and name not in {".", ".."}


def _coerce(spec: Spec, raw: Any) -> Any | None:
    """Validated value of one key, or `None` when the stored one is unusable."""
    if spec.kind == "bool":
        return raw if isinstance(raw, bool) else None
    if spec.kind == "bank":
        return raw if isinstance(raw, str) and safe_bank_name(raw) else None
    # `bool` is an `int` in Python; it never means a number here.
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if spec.minimum is not None and raw < spec.minimum:
        return None
    if spec.maximum is not None and raw > spec.maximum:
        return None
    return raw


def defaults() -> Values:
    """The `.env` values, before any row of the panel is applied."""
    settings = get_settings()
    return Values(**{spec.key: getattr(settings, spec.key) for spec in SPECS})


def current() -> Values:
    """Effective values: env defaults with the stored overrides applied."""
    settings = get_settings()
    values: dict[str, Any] = {spec.key: getattr(settings, spec.key) for spec in SPECS}
    values.update(_overrides)
    return Values(**values)


def active_keys() -> tuple[str, ...]:
    """Keys the stored rows currently change; an unusable row is not one."""
    return tuple(spec.key for spec in SPECS if spec.key in _overrides)


def revision() -> int:
    """Version of the override cache; changes after every load/reset."""
    return _revision


def load(db: OrmSession) -> Values:
    """Read every stored override into the process cache."""
    global _overrides, _revision
    overrides: dict[str, Any] = {}
    for row in db.scalars(select(AppSettings)).all():
        spec = BY_KEY.get(row.key)
        if spec is None:
            continue
        try:
            raw = json.loads(row.value)
        except ValueError:
            continue
        value = _coerce(spec, raw)
        if value is not None:
            overrides[spec.key] = value
    _overrides = overrides
    _revision += 1
    return current()


def stored(db: OrmSession) -> list[AppSettings]:
    """Rows of the panel, for showing who changed what and when."""
    return list(db.scalars(select(AppSettings)).all())


def prune(db: OrmSession) -> list[AppSettings]:
    """Drop rows equal to the env value; a change is what a row means.

    The panel used to send its whole form, so a database written before that
    fix has a row for every key, all equal to their `FRETFLOW_*` defaults and
    all shown as changed by the last admin. Removing them at startup leaves
    only real changes. The caller commits: a service never commits.
    """
    default = defaults()
    removed: list[AppSettings] = []
    for row in stored(db):
        spec = BY_KEY.get(row.key)
        if spec is None:
            continue
        try:
            raw = json.loads(row.value)
        except ValueError:
            continue
        value = _coerce(spec, raw)
        if value is not None and value == getattr(default, spec.key):
            db.delete(row)
            removed.append(row)
    return removed


def bank_options() -> list[str]:
    """Bank files actually provisioned in the library (may be empty).

    The suffix is compared case-insensitively: banks in the wild are spelled
    both `.sf2` and `.SF2`, and the panel must offer every one of them.
    """
    directory = soundfonts.library_dir()
    if not directory.is_dir():
        return []
    return sorted(
        path.name
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() == ".sf2"
    )


def save(
    db: OrmSession,
    patch: Mapping[str, Any],
    *,
    reset: Iterable[str] = (),
    actor: User,
) -> Values:
    """Store the edited keys, drop the reset ones and reload the cache.

    The caller validates the request body; this repeats the bounds check because
    the row is the last gate before a value reaches a request handler.

    A value that changes nothing is not a change: a patch equal to the effective
    value leaves no row (and an existing row untouched), so a client that sends
    the whole form does not mark every key as edited by the last admin.
    """
    rows = {row.key: row for row in stored(db)}
    reset_keys = list(reset)
    before = current()

    for key in reset_keys:
        spec = BY_KEY.get(key)
        if spec is None:
            raise ValueError(f"unknown setting {key!r}")
        row = rows.pop(key, None)
        if row is not None:
            db.delete(row)

    for key, value in patch.items():
        spec = BY_KEY.get(key)
        if spec is None:
            raise ValueError(f"unknown setting {key!r}")
        checked = _coerce(spec, value)
        if checked is None:
            raise ValueError(f"invalid value for {key!r}")
        encoded = json.dumps(checked, ensure_ascii=True)
        row = rows.get(key)
        if row is None:
            # Equal to the env default: a row here would pin the value and show
            # the key as changed without anything having changed.
            if key not in reset_keys and checked == getattr(before, key):
                continue
            db.add(AppSettings(key=key, value=encoded, updated_by=actor.id))
        elif row.value != encoded:
            row.value = encoded
            row.updated_by = actor.id

    db.commit()
    return load(db)


def readonly() -> dict[str, str]:
    """Settings that stay in the env: they are read before the app is built."""
    settings = get_settings()
    return {
        "db_url": settings.db_url,
        "data_dir": str(settings.data_dir),
        "soundfont_dir": str(settings.soundfont_dir),
    }


def reset() -> None:
    """Forget the cached overrides (tests, and a database swap at runtime)."""
    global _overrides, _revision
    _overrides = {}
    _revision += 1


__all__ = [
    "BY_KEY",
    "GROUPS",
    "SPECS",
    "Spec",
    "Values",
    "active_keys",
    "bank_options",
    "current",
    "defaults",
    "load",
    "prune",
    "readonly",
    "reset",
    "revision",
    "safe_bank_name",
    "save",
    "stored",
]
