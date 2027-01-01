"""The common track columns are declared once, on the base `tracks` table.

Every track kind shares one row in `tracks`: id, owner, title, visibility,
counters and creation time. The detail tables hold only what
describes how the track came to be. These tests pin the *contract* of that
surface (which table owns what, the foreign keys, the kind discriminator and
the fact that a row carries no API representation) and the promise that the
schema comes from the migrations. How a column is declared inside the mixin is not pinned: a
`title` grown to 200 characters is a model edit, not a broken test.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint

from app.core.db import Base, engine
from app.models.generated_track import GeneratedTrack
from app.models.imported_track import ImportedTrack
from app.models.track import KIND_CHECK, KIND_GENERATED, KIND_IMPORTED, Track
from app.schemas.track import TrackBaseOut

BACKEND_DIR = Path(__file__).resolve().parents[1]

COMMON_COLUMNS = (
    "id",
    "owner_id",
    "title",
    "visibility",
    "notes_count",
    "secs",
    "bytes",
    "created_at",
)

DETAILS = [GeneratedTrack, ImportedTrack]


@pytest.mark.parametrize("model", DETAILS)
def test_details_do_not_repeat_common_columns(model) -> None:
    """A detail table carries its own `id` (the FK) and nothing else shared."""
    detail_columns = set(model.__table__.columns.keys())
    assert detail_columns & set(COMMON_COLUMNS) == {"id"}
    assert model.__table__.c.id.primary_key


@pytest.mark.parametrize("model", DETAILS)
def test_detail_id_points_at_the_base_row(model) -> None:
    (foreign_key,) = model.__table__.c.id.foreign_keys
    assert foreign_key.target_fullname == "tracks.id"
    assert foreign_key.ondelete == "CASCADE"


def test_owner_foreign_key_is_declared_once() -> None:
    (foreign_key,) = Track.__table__.c.owner_id.foreign_keys
    assert foreign_key.target_fullname == "users.id"
    assert foreign_key.ondelete == "CASCADE"


def test_kind_is_checked_and_drives_the_polymorphic_load() -> None:
    assert Track.__table__.c.kind.nullable is False
    checks = {
        constraint.name: str(constraint.sqltext)
        for constraint in Track.__table__.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert checks == {"ck_tracks_kind": KIND_CHECK}
    assert {KIND_GENERATED, KIND_IMPORTED} == {"generated", "imported"}

    for model, identity in (
        (GeneratedTrack, KIND_GENERATED),
        (ImportedTrack, KIND_IMPORTED),
    ):
        assert model.__mapper__.polymorphic_identity == identity
        assert model.__mapper__.polymorphic_on is Track.__table__.c.kind


def test_download_urls_are_built_by_the_schema_not_the_row() -> None:
    """A row stores data; the response model spells the API paths."""
    track = Track(id=str(uuid.uuid4()))

    for name in ("midi_url", "musicxml_url", "gp_url", "layout_url"):
        assert not hasattr(track, name), f"the row still builds {name}"

    out = TrackBaseOut.model_construct(id=track.id)
    assert out.midi_url == f"/api/tracks/{track.id}/midi/download"
    assert out.musicxml_url == f"/api/tracks/{track.id}/musicxml"
    assert out.gp_url == f"/api/tracks/{track.id}/gp"
    assert out.layout_url == f"/api/tracks/{track.id}/layout"


def test_imported_row_does_not_parse_the_selection_for_the_answer() -> None:
    """`included_voices` is counted in the schema, not in the model."""
    row = ImportedTrack(
        id=str(uuid.uuid4()),
        original_name="broken.mid",
        selection_json="not json at all",
        display_index=0,
        source_voices=2,
        bpm=120.0,
        time_signature="4/4",
    )

    assert not hasattr(row, "import_info")


def test_schema_matches_the_migrations_after_upgrade() -> None:
    """The schema comes from Alembic, not from the models.

    `conftest.py` builds the test database with `alembic upgrade head`, so this
    comparison is what catches a model column added without a migration, a
    hand-edited migration or a missing index — instead of `./run.sh` failing on
    an existing `data/fretflow.db`.
    """
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    (head,) = ScriptDirectory.from_config(config).get_heads()

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
        assert context.get_current_revision() == head
        # The revision recorded by `alembic upgrade head` is the only head, so
        # the column move produced no new migration.
        version_rows = connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).all()
    assert version_rows == [(head,)]
