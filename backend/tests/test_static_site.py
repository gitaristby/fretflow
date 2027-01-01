"""The SPA is served by the hub with a cache policy that survives a rebuild.

There are no embedded builds left: the hub serves its own Vite bundle from
`backend/app/static`, and `reserved_prefixes()` keeps `/api` and `/soundfont`
from falling through to the SPA catch-all.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import STATIC_DIR
from app.main import create_app
from app.static_site import (
    ASSET_CACHE_CONTROL,
    HTML_CACHE_CONTROL,
    cache_control_for,
    reserved_prefixes,
)

SPA_BUILT = (STATIC_DIR / "index.html").is_file()
SPA_MARKUP = '<div id="app">'
# Routes the SPA owns; the API and the banks sit beside them, never under them.
SPA_ROUTES = ("/", "/library", "/generator", "/upload", "/import/draft-id")


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


def test_reserved_prefixes_are_api_and_soundfont() -> None:
    assert reserved_prefixes() == ("api", "soundfont")


def test_cache_control_for_assets_and_documents() -> None:
    assert cache_control_for("index.html") == HTML_CACHE_CONTROL
    assert cache_control_for("assets/index-abc.js") == ASSET_CACHE_CONTROL
    assert cache_control_for(r"assets\index-abc.js") == ASSET_CACHE_CONTROL


def test_api_is_unaffected_by_the_spa(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/does-not-exist").status_code == 404


@pytest.mark.skipif(not SPA_BUILT, reason="SPA bundle is not built")
def test_spa_routes_serve_the_app(client: TestClient) -> None:
    for route in SPA_ROUTES:
        response = client.get(route)
        assert response.status_code == 200, route
        assert SPA_MARKUP in response.text, route
        assert response.headers["cache-control"] == HTML_CACHE_CONTROL, route


@pytest.mark.skipif(not SPA_BUILT, reason="SPA bundle is not built")
def test_generator_page_route_belongs_to_the_spa(client: TestClient) -> None:
    """`/generator` is the native SPA page."""
    page = client.get("/generator")
    assert page.status_code == 200
    assert SPA_MARKUP in page.text
    assert "<title>generator</title>" not in page.text
