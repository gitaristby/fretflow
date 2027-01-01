"""SoundFonts: the bank library, the two served names, the derived `gen` bank
and the bank each kind of content follows (see docs/soundfonts.md)."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services import soundfonts
from app.services.generator.core.instruments import POOL
from app.services.soundfonts import build as sfbuild

from .conftest import CSRF_HEADERS

REPO_ROOT = Path(__file__).resolve().parents[2]
BANK_NAME = "ChaosBank.sf2"

# Any bytes work for delivery: the route never parses the file, it only hashes
# and streams it. The builder tests below use a synthetic bank instead.
BANK_BYTES = b"RIFF\x00\x00\x00\x00sfbk" + b"fake bank" * 64

# The generator's presets, read from the pool registry independently of the
# constant in build.py, in the order the synthetic bank declares them.
POOL_PRESETS = tuple((0, inst.program) for inst in POOL)
SYNTH_PRESETS = POOL_PRESETS


def _name(value: bytes) -> bytes:
    assert len(value) <= 20
    return value.ljust(20, b"\0")


def _pairs(rows: list[tuple[int, int]]) -> bytes:
    return b"".join(struct.pack("<HH", first, second) for first, second in rows)


def _sf2(presets=SYNTH_PRESETS, points: int = 64) -> bytes:
    """A minimal but well-formed SF2: one zone per preset, one sample each.

    Real banks are megabytes, but the builder only rewrites the chunk tree, so a
    few hundred bytes of sample data exercise every code path. The result parses
    exactly like a shipped bank (`sfbuild.read_bank`), which keeps the tests
    offline and fast.
    """
    smpl = bytearray(b"\0\0" * sfbuild.LEAD_POINTS)
    shdr: list[bytes] = []
    position = sfbuild.LEAD_POINTS
    for index in range(len(presets)):
        smpl += bytes((index * 37 + step) % 256 for step in range(points * 2))
        start = position
        end = start + points - 1
        shdr.append(
            _name(f"sample{index}".encode())
            + struct.pack("<IIIII", start, end, start, end - 1, 44100)
            # originalPitch, pitchCorrection, sampleLink, sampleType (mono).
            + struct.pack("<BbHH", 60, 0, 0, 1)
        )
        position += points
    shdr.append(_name(b"EOS") + b"\0" * (sfbuild.SHDR - 20))

    pgen = [(sfbuild.GEN_INSTRUMENT, index) for index in range(len(presets))]
    pgen.append((0, 0))
    pbag = [(index, 0) for index in range(len(presets))]
    pbag.append((len(pgen) - 1, 0))
    phdr = [
        _name(f"preset{index}".encode())
        + struct.pack("<HH", program, bank)
        + struct.pack("<H", index)
        + b"\0" * 12
        for index, (bank, program) in enumerate(presets)
    ]
    phdr.append(
        b"EOP".ljust(20, b"\0")
        + struct.pack("<HHH", 255, 255, len(pbag) - 1)
        + b"\0" * 12
    )

    igen = [(sfbuild.GEN_SAMPLE_ID, index) for index in range(len(presets))]
    igen.append((0, 0))
    ibag = [(index, 0) for index in range(len(presets))]
    ibag.append((len(igen) - 1, 0))
    inst = [
        _name(f"inst{index}".encode()) + struct.pack("<H", index)
        for index in range(len(presets))
    ]
    inst.append(b"EOI".ljust(20, b"\0") + struct.pack("<H", len(ibag) - 1))

    pdta = b"".join(
        [
            sfbuild.chunk(b"phdr", b"".join(phdr)),
            sfbuild.chunk(b"pbag", _pairs(pbag)),
            sfbuild.chunk(b"pmod", b""),
            sfbuild.chunk(b"pgen", _pairs(pgen)),
            sfbuild.chunk(b"inst", b"".join(inst)),
            sfbuild.chunk(b"ibag", _pairs(ibag)),
            sfbuild.chunk(b"imod", b""),
            sfbuild.chunk(b"igen", _pairs(igen)),
            sfbuild.chunk(b"shdr", b"".join(shdr)),
        ]
    )
    body = (
        b"sfbk"
        + sfbuild.list_chunk(b"INFO", sfbuild.chunk(b"INAM", b"FretFlow test"))
        + sfbuild.list_chunk(b"sdta", sfbuild.chunk(b"smpl", bytes(smpl)))
        + sfbuild.list_chunk(b"pdta", pdta)
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


SYNTH_BANK = _sf2()


@pytest.fixture
def bank_dir(tmp_path, monkeypatch) -> Path:
    """Point the service at an empty temporary library."""
    directory = tmp_path / "soundfonts"
    (directory / soundfonts.BANKS_SUBDIR).mkdir(parents=True)
    settings = get_settings()
    monkeypatch.setattr(settings, "soundfont_dir", directory, raising=False)
    monkeypatch.setattr(settings, "soundfont_bank", BANK_NAME, raising=False)
    soundfonts._sha_cache.clear()
    yield directory
    soundfonts._sha_cache.clear()


def _put(directory: Path, payload: bytes = BANK_BYTES, name: str = BANK_NAME) -> str:
    """Drop a bank into the library and return the sha8 of its URL."""
    (directory / soundfonts.BANKS_SUBDIR / name).write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()[:8]


def _derived(directory: Path) -> list[Path]:
    directory = directory / soundfonts.DERIVED_SUBDIR
    return sorted(directory.glob("gen-*.sf2")) if directory.is_dir() else []


def _generate(client, **overrides):
    payload = {
        "bpm": 96,
        "key": "A",
        "mode": "minor",
        "bars": 8,
        "seed": 4242,
        **overrides,
    }
    payload["seed"] = str(payload["seed"])
    response = client.post("/api/tracks", json=payload, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text
    return response


# ---- delivery


def test_serves_the_configured_bank_with_immutable_cache(bank_dir, client) -> None:
    sha8 = _put(bank_dir)

    response = client.get(f"/soundfont/full-{sha8}.sf2")

    assert response.status_code == 200
    assert response.content == BANK_BYTES
    assert response.headers["content-type"] == "audio/soundfont"
    assert response.headers["cache-control"] == ("public, max-age=31536000, immutable")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-length"] == str(len(BANK_BYTES))


def test_head_returns_headers_without_body(bank_dir, client) -> None:
    sha8 = _put(bank_dir)

    response = client.head(f"/soundfont/full-{sha8}.sf2")

    assert response.status_code == 200
    assert response.headers["content-length"] == str(len(BANK_BYTES))
    assert response.content == b""


def test_only_the_two_served_names_are_reachable(bank_dir, client) -> None:
    sha8 = _put(bank_dir)
    # The library file is not addressable by its own name: the URL name is a
    # whitelist key, not a file name.
    assert client.get(f"/soundfont/ChaosBank-{sha8}.sf2").status_code == 404
    assert client.get(f"/soundfont/chaosbank-{sha8}.sf2").status_code == 404
    assert client.get(f"/soundfont/selected-{sha8}.sf2").status_code == 404
    # `gen` is whitelisted but not built yet.
    assert client.get(f"/soundfont/gen-{sha8}.sf2").status_code == 404
    # The old derived name is not whitelisted at all.
    assert client.get(f"/soundfont/small-{sha8}.sf2").status_code == 404


def test_missing_bank_is_404(bank_dir, client) -> None:
    # The library exists but holds no file under the configured name.
    assert client.get(f"/soundfont/full-{'0' * 8}.sf2").status_code == 404
    assert client.get(f"/soundfont/gen-{'0' * 8}.sf2").status_code == 404


def test_stale_hash_is_404(bank_dir, client) -> None:
    sha8 = _put(bank_dir)
    other = "0" * 8 if sha8 != "0" * 8 else "1" * 8

    assert client.get(f"/soundfont/full-{other}.sf2").status_code == 404
    assert client.get("/soundfont/full-nothex00.sf2").status_code == 404
    assert client.get("/soundfont/full.sf2").status_code == 404


def test_bank_url_is_versioned_and_absent_without_file(bank_dir) -> None:
    assert soundfonts.bank_url("full") is None

    sha8 = _put(bank_dir)

    assert soundfonts.bank_url("full") == f"/soundfont/full-{sha8}.sf2"
    assert soundfonts.bank_url("gen") is None


# ---- the derived bank


def test_startup_builds_the_gen_bank(bank_dir) -> None:
    _put(bank_dir, SYNTH_BANK)

    # The app's lifespan is the only place that builds it.
    with TestClient(create_app()) as client:
        derived = _derived(bank_dir)
        assert len(derived) == 1
        bank = sfbuild.inspect_bank(derived[0].read_bytes())
        assert set(bank["presets"]) == set(POOL_PRESETS)
        assert set(bank["presets"]) == set(sfbuild.GENERATOR_PRESETS)
        # The generator has no drum track: no percussion preset is kept.
        assert all(bank_number == 0 for bank_number, _ in bank["presets"])

        url = f"/soundfont/gen-{soundfonts.bank_sha8(derived[0])}.sf2"
        response = client.get(url)

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/soundfont"
    assert response.content.startswith(b"RIFF")
    assert response.content[8:12] == b"sfbk"


def test_gen_bank_is_rebuilt_for_a_replaced_file(bank_dir) -> None:
    source = bank_dir / soundfonts.BANKS_SUBDIR / BANK_NAME
    source.write_bytes(SYNTH_BANK)
    first, built = soundfonts.ensure_gen()
    assert built
    assert first == soundfonts.derived_path(source)

    # Same name, other content: the source hash names the build, so the old one
    # is not reused.
    source.write_bytes(_sf2(points=32))
    soundfonts._sha_cache.clear()
    second, built = soundfonts.ensure_gen()

    assert built
    assert second != first
    assert not first.exists()
    assert _derived(bank_dir) == [second]


def test_stale_derived_files_are_pruned(bank_dir) -> None:
    source = bank_dir / soundfonts.BANKS_SUBDIR / BANK_NAME
    source.write_bytes(SYNTH_BANK)
    derived = bank_dir / soundfonts.DERIVED_SUBDIR
    derived.mkdir(parents=True, exist_ok=True)
    # Leftovers of an older version (the old `small-*` name) and of another
    # source file must not pile up in `derived/`.
    stale = [derived / "small-0123abcd.sf2", derived / f"gen-{'0' * 8}.sf2"]
    for path in stale:
        path.write_bytes(b"old")

    keep, built = soundfonts.ensure_gen()

    assert built
    assert sorted(derived.glob("*.sf2")) == [keep]
    assert all(not path.exists() for path in stale)


def test_bank_without_a_pool_preset_is_not_derived(bank_dir) -> None:
    # Drop one pool preset (flute, program 73): the bank must not be derived.
    missing = next(inst for inst in POOL if inst.key == "flute")
    incomplete = tuple(pair for pair in POOL_PRESETS if pair != (0, missing.program))
    sha8 = _put(bank_dir, _sf2(presets=incomplete))

    with pytest.raises(sfbuild.BankError) as error:
        soundfonts.ensure_gen()

    message = str(error.value)
    assert f"bank 0 program {missing.program}" in message
    # Only the actually missing presets are listed.
    for bank_number, program in incomplete:
        assert f"bank {bank_number} program {program}" not in message

    # Generated material still sounds, just with the full bank, and a startup
    # that could not build `gen` is a warning, not a failed start.
    assert soundfonts.bank_url_for("generated") == soundfonts.bank_url("full")
    assert _derived(bank_dir) == []
    with TestClient(create_app()) as client:
        response = client.get(f"/soundfont/full-{sha8}.sf2")
    assert response.status_code == 200


def test_startup_survives_a_misconfigured_setting(bank_dir, monkeypatch) -> None:
    _put(bank_dir)
    monkeypatch.setattr(get_settings(), "soundfont_bank", "../ChaosBank.sf2")

    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200

    assert _derived(bank_dir) == []


def test_misconfigured_setting_serves_nothing(bank_dir, monkeypatch) -> None:
    _put(bank_dir)
    monkeypatch.setattr(get_settings(), "soundfont_bank", "../banks/ChaosBank.sf2")

    assert soundfonts.bank_filename() is None
    assert soundfonts.active_bank_path() is None
    assert soundfonts.bank_url_for("full") is None


# ---- which bank a kind of content follows


def test_content_follows_the_derived_bank(bank_dir) -> None:
    full = _put(bank_dir, SYNTH_BANK)

    # Generated material prefers the gen bank, which only exists after the
    # startup build: until then it falls back to the full one.
    assert soundfonts.bank_url_for("generated") == f"/soundfont/full-{full}.sf2"
    # Imported material may use any instrument: it always asks for the full GM.
    assert soundfonts.bank_url_for("imported") == f"/soundfont/full-{full}.sf2"
    assert soundfonts.bank_url_for("import") == f"/soundfont/full-{full}.sf2"

    gen, _ = soundfonts.ensure_gen()
    gen_url = f"/soundfont/gen-{soundfonts.bank_sha8(gen)}.sf2"

    assert soundfonts.bank_url_for("generated") == gen_url
    assert soundfonts.bank_url_for("imported") == f"/soundfont/full-{full}.sf2"
    assert soundfonts.bank_url_for("import") == f"/soundfont/full-{full}.sf2"


def test_no_bank_means_no_url(bank_dir) -> None:
    kinds = ("generated", "imported", "import")

    assert all(soundfonts.bank_url_for(kind) is None for kind in kinds)


def test_generated_track_follows_the_derived_bank(bank_dir, authed_client) -> None:
    _put(bank_dir, SYNTH_BANK)
    first = _generate(authed_client, seed=1).json()
    assert first["soundfont_url"].startswith("/soundfont/full-")

    soundfonts.ensure_gen()
    second = _generate(authed_client, seed=2).json()
    assert second["soundfont_url"].startswith("/soundfont/gen-")


def test_generated_track_without_any_bank_has_no_audio(bank_dir, authed_client) -> None:
    track = _generate(authed_client).json()

    assert track["soundfont_url"] is None


# ---- the builder itself


def test_derived_bank_keeps_sample_data_verbatim() -> None:
    """Timbre is unchanged only if the PCM, rates and loops are identical."""
    source = sfbuild.read_bank(SYNTH_BANK)
    data, stats = sfbuild.build_gen(source)
    gen = sfbuild.read_bank(data)

    def by_name(bank) -> dict[bytes, bytes]:
        shdr = sfbuild.records(bank.pdta[b"shdr"], sfbuild.SHDR)
        return {record[:20]: record for record in shdr[:-1]}

    source_samples = by_name(source)
    gen_samples = by_name(gen)
    assert set(gen_samples) == set(source_samples)
    assert set(stats["presets"]) == set(POOL_PRESETS)

    for name, record in gen_samples.items():
        original = source_samples[name]
        start, end, loop_start, loop_end, rate = struct.unpack_from(
            "<IIIII", record, 20
        )
        old_start, old_end, old_loop_start, old_loop_end, old_rate = struct.unpack_from(
            "<IIIII", original, 20
        )

        assert rate == old_rate
        assert end - start == old_end - old_start
        assert loop_end - loop_start == old_loop_end - old_loop_start
        assert (
            source.smpl[old_start * 2 : (old_end + 1) * 2]
            == gen.smpl[start * 2 : (end + 1) * 2]
        )
        assert (
            source.smpl[old_loop_start * 2 : old_loop_end * 2]
            == gen.smpl[loop_start * 2 : loop_end * 2]
        )


def test_unused_presets_and_samples_disappear() -> None:
    full = _sf2(presets=SYNTH_PRESETS + ((0, 1),))
    trimmed, stats = sfbuild.build_gen(sfbuild.read_bank(full))

    assert set(stats["presets"]) == set(POOL_PRESETS)
    # The extra preset brought its own instrument and sample along.
    assert stats["samples"] == len(SYNTH_PRESETS)
    assert len(trimmed) < len(full)


def _real_bank() -> Path | None:
    """A full bank provisioned into the hub (`scripts/fetch_soundfonts.py`)."""
    path = REPO_ROOT / "data" / "soundfonts" / soundfonts.BANKS_SUBDIR / BANK_NAME
    return path if path.is_file() else None


REAL_BANK = _real_bank()


@pytest.mark.skipif(REAL_BANK is None, reason="no full SoundFont bank on disk")
def test_real_bank_is_trimmed_to_the_generator_presets() -> None:
    data, stats = sfbuild.build_gen_bank(REAL_BANK)

    assert set(stats["presets"]) == set(POOL_PRESETS)
    assert stats["used_samples"] == stats["samples"]
    assert stats["bytes"] < REAL_BANK.stat().st_size // 2
    assert len(data) == stats["bytes"]
