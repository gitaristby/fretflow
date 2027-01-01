"""The generator parameter registry is the only list of names and defaults.

A new parameter touches four places outside `services/generator/`: the
Pydantic schema, the model column, the prefill link of the SPA and the bot
swarm. Missing one of them does not break a build - the track is still created
and the field silently disappears from the library, the prefill query or the
swarm payload. These guards compare each place with `generator.PARAM_SPEC`, so
the forgotten one fails here with the parameter name in the message.

`frontend/src/generator/codec.ts` and `prefill.ts` are not generated and have no
backend model to compare with, so they are parsed out of the TypeScript source,
the same way `test_api_types.py` reads `types.ts`.
"""

from __future__ import annotations

import random
import re
import sys
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.generated_track import GeneratedTrack as GeneratedTrackRow
from app.schemas.track import TrackGenerateIn
from app.services import generator
from app.services.generator import core

from .conftest import CSRF_HEADERS

ROOT = Path(__file__).resolve().parents[2]
PREFILL_TS = ROOT / "frontend" / "src" / "generator" / "prefill.ts"
CODEC_TS = ROOT / "frontend" / "src" / "generator" / "codec.ts"

NAMES = {spec.name for spec in generator.PARAM_SPEC}

# Columns of `generated_tracks` that are not generator parameters: the shared
# track surface plus what the generation run reports. A new column outside both
# sets is a parameter somebody forgot to register.
NON_PARAM_COLUMNS = frozenset(
    {
        "id",
        "owner_id",
        "title",
        "visibility",
        "notes_count",
        "secs",
        "created_at",
        "total_bars",
        "lo",
        "hi",
        "extra_instruments_json",
        "config_hash",
    }
)


def test_registry_is_the_single_list_of_names() -> None:
    """`PARAM_FIELDS` and the request schema carry exactly the registry."""
    problems = []
    for label, actual in (
        ("PARAM_FIELDS", set(generator.PARAM_FIELDS)),
        ("TrackGenerateIn", set(TrackGenerateIn.model_fields)),
    ):
        if actual != NAMES:
            problems.append(
                f"{label}: missing {sorted(NAMES - actual)}, "
                f"extra {sorted(actual - NAMES)}"
            )
    assert not problems, "\n".join(problems)


def test_schema_defaults_come_from_the_registry() -> None:
    """A default changed in one place only shows up as a different payload."""
    for spec in generator.PARAM_SPEC:
        field = TrackGenerateIn.model_fields[spec.name]
        assert field.default == spec.default, (
            f"{spec.name}: registry default {spec.default!r}, "
            f"schema default {field.default!r}"
        )
        assert generator.PARAM_DEFAULTS[spec.name] == spec.default


def test_every_parameter_has_a_model_column() -> None:
    """The columns are the only storage of a parameter: no JSON snapshot."""
    columns = set(GeneratedTrackRow.__table__.columns.keys())
    missing = sorted(NAMES - columns)
    assert not missing, (
        "no GeneratedTrack column for "
        f"{missing}: add the column and a migration, or name the column in the test"
    )


def test_no_column_sneaks_in_outside_the_registry() -> None:
    """A new parameter column without a registry entry stays out of hashes."""
    columns = set(GeneratedTrackRow.__table__.columns.keys())
    unknown = sorted(columns - NAMES - NON_PARAM_COLUMNS)
    assert not unknown, (
        f"GeneratedTrack has columns outside the registry: {unknown}. "
        "Add a PARAM_SPEC entry, or list the column in NON_PARAM_COLUMNS."
    )


def test_stored_columns_are_the_registry(authed_client, db) -> None:
    """What the API persists is the resolved registry, column by column."""
    response = authed_client.post("/api/tracks", json={}, headers=CSRF_HEADERS)
    assert response.status_code == 201, response.text

    row = db.scalars(select(GeneratedTrackRow)).one()
    assert set(GeneratedTrackRow.__table__.columns.keys()) >= NAMES
    # The hash is computed from the columns alone, so a column that stopped
    # carrying its parameter would no longer reproduce the stored hash.
    stored = {spec.name: getattr(row, spec.name) for spec in generator.PARAM_SPEC}
    assert generator.config_hash(stored) == row.config_hash


