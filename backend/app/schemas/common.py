"""Shared response types of the JSON API.

`UtcDateTime` is the wire form of every timestamp: an ISO string with an explicit
UTC offset, whether the value came from the in-memory object or was reloaded
from SQLite (which drops tzinfo). A single annotation keeps the five response
models from drifting apart.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import PlainSerializer

from ..core.time import as_utc


def _isoformat(value: datetime) -> str:
    return as_utc(value).isoformat()


UtcDateTime = Annotated[datetime, PlainSerializer(_isoformat, return_type=str)]

__all__ = ["UtcDateTime"]
