"""Machine-readable API errors.

The backend never ships user-facing text: every error carries a stable `code`
that the frontend translates. `details` is optional structured payload.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .error_codes import ErrorCode


class ApiError(Exception):
    """Domain error rendered as `{code, details?}`."""

    def __init__(
        self,
        status_code: int,
        code: str,
        *,
        details: Any = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.details = details


def fail(status_code: int, code: str) -> ApiError:
    """Short form of a domain error without details."""
    return ApiError(status_code, code)


def error_payload(code: str, *, details: Any = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"code": code}
    if details is not None:
        payload["details"] = details
    return payload


def validation_detail(field: str, reason: str) -> dict[str, str]:
    """One entry of `validation_error.details`: stable field and reason keys."""
    return {"field": field, "reason": reason}


def _field_name(loc: tuple[Any, ...]) -> str:
    """The rejected field of a Pydantic error; `body` for a model-level one."""
    names = [part for part in loc if isinstance(part, str)]
    return names[-1] if names else "body"


def _status_code_name(status_code: int) -> str:
    return {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        413: "payload_too_large",
        422: "validation_error",
        429: "too_many_requests",
    }.get(status_code, "http_error")


async def _handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        error_payload(exc.code, details=exc.details),
        status_code=exc.status_code,
    )


async def _handle_validation_error(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        validation_detail(
            _field_name(tuple(err.get("loc", ()))),
            str(err.get("type") or "invalid"),
        )
        for err in exc.errors()
    ]
    return JSONResponse(
        error_payload(ErrorCode.VALIDATION_ERROR, details=details), status_code=422
    )


async def _handle_http_exception(
    _: Request, exc: StarletteHTTPException
) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        return JSONResponse(
            error_payload(
                str(detail["code"]),
                details=detail.get("details"),
            ),
            status_code=exc.status_code,
            headers=getattr(exc, "headers", None),
        )
    code = _status_code_name(exc.status_code)
    return JSONResponse(
        error_payload(code), status_code=exc.status_code, headers=exc.headers
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
