"""spec005 — the people of a workspace and the invitations into it (FR-001, FR-003, FR-060).

Two new tables:

- `workspace_members`: one row per person per workspace, with a role. Doors check this
  instead of `workspaces.owner_user_id` from now on.
- `workspace_invitations`: an address asked in, with a role, a hashed link secret and an
  expiry.

**Backfill (FR-060)**: every workspace whose `owner_user_id` names an existing user gets that
user as its first `owner`, joined when the workspace was made. An `owner_user_id` that names
nobody is logged and skipped — there is no person to make a member of, and inventing one
would be worse than the workspace having no owner row (nobody could reach it before this
migration either).

`workspaces.owner_user_id` stays for one release so a server still running the old code
during an upgrade keeps reading; a later migration drops it (spec 005 data-model, wave 2).

The rest of the first wave in data-model.md (agent access, project patron, inbox recipients)
ships with the stories that first use it, each in its own migration, so no column lands here
that no code reads yet.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision = "a5c1e9d3b7f2"
down_revision = "e7b3d1f9a2c4"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    op.create_table(
        "workspace_members",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("workspace_id", "user_id"),
        sa.CheckConstraint(
            "role IN ('owner', 'coordinator', 'member')", name="ck_workspace_members_role"
        ),
    )
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"])

    op.create_table(
        "workspace_invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('coordinator', 'member')", name="ck_workspace_invitations_role"
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked')",
            name="ck_workspace_invitations_status",
        ),
        sa.UniqueConstraint("token_hash", name="uq_workspace_invitations_token_hash"),
    )
    op.create_index(
        "ix_workspace_invitations_workspace_id", "workspace_invitations", ["workspace_id"]
    )
    op.create_index("ix_workspace_invitations_email", "workspace_invitations", ["email"])
    op.create_index(
        "uq_workspace_invitations_one_pending",
        "workspace_invitations",
        ["workspace_id", "email"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )

    _backfill_owners()


def _backfill_owners() -> None:
    """Each workspace's `owner_user_id` becomes its first owner row.

    Matched in Python rather than in SQL: `owner_user_id` is free text holding a hyphenated
    UUID, while `users.id` is stored natively on Postgres and as 32 hex characters on SQLite,
    so no single string comparison is right on both.
    """
    bind = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Uuid()))
    workspaces = sa.table(
        "workspaces",
        sa.column("id", sa.Uuid()),
        sa.column("owner_user_id", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    members = sa.table(
        "workspace_members",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("role", sa.String()),
        sa.column("invited_by", sa.Uuid()),
        sa.column("joined_at", sa.DateTime(timezone=True)),
    )

    known = {row.id for row in bind.execute(sa.select(users.c.id))}
    now = datetime.now(UTC)
    rows: list[dict[str, object]] = []
    for ws in bind.execute(
        sa.select(workspaces.c.id, workspaces.c.owner_user_id, workspaces.c.created_at)
    ):
        owner = _as_uuid(ws.owner_user_id)
        if owner is None or owner not in known:
            logger.warning(
                "workspace %s has owner_user_id %r, which names no user: no owner row made",
                ws.id,
                ws.owner_user_id,
            )
            continue
        rows.append(
            {
                "workspace_id": ws.id,
                "user_id": owner,
                "role": "owner",
                "invited_by": None,
                "joined_at": ws.created_at or now,
            }
        )
    if rows:
        op.bulk_insert(members, rows)


def _as_uuid(value: object) -> UUID | None:
    if value is None:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


def downgrade() -> None:
    op.drop_index("uq_workspace_invitations_one_pending", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_email", table_name="workspace_invitations")
    op.drop_index("ix_workspace_invitations_workspace_id", table_name="workspace_invitations")
    op.drop_table("workspace_invitations")
    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members")
    op.drop_table("workspace_members")
