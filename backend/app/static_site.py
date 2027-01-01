"""Serving the SPA bundle.

The SPA is a Vite build. Asset names carry a content hash, so they can be
cached forever; the entry document cannot. Vite deletes the previous assets on
every build, so an `index.html` reused from a browser's heuristic cache would
point at 404s after a rebuild.

The hub never builds the SPA itself: a missing build simply means there is no
SPA to serve, while the JSON API keeps working.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .core.config import STATIC_DIR

HTML_CACHE_CONTROL = "no-cache"
ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"


def reserved_prefixes() -> tuple[str, ...]:
    """Paths that belong to the JSON API and the banks.

    They must not fall through to the SPA, which would answer them with HTML.
    """
    return ("api", "soundfont")


def cache_control_for(path: str) -> str:
    """Cache policy of one SPA file: hashed asset or entry document.

    `FileResponse` gets a relative path, which may use the native separator
    (`assets\\x.js` on Windows); normalize it before splitting.
    """
    parents = PurePosixPath(path.replace("\\", "/")).parts[:-1]
    return ASSET_CACHE_CONTROL if "assets" in parents else HTML_CACHE_CONTROL


def mount_spa(app: FastAPI) -> None:
    """Serve the Vite bundle and fall back to index.html for client routes."""
    index = STATIC_DIR / "index.html"
    if not index.is_file():
        return

    static_root = STATIC_DIR.resolve()
    reserved = reserved_prefixes()

    @app.api_route(
        "/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False
    )
    async def spa(full_path: str) -> FileResponse:
        if any(
            full_path == prefix or full_path.startswith(f"{prefix}/")
            for prefix in reserved
        ):
            raise HTTPException(status_code=404)
        candidate = (static_root / full_path).resolve()
        if candidate.is_file() and static_root in candidate.parents:
            return FileResponse(
                candidate,
                headers={"Cache-Control": cache_control_for(full_path)},
            )
        return FileResponse(index, headers={"Cache-Control": HTML_CACHE_CONTROL})


__all__ = [
    "ASSET_CACHE_CONTROL",
    "HTML_CACHE_CONTROL",
    "cache_control_for",
    "mount_spa",
    "reserved_prefixes",
]
