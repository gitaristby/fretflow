"""SQLAlchemy engine, session factory, declarative base and the insert helper.

The transaction belongs to the router: one API call is one `db.commit()` and a
service (`app/services/*`) only mutates the session. `insert_or_find` is the
single exception to "no rollback in a service" and it is documented there.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, TypeVar

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings
from .error_codes import ErrorCode
from .errors import ApiError

settings = get_settings()


def _ensure_sqlite_dir(url: str) -> None:
    """Create the parent directory of a file-backed SQLite database."""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        return
    path = url[len(prefix) :]
    if not path or path == ":memory:":
        return
    Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)


_ensure_sqlite_dir(settings.db_url)
_is_sqlite = settings.db_url.startswith("sqlite")

engine = create_engine(
    settings.db_url,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record) -> None:  # noqa: ANN001
    """SQLite ignores foreign keys unless enabled per connection."""
    if not _is_sqlite:
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine, autoflush=False, expire_on_commit=False, class_=Session
)


class Base(DeclarativeBase):
    """Declarative base shared by all models and Alembic."""


T = TypeVar("T")


def insert_or_find(
    db: Session,
    row: Any,
    *,
    find: Callable[[], T | None],
) -> tuple[bool, T | None]:
    """Insert `row`, or hand back the row a unique constraint already protects.

    A duplicate is left to the unique constraint instead of a "select, then
    insert" check, so two concurrent requests cannot both create the same
    track. The attempt is a `flush()`, not a commit: the caller still owns the
    transaction.

    Returns `(created, found)`. `created` is true when the insert won and the
    caller then owns a pending `row`; otherwise the transaction was rolled
    back -- so nothing else may be pending in the session, which is why callers
    insert as the first write of a transaction -- and `found` is what `find()`
    returned. A clash that is not the expected duplicate (`find()` gives
    nothing) is a `409 conflict`: the row changed under the request.
    """
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        existing = find()
        if existing is None:
            raise ApiError(409, ErrorCode.CONFLICT) from exc
        return False, existing
    return True, None


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


__all__ = ["Base", "Engine", "SessionLocal", "engine", "get_db", "insert_or_find"]