def test_bot_swarm_sends_exactly_the_registry() -> None:
    """A parameter the swarm does not send is one the hub never sees under load."""
    pytest.importorskip("faker")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from scripts.bots import domain  # noqa: PLC0415 - needs the root on sys.path

    try:
        params = domain.random_params(random.Random(5))
    except Exception as exc:  # noqa: BLE001 - report the registry mismatch
        pytest.fail(f"random_params cannot build a registry payload: {exc!r}")

    assert set(params) == NAMES, (
        f"random_params: missing {sorted(NAMES - set(params))}, "
        f"extra {sorted(set(params) - NAMES)}"
    )
    assert generator.normalize_params(params) == params


def _const_array(text: str, name: str) -> set[str]:
    """String members of `const NAME = [...] as const;`."""
    match = re.search(rf"const {name} = \[(.*?)\] as const;", text, re.S)
    assert match, f"prefill.ts has no `{name}` list"
    return set(re.findall(r'"([^"]+)"', match.group(1)))


def _function_body(text: str, name: str) -> str:
    match = re.search(rf"(?:export )?function {name}\b", text)
    assert match, f"prefill.ts has no `{name}` function"
    return text[match.start() :]


def test_prefill_link_covers_every_parameter() -> None:
    """The card -> form link must not drop a field of a newer track."""
    codec_text = CODEC_TS.read_text(encoding="utf-8")
    codec_fields = _const_array(codec_text, "CODEC_FIELDS")
    assert codec_fields == NAMES, (
        f"codec packs {sorted(codec_fields)}, registry has {sorted(NAMES)}"
    )
    assert codec_text.count("for (const field of CODEC_FIELDS)") == 2, (
        "codec must iterate CODEC_FIELDS for both packing and unpacking"
    )

    text = PREFILL_TS.read_text(encoding="utf-8")
    written_body = _function_body(text, "legacyQueryOf").split("return query;", 1)[0]
    written = set(re.findall(r"^\s+([a-z0-9_]+):", written_body, re.M))
    # `n16 = null` means "auto", so the key is added conditionally instead.
    conditional_n16 = re.search(r"if \(track\.n16 !== null\) query\.n16", written_body)
    assert conditional_n16, "legacyQueryOf must omit `n16` when it is null"
    written.add("n16")
    assert written == NAMES, (
        f"legacyQueryOf writes {sorted(written)}, registry has {sorted(NAMES)}"
    )
    assert "decodeParams" in _function_body(text, "prefillFromQuery")

    read_body = _function_body(text, "legacyFromQuery")
    read = (
        _const_array(text, "TEXT_FIELDS")
        | _const_array(text, "INT_FIELDS")
        # The seed is a decimal string, so it has its own list and reader.
        | _const_array(text, "SEED_FIELDS")
    )
    if "prefill.n16" in read_body:
        read.add("n16")
    else:
        pytest.fail("legacyFromQuery does not read `n16`")
    if "prefill.extra_instruments" in read_body:
        read.add("extra_instruments")
    else:
        pytest.fail("legacyFromQuery does not read `extra_instruments`")
    assert read == NAMES, (
        f"legacyFromQuery reads {sorted(read)}, registry has {sorted(NAMES)}"
    )


def test_generator_text_is_not_forwarded_in_details(authed_client, monkeypatch) -> None:
    """`details[].reason` is a stable key, not the generator's own message."""

    def explode(**kwargs):
        raise ValueError("internal failure at C:/secret/path")

    monkeypatch.setattr(core, "generate", explode)
    response = authed_client.post(
        "/api/tracks",
        json={"bpm": 96, "key": "C", "mode": "major", "bars": 8, "seed": "1"},
        headers=CSRF_HEADERS,
    )

    assert response.status_code == 422, response.text
    assert response.json()["details"] == [
        {"field": "params", "reason": "invalid_params"}
    ]
    assert "secret" not in response.text
