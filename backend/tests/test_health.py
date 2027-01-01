from __future__ import annotations


def test_health(client) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_api_route_is_json_404(client) -> None:
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_api_answers_are_not_cached(client) -> None:
    # `liked` is per viewer, so a cached listing would show a stale heart.
    response = client.get("/api/tracks?scope=catalog")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
