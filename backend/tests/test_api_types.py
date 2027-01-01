"""The hand-written SPA types must match the API schemas they mirror.

`frontend/src/api/types.ts` is not generated: every interface is kept in sync
with its Pydantic model by hand, so a field added on one side would only show up
in the browser as `undefined` (or as a value nobody reads). `vue-tsc` cannot
catch that: from the SPA's point of view the file is consistent with itself.

This test reads the interfaces out of the TypeScript file and compares each one
with the Pydantic schema it mirrors. Adding a field to a mapped schema, renaming
an interface, or adding a new interface without mapping it fails here instead of
in a page nobody opened yet.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from app.schemas import (
    app_settings as admin_settings,
    auth,
    chords,
    imports,
    layout,
    track,
    trainer,
    user,
)

ROOT = Path(__file__).resolve().parents[2]
TS_TYPES = ROOT / "frontend" / "src" / "api" / "types.ts"

# Interfaces that describe the catalogue *query*, not a body: the backend has no
# model for them (the API takes flat query parameters, see `api/tracks.py`).
TS_ONLY = frozenset({"CatalogFilters"})

# How a schema is read:
#   "in"  — a request body, so the JSON keys are the field names;
#   "out" — a response body, so serialization aliases apply (`import_info`
#           is sent as `import`, exactly as the SPA declares it).
_MAPPING: tuple[tuple[str, type[BaseModel], str], ...] = (
    ("User", auth.UserOut, "out"),
    ("RegisterPayload", auth.RegisterIn, "in"),
    ("LoginPayload", auth.LoginIn, "in"),
    ("TrackOwner", track.TrackOwnerOut, "out"),
    ("TrackBase", track.TrackBaseOut, "out"),
    ("GeneratedTrack", track.GeneratedTrackOut, "out"),
    ("ImportedTrack", track.ImportedTrackOut, "out"),
    ("ImportDetails", track.ImportSummary, "out"),
    ("TrackPage", track.TrackPage, "out"),
    ("CatalogFacets", track.CatalogFacets, "out"),
    ("LikeState", track.LikeState, "out"),
    ("TrackLayout", layout.TrackLayout, "out"),
    ("LayoutTrack", layout.LayoutTrack, "out"),
    ("LayoutNote", layout.LayoutNote, "out"),
    ("ChordVoicing", chords.ChordVoicingOut, "out"),
    ("ChordsResponse", chords.ChordsOut, "out"),
    ("TrainerSettings", trainer.TrainerSettingsOut, "out"),
    ("GeneratorParams", track.TrackGenerateIn, "in"),
    ("ImportDraft", imports.ImportDraftOut, "out"),
    ("ImportSelection", imports.ImportSelectionIn, "in"),
    ("Profile", user.ProfileOut, "out"),
    ("Usage", user.UsageOut, "out"),
    ("FeedEvent", user.FeedEventOut, "out"),
    ("FeedPage", user.FeedPage, "out"),
    ("AdminField", admin_settings.AdminFieldOut, "out"),
    ("AdminGroup", admin_settings.AdminGroupOut, "out"),
    ("AdminChange", admin_settings.AdminChangeOut, "out"),
    ("AdminSettings", admin_settings.AdminSettingsOut, "out"),
    ("AdminSettingsPatch", admin_settings.AdminSettingsPatch, "in"),
)

_INTERFACE = re.compile(r"export interface\s+(\w+)([^{]*)\{")
_PROPERTY = re.compile(r"\s*([A-Za-z_$][\w$]*)\s*\??\s*:")


def _ts_fields(body: str) -> set[str]:
    """Property names of an interface body (flat or nested object types)."""
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    body = re.sub(r"//[^\n]*", "", body)

    fields: set[str] = set()
    depth = 0
    start = 0
    for index, character in enumerate(body):
        if character in "{([":
            depth += 1
        elif character in "})]":
            depth -= 1
        elif character == ";" and depth == 0:
            match = _PROPERTY.match(body[start:index])
            start = index + 1
            if match:
                fields.add(match.group(1))
    return fields


def _ts_interfaces() -> dict[str, tuple[tuple[str, ...], set[str]]]:
    """Every `export interface` as `name -> (bases, own fields)`."""
    text = TS_TYPES.read_text(encoding="utf-8")
    interfaces: dict[str, tuple[tuple[str, ...], set[str]]] = {}

    for match in _INTERFACE.finditer(text):
        body_start = match.end()
        depth = 1
        end = body_start
        while depth > 0:
            if text[end] == "{":
                depth += 1
            elif text[end] == "}":
                depth -= 1
            end += 1

        head = match.group(2)
        bases = (
            tuple(re.findall(r"[A-Za-z_$][\w$]*", head.split("extends", 1)[1]))
            if "extends" in head
            else ()
        )
        interfaces[match.group(1)] = (bases, _ts_fields(text[body_start : end - 1]))

    assert interfaces, f"no interfaces parsed out of {TS_TYPES}"
    return interfaces


def _ts_fields_resolved(
    interfaces: dict[str, tuple[tuple[str, ...], set[str]]], name: str
) -> set[str]:
    """Fields of an interface including everything it extends."""
    if name not in interfaces:
        raise AssertionError(f"types.ts has no interface `{name}`")
    bases, own = interfaces[name]
    resolved = set(own)
    for base in bases:
        resolved |= _ts_fields_resolved(interfaces, base)
    return resolved


def _schema_fields(model: type[BaseModel], direction: str) -> set[str]:
    """JSON keys of a schema: aliases included for responses."""
    if direction == "in":
        return set(model.model_fields)
    schema = model.model_json_schema(mode="serialization", by_alias=True)
    return set(schema["properties"])


def test_schemas_and_ts_interfaces_carry_the_same_fields() -> None:
    interfaces = _ts_interfaces()

    problems = []
    for ts_name, model, direction in _MAPPING:
        expected = _schema_fields(model, direction)
        actual = _ts_fields_resolved(interfaces, ts_name)
        if expected == actual:
            continue
        problems.append(
            f"{ts_name} vs {model.__module__}.{model.__name__}: "
            f"missing in types.ts {sorted(expected - actual)}, "
            f"declared only in types.ts {sorted(actual - expected)}"
        )

    assert not problems, "\n".join(problems)


def test_every_interface_is_checked_or_declared_ts_only() -> None:
    """A new interface must be mapped or listed, never silently skipped."""
    declared = set(_ts_interfaces())
    mapped = {ts_name for ts_name, _model, _direction in _MAPPING}

    unknown = declared - mapped - TS_ONLY
    assert not unknown, (
        "types.ts has interfaces nobody compares with a schema: "
        f"{sorted(unknown)}. Map them in _MAPPING or add them to TS_ONLY."
    )
    assert not (mapped & TS_ONLY), (
        f"TS_ONLY must not list mapped interfaces: {sorted(mapped & TS_ONLY)}"
    )
    assert not (mapped - declared), (
        f"_MAPPING points at missing interfaces: {sorted(mapped - declared)}"
    )


def test_types_file_exists() -> None:
    """The check above is worthless if the path silently went away."""
    assert TS_TYPES.is_file(), f"missing SPA types at {TS_TYPES}"
