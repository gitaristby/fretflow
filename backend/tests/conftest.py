"""Test fixtures: isolated database and data directory per test run.

The sandbox below is created per *process*, which is also why the suite runs
under `pytest -n auto` (`scripts/check.py --jobs`): every xdist worker imports
this module itself, gets its own `test.db`, its own `data/` and its own
`alembic upgrade head`, and no test shares a row or a file with another.
"""

from __future__ import annotations

import atexit
import contextlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
_REPO_TEMP = REPO_ROOT / ".pytest_tmp"


def _temp_base() -> Path:
    """Directory `mkdtemp` may create the run's sandbox in.

    `tempfile.gettempdir()` falls back to the *current* directory when `TEMP`,
    `TMP` and `TMPDIR` are all unset (IDE and tool runners sanitise them), and
    pytest runs from the repository root: the sandbox then landed next to the
    sources. Such a run gets the ignored `.pytest_tmp` instead.
    """
    base = Path(tempfile.gettempdir()).resolve()
    if base == REPO_ROOT or REPO_ROOT in base.parents:
        _REPO_TEMP.mkdir(parents=True, exist_ok=True)
        return _REPO_TEMP
    return base


_TEMP_BASE = _temp_base()
# Configure the app *before* anything imports `app.core.config`.
_TMP = Path(tempfile.mkdtemp(prefix="fretflow-tests-", dir=_TEMP_BASE))
# `mkdtemp` leaves the sandbox to its owner; nothing else frees it. The hook
# below does that, `atexit` covers a run that dies before the session ends.
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["FRETFLOW_DB_URL"] = f"sqlite:///{_TMP.as_posix()}/test.db"
os.environ["FRETFLOW_DATA_DIR"] = str(_TMP / "data")
# Keep the run independent of banks provisioned into the real `data/soundfonts`:
# tests expect "no bank" unless they create one themselves.
os.environ["FRETFLOW_SOUNDFONT_DIR"] = str(_TMP / "soundfonts")
os.environ["FRETFLOW_SOUNDFONT_BANK"] = "ChaosBank.sf2"
os.environ["FRETFLOW_COOKIE_SECURE"] = "false"
os.environ["FRETFLOW_SESSION_TTL_DAYS"] = "30"

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.core.rate_limit import reset as reset_rate_limits  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services import app_settings as app_settings_service  # noqa: E402

CSRF_HEADERS = {"X-Requested-With": "fetch"}

BACKEND_DIR = REPO_ROOT / "backend"
DATA_DIR = Path(os.environ["FRETFLOW_DATA_DIR"])


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config: pytest.Config) -> None:
    """Keep pytest's own `tmp_path` base out of the repository as well.

    `tmp_path_factory` resolves its base from `tempfile.gettempdir()` too, so
    with an empty `TEMP` it produced `pytest-of-<user>` next to the sources.
    The given base is normally left in place for `tmp_path_retention_count`
    runs; nesting it in the sandbox makes the hook below drop it instead.
    """
    if _TEMP_BASE == _REPO_TEMP and config.option.basetemp is None:
        config.option.basetemp = str(_TMP / "tmp-path")


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Drop the sandbox of this run.

    `engine.dispose()` comes first: on Windows an open SQLite connection keeps
    `test.db` locked and `rmtree` would silently leave the directory behind.
    """
    engine.dispose()
    shutil.rmtree(_TMP, ignore_errors=True)
    if _TEMP_BASE == _REPO_TEMP:
        # Leave nothing behind at all; a parallel run keeps the base busy.
        with contextlib.suppress(OSError):
            _REPO_TEMP.rmdir()


@pytest.fixture(scope="session", autouse=True)
def migrated_schema() -> None:
    """Build the schema from the migrations, once for the whole run.

    `Base.metadata.create_all` used to build it from the models, so a migration
    that drifted from them stayed invisible until the app met a real database.
    Here the schema comes from Alembic (`alembic/env.py` reads the same
    `FRETFLOW_DB_URL` the tests configured above, no subprocess needed) and
    `test_migrations_match_models` compares the two afterwards.
    """
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")


@pytest.fixture(autouse=True)
def fresh_database(migrated_schema: None) -> Iterator[None]:
    """Every test starts from empty tables and an empty MIDI directory.

    The schema is kept (one migration run per session, not per test): only the
    rows are deleted, in reverse dependency order. `alembic_version` is not in
    `Base.metadata`, so the recorded revision survives the cleanup.
    """
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
    reset_rate_limits()
    # The panel cache outlives its rows: the cleanup below deletes them directly.
    app_settings_service.reset()
    for name in ("midi", "imports", "layout"):
        directory = DATA_DIR / name
        if not directory.is_dir():
            continue
        for child in directory.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
    yield


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def db():
    """Direct database access for assertions."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def register(
    client: TestClient,
    username: str = "guitarist",
    email: str | None = None,
    password: str = "secret-password",
) -> dict:
    """Register a user (auto-login sets the session cookie on `client`)."""
    response = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email or f"{username.lower()}@example.com",
            "password": password,
        },
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 201, response.text
    return response.json()


def new_client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture
def authed_client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        register(test_client)
        yield test_client
