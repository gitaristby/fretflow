"""Track generation, dedup, ownership and MIDI delivery."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from mido import MidiFile
from sqlalchemy import text

from app.services import tracks as tracks_service
from app.services.generator.core import POOL

from .conftest import CSRF_HEADERS, DATA_DIR, new_client, register

PARAMS = {"bpm": 96, "key": "A", "mode": "minor", "bars": 8, "seed": "4242"}


def _generate(client, **overrides):
    # The contract carries the seed as a decimal string, never a JSON number.
    payload = {**PARAMS, **overrides}
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    # A generation is only a preview; the tests below are about library tracks.
    if response.status_code == 201:
        _save(client, response.json())
    return response


def _save(client, track: dict) -> dict:
    response = client.post(f"/api/tracks/{track['id']}/save", headers=CSRF_HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def _midi_path(track: dict) -> Path:
    """Flat file of a track, named by its id."""
    return DATA_DIR / "midi" / f"{track['id']}.mid"


def test_generate_creates_row_and_file(authed_client) -> None:
    response = _generate(authed_client)
    assert response.status_code == 201, response.text
    track = response.json()

    assert track["title"] == "Am - aa - 96 BPM"
    assert track["form"] == "aa"
    assert track["total_bars"] == 12  # 2-bar intro + 8 bars + 2-bar outro
    assert track["notes_count"] > 0
    assert track["midi_url"] == f"/api/tracks/{track['id']}/midi/download"

    midi = _midi_path(track)
    assert midi.is_file()
    assert midi.name == f"{track['id']}.mid"
    assert midi.read_bytes()[:4] == b"MThd"


def test_generated_track_reports_extra_instruments(authed_client) -> None:
    """Preview and GET both carry the ordered instrumentation of the extras."""
    created = _generate(authed_client, seed=5).json()
    fetched = authed_client.get(f"/api/tracks/{created['id']}").json()

    extras = created["extra_instruments"]
    assert 2 <= len(extras) <= 4
    assert set(extras) <= {inst.key for inst in POOL}
    # Seed 5 selects the same instrument twice: duplicates are preserved.
    assert extras.count("violin") == 2
    assert fetched["extra_instruments"] == extras


def test_extra_instruments_match_midi_tracks(authed_client) -> None:
    """The API list is the real extra tracks of the stored MIDI, in order."""
    track = _generate(authed_client, seed=5).json()
    midi = MidiFile(_midi_path(track))
    extras = midi.tracks[2:]
    assert len(midi.tracks) == 2 + len(track["extra_instruments"])

    by_program = {inst.program: inst.key for inst in POOL}
    programs = [
        next(m.program for m in part if m.type == "program_change") for part in extras
    ]
    assert [by_program[p] for p in programs] == track["extra_instruments"]


def test_manual_extra_instruments_are_stored_and_hashed(authed_client) -> None:
    """Manual selection: exact list, empty means base only, hash differs from auto."""
    manual = _generate(authed_client, extra_instruments=["flute", "violin"])
    assert manual.status_code == 201, manual.text
    body = manual.json()
    assert body["extra_instruments"] == ["violin", "flute"]
    assert body["extra_instruments_selected"] == ["violin", "flute"]
    # Order of the request does not matter: the list is canonical.
    reordered = _generate(authed_client, extra_instruments=["violin", "flute"])
    assert reordered.status_code == 200
    assert reordered.json()["id"] == body["id"]

    auto = _generate(authed_client, seed=5)
    assert auto.status_code == 201
    assert auto.json()["id"] != body["id"]
    assert auto.json()["extra_instruments_selected"] is None

    only_base = _generate(authed_client, extra_instruments=[])
    assert only_base.status_code == 201
    assert only_base.json()["extra_instruments"] == []
    assert only_base.json()["extra_instruments_selected"] == []
    midi = MidiFile(_midi_path(only_base.json()))
    assert len(midi.tracks) == 2


def test_manual_extra_instruments_reject_unknown_and_duplicates(authed_client) -> None:
    for payload, reason in (
        ({"extra_instruments": ["drums"]}, "unknown"),
        ({"extra_instruments": ["flute", "flute"]}, "duplicate"),
        ({"extra_instruments": ["flute", 1]}, "string_type"),
    ):
        response = _generate(authed_client, **payload)
        assert response.status_code == 422
        assert response.json()["details"] == [
            {"field": "extra_instruments", "reason": reason}
        ]


def test_old_track_without_extra_instruments_reports_empty(authed_client, db) -> None:
    """Rows migrated with the empty default serialize as an empty list."""
    track = _generate(authed_client).json()
    db.execute(
        text(
            "UPDATE generated_tracks SET extra_instruments_json = '[]' WHERE id = :id"
        ),
        {"id": track["id"]},
    )
    db.commit()

    fetched = authed_client.get(f"/api/tracks/{track['id']}").json()
    assert fetched["extra_instruments"] == []


def test_track_carries_every_prefill_field(authed_client) -> None:
    """The card builds the generator link from the track it already has.

    The `prefill` link sends `GeneratorParams` as query parameters, so the
    listing must keep every field complete; nothing is re-fetched by track id.
    """
    created = _generate(authed_client, n16=12).json()
    fetched = authed_client.get(f"/api/tracks/{created['id']}").json()

    for field in (
        "key",
        "mode",
        "form",
        "bars",
        "strings",
        "borrowed",
        "seed",
        "n16",
    ):
        assert fetched[field] == created[field]
    assert fetched["bpm"] == 96


def test_tempo_is_written_to_the_file(authed_client) -> None:
    """Changing only BPM changes the stored tempo, not the notes."""
    slow = _generate(authed_client, bpm=60)
    fast = _generate(authed_client, bpm=160)
    assert slow.status_code == 201, slow.text
    assert fast.status_code == 201, fast.text
    slow, fast = slow.json(), fast.json()

    assert slow["id"] != fast["id"]
    assert (slow["bpm"], fast["bpm"]) == (60, 160)
    assert slow["notes_count"] == fast["notes_count"]

    assert _midi_path(slow) != _midi_path(fast)
    slow_bytes = _midi_path(slow).read_bytes()
    fast_bytes = _midi_path(fast).read_bytes()
    assert slow_bytes != fast_bytes

    for track, tempo in ((slow, 1_000_000), (fast, 375_000)):
        midi = MidiFile(_midi_path(track))
        tempos = [
            message.tempo
            for part in midi.tracks
            for message in part
            if message.type == "set_tempo"
        ]
        assert tempos and set(tempos) == {tempo}

    seconds = 12 * 4 * 60  # total_bars * beats * seconds-per-minute
    assert slow["secs"] == pytest.approx(seconds / 60)
    assert fast["secs"] == pytest.approx(seconds / 160)


def test_modal_mixture_reaches_the_generator(authed_client) -> None:
    """Borrowed chords are a first-class param.

    The generator form sends it on every submit, so a hub that dropped or
    refused it would break generation from `/generator`.
    """
    plain = _generate(authed_client, seed=7)
    richer = _generate(authed_client, seed=7, borrowed="auto", bars=16)
    assert plain.status_code == 201, plain.text
    assert richer.status_code == 201, richer.text
    track = richer.json()

    assert track["borrowed"] == "auto"
    # The switch changes the music, so the two tracks get different rows, files
    # and payloads.
    assert track["id"] != plain.json()["id"]
    assert track["total_bars"] == 20  # 2-bar intro + 16 bars + 2-bar outro
    assert _midi_path(track).is_file()
    assert _midi_path(track).read_bytes() != _midi_path(plain.json()).read_bytes()


def test_intro_is_gone(authed_client) -> None:
    """`intro` is a generator frame, not a request field.

    The two-bar intro comes from `INTRO_BARS` on every generation, so the hub
    must not accept it in the body: a request field would be a second switch.
    """
    response = _generate(authed_client, intro="pickup")
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "validation_error"

    track = _generate(authed_client).json()
    assert "intro" not in track


def test_bass_voice_is_gone(authed_client) -> None:
    """The generator dropped its second guitar voice; the hub follows.

    `bass` is no longer part of the generator whitelist, so the request body
    rejects it instead of forwarding it to `core.generate`.
    """
    response = _generate(authed_client, bass="1")
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "validation_error"

    track = _generate(authed_client).json()
    assert "bass" not in track


def test_long_form_names_fit_the_column(authed_client) -> None:
    """`head_solo` is 9 characters; the old form column was 8 wide."""
    response = _generate(authed_client, form="head_solo", bars=24)
    assert response.status_code == 201, response.text
    assert response.json()["form"] == "head_solo"


def test_duplicate_generation_returns_existing(authed_client) -> None:
    first = _generate(authed_client)
    second = _generate(authed_client)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]

    listing = authed_client.get("/api/tracks?scope=mine")
    assert listing.json()["total"] == 1


def test_auto_and_explicit_form_share_config(authed_client) -> None:
    auto = _generate(authed_client, bars=32, form="auto")
    explicit = _generate(authed_client, bars=32, form="aaba")
    assert auto.status_code == 201
    assert explicit.status_code == 200
    assert explicit.json()["id"] == auto.json()["id"]
    assert explicit.json()["form"] == "aaba"


def test_invalid_parameters(authed_client) -> None:
    cases = [
        {"bpm": 10},
        {"bpm": 161},
        {"bars": 10},
        {"bars": 72},
        {"key": "H"},
        {"mode": "aeolian"},  # лад, которого у генератора нет
        {"form": "abba"},
        {"form": "aaba", "bars": 8},
        {"form": "rondo", "bars": 8},
        {"form": "ab", "bars": 8},
        {"strings": 6},
        # The outro style is picked by the generator: the field is outside the
        # whitelist, and `extra="forbid"` refuses a body that still sends it.
        {"outro": "loud"},
        {"borrowed": "rare"},
        {"n16": 9999},
        {"seed": "-1"},
        {"seed": "not-a-number"},
        {"n16": True},
    ]
    for case in cases:
        response = _generate(authed_client, **case)
        assert response.status_code == 422, (case, response.text)
        assert response.json()["code"] == "validation_error"


def test_seed_range_edges(authed_client) -> None:
    """The seed is the whole signed 64-bit range, on the wire as a string."""
    for seed in ("0", "9223372036854775807"):
        response = _generate(authed_client, seed=seed)
        assert response.status_code == 201, (seed, response.text)
        assert response.json()["seed"] == seed

    for seed in ("9223372036854775808", "12345678901234567890"):
        response = _generate(authed_client, seed=seed)
        assert response.status_code == 422, (seed, response.text)
        assert response.json()["details"][0]["reason"] == "out_of_range"


def test_seed_must_be_a_decimal_string(authed_client) -> None:
    """A JSON number loses precision past 2^53-1, so the wire type is a string."""
    payload = {**PARAMS, "seed": 1}
    response = authed_client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "validation_error"
    # Schema-level Pydantic errors use the same `{field, reason}` shape as the
    # domain ones, so the SPA can name the rejected field.
    assert response.json()["details"] == [{"field": "seed", "reason": "string_type"}]


# Keys written with more than seven accidentals have no MIDI key signature;
# the generator spells them enharmonically instead of failing.
ENHARMONIC_KEYS = [
    ("G#", "major"),
    ("D#", "major"),
    ("A#", "major"),
    ("Db", "minor"),
    ("Gb", "minor"),
    ("Db", "harmonic_minor"),
    ("Gb", "harmonic_minor"),
]


@pytest.mark.parametrize(("key", "mode"), ENHARMONIC_KEYS)
def test_enharmonic_key_spellings_generate(authed_client, key, mode) -> None:
    """Regression: these spellings used to crash `write_midi`.

    `mido` rejects key signatures beyond seven accidentals, so the generator
    writes Ab/Eb/Bb, C#m/F#m into the file while the track keeps the key the
    user picked (title included).
    """
    response = _generate(authed_client, key=key, mode=mode)
    assert response.status_code == 201, response.text
    track = response.json()

    assert track["key"] == key
    assert track["mode"] == mode
    assert track["title"].startswith(key)
    assert _midi_path(track).is_file()


def test_enharmonic_spelling_keeps_the_same_music(authed_client) -> None:
    """G# major and Ab major differ only in the key signature meta event."""
    sharp = _generate(authed_client, key="G#", mode="major")
    flat = _generate(authed_client, key="Ab", mode="major")
    assert sharp.status_code == 201, sharp.text
    assert flat.status_code == 201, flat.text
    sharp, flat = sharp.json(), flat.json()

    assert sharp["id"] != flat["id"]
    assert sharp["notes_count"] == flat["notes_count"]
    assert _midi_path(sharp).read_bytes() == _midi_path(flat).read_bytes()


