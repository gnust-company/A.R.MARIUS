"""Workspace & Project use cases."""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from armarius.application.use_cases.skills import SkillService
from armarius.application.use_cases.types import UowFactory
from armarius.application.use_cases.workspace_agent import WorkspaceAgentService
from armarius.domain.entities.membership import Membership, WorkspaceRole
from armarius.domain.entities.user import User
from armarius.domain.entities.workspace import Project, Workspace
from armarius.shared.clock import utcnow
from armarius.shared.errors import BadRequest, NotFound

logger = logging.getLogger(__name__)


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "untitled"


def _as_user_id(value: str | None) -> UUID | None:
    """A creator's id as the member table keys it, or None for the few callers (tests, the
    admin listing) that make a workspace without a real person behind it."""
    if value is None:
        return None
    try:
        return UUID(str(value))
    except ValueError:
        return None


async def _first_owner(uow, workspace: Workspace) -> None:  # noqa: ANN001 - UnitOfWork
    """Whoever makes a workspace is its first owner (spec 005 FR-001), in the same
    transaction, so there is never a moment when a workspace exists and nobody may enter it."""
    user_id = _as_user_id(workspace.owner_user_id)
    if user_id is None:
        return
    await uow.memberships.add(
        Membership(
            workspace_id=workspace.id,
            user_id=user_id,
            role=WorkspaceRole.OWNER,
            joined_at=workspace.created_at or utcnow(),
        )
    )


@dataclass(frozen=True)
class MemberWorkspace:
    """A workspace as one of its members sees it in their list (research R11)."""

    workspace: Workspace
    my_role: WorkspaceRole
    owner_names: tuple[str, ...]


