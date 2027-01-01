"""The one router every `tracks` module registers its routes on."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/tracks", tags=["tracks"])
