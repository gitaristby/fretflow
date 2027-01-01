"""CSRF guard for state-changing requests."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from .config import get_settings
from .error_codes import ErrorCode
from .errors import error_payload

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# JSON API answers are per-viewer: `liked` and `likes_count` change without the
# URL changing, so a browser cache would show the state from before a like.
API_PREFIX = "/api"


class CsrfMiddleware(BaseHTTPMiddleware):
    """`SameSite=Lax` plus a custom header for every mutating request.

    Cross-site form posts cannot set `X-Requested-With`, so requiring it blocks
    them while staying cookie-less on the client side.
    """

    def __init__(self, app: ASGIApp) -> None:
        super().__init__(app)
        settings = get_settings()
        self.header = settings.csrf_header
        self.value = settings.csrf_value

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method in MUTATING_METHODS:
            if request.headers.get(self.header) != self.value:
                return JSONResponse(error_payload(ErrorCode.FORBIDDEN), status_code=403)
        return await call_next(request)


class ApiNoStoreMiddleware(BaseHTTPMiddleware):
    """Stop the browser from reusing a JSON API answer.

    Listings carry the viewer's `liked` flag; without an explicit header a
    heuristic cache could serve the catalog from before a like made in the
    library, and the hearts would look empty. Responses that already set
    `Cache-Control` (import drafts) keep theirs.
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith(API_PREFIX) and "cache-control" not in {
            name.lower() for name in response.headers
        }:
            response.headers["Cache-Control"] = "no-store"
        return response
