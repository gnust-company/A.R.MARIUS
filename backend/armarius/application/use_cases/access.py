"""Who a decision goes to (spec 005 FR-031, FR-034, research R4).

One function answers *who gets this letter*, and every place that writes a letter asks it.
Before spec 005 three different chains answered that question — *seat granter → project
creator → workspace owner*, *project creator*, *project creator else owner* — scattered over
five files, and a chain that came up empty meant the letter was quietly never written.

The group is:

- the project's **patron** (FR-030),
- the **owner of the agent concerned** — the one doing the task, or the Leader for a letter
  about the project as a whole (table in R4),
- the workspace's **owners**, who see every pending decision (FR-010),

with duplicates removed and only people still in the workspace kept. Owners are always in
it, so the group is never empty while the workspace has an owner, which the last-owner rule
guarantees. A project with no valid patron still gets its letters — to the owners — and the
reason is logged (FR-034).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.seats import leader_marius_id
from armarius.domain.entities.inbox_item import InboxItem, InboxItemKind
from armarius.domain.entities.membership import WorkspaceRole
from armarius.domain.entities.workspace import Project
from armarius.shared.logging import get_logger

logger = get_logger(__name__)

#: Why someone is in a letter's group. Codes, not words: the screen says them.
MARK_PATRON = "patron"
MARK_AGENT_OWNER = "agent_owner"
MARK_OWNER = "owner"

# Letters about one task whose agent is the one doing it. Every other letter — a plan, a
# phase, a batch, a major change, an out-of-scope task, the Leader gone — is about the
# project, and its agent is the Leader who raised it (R4).
_ABOUT_THE_ASSIGNEE = frozenset({InboxItemKind.OUTPUT_ACCEPTANCE, InboxItemKind.ESCALATION})


@dataclass
class RecipientGroup:
    user_ids: list[str] = field(default_factory=list)
    #: user id → why they are in it, for the *Sent to: you, Lan (agent owner), owner* line.
    marks: dict[str, list[str]] = field(default_factory=dict)

    def add(self, user_id: str, mark: str) -> None:
        if user_id not in self.marks:
            self.user_ids.append(user_id)
            self.marks[user_id] = []
        if mark not in self.marks[user_id]:
            self.marks[user_id].append(mark)


async def related_agent_for(
    uow: UnitOfWork,
    *,
    project_id: UUID | None,
    task_id: UUID | None,
    kind: InboxItemKind,
) -> UUID | None:
    """The agent a letter is about, by the R4 table."""
    if task_id is not None and kind in _ABOUT_THE_ASSIGNEE:
        task = await uow.tasks.get(task_id)
        return task.assigned_marius_id if task is not None else None
    if project_id is None:
        return None
    return await leader_marius_id(uow, project_id)


async def group_for(
    uow: UnitOfWork,
    project: Project | None,
    related_marius_id: UUID | None,
    *,
    workspace_id: UUID | None = None,
) -> RecipientGroup:
    """The people a decision about `project` (and `related_marius_id`) goes to."""
    ws = project.workspace_id if project is not None else workspace_id
    group = RecipientGroup()
    if ws is None:
        return group

    async def is_member(raw: str | None) -> bool:
        who = _as_uuid(raw)
        return who is not None and await uow.memberships.get(ws, who) is not None

    patron = project.patron_user_id if project is not None else None
    if await is_member(patron):
        assert patron is not None
        group.add(str(_as_uuid(patron)), MARK_PATRON)
    elif project is not None:
        logger.info(
            "project %s has no patron in the workspace (%r): its letters go to the owners",
            project.id,
            patron,
        )

    if related_marius_id is not None:
        agent = await uow.mariuses.get(related_marius_id)
        owner = agent.owner_user_id if agent is not None else None
        if await is_member(owner):
            assert owner is not None
            group.add(str(_as_uuid(owner)), MARK_AGENT_OWNER)

    for m in sorted(
        await uow.memberships.with_role([ws], WorkspaceRole.OWNER),
        key=lambda m: (m.joined_at is None, m.joined_at),
    ):
        group.add(str(m.user_id), MARK_OWNER)
    return group


async def first_patron(
    uow: UnitOfWork, workspace_id: UUID, creator: str | None
) -> str | None:
    """Who answers for a new project: its creator when they are a member, otherwise the
    workspace's earliest owner (data-model §Migration step 3, FR-030)."""
    who = _as_uuid(creator)
    if who is not None and await uow.memberships.get(workspace_id, who) is not None:
        return str(who)
    owners = sorted(
        await uow.memberships.with_role([workspace_id], WorkspaceRole.OWNER),
        key=lambda m: (m.joined_at is None, m.joined_at),
    )
    return str(owners[0].user_id) if owners else None


async def recipients_for(
    uow: UnitOfWork,
    project: Project | None,
    related_marius_id: UUID | None,
    *,
    workspace_id: UUID | None = None,
) -> list[str]:
    """Patron ∪ owner of the related agent ∪ owners, deduplicated, members only (R4)."""
    group = await group_for(uow, project, related_marius_id, workspace_id=workspace_id)
    if not group.user_ids:
        logger.warning(
            "nobody to address a letter to in workspace %s (project %s)",
            project.workspace_id if project is not None else workspace_id,
            project.id if project is not None else None,
        )
    return group.user_ids


async def group_of_item(uow: UnitOfWork, item: InboxItem) -> RecipientGroup:
    """Who this letter *should* go to now — for recomputing it when the patron changes."""
    project = await uow.projects.get(item.project_id) if item.project_id else None
    related = await related_agent_for(
        uow, project_id=item.project_id, task_id=item.task_id, kind=item.kind
    )
    return await group_for(uow, project, related, workspace_id=item.workspace_id)


def _as_uuid(raw: object) -> UUID | None:
    if raw is None or raw == "":
        return None
    try:
        return raw if isinstance(raw, UUID) else UUID(str(raw))
    except ValueError:
        return None


__all__ = [
    "first_patron",
    "MARK_AGENT_OWNER",
    "MARK_OWNER",
    "MARK_PATRON",
    "RecipientGroup",
    "group_for",
    "group_of_item",
    "recipients_for",
    "related_agent_for",
]