def test_count_is_rejected(authed_client) -> None:
    response = _generate(authed_client, count=3)
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_unknown_scope_is_rejected(authed_client) -> None:
    response = authed_client.get("/api/tracks?scope=elsewhere")
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_scope"


def test_listing_is_scoped_to_owner(authed_client) -> None:
    track = _generate(authed_client).json()

    other = new_client()
    register(other, username="other", email="other@example.com")

    listing = other.get("/api/tracks?scope=mine")
    assert listing.status_code == 200
    assert listing.json()["items"] == []
    assert listing.json()["total"] == 0

    # Public tracks stay readable by id and downloadable by anyone.
    assert other.get(f"/api/tracks/{track['id']}").status_code == 200
    assert other.get(f"/api/tracks/{track['id']}/midi/download").status_code == 200


def test_pagination(authed_client) -> None:
    for seed in (1, 2, 3):
        assert _generate(authed_client, seed=seed).status_code == 201

    page = authed_client.get("/api/tracks?scope=mine&limit=2&offset=0").json()
    assert page["total"] == 3
    assert len(page["items"]) == 2

    rest = authed_client.get("/api/tracks?scope=mine&limit=2&offset=2").json()
    assert len(rest["items"]) == 1
    assert {item["id"] for item in page["items"]} & {
        item["id"] for item in rest["items"]
    } == set()


