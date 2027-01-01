"""Guitar chord dictionary: the subset endpoint and the committed data."""

from __future__ import annotations

from app.services import chords


def test_returns_only_the_requested_chords(client) -> None:
    response = client.get("/api/chords?symbols=Am,C,Gmaj7")

    assert response.status_code == 200
    payload = response.json()
    assert list(payload["chords"]) == ["Am", "C", "Gmaj7"]
    assert payload["chords"]["Am"][0] == {
        "frets": [None, 0, 2, 2, 1, 0],
        "fingers": [None, None, 2, 3, 1, None],
    }
    # The dictionary is static public data, so it overrides the API no-store.
    assert response.headers["cache-control"] == "public, max-age=86400"


def test_skips_unknown_symbols_and_duplicates(client) -> None:
    response = client.get("/api/chords?symbols=Am,H13,Am,,")

    assert response.status_code == 200
    assert list(response.json()["chords"]) == ["Am"]


def test_empty_query_returns_no_chords(client) -> None:
    response = client.get("/api/chords")

    assert response.status_code == 200
    assert response.json() == {"chords": {}}


def test_rejects_an_overlong_query(client) -> None:
    response = client.get("/api/chords?symbols=" + "A," * 2000)

    assert response.status_code == 422


def test_every_trainer_chord_is_in_the_dictionary() -> None:
    known = chords.catalog()
    roots = "C C# Db D D# Eb E F F# Gb G G# Ab A A# Bb B".split()
    suffixes = ("", "m", "dim", "aug", "7", "maj7", "m7", "sus4", "5")

    missing = [
        root + suffix
        for root in roots
        for suffix in suffixes
        if root + suffix not in known
    ]
    assert not missing, missing


def test_every_voicing_is_aligned_with_six_strings() -> None:
    for symbol, voicings in chords.catalog().items():
        assert voicings, f"{symbol} has no voicings"
        for voicing in voicings:
            frets = voicing["frets"]
            fingers = voicing["fingers"]
            assert len(frets) == 6 and len(fingers) == 6, symbol
            for fret, finger in zip(frets, fingers, strict=True):
                if fret is not None and fret > 0:
                    assert finger in (1, 2, 3, 4), (symbol, frets, fingers)
                else:
                    assert finger is None, (symbol, frets, fingers)
