"""One rolling window over a log table: how many rows fall into it."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session as OrmSession


def count_since(
    db: OrmSession,
    model: Any,
    column: Any,
    since: datetime,
    *conditions: Any,
) -> int:
    """Rows of `model` with `column >= since` and every extra condition.

    The windows are per owner, so the caller passes `Model.owner_id == id` as a
    condition; the helper itself stays model-agnostic because the generation
    log and the draft table are counted the same way.
    """
    return (
        db.scalar(
            select(func.count()).select_from(model).where(column >= since, *conditions)
        )
        or 0
    )


__all__ = ["count_since"]
