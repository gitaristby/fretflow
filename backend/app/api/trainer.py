"""Trainer settings API: constants the practice page needs at runtime.

The practice page is behind a session (`requiresAuth` in the SPA), so its
settings endpoint is gated the same way: a guest gets `401 unauthorized`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..models.user import User
from ..schemas.trainer import TrainerSettingsOut
from ..services import app_settings
from .deps import get_current_user

router = APIRouter(tags=["trainer"])


@router.get("/trainer/settings", response_model=TrainerSettingsOut)
def read_trainer_settings(
    _: User = Depends(get_current_user),
) -> TrainerSettingsOut:
    return TrainerSettingsOut(
        metronome_volume=app_settings.current().trainer_metronome_volume,
    )
