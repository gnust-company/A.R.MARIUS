"""What follows when somebody leaves a workspace, or is taken out of it (spec 005 FR-016, R9).

One use case, called after the membership row is gone — from *remove* and from *leave* alike —
and each step goes down a road that already exists and is already tested. Writing a new road
for *a person left* would be a second way to reach the same ending:

- Their places of work stop serving this workspace — taken out as a person removing them
  would (FR-001d); agents of others that worked there are left with nowhere to work.
- Their agents stop: `suspended_at`, so offline; the tasks they hold go down the recovery
  ladder (`agent_went_offline`), and whatever they are running is stopped with a reason.
- The workspace host is handed to a remaining owner, never suspended (FR-017).
- A chat turn they are waiting on is stopped; the conversation is free for the next person.
- Projects they answer for are handed to a remaining owner, announced like any patron change.
- Every waiting letter is addressed again from today's people; none is deleted (FR-033).

What they did stays theirs: comments, decisions and signatures keep their author (FR-015).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol
from uuid import UUID

from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.leader_chat import ChatState
from armarius.domain.entities.membership import WorkspaceRole
from armarius.infrastructure.events.topic_bus import TopicEventBus
from armarius.infrastructure.events.workspace_trace import (
    announce_access_changed,
    announce_patron_changed,
)
from armarius.shared.clock import utcnow
from armarius.shared.logging import get_logger

if TYPE_CHECKING:  # pragma: no cover - typing only
    from armarius.application.use_cases.automations import AutomationService
    from armarius.application.use_cases.inbox import InboxService
    from armarius.application.use_cases.liveness import LivenessEngine
    from armarius.application.use_cases.wake_engine import WakeEngine

logger = get_logger(__name__)

#: Why the runs of a departed person's agent stop. A code: the board and the agent each word it.
OWNER_LEFT = "owner_left_workspace"


class PersonalPlaces(Protocol):
    """The places of work a person brought into a workspace — taken out with them.

    The business layer may not know that a place of work is a CLI on a machine (Constitution
    III); it only knows that a person's places go when the person does. Returns the agents
    that were working there and now have nowhere to work.
    """

    async def withdraw(self, workspace_id: UUID, user_id: UUID) -> list[UUID]: ...


class DepartureService:
    def __init__(
        self,
        uow_factory: UowFactory,
        *,
        places: PersonalPlaces,
        liveness: LivenessEngine,
        wake: WakeEngine,
        inbox: InboxService,
        control_bus: TopicEventBus | None = None,
        automations: AutomationService | None = None,
    ) -> None:
        self._uow = uow_factory
        self._places = places
        self._liveness = liveness
        self._wake = wake
        self._inbox = inbox
        self._bus = control_bus
        self._automations = automations

    async def carry_out(self, workspace_id: UUID, user_id: UUID) -> None:
        """Every consequence of `user_id` no longer being in `workspace_id`. Each step is
        guarded on its own: one failing must not leave the others undone."""
        steps = (
            ("automations", self._pause_automations),
            ("places", self._withdraw_places),
            ("agents", self._stop_agents),
            ("chats", self._free_chats),
            ("projects", self._hand_on_projects),
            ("letters", self._readdress_letters),
        )
        for name, step in steps:
            try:
                await step(workspace_id, user_id)
            except Exception:
                logger.exception(
                    "departure of %s from %s: step %s failed", user_id, workspace_id, name
                )

    # ── steps ─────────────────────────────────────────────────────────────────────

    async def _pause_automations(self,workspace_id: UUID,user_id: UUID) -> None:
        if self._automations:
            await self._automations.creator_left(workspace_id,user_id)

    async def _withdraw_places(self, workspace_id: UUID, user_id: UUID) -> None:
        homeless = await self._places.withdraw(workspace_id, user_id)
        if homeless:
            await self._liveness.placement_changed(homeless)

    async def _stop_agents(self, workspace_id: UUID, user_id: UUID) -> None:
        now = utcnow()
        suspended: list[UUID] = []
        rehomed: list[UUID] = []
        async with self._uow() as uow:
            workspace = await uow.workspaces.get(workspace_id)
            heir = await _an_owner(uow, workspace_id)
            for agent in await uow.mariuses.list_by_workspace(workspace_id):
                if not _same(agent.owner_user_id, user_id):
                    continue
                if workspace is not None and agent.id == workspace.workspace_agent_id:
                    # The host is the workspace's, not its maker's (FR-017).
                    if heir is not None:
                        agent.owner_user_id = str(heir)
                        rehomed.append(agent.id)
                else:
                    agent.suspended_at = now
                    suspended.append(agent.id)
                agent.updated_at = now
                await uow.mariuses.update(agent)
            await uow.commit()
        for agent_id in suspended:
            await self._wake.stop_runs_of(agent_id, cause=OWNER_LEFT)
        await self._liveness.suspend(suspended, now)
        for agent_id in [*suspended, *rehomed]:
            await announce_access_changed(self._bus, workspace_id, agent_id)

    async def _free_chats(self, workspace_id: UUID, user_id: UUID) -> None:
        """A turn the departed person is waiting on is stopped; nobody else is held up by it."""
        stopped_runs: list[UUID] = []
        async with self._uow() as uow:
            conversations = []
            for project in await uow.projects.list_by_workspace(workspace_id):
                found = await uow.leader_chats.get_by_project(project.id)
                if found is not None:
                    conversations.append((uow.leader_chats, found))
            for agent in await uow.mariuses.list_by_workspace(workspace_id):
                found = await uow.agent_chats.get_by_agent(agent.id)
                if found is not None:
                    conversations.append((uow.agent_chats, found))
            for repo, conversation in conversations:
                if conversation.state != ChatState.THINKING:
                    continue
                if not _waiting_on(conversation.transcript, user_id):
                    continue
                if conversation.driving_run_id is not None:
                    stopped_runs.append(conversation.driving_run_id)
                conversation.state = ChatState.IDLE
                conversation.driving_run_id = None
                conversation.updated_at = utcnow()
                await repo.update(conversation)
            await uow.commit()
        if stopped_runs:
            await self._wake.stop_runs(stopped_runs, cause=OWNER_LEFT)

    async def _hand_on_projects(self, workspace_id: UUID, user_id: UUID) -> None:
        handed: list[tuple[UUID, str]] = []
        async with self._uow() as uow:
            heir = await _an_owner(uow, workspace_id)
            if heir is None:
                return
            for project in await uow.projects.list_by_workspace(workspace_id):
                if not _same(project.patron_user_id, user_id):
                    continue
                project.patron_user_id = str(heir)
                project.updated_at = utcnow()
                await uow.projects.update(project)
                handed.append((project.id, str(heir)))
            await uow.commit()
        for project_id, patron in handed:
            await announce_patron_changed(self._bus, workspace_id, project_id, patron)

    async def _readdress_letters(self, workspace_id: UUID, user_id: UUID) -> None:
        """Every waiting letter is addressed again from today's people (FR-033). The person
        who left drops out because they are no longer a member, not because a row was
        deleted: the letter itself stays, so no question is lost (SC-004)."""
        async with self._uow() as uow:
            projects = [p.id for p in await uow.projects.list_by_workspace(workspace_id)]
        for project_id in projects:
            await self._inbox.regroup_project(project_id)


async def _an_owner(uow, workspace_id: UUID) -> UUID | None:  # noqa: ANN001 - UnitOfWork
    owners = sorted(
        await uow.memberships.with_role([workspace_id], WorkspaceRole.OWNER),
        key=lambda m: (m.joined_at is None, m.joined_at),
    )
    return owners[0].user_id if owners else None


def _same(raw: str | None, user_id: UUID) -> bool:
    if not raw:
        return False
    try:
        return UUID(str(raw)) == user_id
    except ValueError:
        return False


def _waiting_on(transcript: Sequence[dict], user_id: UUID) -> bool:
    for entry in reversed(list(transcript)):
        if entry.get("role") == "patron":
            return _same(entry.get("author_user_id"), user_id)
    return False


__all__ = ["OWNER_LEFT", "DepartureService", "PersonalPlaces"]
