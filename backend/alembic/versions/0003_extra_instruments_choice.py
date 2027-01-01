"""explicit extra instrument selection of generated tracks

Revision ID: 0003_extra_instruments_choice
Revises: 0002_extra_instruments
Create Date: 2026-12-23 00:00:00.000000

Stores the request parameter of the extra accompaniment instruments: JSON list
of unique pool keys, or NULL for the automatic random selection. The resolved
list stays in `extra_instruments_json`.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_extra_instruments_choice"
down_revision: Union[str, Sequence[str], None] = "0002_extra_instruments"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable request parameter column; old rows mean auto."""
    with op.batch_alter_table("generated_tracks") as batch:
        batch.add_column(sa.Column("extra_instruments", sa.Text(), nullable=True))


def downgrade() -> None:
    """Drop the stored explicit instrument selection."""
    with op.batch_alter_table("generated_tracks") as batch:
        batch.drop_column("extra_instruments")
