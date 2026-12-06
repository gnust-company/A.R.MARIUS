"""spec004 — a machine belongs to a person and serves many workspaces (data-model.md §1, T004).

- `machine_workspaces (machine_id, workspace_id, created_at)`: which workspaces a machine
  serves. Replaces `machines.workspace_id`.
- `machines.linked_by`: `manual` (the device-code flow) or `desktop` (the desktop app's
  self-link), so the Machines screen can tell them apart (FR-008).
- `workplaces`: one workplace per (machine, workspace, CLI) instead of per (machine, CLI).

**Backfill**: each existing machine gets exactly one row, for the workspace it served. The
migration deliberately does not open an old machine to its owner's other workspaces: the
person linked it to one workspace on purpose.

**Downgrade** keeps each machine's oldest serving row as its `workspace_id` and drops the
workplaces it holds anywhere else, since the old unique constraint cannot hold them.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b6e1d3f8a4c2"
down_revision = "d4f6a8c0e2b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "machine_workspaces",
        sa.Column("machine_id", sa.Uuid(), sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("machine_id", "workspace_id", name="pk_machine_workspaces"),
    )
    op.create_index(
        "ix_machine_workspaces_workspace_id", "machine_workspaces", ["workspace_id"]
    )
    op.execute(
        sa.text(
            "INSERT INTO machine_workspaces (machine_id, workspace_id, created_at) "
            "SELECT id, workspace_id, COALESCE(created_at, CURRENT_TIMESTAMP) FROM machines"
        )
    )

    op.drop_index("ix_machines_workspace_id", table_name="machines")
    with op.batch_alter_table("machines") as batch:
        batch.drop_column("workspace_id")
        batch.add_column(
            sa.Column(
                "linked_by", sa.String(length=16), nullable=False, server_default="manual"
            )
        )

    with op.batch_alter_table("workplaces") as batch:
        batch.drop_constraint("uq_workplace_machine_cli", type_="unique")
        batch.create_unique_constraint(
            "uq_workplace_machine_ws_cli", ["machine_id", "workspace_id", "cli_kind"]
        )


def downgrade() -> None:
    # Bring the column back nullable, fill it, then tighten it — the order a populated table
    # needs on either engine.
    with op.batch_alter_table("machines") as batch:
        batch.add_column(sa.Column("workspace_id", sa.Uuid(), nullable=True))
        batch.drop_column("linked_by")
    op.execute(
        sa.text(
            "UPDATE machines SET workspace_id = ("
            " SELECT mw.workspace_id FROM machine_workspaces mw"
            " WHERE mw.machine_id = machines.id"
            " ORDER BY mw.created_at, mw.workspace_id LIMIT 1)"
        )
    )
    # Workplaces outside the machine's kept workspace would collide under the old (machine,
    # cli) constraint; a machine serving nobody (its approver owned no workspace) keeps none
    # at all. Their claims and bindings go first: both point at them.
    stray = (
        "SELECT w.id FROM workplaces w JOIN machines m ON m.id = w.machine_id"
        " WHERE m.workspace_id IS NULL OR w.workspace_id <> m.workspace_id"
    )
    op.execute(sa.text(f"DELETE FROM run_claims WHERE workplace_id IN ({stray})"))
    op.execute(sa.text(f"DELETE FROM agent_workplace_bindings WHERE workplace_id IN ({stray})"))
    op.execute(sa.text(f"DELETE FROM workplaces WHERE id IN ({stray})"))

    # A machine serving nobody has no workspace to return to; the old schema has no way to
    # hold it, and nothing could reach it there anyway. Everything still pointing at it goes
    # first: its spent link code is dropped, as `forget_machine` does. Its own workplaces and
    # their claims already went above; a claim it still holds on any other workplace (none
    # should exist) is set free rather than deleted, so that run can still be claimed.
    homeless = "SELECT id FROM machines WHERE workspace_id IS NULL"
    op.execute(
        sa.text(
            "UPDATE run_claims SET machine_id = NULL, claimed_at = NULL,"
            " claim_expires_at = NULL, run_token_hash = NULL"
            f" WHERE machine_id IN ({homeless})"
        )
    )
    op.execute(sa.text(f"DELETE FROM daemon_link_codes WHERE machine_id IN ({homeless})"))
    op.execute(sa.text(f"DELETE FROM machines WHERE id IN ({homeless})"))

    with op.batch_alter_table("machines") as batch:
        batch.alter_column("workspace_id", existing_type=sa.Uuid(), nullable=False)
        batch.create_foreign_key(
            "fk_machines_workspace_id", "workspaces", ["workspace_id"], ["id"]
        )
    op.create_index("ix_machines_workspace_id", "machines", ["workspace_id"])

    with op.batch_alter_table("workplaces") as batch:
        batch.drop_constraint("uq_workplace_machine_ws_cli", type_="unique")
        batch.create_unique_constraint("uq_workplace_machine_cli", ["machine_id", "cli_kind"])

    op.drop_index("ix_machine_workspaces_workspace_id", table_name="machine_workspaces")
    op.drop_table("machine_workspaces")