def test_rename_track(authed_client) -> None:
    track = _generate(authed_client).json()
    response = authed_client.patch(
        f"/api/tracks/{track['id']}",
        json={"title": "  Night riff  "},
        headers=CSRF_HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["title"] == "Night riff"

    empty = authed_client.patch(
        f"/api/tracks/{track['id']}", json={"title": "   "}, headers=CSRF_HEADERS
    )
    assert empty.status_code == 422


def test_rename_does_not_break_dedup(authed_client) -> None:
    track = _generate(authed_client).json()
    authed_client.patch(
        f"/api/tracks/{track['id']}",
        json={"title": "Renamed"},
        headers=CSRF_HEADERS,
    )
    again = _generate(authed_client)
    assert again.status_code == 200
    assert again.json()["id"] == track["id"]
    assert again.json()["title"] == "Renamed"


def test_foreign_track_cannot_be_renamed_or_deleted(authed_client) -> None:
    track = _generate(authed_client).json()

    other = new_client()
    register(other, username="intruder", email="intruder@example.com")

    rename = other.patch(
        f"/api/tracks/{track['id']}", json={"title": "Mine now"}, headers=CSRF_HEADERS
    )
    assert rename.status_code == 403
    assert rename.json()["code"] == "forbidden"

    delete = other.delete(f"/api/tracks/{track['id']}", headers=CSRF_HEADERS)
    assert delete.status_code == 403
    assert delete.json()["code"] == "forbidden"

    assert other.get(f"/api/tracks/{track['id']}").status_code == 200


def test_delete_removes_row_and_file(authed_client) -> None:
    track = _generate(authed_client).json()
    midi = _midi_path(track)
    assert midi.is_file()

    response = authed_client.delete(f"/api/tracks/{track['id']}", headers=CSRF_HEADERS)
    assert response.status_code == 204
    # The file belongs to the row: both are gone.
    assert not midi.is_file()
    assert authed_client.get(f"/api/tracks/{track['id']}").status_code == 404


def test_delete_without_file_still_succeeds(authed_client) -> None:
    """A file already gone must not turn the delete into a `500`."""
    track = _generate(authed_client).json()
    _midi_path(track).unlink()

    response = authed_client.delete(f"/api/tracks/{track['id']}", headers=CSRF_HEADERS)
    assert response.status_code == 204
    assert authed_client.get(f"/api/tracks/{track['id']}").status_code == 404


def test_midi_download(authed_client) -> None:
    track = _generate(authed_client).json()
    response = authed_client.get(f"/api/tracks/{track['id']}/midi/download")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith('.mid"')
    assert response.content[:4] == b"MThd"


def test_midi_download_removes_melody_marker(authed_client) -> None:
    """The user download is cleaned in memory; the stored file keeps its mark."""
    track = _generate(authed_client).json()
    stored = _midi_path(track).read_bytes()
    stored_midi = MidiFile(file=io.BytesIO(stored))
    stored_names = [
        message.name
        for part in stored_midi.tracks
        for message in part
        if message.type == "track_name"
    ]
    assert stored_names[0] == "Guitar [FF-MELODY]"

    response = authed_client.get(track["midi_url"])
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert response.headers["content-disposition"].endswith('.mid"')
    assert response.content[:4] == b"MThd"
    assert response.content != stored

    downloaded = MidiFile(file=io.BytesIO(response.content))
    names = [
        message.name
        for part in downloaded.tracks
        for message in part
        if message.type == "track_name"
    ]
    assert names[0] == "Guitar"
    assert all("[FF-MELODY]" not in name for name in names)

    def _semantics(midi: MidiFile):
        return [
            [
                (message.type, message.dict())
                for message in part
                if message.type != "track_name"
            ]
            for part in midi.tracks
        ]

    assert _semantics(downloaded) == _semantics(stored_midi)

    # The stored file and the raw practice endpoint are unchanged.
    assert _midi_path(track).read_bytes() == stored
    raw = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assert raw.status_code == 200
    assert raw.content == stored


@pytest.mark.parametrize(("bpm", "tempo"), [(60, 1_000_000), (120, 500_000)])
def test_download_serves_the_stored_tempo(authed_client, bpm, tempo) -> None:
    """Practice and the stored file keep the track tempo as-is."""
    track = _generate(authed_client, bpm=bpm).json()

    response = authed_client.get(f"/api/tracks/{track['id']}/midi")
    assert response.status_code == 200
    assert response.content == _midi_path(track).read_bytes()
    downloaded = MidiFile(file=io.BytesIO(response.content))
    tempos = [m.tempo for m in downloaded if m.type == "set_tempo"]
    assert tempos == [tempo]


def test_identical_content_keeps_one_file_per_track(authed_client) -> None:
    """Different users get their own row and their own copy of the bytes."""
    first = _generate(authed_client).json()

    other = new_client()
    register(other, username="clone", email="clone@example.com")
    second = _generate(other).json()

    assert first["id"] != second["id"]
    assert _midi_path(first) != _midi_path(second)
    assert _midi_path(first).read_bytes() == _midi_path(second).read_bytes()
    assert len(list((DATA_DIR / "midi").glob("*.mid"))) == 2

    # Removing one row takes its own file only.
    assert (
        authed_client.delete(
            f"/api/tracks/{first['id']}", headers=CSRF_HEADERS
        ).status_code
        == 204
    )
    assert not _midi_path(first).is_file()
    assert _midi_path(second).is_file()
    assert other.get(f"/api/tracks/{second['id']}/midi").status_code == 200


def test_a_stale_file_of_one_track_does_not_affect_another(authed_client) -> None:
    """Files are named by id, so a leftover byte string cannot collide."""
    first = _generate(authed_client).json()
    path = _midi_path(first)
    fresh = path.read_bytes()
    path.write_bytes(b"output of an older generator")

    other = new_client()
    register(other, username="collision", email="collision@example.com")
    second = _generate(other).json()

    assert _midi_path(second).read_bytes() == fresh
    assert _midi_path(first).read_bytes() == b"output of an older generator"


def test_unknown_track_is_404(authed_client) -> None:
    missing = "00000000-0000-4000-8000-000000000000"
    response = authed_client.get(f"/api/tracks/{missing}")
    assert response.status_code == 404
    assert response.json()["code"] == "track_not_found"


def test_midi_file_missing_on_disk(authed_client) -> None:
    track = _generate(authed_client).json()
    Path(_midi_path(track)).unlink()
    response = authed_client.get(f"/api/tracks/{track['id']}/midi/download")
    assert response.status_code == 404
    assert response.json()["code"] == "midi_not_found"
    assert authed_client.get(f"/api/tracks/{track['id']}/midi").status_code == 404


def test_download_name_keeps_sharp_and_cyrillic() -> None:
    """A sharp is a musical sign, and any script is a legal file name."""

    class _Row:
        id = "00000000-0000-4000-8000-000000000000"

        def __init__(self, title: str) -> None:
            self.title = title

    assert (
        tracks_service.download_name(_Row("C#m - aa - 96 BPM"), ext="gp5")
        == "C#m_-_aa_-_96_BPM.gp5"
    )
    assert (
        tracks_service.download_name(_Row("Фа диез - aa - 96 BPM"))
        == "Фа_диез_-_aa_-_96_BPM.mid"
    )
    # Path separators and quotes never reach the header.
    assert tracks_service.download_name(_Row('a/b:c "d"')) == "a_b_c_d.mid"


@pytest.mark.parametrize("ext", ["midi", "musicxml", "gp"])
def test_download_name_header_is_utf8_with_ascii_fallback(authed_client, ext) -> None:
    """All three exports send `filename*` plus a plain ASCII fallback."""
    track = _generate(authed_client).json()
    renamed = authed_client.patch(
        f"/api/tracks/{track['id']}",
        json={"title": "C#m - Фа диез"},
        headers=CSRF_HEADERS,
    )
    assert renamed.status_code == 200

    response = authed_client.get(f"/api/tracks/{track['id']}/{ext}")
    assert response.status_code == 200
    header = response.headers["content-disposition"]

    assert header.startswith('attachment; filename="')
    assert "filename*=UTF-8''C%23m_-_%D0%A4" in header
    fallback = header.split('filename="', 1)[1].split('"', 1)[0]
    assert fallback.isascii()
    assert fallback.startswith("C#m")
