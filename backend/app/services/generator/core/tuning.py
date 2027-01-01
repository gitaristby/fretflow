"""Runtime-tunable generator constants, editable in the admin panel.

The default values below are the generator's baseline. The hub builds a
:class:`Tuning` from the admin panel settings and passes it into
:func:`core.generate`; a :class:`~contextvars.ContextVar` carries it down to the
helpers (guitar, piano, accompaniment, intro, rhythm) so their signatures stay
as they are. Calls without a tuning (CLI, tests) use :data:`DEFAULT_TUNING`,
whose values match the constants the generator was written with, so the
generated MIDI is byte-identical.

``Tuning`` never imports the hub: it is plain data plus a context manager.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

# --- Guitar articulation and loudness ------------------------------------

GUITAR_BASE_VEL = 88  # headroom for accents and the arc: peak ≈ 109, no clipping
GUITAR_ARC_VEL = 10  # arc rise towards the middle of the piece
GUITAR_ARC_END = 6  # fade towards the last bar

# --- Piano loudness ------------------------------------------------------

PIANO_VEL_SCALE = 1.1

# --- Additional accompaniment tracks -------------------------------------

ACCOMPANIMENT_MIN = 2
ACCOMPANIMENT_MAX = 4
MAX_REPEATS = 2
PAN_MIN, PAN_MAX = 14, 114
VEL_FLOOR = 1
VEL_RAMP_START = 0.4
VEL_FADE_END = 0.4

# Fixed loudness multiplier per instrument; every pool key must have one.
INSTRUMENT_VOLUME = {
    "piano": 0.68,
    "steel_guitar": 0.64,
    "nylon_guitar": 0.62,
    "clean_guitar": 0.62,
    "electric_piano": 0.64,
    "finger_bass": 0.74,
    "violin": 0.64,
    "cello": 0.70,
    "pizzicato": 0.66,
    "strings": 0.60,
    "flute": 0.56,
    "clarinet": 0.58,
    "tenor_sax": 0.58,
    "trumpet": 0.62,
}

# --- Musical behaviour ---------------------------------------------------

# Chance that the intro gets a pickup motif (`patterns.INTRO_PICKUP`).
INTRO_PICKUP_CHANCE = 0.45
# Share of bars whose second half takes the next bar's chord.
HALF_CHANCE = 0.25


@dataclass(frozen=True)
class Tuning:
    """One generation's tunable constants; defaults are the baseline."""

    instrument_volume: Mapping[str, float] = field(
        default_factory=lambda: dict(INSTRUMENT_VOLUME)
    )
    guitar_base_vel: int = GUITAR_BASE_VEL
    guitar_arc_vel: int = GUITAR_ARC_VEL
    guitar_arc_end: int = GUITAR_ARC_END
    piano_vel_scale: float = PIANO_VEL_SCALE
    pan_min: int = PAN_MIN
    pan_max: int = PAN_MAX
    vel_ramp_start: float = VEL_RAMP_START
    vel_fade_end: float = VEL_FADE_END
    accompaniment_min: int = ACCOMPANIMENT_MIN
    accompaniment_max: int = ACCOMPANIMENT_MAX
    max_repeats: int = MAX_REPEATS
    intro_pickup_chance: float = INTRO_PICKUP_CHANCE
    half_chance: float = HALF_CHANCE


DEFAULT_TUNING = Tuning()

_tuning_var: ContextVar[Tuning] = ContextVar("fretflow_tuning", default=DEFAULT_TUNING)


def get_tuning() -> Tuning:
    """The tuning of the generation in progress (or the baseline)."""
    return _tuning_var.get()


@contextmanager
def use_tuning(tuning: Tuning | None) -> Iterator[None]:
    """Apply `tuning` for the current context; `None` keeps the baseline."""
    token = _tuning_var.set(DEFAULT_TUNING if tuning is None else tuning)
    try:
        yield
    finally:
        _tuning_var.reset(token)


__all__ = [
    "ACCOMPANIMENT_MAX",
    "ACCOMPANIMENT_MIN",
    "DEFAULT_TUNING",
    "GUITAR_ARC_END",
    "GUITAR_ARC_VEL",
    "GUITAR_BASE_VEL",
    "HALF_CHANCE",
    "INSTRUMENT_VOLUME",
    "INTRO_PICKUP_CHANCE",
    "MAX_REPEATS",
    "PAN_MAX",
    "PAN_MIN",
    "PIANO_VEL_SCALE",
    "Tuning",
    "VEL_FADE_END",
    "VEL_FLOOR",
    "VEL_RAMP_START",
    "get_tuning",
    "use_tuning",
]
