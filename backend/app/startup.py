"""Application lifespan: the startup sweeps and the SoundFont report.

Cleanup touches the database, so a failure (unmigrated schema, read-only disk)
is logged and ignored: it must never keep the hub from starting. The same goes
for the SoundFont banks: a missing file is a warning, and so is a build of the
derived bank that the configured file cannot satisfy.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .core.db import SessionLocal
from .services import accounts
from .services import app_settings as app_settings_service
from .services import imports as imports_service
from .services import limits
from .services import soundfonts as soundfonts_service
from .services import storage  # noqa: F401 - registers the after_delete listener
from .services import tracks as tracks_service

logger = logging.getLogger(__name__)


def report_soundfonts() -> None:
    """Build the derived bank for the configured file and report both of them.

    The settings are loaded above this call, so the bank the panel chose is the
    one that gets built. The build itself lives in `services.soundfonts`, which
    the panel calls again after a change, so a restart is not needed.
    """
    soundfonts_service.report()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Expire stale upload drafts and generated previews, then serve."""
    try:
        with SessionLocal() as db:
            # No router here, so the sweep commits for itself.
            imports_service.cleanup_drafts(db)
            # Generated previews that were never saved into a library.
            tracks_service.cleanup_drafts(db)
            # Sessions outlive their cookie until the startup sweep.
            accounts.purge_expired_sessions(db)
            # The generation log trimmed to its longest window.
            limits.prune_events(db)
            # Rows a no-op save would not have written (a whole-form body used
            # to create one per key); dropped before the cache is loaded.
            app_settings_service.prune(db)
            db.commit()
            # Panel overrides of the env settings, cached for the process.
            app_settings_service.load(db)
    except Exception:  # noqa: BLE001 - cleanup is best effort
        logger.warning("import draft cleanup failed", exc_info=True)
    try:
        report_soundfonts()
    except Exception:  # noqa: BLE001 - never block startup on file checks
        logger.warning("soundfont check failed", exc_info=True)
    yield


__all__ = ["lifespan", "report_soundfonts"]
