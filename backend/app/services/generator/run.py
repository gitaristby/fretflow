"""One generation run: validate, render a MIDI file, resolve the parameters.

The parameters are validated against the whitelist *before* the generator runs
(`registry.normalize_params`), and `form` is stored as the generator resolved
it (`auto` -> concrete value), so the hub hashes the effective configuration
instead of the request placeholder.
"""

from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...core.error_codes import ErrorCode
from ...core.errors import ApiError
from .. import app_settings
from . import core
from .registry import _invalid, config_hash, normalize_params


@dataclass
class GeneratedTrack:
    """Result of one generation run, before it is persisted."""

    params: dict[str, Any]
    config_hash: str
    midi_path: Path
    workdir: Path
    info: dict[str, Any] = field(default_factory=dict)

    def cleanup(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


_tuning_cache: tuple[int, core.Tuning] | None = None


def tuning_from_settings() -> core.Tuning:
    """Build the generator's tunable constants from the admin settings.

    Stored values are whole percents (volumes, chances, dynamic factors) and
    MIDI levels (velocities, panorama); the generator works with fractions
    and raw MIDI values. Reversed ranges and min>max are normalised here so a
    hand-edited row can never break `rng.randint`: stored bounds stay plain.

    The result is cached against `app_settings.revision()`, so the DB rows are
    converted once per load/save instead of once per generation.
    """
    global _tuning_cache
    revision = app_settings.revision()
    if _tuning_cache is not None and _tuning_cache[0] == revision:
        return _tuning_cache[1]

    values = app_settings.current()
    volume = {
        inst.key: getattr(values, f"generator_volume_{inst.key}") / 100
        for inst in core.POOL
    }
    accomp_min, accomp_max = sorted(
        (values.generator_accompaniment_min, values.generator_accompaniment_max)
    )
    pan_min, pan_max = sorted((values.generator_pan_min, values.generator_pan_max))
    tuning = core.Tuning(
        instrument_volume=volume,
        guitar_base_vel=values.generator_guitar_base_vel,
        guitar_arc_vel=values.generator_guitar_arc_vel,
        guitar_arc_end=values.generator_guitar_arc_end,
        piano_vel_scale=values.generator_piano_vel_scale / 100,
        pan_min=pan_min,
        pan_max=pan_max,
        vel_ramp_start=values.generator_vel_ramp_start / 100,
        vel_fade_end=values.generator_vel_fade_end / 100,
        accompaniment_min=accomp_min,
        accompaniment_max=accomp_max,
        max_repeats=values.generator_instrument_max_repeats,
        intro_pickup_chance=values.generator_intro_pickup_chance / 100,
        half_chance=values.generator_half_chance / 100,
    )
    _tuning_cache = (revision, tuning)
    return tuning


def generate(raw: dict[str, Any]) -> GeneratedTrack:
    """Validate, generate one MIDI file into a temp dir, resolve effective params."""
    params = normalize_params(raw)

    workdir = Path(tempfile.mkdtemp(prefix="fretflow-midi-"))
    try:
        # The whitelist is also the call: a parameter accepted by the registry
        # is passed to the generator.
        info = core.generate(
            outdir=str(workdir),
            tuning=tuning_from_settings(),
            **params,
        )
    except ValueError as exc:
        shutil.rmtree(workdir, ignore_errors=True)
        # The text is the generator's, possibly with a path in it; `details`
        # keeps the stable reason key the SPA translates.
        raise _invalid("params", "invalid_params") from exc
    except BaseException:
        shutil.rmtree(workdir, ignore_errors=True)
        raise

    midi_path = Path(info["path"])
    if not midi_path.is_file():
        shutil.rmtree(workdir, ignore_errors=True)
        raise ApiError(502, ErrorCode.GENERATOR_FAILED)

    # `form` comes back resolved (auto -> concrete value): store and hash the
    # effective configuration, not the request placeholder.
    resolved = dict(params)
    resolved["form"] = info.get("form", params["form"])

    return GeneratedTrack(
        params=resolved,
        config_hash=config_hash(resolved),
        midi_path=midi_path,
        workdir=workdir,
        info=info,
    )


__all__ = ["GeneratedTrack", "generate", "tuning_from_settings"]
