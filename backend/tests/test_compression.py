"""Transport compression of the answers (`GZipMiddleware` in `main.py`).

The layout JSON is the reason the middleware exists: it spells `ticks`, `pitch`,
`string` and `fret` out for every note, so a long track is ~40 KB of keys the
client already knows. These tests pin the three promises of the layer: a big
JSON answer arrives gzipped and says so, a tiny answer is not inflated by the
gzip header, and the SoundFont banks — the one large binary the hub serves —
are passed through as stored.
"""

from __future__ import annotations

from .conftest import new_client
from .test_musicxml import _generate
from .test_soundfonts import BANK_BYTES, _put, bank_dir  # noqa: F401 (fixture)


def test_layout_is_gzipped_for_a_client_that_accepts_it(authed_client) -> None:
    track = _generate(authed_client)

    compressed = authed_client.get(
        track["layout_url"], headers={"Accept-Encoding": "gzip"}
    )
    plain = authed_client.get(
        track["layout_url"], headers={"Accept-Encoding": "identity"}
    )

    assert compressed.status_code == 200
    # httpx has already decoded the body: a re-encoded header means the bytes
    # on the wire were gzip, and the client still reads the original JSON.
    assert compressed.headers["content-encoding"] == "gzip"
    assert "Accept-Encoding" in compressed.headers["vary"]
    assert compressed.json() == plain.json()
    # The layout route sets its own cache policy (a day, public for a saved
    # track); it must survive the encoding.
    assert compressed.headers["cache-control"] == "public, max-age=86400"
    # A readable layout of eight bars is well over the 1 KiB threshold.
    assert len(plain.content) > 1024


def test_a_tiny_answer_is_left_alone(authed_client) -> None:
    response = authed_client.get(
        "/api/tracks/00000000-0000-0000-0000-000000000000",
        headers={"Accept-Encoding": "gzip"},
    )

    assert response.status_code == 404
    assert "content-encoding" not in response.headers
    assert response.headers["content-length"] == str(len(response.content))


def test_a_bank_is_served_as_stored(bank_dir) -> None:  # noqa: F811
    """Audio is excluded by content type: `sf2` never pays for gzip."""
    payload = BANK_BYTES * 64
    sha8 = _put(bank_dir, payload)

    response = new_client().get(
        f"/soundfont/full-{sha8}.sf2", headers={"Accept-Encoding": "gzip"}
    )

    assert response.status_code == 200
    assert "content-encoding" not in response.headers
    assert response.content == payload
