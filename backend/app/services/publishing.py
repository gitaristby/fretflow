"""The one protocol "write the file, insert the row, undo the loser".

Three places store a track — a generated preview, a taken copy, a confirmed
import — and each of them writes a file for a row id before the row is known
to be unique. The row may lose a race to a concurrent request, or the insert may
fail outright; either way the file just written belongs to no row, and a
forgotten removal leaves an orphaned MIDI on disk.

The helper owns only that pair. The caller still owns the transaction: it
commits, and it compensates a failed commit (`storage.remove(row.id)`), because
the helper cannot see whether the transaction survived.

A duplicate is left to the unique constraint via `core.db.insert_or_find`, so
two concurrent requests cannot both create the row.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

from sqlalchemy.orm import Session as OrmSession

from ..core.db import insert_or_find
from . import storage

T = TypeVar("T")


def publish(
    db: OrmSession,
    row: Any,
    *,
    write_file: Callable[[], None],
    find: Callable[[], T | None],
) -> tuple[bool, T | None]:
    """Write `row`'s file, insert the row, drop the file if the row lost.

    Returns `(created, found)` as `insert_or_find` does: `created` is true when
    this call won and owns a pending row; otherwise the file just written is
    removed and `found` is the row the unique constraint protected. An
    exception from `write_file` or from the insert removes the file and
    propagates, so a failure never leaves a file behind either.

    `write_file` writes the file of `row.id` and may refuse (a lost source
    file); a refusal is just an exception, and removing a file that was never
    written is a no-op.
    """
    wrote = False
    try:
        write_file()
        wrote = True
        created, found = insert_or_find(db, row, find=find)
    except BaseException:
        if wrote:
            storage.remove(row.id)
        raise
    if not created:
        # The insert lost: the file belongs to a row nobody ever had.
        storage.remove(row.id)
    return created, found


__all__ = ["publish"]
