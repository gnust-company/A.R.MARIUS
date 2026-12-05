"""spec005 — one letter, many recipients; every project has a patron (FR-030, FR-031, FR-034).

- `inbox_recipients (item_id, user_id)`: who a pending decision is addressed to. A letter is
  listed for a person when they have a row here (research R4). Replaces
  `inbox_items.recipient_user_id`, which stops being written; a later migration drops it
  (data-model, wave 2), so a server still running the old code during an upgrade can read.
- `inbox_items.answered_by_user_id`: who closed it, taken from the session.
- `projects.patron_user_id`: the person who answers for the project (research R5).
- `project_auto_approvals`: the *stop asking me* switch belongs to the project, not to a
  (project, person) pair. The patron's row is kept.

**Backfill (FR-060, data-model §Migration)**:

1. each `inbox_items.recipient_user_id` that names a user → one `inbox_recipients` row;
2. `projects.patron_user_id` = `created_by_user_id` when that person is a member of the
   project's workspace, otherwise the workspace's earliest owner, otherwise left empty — the
   recipient rule then falls back to the owners (FR-034);
3. auto-approval switches: the patron's row stays, other rows go (there are none today).

`patron_user_id` is nullable, unlike data-model.md's *not null*: a project made by the
system or by a test has no creator, and FR-034 already says what such a project does.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from uuid import UUID

import sqlalchemy as sa
from alembic import op

revision = "c8e2f4a6b1d3"
down_revision = "a5c1e9d3b7f2"
branch_labels = None
depends_on = None

logger = logging.getLogger("alembic.runtime.migration")


def upgrade() -> None:
    op.create_table(
        "inbox_recipients",
        sa.Column(
            "item_id",
            sa.Uuid(),
            sa.ForeignKey("inbox_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.PrimaryKeyConstraint("item_id", "user_id"),
    )
    op.create_index("ix_inbox_recipients_user_id", "inbox_recipients", ["user_id"])

    with op.batch_alter_table("inbox_items") as batch:
        batch.add_column(sa.Column("answered_by_user_id", sa.Uuid(), nullable=True))
        batch.alter_column("recipient_user_id", existing_type=sa.String(200), nullable=True)

    with op.batch_alter_table("projects") as batch:
        batch.add_column(
            sa.Column(
                "patron_user_id",
                sa.Uuid(),
                sa.ForeignKey("users.id", name="fk_projects_patron_user_id"),
                nullable=True,
            )
        )

    _backfill()

    with op.batch_alter_table("project_auto_approvals") as batch:
        batch.drop_constraint("uq_auto_approval_project_user", type_="unique")
        batch.create_unique_constraint("uq_auto_approval_project", ["project_id"])


def _backfill() -> None:
    """Matched in Python, for the reason the members migration gives: the user columns being
    copied are hyphenated text, while `users.id` is native on Postgres and 32 hex characters on
    SQLite, so no single string comparison is right on both."""
    bind = op.get_bind()
    users = sa.table("users", sa.column("id", sa.Uuid()))
    members = sa.table(
        "workspace_members",
        sa.column("workspace_id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("role", sa.String()),
        sa.column("joined_at", sa.DateTime(timezone=True)),
    )
    items = sa.table(
        "inbox_items", sa.column("id", sa.Uuid()), sa.column("recipient_user_id", sa.String())
    )
    recipients = sa.table(
        "inbox_recipients", sa.column("item_id", sa.Uuid()), sa.column("user_id", sa.Uuid())
    )
    projects = sa.table(
        "projects",
        sa.column("id", sa.Uuid()),
        sa.column("workspace_id", sa.Uuid()),
        sa.column("created_by_user_id", sa.String()),
        sa.column("patron_user_id", sa.Uuid()),
    )
    switches = sa.table(
        "project_auto_approvals",
        sa.column("id", sa.Uuid()),
        sa.column("project_id", sa.Uuid()),
        sa.column("user_id", sa.String()),
    )

    known = {row.id for row in bind.execute(sa.select(users.c.id))}

    rows: list[dict[str, object]] = []
    for item in bind.execute(sa.select(items.c.id, items.c.recipient_user_id)):
        who = _as_uuid(item.recipient_user_id)
        if who is None or who not in known:
            logger.warning(
                "inbox item %s is addressed to %r, which names no user: no recipient row",
                item.id,
                item.recipient_user_id,
            )
            continue
        rows.append({"item_id": item.id, "user_id": who})
    if rows:
        op.bulk_insert(recipients, rows)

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

    patron_of: dict[UUID, UUID] = {}
    for p in bind.execute(
        sa.select(projects.c.id, projects.c.workspace_id, projects.c.created_by_user_id)
    ):
        creator = _as_uuid(p.created_by_user_id)
        if creator is not None and creator in in_workspace.get(p.workspace_id, set()):
            patron = creator
        elif p.workspace_id in first_owner:
            patron = first_owner[p.workspace_id][1]
        else:
            logger.warning("project %s has nobody to answer for it: patron left empty", p.id)
            continue
        patron_of[p.id] = patron
        bind.execute(
            sa.update(projects).where(projects.c.id == p.id).values(patron_user_id=patron)
        )

    for s in bind.execute(sa.select(switches.c.id, switches.c.project_id, switches.c.user_id)):
        if _as_uuid(s.user_id) != patron_of.get(s.project_id):
            bind.execute(sa.delete(switches).where(switches.c.id == s.id))


def _as_uuid(value: object) -> UUID | None:
    if value is None:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


def downgrade() -> None:
    with op.batch_alter_table("project_auto_approvals") as batch:
        batch.drop_constraint("uq_auto_approval_project", type_="unique")
        batch.create_unique_constraint(
            "uq_auto_approval_project_user", ["project_id", "user_id"]
        )
    with op.batch_alter_table("projects") as batch:
        batch.drop_constraint("fk_projects_patron_user_id", type_="foreignkey")
        batch.drop_column("patron_user_id")
    # Letters written after the upgrade have no single addressee; give each its first
    # recipient back so the old code still lists it for someone.
    bind = op.get_bind()
    first: dict[object, object] = {}
    for row in bind.execute(sa.text("SELECT item_id, user_id FROM inbox_recipients")):
        first.setdefault(row.item_id, row.user_id)
    for item_id, user_id in first.items():
        bind.execute(
            sa.text(
                "UPDATE inbox_items SET recipient_user_id = :u "
                "WHERE id = :i AND recipient_user_id IS NULL"
            ),
            {"u": str(UUID(str(user_id))), "i": item_id},
        )
    bind.execute(sa.text("UPDATE inbox_items SET recipient_user_id = '' WHERE recipient_user_id IS NULL"))
    with op.batch_alter_table("inbox_items") as batch:
        batch.alter_column("recipient_user_id", existing_type=sa.String(200), nullable=False)
        batch.drop_column("answered_by_user_id")
    op.drop_index("ix_inbox_recipients_user_id", table_name="inbox_recipients")
    op.drop_table("inbox_recipients")
