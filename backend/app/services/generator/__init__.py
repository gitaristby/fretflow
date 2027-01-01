"""The generator: music engine, parameter whitelist and one run.

`services.generator` is the public name: routers, `services.tracks`,
the bot swarm and the tests import it. The package is split
by responsibility and re-exports the whole surface here, so a caller never
reaches into a submodule:

  * `core` — the generator itself: theory, patterns, melody, arrangement and
    the MIDI renderer (formerly the external `melodygen` package);
  * `registry` — the parameter whitelist: types, defaults, domains, validation,
    `config_hash`, the default title;
  * `run` — one generation run and its temporary workdir.
"""

from __future__ import annotations

from ...core.errors import ApiError
from .registry import (
    BARS_STEP,
    MAX_BARS,
    MAX_BPM,
    MIN_BARS,
    MIN_BPM,
    PARAM_DEFAULTS,
    PARAM_FIELDS,
    PARAM_SPEC,
    Domain,
    ParamKind,
    ParamSpec,
    choices,
    config_hash,
    default_title,
    normalize_params,
    seed_bounds,
)
from .run import GeneratedTrack, generate

__all__ = [
    "BARS_STEP",
    "Domain",
    "GeneratedTrack",
    "MAX_BARS",
    "MAX_BPM",
    "MIN_BARS",
    "MIN_BPM",
    "PARAM_DEFAULTS",
    "PARAM_FIELDS",
    "PARAM_SPEC",
    "ApiError",
    "ParamKind",
    "ParamSpec",
    "choices",
    "config_hash",
    "default_title",
    "generate",
    "normalize_params",
    "seed_bounds",
]
