"""Trainer settings exposed to the SPA (the practice page is login-only)."""

from __future__ import annotations

from pydantic import BaseModel


class TrainerSettingsOut(BaseModel):
    """Effective trainer constants read by the practice page."""

    metronome_volume: int
