"""FastAPI application: the composition root.

Wiring only: middleware, error handlers, routers and the SPA. Cache policy of
the static files lives in `static_site.py`, startup sweeps in `startup.py`.
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware

from .api import (
    auth,
    chords,
    health,
    imports,
    panel,
    soundfonts,
    trainer,
    tracks,
    users,
)
from .core.errors import register_error_handlers
from .core.middleware import ApiNoStoreMiddleware, CsrfMiddleware
from .startup import lifespan
from .static_site import mount_spa

# JSON repeats its keys on every note (the fret layout is ~40 KB for a long
# track) and text assets repeat their syntax, so the transfer is dominated by
# redundancy. `minimum_size` keeps tiny answers as they are, and the middleware
# skips `audio/*`, `image/*`, `video/*`, zip and woff itself, so the SoundFont
# banks are served exactly as stored. Level 6 is the
# point where a narrow JSON body stops getting smaller for the CPU it costs.
# Added innermost: the `BaseHTTPMiddleware` layers above stream every answer,
# and a stream carries no `Content-Length` — the size limit would then be lost
# and an 80-byte error would grow with the gzip header.
COMPRESS_MIN_SIZE = 1024
COMPRESS_LEVEL = 6


def create_app() -> FastAPI:
    app = FastAPI(
        title="FretFlow API",
        version="0.1.0",
        default_response_class=JSONResponse,
        lifespan=lifespan,
    )
    app.add_middleware(
        GZipMiddleware,
        minimum_size=COMPRESS_MIN_SIZE,
        compresslevel=COMPRESS_LEVEL,
    )
    app.add_middleware(CsrfMiddleware)
    app.add_middleware(ApiNoStoreMiddleware)
    register_error_handlers(app)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    api.include_router(auth.router)
    api.include_router(tracks.router)
    api.include_router(users.router)
    api.include_router(imports.router)
    api.include_router(chords.router)
    api.include_router(trainer.router)
    # Panel settings: `/api/{token}/settings`, the token is the panel address.
    api.include_router(panel.router)
    app.include_router(api)
    # Banks live outside the JSON API (pages load them as plain URLs) but must
    # be registered before the catch-all SPA route.
    app.include_router(soundfonts.router)

    mount_spa(app)
    return app


app = create_app()

__all__ = ["app", "create_app"]