class WorkspaceService:
    def __init__(
        self,
        uow_factory: UowFactory,
        skills: SkillService | None = None,
        workspace_agent: WorkspaceAgentService | None = None,
        on_providers_added: Callable[[UUID], Awaitable[None]] | None = None,
    ) -> None:
        self._uow = uow_factory
        self._skills = skills or SkillService(uow_factory)
        self._workspace_agent = workspace_agent or WorkspaceAgentService(uow_factory)
        self._on_providers_added = on_providers_added

    async def _tell_providers(self, providers: Sequence[UUID]) -> None:
        """Ask each provider brought into a new workspace to report its places again.

        After the commit, so whoever answers finds the rows there. A failure is logged and
        swallowed for the reason `_settle_host` gives: the workspace already exists.
        """
        if self._on_providers_added is None:
            return
        for provider in providers:
            try:
                await self._on_providers_added(provider)
            except Exception:  # noqa: BLE001 - the workspace is created either way
                logger.exception("could not tell provider %s about a new workspace", provider)

    async def _settle_host(self, workspace_id: UUID) -> None:
        """Give this workspace its host, and never let that be why creating one failed.

        Every new workspace gets one (FR-110): the host is what someone talks to before there
        is anything else here, and until now nothing created it, so agent-mode project setup
        was dead for every account ever made.

        Swallowed on failure, and this is the one place that is right (FR-113). The workspace
        is already committed by the time this runs; raising here would report failure for
        something that succeeded, and the caller would have no idea which half went wrong. A
        workspace the user was told did not exist is not repairable at all.

        What the swallow leaves behind, said plainly: a workspace with no host, and **nothing
        retries on a schedule**. `provide_host` is idempotent so any later call fixes it, but
        today the only later callers are this line on the next workspace and the backfill
        migration — so a failure here means one workspace whose owner cannot use agent-mode
        project setup, and a logged exception is the only thing that says so.
        """
        try:
            await self._workspace_agent.provide_host(workspace_id)
        except Exception:  # noqa: BLE001 - see the docstring: this must never be the reason
            logger.exception("could not give workspace %s a host", workspace_id)

    async def create_workspace(
        self, name: str, *, owner_user_id: str | None = None
    ) -> Workspace:
        async with self._uow() as uow:
            ws = Workspace(
                name=name, slug=_slugify(name), owner_user_id=owner_user_id, created_at=utcnow()
            )
            created = await uow.workspaces.add(ws)
            await _first_owner(uow, created)
            # The creator is its owner, so their own places come with it (spec 004 FR-006).
            creator = _as_user_id(owner_user_id)
            providers: Sequence[UUID] = ()
            if creator is not None:
                providers = await uow.placements.open_for_new_workspace(creator, created.id)
            await uow.commit()
        await self._tell_providers(providers)
        # Ship the built-in Skill Shop entries so the workspace is ready. A project is
        # NOT auto-created anywhere — the patron commissions the first project explicitly
        # (the board's empty state guides them); inviting an agent no longer creates one
        # either (#49).
        await self._skills.seed_builtins(created.id)
        await self._settle_host(created.id)
        return created

    async def list_workspaces(self, owner_user_id: str | None = None) -> Sequence[Workspace]:
        """List workspaces. Scoped to the owner when given; all when None (admin/demo)."""
        async with self._uow() as uow:
            if owner_user_id is None:
                return await uow.workspaces.list()
            return await uow.workspaces.list_by_owner(owner_user_id)

    async def list_for_member(self, user_id: UUID) -> Sequence[MemberWorkspace]:
        """Every workspace `user_id` belongs to, with their role and who owns it (FR-001)."""
        async with self._uow() as uow:
            mine = await uow.memberships.of_user(user_id)
            ids = [m.workspace_id for m in mine]
            owners = await uow.memberships.with_role(ids, WorkspaceRole.OWNER)
            names: dict[UUID, str] = {}
            for owner in owners:
                if owner.user_id not in names:
                    person = await uow.users.get(owner.user_id)
                    names[owner.user_id] = person.full_name if person else ""
            result: list[MemberWorkspace] = []
            for m in mine:
                ws = await uow.workspaces.get(m.workspace_id)
                if ws is None:
                    continue
                result.append(
                    MemberWorkspace(
                        workspace=ws,
                        my_role=m.role,
                        owner_names=tuple(
                            names[o.user_id]
                            for o in owners
                            if o.workspace_id == m.workspace_id and names.get(o.user_id)
                        ),
                    )
                )
            return result

    async def role_of(self, workspace_id: UUID, user_id: UUID) -> WorkspaceRole | None:
        """The caller's role here, or None when they are not a member (research R2).

        One read by primary key — it replaces the read of `workspaces` every door made to
        compare owners, so no door gets slower.
        """
        async with self._uow() as uow:
            membership = await uow.memberships.get(workspace_id, user_id)
            return membership.role if membership else None

    async def members_of(self, workspace_id: UUID) -> Sequence[Membership]:
        async with self._uow() as uow:
            return await uow.memberships.list(workspace_id)

    async def get_workspace(self, workspace_id: UUID) -> Workspace | None:
        async with self._uow() as uow:
            return await uow.workspaces.get(workspace_id)

    async def rename_workspace(self, workspace_id: UUID, name: str) -> Workspace:
        """Rename a workspace and re-derive its slug from the new name."""
        async with self._uow() as uow:
            ws = await uow.workspaces.get(workspace_id)
            if ws is None:
                raise NotFound("workspace_not_found")
            ws.name = name
            ws.slug = _slugify(name)
            ws.updated_at = utcnow()
            updated = await uow.workspaces.update(ws)
            await uow.commit()
            return updated

    async def delete_workspace(self, workspace_id: UUID, *, user_id: UUID) -> list[UUID]:
        """Delete a workspace and all its contents; return who else was in it.

        Refuses to delete the last workspace the caller still belongs to, so nobody is left
        with nowhere to land (research R11: counted by membership now, not by ownership).
        The caller is told who the other members were so each can be told they lost it.
        """
        async with self._uow() as uow:
            ws = await uow.workspaces.get(workspace_id)
            if ws is None:
                raise NotFound("workspace_not_found")
            # Fast path: reject deleting the only workspace up front (friendly error, no
            # write). This check alone is racy — two concurrent deletes can both read len==2
            # and proceed (issue #27 TOCTOU) — so we re-verify AFTER the delete below.
            mine = await uow.memberships.of_user(user_id)
            if len(mine) <= 1:
                raise BadRequest("last_workspace")
            others = [
                m.user_id for m in await uow.memberships.list(workspace_id) if m.user_id != user_id
            ]
            await uow.workspaces.remove(workspace_id)
            # Re-read inside the same transaction: if the delete just emptied the caller's
            # last workspace (a concurrent delete slipped past the pre-check), raise so the
            # UoW rolls back on __aexit__ and undoes the delete. This closes the race on
            # SQLite (writes serialize) and narrows it sharply on Postgres; a fully airtight
            # Postgres fix would take SELECT ... FOR UPDATE, deferred until PG is in prod.
            if not await uow.memberships.of_user(user_id):
                raise BadRequest("last_workspace")
            await uow.commit()
            return others

    async def ensure_personal_workspace(self, user: User) -> Workspace:
        """Create a user's personal workspace for a newly registered user.

        Named simply "Personal" (not "{name}'s Workspace"). Seeds the built-in Skill
        Shop entries so the workspace is ready; no project is auto-created — new users
        start empty and commission their first project. Idempotent: if the user already
        owns a workspace, returns the first one.
        """
        async with self._uow() as uow:
            owned = await uow.workspaces.list_by_owner(str(user.id))
            if owned:
                return owned[0]

            ws = Workspace(
                name="Personal",
                slug="personal",
                owner_user_id=str(user.id),
                created_at=utcnow(),
            )
            ws = await uow.workspaces.add(ws)
            await _first_owner(uow, ws)
            await uow.commit()

        # Seed the built-in Skill Shop entries for the new workspace.
        await self._skills.seed_builtins(ws.id)
        await self._settle_host(ws.id)
        return ws

    async def create_project(
        self, workspace_id: UUID, name: str, description: str | None = None
    ) -> Project:
        async with self._uow() as uow:
            if await uow.workspaces.get(workspace_id) is None:
                raise NotFound("workspace_not_found")
            project = Project(
                workspace_id=workspace_id,
                name=name,
                slug=_slugify(name),
                description=description,
            )
            created = await uow.projects.add(project)
            await uow.commit()
            return created

    async def list_projects(self, workspace_id: UUID) -> Sequence[Project]:
        async with self._uow() as uow:
            return await uow.projects.list_by_workspace(workspace_id)
