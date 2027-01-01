"""Admin panel settings: the shape of the panel form and its partial update.

The whitelist, the units and the bounds have a single source in
`services/app_settings.py`; this module only declares the HTTP bodies. A key
added to the service must be added here as well — the panel renders the form
from `AdminSettingsOut.groups`, so the two never disagree about what exists.

`AdminSettingsPatch` is flat: the body is the same env-style names the service
stores, unset keys are left alone, and `reset` names the keys that go back to
the `.env` value.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from ..core.time import as_utc

SettingsGroup = Literal[
    "limits", "imports", "security", "sound", "trainer", "generator"
]
SettingsKind = Literal["int", "bool", "bank"]
SettingsUnit = Literal["count", "days", "kib", "mib", "bank", "percent", "level"]


class AdminFieldOut(BaseModel):
    """One editable row of the form; bounds and units drive the input widget."""

    key: str
    group: SettingsGroup
    kind: SettingsKind
    unit: SettingsUnit
    min: int | None
    max: int | None


class AdminGroupOut(BaseModel):
    """A section of the panel, in display order."""

    id: SettingsGroup
    fields: list[AdminFieldOut]


class AdminChangeOut(BaseModel):
    """Who changed a key and when; `by` is `null` after the account is gone."""

    at: datetime
    by: str | None

    @field_serializer("at")
    def _serialize_at(self, value: datetime) -> str:
        return as_utc(value).isoformat()


class AdminSettingsOut(BaseModel):
    """Everything the panel needs in one answer.

    `values` are the effective settings, `defaults` the env ones (shown as the
    "reset" hint), `overridden` the keys a row currently covers.
    """

    groups: list[AdminGroupOut]
    values: dict[str, int | bool | str]
    defaults: dict[str, int | bool | str]
    overridden: list[str]
    bank_options: list[str]
    readonly: dict[str, str]
    changes: dict[str, AdminChangeOut]


class AdminSettingsPatch(BaseModel):
    """Partial update; `null` and absent keys mean "leave it as it is".

    Bounds are repeated from the service specs on purpose: a rejected value must
    name the field in `details[]`, which a model-level check cannot do. The
    service still re-checks before storing.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    generation_max_per_hour: int | None = Field(default=None, ge=1, le=100_000)
    generation_max_per_day: int | None = Field(default=None, ge=1, le=1_000_000)
    disk_max_bytes_per_user: int | None = Field(default=None, ge=1, le=100 * 1024**3)
    limits_exempt_bots: bool | None = None
    like_max_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    import_max_per_hour: int | None = Field(default=None, ge=1, le=10_000)
    import_max_tracks_per_user: int | None = Field(default=None, ge=1, le=1_000_000)
    import_max_bytes: int | None = Field(default=None, ge=1, le=1024**3)
    session_ttl_days: int | None = Field(default=None, ge=1, le=3650)
    cookie_secure: bool | None = None
    soundfont_bank: str | None = Field(default=None, min_length=1, max_length=255)
    generator_accompaniment_min: int | None = Field(default=None, ge=0, le=8)
    generator_accompaniment_max: int | None = Field(default=None, ge=0, le=8)
    generator_instrument_max_repeats: int | None = Field(default=None, ge=1, le=8)
    generator_volume_piano: int | None = Field(default=None, ge=1, le=100)
    generator_volume_steel_guitar: int | None = Field(default=None, ge=1, le=100)
    generator_volume_nylon_guitar: int | None = Field(default=None, ge=1, le=100)
    generator_volume_clean_guitar: int | None = Field(default=None, ge=1, le=100)
    generator_volume_electric_piano: int | None = Field(default=None, ge=1, le=100)
    generator_volume_finger_bass: int | None = Field(default=None, ge=1, le=100)
    generator_volume_violin: int | None = Field(default=None, ge=1, le=100)
    generator_volume_cello: int | None = Field(default=None, ge=1, le=100)
    generator_volume_pizzicato: int | None = Field(default=None, ge=1, le=100)
    generator_volume_strings: int | None = Field(default=None, ge=1, le=100)
    generator_volume_flute: int | None = Field(default=None, ge=1, le=100)
    generator_volume_clarinet: int | None = Field(default=None, ge=1, le=100)
    generator_volume_tenor_sax: int | None = Field(default=None, ge=1, le=100)
    generator_volume_trumpet: int | None = Field(default=None, ge=1, le=100)
    generator_guitar_base_vel: int | None = Field(default=None, ge=1, le=127)
    generator_guitar_arc_vel: int | None = Field(default=None, ge=0, le=60)
    generator_guitar_arc_end: int | None = Field(default=None, ge=0, le=60)
    generator_piano_vel_scale: int | None = Field(default=None, ge=10, le=300)
    generator_pan_min: int | None = Field(default=None, ge=0, le=127)
    generator_pan_max: int | None = Field(default=None, ge=0, le=127)
    generator_vel_ramp_start: int | None = Field(default=None, ge=1, le=100)
    generator_vel_fade_end: int | None = Field(default=None, ge=1, le=100)
    generator_intro_pickup_chance: int | None = Field(default=None, ge=0, le=100)
    generator_half_chance: int | None = Field(default=None, ge=0, le=100)
    trainer_metronome_volume: int | None = Field(default=None, ge=1, le=100)
    reset: list[str] = Field(default_factory=list)
