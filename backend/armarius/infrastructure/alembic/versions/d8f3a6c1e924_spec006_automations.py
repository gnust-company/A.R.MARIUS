"""spec006 — automations: jobs that run on a schedule or a webhook, outside any project.

Five new tables (`automations`, `automation_runs`, `automation_block_results`,
`automation_deliveries`, `automation_run_files`) and three tables widened:

- `mariuses.automation_id`, `mariuses.automation_block_key`: a set `automation_id` marks the
  virtual agent of an automation (R1);
- `runs.automation_run_id`: the automation run an agent run is part of (R2);
- `inbox_items.automation_id`, `inbox_items.automation_run_id`: where a letter about an
  automation opens (R12).

Only additions: nothing existing is renamed or reinterpreted, so no data moves.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d8f3a6c1e924"
down_revision = "c7d2e9a4b1f6"
branch_labels = None
depends_on = None

_OPEN = "status IN ('queued','running')"


def upgrade() -> None:
    op.create_table(
        "automations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("status_reason_code", sa.String(40), nullable=True),
        sa.Column("visibility", sa.String(16), nullable=False),
        sa.Column("trigger_mode", sa.String(16), nullable=False),
        sa.Column("cron", sa.String(120), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("draft_graph", sa.JSON(), nullable=True),
        sa.Column("live_graph", sa.JSON(), nullable=True),
        sa.Column("graph_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("webhook_nonce", sa.String(64), nullable=True),
        sa.Column("webhook_token_hash", sa.String(64), nullable=True, unique=True),
        sa.Column("signing_nonce", sa.String(64), nullable=True),
        sa.Column("event_filters", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("config_warnings", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("api_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("api_nonce", sa.String(64), nullable=True),
        sa.Column("api_key_hash", sa.String(64), nullable=True, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('basic', 'workflow')", name="ck_automations_kind"),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'archived')", name="ck_automations_status"
        ),
        sa.CheckConstraint(
            "visibility IN ('private', 'workspace')", name="ck_automations_visibility"
        ),
        sa.CheckConstraint(
            "trigger_mode IN ('schedule', 'webhook')", name="ck_automations_trigger_mode"
        ),
        sa.CheckConstraint(
            "trigger_mode <> 'schedule' OR cron IS NOT NULL", name="ck_automations_cron"
        ),
        sa.CheckConstraint(
            "kind <> 'basic' OR (draft_graph IS NULL AND live_graph IS NULL "
            "AND api_enabled = false)",
            name="ck_automations_basic_shape",
        ),
        sa.CheckConstraint(
            "kind <> 'workflow' OR prompt IS NULL", name="ck_automations_workflow_shape"
        ),
    )
    op.create_index("ix_automations_workspace_id", "automations", ["workspace_id"])
    op.create_index("ix_automations_created_by_user_id", "automations", ["created_by_user_id"])
    op.create_index(
        "ix_automations_due", "automations", ["status", "trigger_mode", "next_run_at"]
    )

    # Created before `automation_runs`, which points at it; its own pointer back to a run is a
    # plain id with no key, so the two tables do not depend on each other in a circle.
    op.create_table(
        "automation_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "automation_id", sa.Uuid(), sa.ForeignKey("automations.id"), nullable=False
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event", sa.String(200), nullable=False),
        sa.Column("action", sa.String(200), nullable=True),
        sa.Column("signature", sa.String(16), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=True),
        sa.Column("response_status", sa.String(16), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False),
        sa.Column("reason_code", sa.String(60), nullable=True),
        sa.Column("reason_params", sa.JSON(), nullable=True),
        sa.Column("automation_run_id", sa.Uuid(), nullable=True),
        sa.Column("duplicate_of", sa.Uuid(), nullable=True),
        sa.Column("replay_of", sa.Uuid(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("headers", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "signature IN ('none', 'valid', 'invalid')", name="ck_automation_deliveries_sig"
        ),
        sa.CheckConstraint(
            "response_status IN ('accepted', 'skipped', 'ignored', 'duplicate', "
            "'rejected', 'invalid')",
            name="ck_automation_deliveries_response",
        ),
    )
    op.create_index(
        "ix_automation_deliveries_received",
        "automation_deliveries",
        ["automation_id", "received_at"],
    )
    op.create_index(
        "uq_automation_deliveries_idempotency",
        "automation_deliveries",
        ["automation_id", "idempotency_key"],
        unique=True,
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "automation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "automation_id", sa.Uuid(), sa.ForeignKey("automations.id"), nullable=False
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column(
            "started_by_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True
        ),
        sa.Column(
            "delivery_id",
            sa.Uuid(),
            sa.ForeignKey("automation_deliveries.id"),
            nullable=True,
        ),
        sa.Column("trigger_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("input_text", sa.Text(), nullable=True),
        sa.Column("input_payload", sa.JSON(), nullable=True),
        sa.Column("graph_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reason_code", sa.String(60), nullable=True),
        sa.Column("reason_params", sa.JSON(), nullable=True),
        sa.Column("output_text", sa.Text(), nullable=True),
        sa.Column("missed_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "source IN ('schedule', 'webhook', 'manual', 'replay', 'api')",
            name="ck_automation_runs_source",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'skipped', 'cancelled')",
            name="ck_automation_runs_status",
        ),
    )
    op.create_index("ix_automation_runs_workspace_id", "automation_runs", ["workspace_id"])
    op.create_index(
        "ix_automation_runs_automation_created",
        "automation_runs",
        ["automation_id", "created_at"],
    )
    op.create_index(
        "ix_automation_runs_open",
        "automation_runs",
        ["automation_id"],
        sqlite_where=sa.text(_OPEN),
        postgresql_where=sa.text(_OPEN),
    )

    op.create_table(
        "automation_block_results",
        sa.Column(
            "automation_run_id",
            sa.Uuid(),
            sa.ForeignKey("automation_runs.id"),
            primary_key=True,
        ),
        sa.Column("block_key", sa.String(32), primary_key=True),
        sa.Column("iteration", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("input", sa.JSON(), nullable=True),
        sa.Column("output", sa.JSON(), nullable=True),
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("runs.id"), nullable=True),
        sa.Column("reason_code", sa.String(60), nullable=True),
        sa.Column("reason_params", sa.JSON(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'not_reached')",
            name="ck_automation_block_results_status",
        ),
    )

    op.create_table(
        "automation_run_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "automation_run_id",
            sa.Uuid(),
            sa.ForeignKey("automation_runs.id"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(120), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "automation_run_id",
            "name",
            "content_hash",
            name="uq_automation_run_files_run_name_hash",
        ),
    )
    op.create_index(
        "ix_automation_run_files_automation_run_id",
        "automation_run_files",
        ["automation_run_id"],
    )

    with op.batch_alter_table("mariuses") as batch:
        batch.add_column(sa.Column("automation_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("automation_block_key", sa.String(32), nullable=True))
        batch.create_foreign_key(
            "fk_mariuses_automation_id", "automations", ["automation_id"], ["id"]
        )
        batch.create_index("ix_mariuses_automation_id", ["automation_id"])
    op.create_index(
        "uq_mariuses_automation_basic",
        "mariuses",
        ["automation_id"],
        unique=True,
        sqlite_where=sa.text("automation_id IS NOT NULL AND automation_block_key IS NULL"),
        postgresql_where=sa.text("automation_id IS NOT NULL AND automation_block_key IS NULL"),
    )
    op.create_index(
        "uq_mariuses_automation_block",
        "mariuses",
        ["automation_id", "automation_block_key"],
        unique=True,
        sqlite_where=sa.text("automation_block_key IS NOT NULL"),
        postgresql_where=sa.text("automation_block_key IS NOT NULL"),
    )

    with op.batch_alter_table("runs") as batch:
        batch.add_column(sa.Column("automation_run_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_runs_automation_run_id", "automation_runs", ["automation_run_id"], ["id"]
        )
        batch.create_index("ix_runs_automation_run_id", ["automation_run_id"])

    with op.batch_alter_table("inbox_items") as batch:
        batch.add_column(sa.Column("automation_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("automation_run_id", sa.Uuid(), nullable=True))
        batch.create_index("ix_inbox_items_automation_id", ["automation_id"])


def downgrade() -> None:
    with op.batch_alter_table("inbox_items") as batch:
        batch.drop_index("ix_inbox_items_automation_id")
        batch.drop_column("automation_run_id")
        batch.drop_column("automation_id")

    with op.batch_alter_table("runs") as batch:
        batch.drop_index("ix_runs_automation_run_id")
        batch.drop_constraint("fk_runs_automation_run_id", type_="foreignkey")
        batch.drop_column("automation_run_id")

    op.drop_index("uq_mariuses_automation_block", table_name="mariuses")
    op.drop_index("uq_mariuses_automation_basic", table_name="mariuses")
    with op.batch_alter_table("mariuses") as batch:
        batch.drop_index("ix_mariuses_automation_id")
        batch.drop_constraint("fk_mariuses_automation_id", type_="foreignkey")
        batch.drop_column("automation_block_key")
        batch.drop_column("automation_id")

    op.drop_index("ix_automation_run_files_automation_run_id", table_name="automation_run_files")
    op.drop_table("automation_run_files")
    op.drop_table("automation_block_results")
    op.drop_index("ix_automation_runs_open", table_name="automation_runs")
    op.drop_index("ix_automation_runs_automation_created", table_name="automation_runs")
    op.drop_index("ix_automation_runs_workspace_id", table_name="automation_runs")
    op.drop_table("automation_runs")
    op.drop_index("uq_automation_deliveries_idempotency", table_name="automation_deliveries")
    op.drop_index("ix_automation_deliveries_received", table_name="automation_deliveries")
    op.drop_table("automation_deliveries")
    op.drop_index("ix_automations_due", table_name="automations")
    op.drop_index("ix_automations_created_by_user_id", table_name="automations")
    op.drop_index("ix_automations_workspace_id", table_name="automations")
    op.drop_table("automations")
