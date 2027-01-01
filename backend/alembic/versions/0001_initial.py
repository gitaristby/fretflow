"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-21 00:00:00.000000

The only revision of a fresh database. The hub keeps no compatibility
migrations for older files: stored data is reset instead (`data/fretflow.db`
and `data/midi/*` are deleted), so the schema is created from the models in
one step. `server_default` is present only where the model declares it (`users.role`);
every other default lives in the model. `test_schema_matches_the_migrations_after_upgrade`
(`backend/tests/test_track_common_columns.py`) compares the result with
`Base.metadata`.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001_initial"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create every table of the hub."""
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("username_lower", sa.String(length=32), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), server_default="user", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_username_lower", "users", ["username_lower"], unique=True)

    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("key"),
    )

    op.create_table(
        "generation_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_generation_events_owner_created",
        "generation_events",
        ["owner_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "import_drafts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("stem", sa.String(length=120), nullable=False),
        sa.Column("original_name", sa.String(length=120), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_import_drafts_owner_created",
        "import_drafts",
        ["owner_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"], unique=False)

    op.create_table(
        "tracks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("visibility", sa.String(length=16), nullable=False),
        sa.Column("notes_count", sa.Integer(), nullable=False),
        sa.Column("secs", sa.Float(), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=True),
        sa.Column("import_hash", sa.String(length=64), nullable=True),
        sa.CheckConstraint("kind IN ('generated', 'imported')", name="ck_tracks_kind"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "config_hash", name="uq_tracks_owner_config"),
        sa.UniqueConstraint("owner_id", "import_hash", name="uq_tracks_owner_import"),
    )
    op.create_index(
        "ix_tracks_owner_created",
        "tracks",
        ["owner_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "generated_tracks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("bpm", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=4), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("form", sa.String(length=16), nullable=False),
        sa.Column("bars", sa.Integer(), nullable=False),
        sa.Column("strings", sa.Integer(), nullable=False),
        sa.Column("borrowed", sa.String(length=8), nullable=False),
        sa.Column("n16", sa.Integer(), nullable=True),
        sa.Column("total_bars", sa.Integer(), nullable=False),
        sa.Column("lo", sa.String(length=8), nullable=False),
        sa.Column("hi", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "imported_tracks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("selection_json", sa.Text(), nullable=False),
        sa.Column("display_index", sa.Integer(), nullable=False),
        sa.Column("source_voices", sa.Integer(), nullable=False),
        sa.Column("bpm", sa.Float(), nullable=False),
        sa.Column("time_signature", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(["id"], ["tracks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "likes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("track_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "track_id", name="uq_likes_user_track"),
    )
    op.create_index("ix_likes_track_id", "likes", ["track_id"], unique=False)
    op.create_index(
        "ix_likes_user_created",
        "likes",
        ["user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Drop every table; only used to rebuild a throwaway database."""
    op.drop_table("likes")
    op.drop_table("imported_tracks")
    op.drop_table("generated_tracks")
    op.drop_table("tracks")
    op.drop_table("sessions")
    op.drop_table("import_drafts")
    op.drop_table("generation_events")
    op.drop_table("app_settings")
    op.drop_table("users")
