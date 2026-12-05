"""spec005 — every agent has an owner and an access level (FR-020, FR-021, research R6).

- `mariuses.access`: who may *run* the agent — `private` (its owner only), `workspace`
  (every member), `selected` (the people in `marius_access_grants`).
- `mariuses.suspended_at`: set when the owner leaves the workspace (FR-016); nobody runs a
  suspended agent until an owner takes it over.
- `marius_access_grants (marius_id, user_id)`: the people a `selected` agent is open to.

**Backfill (FR-060, data-model §Migration step 2)**: an agent that existed before this has
its owner set to the workspace's earliest owner when it had none (or one that names nobody),
and `access = workspace`, so nobody loses work they were doing the day before. Agents made
from now on are `private` — the application says so when it makes one.

`mariuses.owner_user_id` stays text, unlike data-model.md's *UUID FK*: every other
user-reference column of this era is text, the rule reads it through one parser, and changing
its type buys nothing the rule needs.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision = "d4f6a8c0e2b5"
down_revision = "c8e2f4a6b1d3"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    with op.batch_alter_table("mariuses") as batch:
        batch.add_column(
            sa.Column(
                "access", sa.String(length=16), nullable=False, server_default="workspace"
            )
        )
        batch.add_column(sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_check_constraint(
            "ck_mariuses_access", "access IN ('private', 'workspace', 'selected')"
        )
    op.create_table(
        "marius_access_grants",
        sa.Column(
            "marius_id",
            sa.Uuid(),
            sa.ForeignKey("mariuses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.PrimaryKeyConstraint("marius_id", "user_id"),
    )
    op.create_index("ix_marius_access_grants_user_id", "marius_access_grants", ["user_id"])
    _backfill_owners()


def _backfill_owners() -> None:
    bind = op.get_bind()
    members = sa.table(
        "workspace_members",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("role", sa.String()),
        sa.column("joined_at", sa.DateTime(timezone=True)),
    )
    agents = sa.table(
        "mariuses",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("owner_user_id", sa.String()),
    )
    in_workspace: dict[UUID, set[UUID]] = defaultdict(set)
    first_owner: dict[UUID, tuple[object, UUID]] = {}
    for m in bind.execute(
        sa.select(members.c.workspace_id, members.c.user_id, members.c.role, members.c.joined_at)
    ):
        in_workspace[m.workspace_id].add(m.user_id)
        if m.role == "owner":
            seen = first_owner.get(m.workspace_id)
            if seen is None or (m.joined_at is not None and m.joined_at < seen[0]):
                first_owner[m.workspace_id] = (m.joined_at, m.user_id)
    for a in bind.execute(sa.select(agents.c.id, agents.c.workspace_id, agents.c.owner_user_id)):
        owner = _as_uuid(a.owner_user_id)
        if owner is not None and owner in in_workspace.get(a.workspace_id, set()):
            continue
        if a.workspace_id not in first_owner:
            logger.warning("agent %s has no owner and its workspace has none to give it", a.id)
            continue
        bind.execute(
            sa.update(agents)
            .where(agents.c.id == a.id)
            .values(owner_user_id=str(first_owner[a.workspace_id][1]))
        )


def _as_uuid(value: object) -> UUID | None:
    if value is None:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


def downgrade() -> None:
    op.drop_index("ix_marius_access_grants_user_id", table_name="marius_access_grants")
    op.drop_table("marius_access_grants")
    with op.batch_alter_table("mariuses") as batch:
        batch.drop_constraint("ck_mariuses_access", type_="check")
        batch.drop_column("suspended_at")
        batch.drop_column("access")
