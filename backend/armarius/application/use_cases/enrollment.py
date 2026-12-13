"""Creating an agent — the only way one comes into existence (FR-007g).

Four things and no more: a name, what the agent is told to be, what it can do, and where it
works. That is the whole of it, and it is deliberately the same shape the runtime this
feature is built on already uses.

Everything that used to be here belonged to a world without a daemon. Back then Armarius
reached an agent by calling a gateway somebody else was running, so creating an agent meant
collecting that gateway's address and key, proving they answered, and pushing a setup prompt
down the wire so the agent could learn who it was. None of those four steps has anything left
to do: the daemon runs on the user's own machine and asks for work rather than being called,
so there is no address to collect, nothing to probe, and no setup to push (FR-040a). The
agent's own long-lived token went with them — the system has exactly two tokens, the daemon's
and the run's, and the daemon's is the only one a person ever handles (FR-014a).

What replaced the setup prompt is not a smaller prompt. `instructions` goes down with *every*
run in the claim packet (FR-007i), so an agent cannot drift away from what it was told, and a
compressed session cannot lose it.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.marius import AgentAccess, Marius, NameTaken
from armarius.domain.entities.placement import PLACEMENT_CARRIES_NOTHING, Placement
from armarius.shared.clock import utcnow
from armarius.shared.errors import BadRequest, NotFound

if TYPE_CHECKING:
    from armarius.application.use_cases.liveness import LivenessEngine


class PlacementNotReady(BadRequest):
    """The chosen placement exists in this workspace but cannot take work right now.

    Kept apart from *not found* on purpose: one means look again, the other means fix the
    thing you already picked, and only the person on the other end can tell those apart.
    """


class AgentService:
    """The one create path. There is no second one, by design (FR-007f)."""

    def __init__(
        self, uow_factory: UowFactory, liveness: LivenessEngine | None = None
    ) -> None:
        self._uow = uow_factory
        # Optional only so a test about naming or placement rules need not build a clock.
        # The running service always passes it: an agent made on a ready place is measured
        # before the answer goes back, so the screen does not say offline for its first
        # half-minute (FR-006e).
        self._liveness = liveness

    async def create_unplaced(
        self,
        workspace_id: UUID,
        name: str,
        *,
        instructions: str = "",
        system_instructions: str = "",
        owner_user_id: str | None = None,
        access: AgentAccess = AgentAccess.PRIVATE,
    ) -> Marius:
        """Make an agent that has **nowhere to work yet** — the one exception to FR-007f.

        It lives here, next to `create`, because this module is the only place in the product
        that builds a `Marius` and a guard in the test suite keeps it that way. The point of
        that guard is that somebody reading this file sees *every* way an agent can come into
        existence; an exception hidden in another module would defeat it, and the last time a
        second path existed it sat there for a month before anyone noticed.

        So read this beside `create`'s docstring, which says flatly that there is no such thing
        as an agent that has not been placed. That is the rule for agents a **person** creates,
        and it stays: the place is the decision they are making, and a default there would
        quietly abolish the requirement for everybody.

        This is for the one agent nobody chooses a place for — the workspace's own host, which
        exists from the moment the workspace does, and a workspace exists before any machine has
        been linked to it (FR-110, FR-114). What *not placed* means is defined already: offline,
        with a reason a person can read, never a silence (FR-007f). `adapter_type` is left empty
        for the same reason there is no `runtime` parameter on `create` — which tool carries a
        turn is the place's answer, and there is no place to ask.

        No role either, and no way to pass one. How an agent behaves comes from `instructions`
        and nothing else (Constitution V, FR-007l); the seat an agent may hold is written by
        `WorkspaceAgentService.designate`, which is a separate decision made after the agent
        exists. A guard in the test suite keeps creation and seating apart.

        No credential is minted here either. An agent is an identity, not a bearer (FR-014a).

        `system_instructions` is the half of the prompt the product writes, and it is only here
        because this is the only door the product itself comes through. No door a person reaches
        accepts it, and none ever should: the host's job is what makes it a host, and the owner
        editing their host must not be able to delete it by accident. Their own half lives in
        `instructions` and starts empty (FR-007m).
        """
        now = utcnow()
        async with self._uow() as uow:
            if await uow.workspaces.get(workspace_id) is None:
                raise NotFound("workspace_not_found")
            taken = await uow.mariuses.list_by_workspace(workspace_id)
            if any(one.name.strip().lower() == name.strip().lower() for one in taken):
                raise NameTaken("agent_name_taken", name=name)
            created = await uow.mariuses.add(
                Marius(
                    workspace_id=workspace_id,
                    name=name,
                    instructions=instructions,
                    system_instructions=system_instructions,
                    owner_user_id=owner_user_id,
                    access=access,
                    created_at=now,
                    updated_at=now,
                )
            )
            await uow.commit()
            return created

    async def create(
        self,
        workspace_id: UUID,
        name: str,
        *,
        placement_id: UUID,
        instructions: str = "",
        description: str = "",
        placement_options: dict[str, str] | None = None,
        skills: list[str] | None = None,
        skill_ids: list[str] | None = None,
        owner_user_id: str | None = None,
    ) -> Marius:
        """Create an agent and put it where it will work, in one transaction.

        `placement_id` is required and has no default (FR-007, FR-007f). An agent works in
        exactly one place, chosen here and never again, so there is no such thing as an
        agent that has not been placed yet — the attachment is written inside the very
        transaction that creates the agent, and either both land or neither does. A default
        would quietly reintroduce the state this requirement exists to abolish.

        No role is taken, here or anywhere. How an agent behaves comes from `instructions`
        and nothing else; a project supplies the work, not a second personality
        (Constitution V, FR-007l).

        **Which tool carries this agent's turns is not a parameter of this call.** It is the
        place's answer, read off the placement and written down unchanged. There is no
        default here and there must not be one: a constant in this layer would be the
        business layer naming a runtime, which is precisely what Constitution III forbids —
        and the constant that used to sit here sent every agent ever created down a road
        built for demos.
        """
        now = utcnow()
        async with self._uow() as uow:
            if await uow.workspaces.get(workspace_id) is None:
                raise NotFound("workspace_not_found")

            # Everything that can refuse, refuses before the agent is built. An agent that
            # exists for a moment and is then rolled back has still burned a name, and on a
            # failure path nobody is watching, "rolled back" is a promise rather than a fact.
            taken = await uow.mariuses.list_by_workspace(workspace_id)
            if any(one.name.strip().lower() == name.strip().lower() for one in taken):
                raise NameTaken("agent_name_taken", name=name)

            # Read as the person creating it (spec 005 FR-025): a place they may not use comes
            # back not ready, which is refused just below like any other.
            placement = await uow.placements.get(
                workspace_id, placement_id, for_user_id=owner_user_id
            )
            if placement is None:
                raise NotFound("placement_not_found")
            if not placement.ready:
                raise PlacementNotReady(
                    "placement_not_ready",
                    reason=placement.not_ready_reason or "unknown",
                )
            # What may be set on an agent is the **place's** answer, not the caller's
            # (FR-007k). Checked here rather than only where the screen builds its lists: a
            # screen rendered from the same data keeps an honest person right, and only this
            # keeps everybody right.
            chosen = {k: v for k, v in (placement_options or {}).items()}
            placement.refuse_unchosen(chosen)
            if not placement.carried_by:
                # Nothing a person did causes this, and it is refused all the same: an agent
                # created with no answer to *who does its work* is an agent no wake can ever
                # reach, and it would fail at the first turn instead of here.
                raise PlacementNotReady(
                    "placement_not_ready", reason=PLACEMENT_CARRIES_NOTHING
                )

            marius = Marius(
                workspace_id=workspace_id,
                name=name,
                instructions=instructions,
                description=description,
                skills=skills or [],
                skill_ids=skill_ids or [],
                adapter_type=placement.carried_by,
                placement_options=chosen,
                owner_user_id=owner_user_id,
                created_at=now,
                updated_at=now,
            )
            # No credential is minted here, and none is minted anywhere else either. An
            # agent is an identity, not a bearer: what opens a door is the token of the run
            # it is taking, and that is minted when a machine takes the run and dies with it
            # (FR-014a, FR-014g).
            created = await uow.mariuses.add(marius)
            await uow.placements.attach(created.id, workspace_id, placement.id)
            await uow.commit()
        if self._liveness is None:
            return created
        # Its place was just given to it, which is a change of place like any other (FR-006e).
        # Read back afterwards so the answer to *create* carries what the look found.
        await self._liveness.placement_changed([created.id])
        async with self._uow() as uow:
            return await uow.mariuses.get(created.id) or created


async def make_virtual_agent(
    uow: UnitOfWork,
    *,
    automation_id: UUID,
    workspace_id: UUID,
    owner_user_id: str,
    placement: Placement,
    chosen: dict[str, str],
    skills: Mapping[str, str],
    block_key: str | None = None,
    now: datetime,
) -> Marius:
    """The agent an automation runs on (spec 006, R1), made and placed inside the caller's
    transaction so that the automation and its agent land together or not at all.

    It is an agent like any other — a name, skills, a place, no instructions of its own (the
    prompt rides on each run, R8) — except that it is marked with its automation, which keeps
    it out of every list and every door a person can name an agent at. Built here because this
    file is the one place an agent is built (FR-007f).
    """
    agent = await uow.mariuses.add(
        Marius(
            workspace_id=workspace_id,
            # Never shown: it only has to be unique beside the workspace's real agents, and an
            # id cannot collide with a name anyone typed (FR-007h).
            name=f"automation-{automation_id}" + (f"-{block_key}" if block_key else ""),
            skills=list(skills.values()),
            skill_ids=list(skills.keys()),
            adapter_type=placement.carried_by or "",
            placement_options=dict(chosen),
            owner_user_id=owner_user_id,
            access=AgentAccess.PRIVATE,
            automation_id=automation_id,
            automation_block_key=block_key,
            created_at=now,
            updated_at=now,
        )
    )
    await uow.placements.attach(agent.id, workspace_id, placement.id)
    return agent
