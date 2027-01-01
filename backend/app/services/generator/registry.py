"""The parameter whitelist: types, defaults, domains, validation and hashes.

Everything here is decided before the generator runs, so an unknown parameter
or a value outside a domain is a `422` instead of an exception from `core`.
The registry is the single list of parameter names and defaults: the API
schema, the model columns, the prefill link and the bot swarm are checked
against it by `tests/test_generator_params.py`.

`bpm` is the tempo of the generated MIDI file itself: the generator writes it
into ``set_tempo``, so the hub stores the same value on the track and serves the
stored bytes unchanged. `seed` is a decimal string in JSON (it is a full signed
64-bit value), while the generator and the database column use ``int``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ...core.error_codes import ErrorCode
from ...core.errors import ApiError, validation_detail
from . import core

MIN_BPM = 40
MAX_BPM = 160
MIN_BARS = 8
MAX_BARS = 64
BARS_STEP = 8


class ParamKind(str, Enum):
    """JSON type of a parameter as the hub accepts and stores it.

    ``INT_STR`` accepts a decimal string from JSON but stores a plain ``int``:
    a 19-digit seed does not survive a JSON number in JavaScript, so the wire
    format is a string while the column stays an integer.
    """

    INT = "int"
    INT_STR = "int_str"
    INT_OR_NONE = "int | None"
    STR = "str"
    STR_LIST_OR_NONE = "list[str] | None"


class Domain(str, Enum):
    """Whitelisted domain of a parameter; the value is its `choices()` key."""

    BPM = "bpm"
    BARS = "bars"
    KEYS = "keys"
    MODES = "modes"
    FORMS = "forms"
    BORROWED = "borrowed"
    STRINGS = "strings"
    INSTRUMENTS = "instruments"


# Which constant of `core` backs a domain (`SEED` has none).
_DOMAIN_ATTRS = {
    Domain.KEYS: "KEY_PC",
    Domain.MODES: "MODES",
    Domain.FORMS: "FORMS",
    Domain.BORROWED: "BORROWED",
    Domain.STRINGS: "STRING_LO",
}


def _domain_values(domain: Domain) -> list[Any]:
    """Allowed values of one domain, exactly as `choices()` reported them."""
    if domain is Domain.BPM:
        return [MIN_BPM, MAX_BPM]
    if domain is Domain.BARS:
        return [MIN_BARS, MAX_BARS]
    if domain is Domain.INSTRUMENTS:
        return [inst.key for inst in core.POOL]
    values = getattr(core, _DOMAIN_ATTRS[domain])
    return sorted(values) if domain is Domain.STRINGS else list(values)


@dataclass(frozen=True)
class ParamSpec:
    """One generator parameter: type, default, domain and role."""

    name: str
    kind: ParamKind
    default: Any
    domain: Domain | None = None
    # Whether the value is part of `config_hash` (a duplicate key).
    in_hash: bool = True
    # `seed` picks the material but is not a musical setting of the track.
    musical: bool = True


def seed_bounds() -> tuple[int, int]:
    """Seed range, read from `core` (its single definition)."""
    return core.SEED_MIN, core.SEED_MAX


# Generator error code -> hub wire reason. The rules live in
# `core.params.Params.validate()`; this is only the translation.
_REASONS = {
    "not_integer": "not_an_integer",
    "bpm_out_of_range": "out_of_range",
    "bars_not_multiple": "out_of_range",
    "n16_out_of_range": "out_of_range",
    "seed_out_of_range": "out_of_range",
    "unknown_key": "unknown",
    "unknown_mode": "unknown",
    "unknown_form": "unknown",
    "unknown_borrowed": "unknown",
    "unknown_strings": "unsupported",
    "unknown_instrument": "unknown",
    "duplicate_instrument": "duplicate",
    "not_a_list": "not_a_list",
    "form_bars_mismatch": "incompatible_with_bars",
}

# Order is the order of the API schema and of the model columns.
PARAM_SPEC: tuple[ParamSpec, ...] = (
    ParamSpec("bpm", ParamKind.INT, 96, Domain.BPM),
    ParamSpec("key", ParamKind.STR, "C", Domain.KEYS),
    ParamSpec("mode", ParamKind.STR, "major", Domain.MODES),
    ParamSpec("form", ParamKind.STR, "auto", Domain.FORMS),
    ParamSpec("bars", ParamKind.INT, 8, Domain.BARS),
    ParamSpec("strings", ParamKind.INT, 4, Domain.STRINGS),
    ParamSpec("borrowed", ParamKind.STR, "off", Domain.BORROWED),
    ParamSpec("n16", ParamKind.INT_OR_NONE, None),
    ParamSpec(
        "extra_instruments", ParamKind.STR_LIST_OR_NONE, None, Domain.INSTRUMENTS
    ),
    ParamSpec("seed", ParamKind.INT_STR, "1", musical=False),
)

PARAM_FIELDS = tuple(spec.name for spec in PARAM_SPEC)
PARAM_DEFAULTS = {spec.name: spec.default for spec in PARAM_SPEC}


def choices() -> dict[str, Any]:
    """Whitelisted parameter domains, straight from the generator."""
    return {
        spec.domain.value: _domain_values(spec.domain)
        for spec in PARAM_SPEC
        if spec.domain is not None
    }


def _invalid(field_name: str, reason: str) -> ApiError:
    return ApiError(
        422,
        ErrorCode.VALIDATION_ERROR,
        details=[validation_detail(field_name, reason)],
    )


def _require(condition: bool, field_name: str, reason: str) -> None:
    if not condition:
        raise _invalid(field_name, reason)


def _as_int(value: Any, field_name: str) -> int:
    # bool is an int subclass; reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid(field_name, "not_an_integer")
    return value


def _coerce(value: Any, spec: ParamSpec) -> Any:
    """Apply the registry type and default: ints stay ints, `n16` may be null."""
    if spec.kind is ParamKind.STR:
        if not isinstance(value, str):
            raise _invalid(spec.name, "not_a_string")
        return value
    if spec.kind is ParamKind.INT_STR:
        return _as_seed(value, spec.name)
    if spec.kind is ParamKind.INT_OR_NONE and value is None:
        return None
    if spec.kind is ParamKind.STR_LIST_OR_NONE:
        if value is None:
            return None
        if not isinstance(value, list):
            raise _invalid(spec.name, "not_a_list")
        out: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise _invalid(spec.name, "not_a_string")
            out.append(item)
        return out
    return _as_int(value, spec.name)


def _as_seed(value: Any, field_name: str) -> int:
    """A decimal seed: `"42"` from JSON, or an `int` from an internal caller."""
    if isinstance(value, bool):
        raise _invalid(field_name, "not_an_integer")
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        raise _invalid(field_name, "not_a_decimal_string")
    # `isdigit()` alone accepts non-ASCII digits and `int()` has a 4300-digit
    # conversion limit: both must be a 422, not a 500.
    if not value.isascii() or not value.isdigit():
        raise _invalid(field_name, "not_a_decimal_string")
    try:
        return int(value)
    except ValueError:
        raise _invalid(field_name, "not_a_decimal_string") from None


def normalize_params(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate request parameters against the generator whitelist.

    Two passes on purpose: every value is coerced before any domain rule runs,
    so a rule may read another field of the resolved set (the `form`/`bars`
    pair, `n16` up to `4 * bars`). An unknown key is rejected instead of being
    dropped: a caller that invented a parameter (the bot swarm, a test) must
    not silently lose it.
    """
    unknown = sorted(set(raw) - set(PARAM_FIELDS))
    if unknown:
        raise _invalid(unknown[0], "unknown")
    params = {
        spec.name: _coerce(raw.get(spec.name, spec.default), spec)
        for spec in PARAM_SPEC
    }
    # The generator takes any multiple of 8; the hub whitelist caps the form at
    # `MAX_BARS` so the SPA never asks for a page-sized file.
    _require(params["bars"] <= MAX_BARS, "bars", "out_of_range")
    try:
        core.Params(**params).validate()
    except core.GenerationError as exc:
        # Reasons stay a hub wire format; codes are the generator's.
        raise _invalid(
            exc.field or "params", _REASONS.get(exc.code, "invalid_params")
        ) from exc
    if params["extra_instruments"] is not None:
        params["extra_instruments"] = list(
            core.canonical_keys(params["extra_instruments"])
        )
    return params


def default_title(params: dict[str, Any]) -> str:
    """Human title from resolved parameters: ``Am - aa - 96 BPM``."""
    suffix = core.MODE_SUFFIX[params["mode"]]
    # `seed` is the only non-musical parameter; the title reads none of it.
    return f"{params['key']}{suffix} - {params['form']} - {params['bpm']} BPM"


def config_hash(params: dict[str, Any]) -> str:
    """sha256 over the canonical parameter JSON (title is deliberately absent)."""
    canonical = json.dumps(
        {spec.name: params.get(spec.name) for spec in PARAM_SPEC if spec.in_hash},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "BARS_STEP",
    "Domain",
    "MAX_BARS",
    "MAX_BPM",
    "MIN_BARS",
    "MIN_BPM",
    "PARAM_DEFAULTS",
    "PARAM_FIELDS",
    "PARAM_SPEC",
    "ParamKind",
    "ParamSpec",
    "choices",
    "config_hash",
    "default_title",
    "normalize_params",
    "seed_bounds",
]
