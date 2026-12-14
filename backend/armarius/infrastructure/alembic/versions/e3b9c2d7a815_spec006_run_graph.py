"""spec006 — a Workflow run keeps the graph it started with.

- `automation_runs.graph`: the live graph as it was when the run started (R9: a run walks the
  graph of its start, even when the Workflow is enabled again while it runs);
- an index on `automation_block_results.run_id`: an Agent block's run finds its block.

Only additions.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e3b9c2d7a815"
down_revision = "d8f3a6c1e924"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("automation_runs", sa.Column("graph", sa.JSON(), nullable=True))
    op.create_index(
        "ix_automation_block_results_run_id", "automation_block_results", ["run_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_automation_block_results_run_id", table_name="automation_block_results")
    op.drop_column("automation_runs", "graph")
