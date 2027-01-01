"""extra accompaniment instruments of generated tracks

Revision ID: 0002_extra_instruments
Revises: 0001_initial
Create Date: 2026-12-22 00:00:00.000000

Stores the ordered list of extra-accompaniment pool keys as JSON text; existing
rows get the empty list via `server_default`.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_extra_instruments"
down_revision: Union[str, Sequence[str], None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the stored list of extra accompaniment instruments."""
    with op.batch_alter_table("generated_tracks") as batch:
        batch.add_column(
            sa.Column(
                "extra_instruments_json",
                sa.Text(),
                server_default="[]",
                nullable=False,
            )
        )


def downgrade() -> None:
    """Drop the stored list of extra accompaniment instruments."""
    with op.batch_alter_table("generated_tracks") as batch:
        batch.drop_column("extra_instruments_json")
