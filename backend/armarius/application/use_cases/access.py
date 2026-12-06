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

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.seats import leader_marius_id
from armarius.domain.entities.inbox_item import InboxItem, InboxItemKind
from armarius.domain.entities.marius import Marius, may_run
from armarius.domain.entities.membership import WorkspaceRole
from armarius.domain.entities.workspace import Project
from armarius.shared.errors import Forbidden, NotFound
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


# ── who may run an agent (FR-021, FR-024, research R6) ───────────────────────────────────


async def can_run(uow: UnitOfWork, user_id: str | UUID | None, agent: Marius) -> bool:
    """Whether `user_id` may give `agent` work, seat it, mention it or chat to it."""
    return agent.id in await runnable(uow, user_id, [agent])


async def runnable(
    uow: UnitOfWork, user_id: str | UUID | None, agents: Sequence[Marius]
) -> set[UUID]:
    """The agents of `agents` that `user_id` may run — one membership read per workspace and
    one grant read for the whole list, however long it is."""
    who = _as_uuid(user_id)
    if who is None or not agents:
        return set()
    member_of: dict[UUID, bool] = {}
    for ws in {a.workspace_id for a in agents if a.workspace_id is not None}:
        member_of[ws] = await uow.memberships.get(ws, who) is not None
    granted = await uow.marius_grants.of([a.id for a in agents])
    return {
        a.id
        for a in agents
        if may_run(
            a,
            str(who),
            is_member=member_of.get(a.workspace_id, False) if a.workspace_id else False,
            granted=granted.get(a.id, set()),
        )
    }


async def require_runnable(
    uow: UnitOfWork, user_id: str | UUID | None, marius_id: UUID
) -> None:
    """Refuse a person's attempt to run an agent that is not open to them (FR-021, FR-023).

    The refusal says *not runnable*, not *not found*: the agent is in their workspace and on
    their screen, so its existence is no secret (contracts/server-api.md). An agent of a
    workspace they are not in is *not found*.
    """
    agent = await uow.mariuses.get(marius_id)
    if agent is None:
        return  # the caller's own "not found" comes next
    # An agent of a workspace the person is not in does not exist for them (Constitution I,
    # FR-002): *not found*, never a refusal that names it.
    who = _as_uuid(user_id)
    if (
        who is None
        or agent.workspace_id is None
        or await uow.memberships.get(agent.workspace_id, who) is None
    ):
        raise NotFound("agent_not_found")
    if not await can_run(uow, user_id, agent):
        raise Forbidden("agent_not_runnable", agent=agent.name)


async def require_runnable_for(
    uow: UnitOfWork, project: Project | None, marius_id: UUID
) -> None:
    """An agent putting another agent to work does it with the patron's rights (FR-024).

    A project nobody answers for — one made before projects had a patron, or by the system —
    has no person to borrow rights from; that is logged and let through, which is what such a
    project did before there were rights to borrow.
    """
    if project is None:
        return
    if not project.patron_user_id:
        logger.info(
            "project %s has no patron: agent %s is put to work without a rights check",
            project.id,
            marius_id,
        )
        return
    await require_runnable(uow, project.patron_user_id, marius_id)


# ── who is talking (spec 005 FR-040, FR-050, research R8) ────────────────────────────


@dataclass(frozen=True)
class Speaker:
    user_id: str
    name: str
    #: The English phrase an agent reads beside the name: "project patron", "owner of this
    #: agent". Empty when the person has no role to name in this conversation.
    label: str = ""


async def speaker_of(
    uow: UnitOfWork,
    user_id: str | UUID | None,
    *,
    project: Project | None = None,
    agent: Marius | None = None,
) -> Speaker | None:
    """Who is writing, by name and by what they are to this project and agent."""
    who = _as_uuid(user_id)
    if who is None:
        return None
    user = await uow.users.get(who)
    name = (user.full_name or user.email) if user else ""
    roles: list[str] = []
    if project is not None and _as_uuid(project.patron_user_id) == who:
        roles.append("project patron")
    if agent is not None and _as_uuid(agent.owner_user_id) == who:
        roles.append("owner of this agent")
    return Speaker(user_id=str(who), name=name, label=", ".join(roles))


def turn_author(entry: dict) -> str:
    """A transcript entry's speaker as the agent reads it: "Lan (project patron)"."""
    name = str(entry.get("author_name") or "").strip()
    label = str(entry.get("author_label") or "").strip()
    if not name:
        return ""
    return f"{name} ({label})" if label else name


def _as_uuid(raw: object) -> UUID | None:
    if raw is None or raw == "":
        return None
    try:
        return raw if isinstance(raw, UUID) else UUID(str(raw))
    except ValueError:
        return None


__all__ = [
    "Speaker",
    "speaker_of",
    "turn_author",
    "can_run",
    "require_runnable",
    "require_runnable_for",
    "runnable",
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
