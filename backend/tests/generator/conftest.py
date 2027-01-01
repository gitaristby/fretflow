"""Generator invariant tests: pure logic, no hub sandbox.

The hub conftest (`../conftest.py`) builds an API test database and cleans it
before every test. These tests touch neither the API nor the database, so both
autouse hooks are overridden with no-ops here. Golden files are refreshed with
`MELODYGEN_UPDATE_GOLDEN=1 pytest backend/tests/generator`.
"""

from __future__ import annotations

import pytest


@pytest.fixture(scope="session", autouse=True)
def migrated_schema() -> None:
    """No database schema is needed: the generator is pure functions."""


@pytest.fixture(autouse=True)
def fresh_database() -> None:
    """No rows to clean: generator tests never touch the database."""
