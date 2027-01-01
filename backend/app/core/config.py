"""Application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Path of the built-in frontend bundle, relative to the app package.
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


class Settings(BaseSettings):
    """Runtime configuration; every field is overridable via FRETFLOW_*."""

    model_config = SettingsConfigDict(
        env_prefix="FRETFLOW_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_url: str = "sqlite:///./data/fretflow.db"
    data_dir: Path = Path("data")
    # SoundFont library (see docs/packages.md, docs/soundfonts.md). Every
    # full bank is a plain file in `<soundfont_dir>/banks/`; the binaries are
    # provisioned or dropped there by hand and are never part of the checkout.
    # A missing bank is a warning, not a startup error.
    soundfont_dir: Path = Path("data/soundfonts")
    # Name of the bank file inside `<soundfont_dir>/banks/` the hub sounds with.
    # Startup derives `gen` from this file (services/soundfonts/build.py) and
    # serves that to generated tracks; imported material gets the file itself.
    soundfont_bank: str = "ChaosBank.sf2"

    # Upload limits of user MIDI import.
    import_max_bytes: int = 1024 * 1024
    import_max_tracks_per_user: int = 250
    import_max_per_hour: int = 20

    # Anti-spam window for like/unlike actions, per user (see core/rate_limit).
    like_max_per_minute: int = 30

    # Per-user usage limits: generations per rolling window and stored MIDI.
    # Bots of the dev swarm generate around the clock, so they are exempt while
    # this flag is on (development only; see docs/bots.md). The `bot_` name
    # prefix is the only mark, so any account with such a name bypasses the
    # limits: turn this off outside development.
    generation_max_per_hour: int = 100
    generation_max_per_day: int = 1000
    disk_max_bytes_per_user: int = 20 * 1024 * 1024
    limits_exempt_bots: bool = True

    session_ttl_days: int = 30
    cookie_secure: bool = False

    # Generator constants editable in the admin panel (group "generator").
    # Volumes, chances and dynamic factors are whole percents (1..100 = 0.01..1.0);
    # velocities and panorama are MIDI values (0..127). Defaults mirror
    # `services/generator/core/tuning.py`.
    generator_accompaniment_min: int = 2
    generator_accompaniment_max: int = 4
    generator_instrument_max_repeats: int = 2
    generator_volume_piano: int = 68
    generator_volume_steel_guitar: int = 64
    generator_volume_nylon_guitar: int = 62
    generator_volume_clean_guitar: int = 62
    generator_volume_electric_piano: int = 64
    generator_volume_finger_bass: int = 74
    generator_volume_violin: int = 64
    generator_volume_cello: int = 70
    generator_volume_pizzicato: int = 66
    generator_volume_strings: int = 60
    generator_volume_flute: int = 56
    generator_volume_clarinet: int = 58
    generator_volume_tenor_sax: int = 58
    generator_volume_trumpet: int = 62
    generator_guitar_base_vel: int = 88
    generator_guitar_arc_vel: int = 10
    generator_guitar_arc_end: int = 6
    generator_piano_vel_scale: int = 110
    generator_pan_min: int = 14
    generator_pan_max: int = 114
    generator_vel_ramp_start: int = 40
    generator_vel_fade_end: int = 40
    generator_intro_pickup_chance: int = 45
    generator_half_chance: int = 25

    # Trainer constants editable in the admin panel (group "trainer"). The
    # metronome click volume is a percentage where 100 % is three times the original
    # trainer click level; it is read by the practice page.
    trainer_metronome_volume: int = 100

    session_cookie: str = "ff_session"
    csrf_header: str = "X-Requested-With"
    csrf_value: str = "fetch"

    @property
    def midi_dir(self) -> Path:
        return self.data_dir / "midi"

    @property
    def imports_dir(self) -> Path:
        return self.data_dir / "imports"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton."""
    return Settings()
