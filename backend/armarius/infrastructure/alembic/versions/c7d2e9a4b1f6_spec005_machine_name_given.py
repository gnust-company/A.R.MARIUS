"""spec005 — a machine keeps the name its owner gave it (FR-028, T062).

`machines.name_given`: true once the machine's owner has named it. From then on the name the
machine reports about itself (its hostname, sent again each time the desktop app links it)
no longer overwrites `display_name`. One name for every workspace the machine serves, and
only its owner gives it (decided 2026-12-12, same reason as spec 004 FR-006f).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "c7d2e9a4b1f6"
down_revision = "b6e1d3f8a4c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("machines") as batch:
        batch.add_column(
            sa.Column("name_given", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("machines") as batch:
        batch.drop_column("name_given")
