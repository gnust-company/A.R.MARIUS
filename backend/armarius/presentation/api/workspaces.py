"""Workspace, Project and Marius (directory) endpoints."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, Response

from armarius.domain.entities.marius import AgentAccess, Marius
from armarius.domain.entities.membership import Action, WorkspaceRole
from armarius.domain.entities.placement import PlacementOption
from armarius.infrastructure.daemon.workplaces import LinkedMachine
from armarius.infrastructure.events.workspace_trace import (
    ControlBusWorkspaceTrace,
    announce_access_changed,
    announce_machine_linked,
    announce_member_changed,
    announce_membership_revoked,
    announce_workplaces_reported,
)
from armarius.presentation.api.access import caller_id, require_action, require_member
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.container import Container
from armarius.presentation.deps import ContainerDep
from armarius.presentation.schemas import (
    AgentAccessIn,
    AgentChatOut,
    AgentChatSendIn,
    AgentRuntimeOut,
    CreateWorkspaceIn,
    ImportSkillIn,
    InstallSkillsIn,
    InstallSkillsOut,
    MachineOut,
    MachineWorkplaceOut,
    ManualSkillIn,
    MariusCreatedOut,
    MariusOut,
    PlaceHostIn,
    PlacementOptionOut,
    RegisterMariusIn,
    ResidentAgentOut,
    RunOut,
    SkillOut,
    UpdateMachineIn,
    UpdateMariusIn,
    UpdateSkillIn,
    UpdateWorkspaceIn,
    WorkplaceChoiceOut,
    WorkspaceOut,
)
from armarius.shared.errors import BadRequest, CodedError, Conflict, Forbidden, NotFound

router = APIRouter(prefix="/v1", tags=["workspaces"])


@router.post("/workspaces", response_model=WorkspaceOut, status_code=201)
async def create_workspace(
    body: CreateWorkspaceIn, container: ContainerDep, user: CurrentUser
) -> WorkspaceOut:
    ws = await container.workspaces.create_workspace(body.name, owner_user_id=str(user.id))
    out = WorkspaceOut.model_validate(ws)
    out.my_role = str(WorkspaceRole.OWNER)
    out.owner_names = [user.full_name] if user.full_name else []
    return out


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def list_workspaces(container: ContainerDep, user: CurrentUser) -> list[WorkspaceOut]:
    """Every workspace the caller is a member of, with their role (spec 005 FR-001, R11)."""
    items = await container.workspaces.list_for_member(user.id)
    result: list[WorkspaceOut] = []
    for item in items:
        out = WorkspaceOut.model_validate(item.workspace)
        out.my_role = str(item.my_role)
        out.owner_names = list(item.owner_names)
        result.append(out)
    return result


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceOut)
async def rename_workspace(
    workspace_id: UUID,
    body: UpdateWorkspaceIn,
    container: ContainerDep,
    user: CurrentUser,
) -> WorkspaceOut:
    role = await require_action(container, user, workspace_id, Action.MANAGE_WORKSPACE)
    ws = await container.workspaces.rename_workspace(workspace_id, body.name)
    await announce_member_changed(container.control_bus, workspace_id)
    out = WorkspaceOut.model_validate(ws)
    out.my_role = str(role)
    return out


@router.delete("/workspaces/{workspace_id}", status_code=204)
async def delete_workspace(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> None:
    """Only an owner deletes a workspace (FR-010). Everyone else in it loses it at once: their
    streams close and their screens go back to the workspace list (spec 005 Edge Cases)."""
    await require_action(container, user, workspace_id, Action.DELETE_WORKSPACE)
    others = await container.workspaces.delete_workspace(workspace_id, user_id=user.id)
    await announce_membership_revoked(container.control_bus, workspace_id, others)


# Project + roster + grant routes live in `presentation/api/projects.py`
# (the roster-driven ProjectService surface, API_CONTRACT §3).


async def _require_owned_workspace(
    container, user, workspace_id: UUID, *, at_least: WorkspaceRole = WorkspaceRole.MEMBER
):
    """The workspace, if the caller is a member with at least `at_least` (spec 005 R2).

    The name is older than membership; every door here now lets any member through unless it
    asks for more.
    """
    await require_member(container, user, workspace_id, at_least=at_least)
    ws = await container.workspaces.get_workspace(workspace_id)
    if ws is None:
        raise NotFound("workspace_not_found")
    return ws


@router.get("/workspaces/{workspace_id}/machines", response_model=list[MachineOut])
async def list_machines(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[MachineOut]:
    """Every machine the patron has linked, and what is running where (FR-003, FR-033).

    Unlike the workplace picker beside it, this lists **everything** — including the
    workplaces that cannot take work. That is the point of the screen: a CLI that was
    uninstalled does not vanish from here, it turns red and keeps the agents attached to
    it, because those agents are attached for life (FR-007) and *who is stranded on this*
    is the question the person is actually asking.

    Owner-scoped through the same check every other workspace door uses, so somebody
    else's workspace reads exactly like one that does not exist (Constitution I).

    An empty list is a real answer: nobody has linked a machine yet.
    """
    await _require_owned_workspace(container, user, workspace_id)
    machines = await container.daemon_workplaces.list_machines(workspace_id)
    return [_machine_out(machine) for machine in machines]


@router.patch(
    "/workspaces/{workspace_id}/machines/{machine_id}", response_model=MachineOut
)
async def update_machine(
    workspace_id: UUID,
    machine_id: UUID,
    body: UpdateMachineIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MachineOut:
    """Set how many runs this machine may hold at once (FR-008), or name it (spec 005 FR-028).

    The ceiling is the server's word, and the daemon's report of free slots is advice; the
    claim takes the smaller of the two (FR-008d). So this is the only number in that pair a
    person can move, and until this door existed it was a column with a default nobody could
    change — which made *the ceiling is adjustable* true of the schema and false of the
    product.

    **It takes effect on the next ask for work, not on the runs already out.** Lowering it
    does not recall anything: the number is read when a machine asks, and work past that
    point is being executed on a machine that was told to have it.

    A machine in a workspace that is not the caller's reads exactly like one that does not
    exist (Constitution I).
    """
    await _may_manage_whole_machine(container, user, workspace_id, machine_id)
    # One write for both fields, each checked before anything changes (spec 005 T062). With
    # neither, nothing changes: checked after the caller, so a stranger still meets the same
    # *not found* as at every other door (Constitution I).
    updated = await container.daemon_workplaces.update(
        workspace_id, machine_id, name=body.name, ceiling=body.max_concurrent
    )
    if updated is None:
        raise NotFound("machine_not_found")
    machine, changed_in = updated
    # The machine's name and ceiling are one for every workspace it serves: each hears that
    # they changed, so a Machines screen or runtime picker open there reads them again (T063).
    await _announce_machine_changed(container, changed_in)
    return _machine_out(machine)


async def _may_manage_machine(
    container: Container, user: object, workspace_id: UUID, machine_id: UUID
) -> None:
    """What touches only *this workspace's* side of a machine: its owner, or an owner of the
    workspace (spec 005 FR-028, spec 004 FR-006f). Anyone else in the workspace is refused
    with the role that would do."""
    role = await require_member(container, user, workspace_id)
    owner = await container.daemon_workplaces.owner_of(workspace_id, machine_id)
    if owner is False:
        raise NotFound("machine_not_found")
    if role is WorkspaceRole.OWNER or owner == caller_id(user):
        return
    raise Forbidden("role_required", at_least=str(WorkspaceRole.OWNER))


async def _may_manage_whole_machine(
    container: Container, user: object, workspace_id: UUID, machine_id: UUID
) -> None:
    """What reaches past this workspace — removing the machine outright, or its ceiling,
    which counts across every workspace it serves: its owner only (spec 004 FR-006f).

    Not a role question, so nobody is told a role would do: an owner of this workspace
    deciding for the other workspaces the machine serves is exactly what this refuses."""
    await require_member(container, user, workspace_id)
    owner = await container.daemon_workplaces.owner_of(workspace_id, machine_id)
    if owner is False:
        raise NotFound("machine_not_found")
    if owner != caller_id(user):
        raise Forbidden("machine_owner_required")


async def _announce_machine_changed(container: Container, workspace_ids: Sequence[UUID]) -> None:
    """Tell each workspace that a machine there changed (spec 005 T063, Constitution IV).

    The same signal a daemon's own report sends: a Machines screen or runtime picker open there
    reads again. A signal, never the state: nothing about the machine rides along.
    """
    trace = ControlBusWorkspaceTrace(container.control_bus)
    for workspace_id in workspace_ids:
        await announce_workplaces_reported(trace, workspace_id)


def _machine_out(machine: LinkedMachine) -> MachineOut:
    """One machine, shaped for the screen. One assembly, so two doors cannot disagree."""
    return MachineOut(
        id=machine.id,
        display_name=machine.display_name,
        platform=machine.platform,
        daemon_version=machine.daemon_version,
        last_heartbeat_at=machine.last_heartbeat_at,
        reachable=machine.reachable,
        linked_by=machine.linked_by,
        max_concurrent=machine.max_concurrent,
        update_problem=machine.update_problem,
        owner_user_id=str(machine.owner_user_id) if machine.owner_user_id else None,
        owner_name=machine.owner_name,
        workplaces=[
            MachineWorkplaceOut(
                id=place.id,
                cli_kind=place.cli_kind,
                cli_version=place.cli_version,
                ready=place.ready,
                not_ready_reason=place.not_ready_reason,
                agents=[
                    ResidentAgentOut(id=agent.id, name=agent.name)
                    for agent in place.agents
                ],
            )
            for place in machine.workplaces
        ],
    )



@router.delete("/workspaces/{workspace_id}/machines/{machine_id}", status_code=204)
async def remove_machine(
    workspace_id: UUID,
    machine_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
) -> Response:
    """Remove a machine outright, and take its credential with it (FR-001d).

    Out of **every** workspace it serves, so its owner's alone (spec 004 FR-006f); taking it
    out of just this workspace is `DELETE …/membership`.

    *Người chủ hỏi 2026-09-07: "tại sao thêm máy lại không xóa được máy?"* — và there was no
    door at all: linking existed, reading and adjusting existed, removing did not. That is not
    an untidiness. Every linked machine holds a live token, so a machine retired, sold or lost
    kept working papers for as long as its row stood, and nobody could take them back.

    What it takes with it is spelled out in ``cleanup.forget_machine``. Agents that lived here
    are **not** deleted — they become unplaced, which is a state with a defined meaning and a
    way back (FR-006c).

    A machine in a workspace that is not the caller's reads exactly like one that does not
    exist (Constitution I).
    """
    await _may_manage_whole_machine(container, user, workspace_id, machine_id)
    removed = await container.daemon_workplaces.remove(workspace_id, machine_id)
    if removed is None:
        raise NotFound("machine_not_found")
    unplaced, served = removed
    # Gone from every workspace it served: each hears it, so a screen open there drops it (T063).
    await _announce_machine_changed(container, served)
    # Losing a place is a change of place too: without this, an agent that answered a moment
    # ago is believed online for another ninety seconds on a machine that no longer exists
    # (FR-006e).
    await container.liveness.placement_changed(unplaced)
    return Response(status_code=204)


@router.put("/workspaces/{workspace_id}/machines/{machine_id}/membership")
async def bring_machine_into_workspace(
    workspace_id: UUID,
    machine_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
) -> dict[str, str]:
    """Its owner brings one of their machines into a workspace they belong to (spec 004 FR-006b).

    Its owner only: the screen warns them first that agents placed here run under their own
    account. Anyone else — an owner of this workspace included — and a machine that is not
    the caller's read exactly like one that does not exist (Constitution I).
    """
    await require_member(container, user, workspace_id)
    if not await container.daemon_workplaces.join_workspace(
        workspace_id, machine_id, caller_id(user)
    ):
        raise NotFound("machine_not_found")
    await announce_machine_linked(ControlBusWorkspaceTrace(container.control_bus), workspace_id)
    return {"status": "serving"}


@router.delete(
    "/workspaces/{workspace_id}/machines/{machine_id}/membership", status_code=204
)
async def take_machine_out_of_workspace(
    workspace_id: UUID,
    machine_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
) -> Response:
    """Take a machine out of this workspace and leave it serving the others (spec 004 FR-006e).

    Its owner may, and so may an owner of this workspace (FR-006f): what goes is this
    workspace's side only — its workplaces here, and the agents placed on them become
    unplaced. The machine keeps its token and its other workspaces. Removing it outright is
    the other door, and its owner's alone.
    """
    await _may_manage_machine(container, user, workspace_id, machine_id)
    unplaced = await container.daemon_workplaces.leave_workspace(workspace_id, machine_id)
    if unplaced is None:
        raise NotFound("machine_not_found")
    # The workspace it left hears it; the others hear the daemon's own resync (T063).
    await _announce_machine_changed(container, [workspace_id])
    await container.liveness.placement_changed(unplaced)
    return Response(status_code=204)


@router.get(
    "/workspaces/{workspace_id}/workplaces",
    response_model=list[WorkplaceChoiceOut],
)
async def list_workplaces(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[WorkplaceChoiceOut]:
    """The workplaces a new agent may be put on, in this workspace only (FR-007f).

    Owner-scoped through the same check every other workspace door uses, so a workspace
    that is not the caller's reads exactly like one that does not exist (Constitution I).

    An empty list is a real answer, not an error: it means this person has linked no machine
    yet, or every machine they linked has nothing runnable on it. The screen says so and
    points at linking a machine — refusing here would only turn a thing they can fix into an
    error they cannot read.
    """
    await _require_owned_workspace(container, user, workspace_id)
    # Only the places this person may use (spec 005 FR-025, FR-027).
    offered = await container.daemon_workplaces.list_ready(workspace_id, for_user_id=user.id)
    return [
        WorkplaceChoiceOut(
            id=one.id,
            cli_kind=one.cli_kind,
            machine_name=one.machine_name,
            options=[_option_out(option) for option in one.options],
            machine_owner_name=one.machine_owner_name,
            on_someone_elses_machine=one.on_someone_elses_machine,
        )
        for one in offered
    ]


def _option_out(option: PlacementOption) -> PlacementOptionOut:
    """One offered setting, shaped for the screen. One assembly for both doors that list them."""
    return PlacementOptionOut(
        key=option.key,
        values=list(option.values),
        source=str(option.source.value),
        labels=dict(option.labels),
        narrows={
            value: {other: list(allowed) for other, allowed in rule.items()}
            for value, rule in option.narrows.items()
        },
    )


async def _as_shown(
    container: Container, mariuses: Sequence[Marius], viewer: str | None
) -> list[MariusOut]:
    """Render agents for the screen: why each has nowhere to work (FR-006c), and where it
    works when it does (FR-007o).

    Every route that hands an agent to a person goes through here, rather than only the
    one the roster happens to load from today. The screen keeps agents in a single store
    and writes back whatever the last call returned, so a route that skipped this would
    quietly blank both out the next time somebody renamed an agent.
    """
    ids = [m.id for m in mariuses]
    reasons = await container.mariuses.offline_reasons(ids)
    where = await container.daemon_workplaces.where_agents_work(ids)
    busy = await container.mariuses.mid_run(ids)
    open_to_viewer, granted = await container.mariuses.access_view(viewer, mariuses)
    return [
        MariusOut.model_validate(m).model_copy(
            update={
                "running": m.id in busy,
                "can_run": m.id in open_to_viewer,
                "suspended": m.suspended_at is not None,
                "granted_user_ids": sorted(granted.get(m.id, set())),
                "offline_reason": reasons.get(m.id),
                "runtime": (
                    AgentRuntimeOut(
                        cli_kind=where[m.id].cli_kind, machine_name=where[m.id].machine_name
                    )
                    if m.id in where
                    else None
                ),
            }
        )
        for m in mariuses
    ]


# Built-in skills are attached by the system to every agent on every run (`builtins_for`), so
# a person has nothing to decide about them and no screen shows them (spec 003 FR-123). These
# two are the whole of that rule on the people's side of the API: what is listed, and what an
# agent's own list is allowed to hold. The agent's side is untouched — a run still gets every
# built-in, whatever an agent's list says.
BUILTIN = "builtin"


async def _without_builtins(
    container: Container,
    workspace_id: UUID,
    skill_ids: list[str] | None,
    names: list[str] | None,
) -> tuple[list[str] | None, list[str] | None]:
    """An agent's chosen skills with the built-ins taken out.

    Dropped rather than refused. A client from before the built-ins were hidden may still send
    one, and it is not wrong to — only redundant: the skill reaches every run regardless. A
    refusal would make a person pay for something they can no longer even see.

    Only ids decide what goes. When one does, the names are **rebuilt from the ids that are
    left**, the way `SkillService._forget_everywhere` rebuilds them after a deletion, rather
    than filtered by matching titles: a person's own skill may carry the very name a built-in
    has, and filtering by name would strip its name while keeping its id — two lists that no
    longer agree about what the agent has. When no id goes, both lists stay as they were sent.
    """
    if not skill_ids:
        return skill_ids, names
    builtins = {str(one.id) for one in await container.skills.builtins_for(workspace_id)}
    kept = [i for i in skill_ids if i not in builtins]
    if len(kept) == len(skill_ids):
        return skill_ids, names
    if names is None:
        return kept, None
    shown = {str(one.id): one.name for one in await container.skills.resolve(kept)}
    return kept, [shown[i] for i in kept if i in shown]


@router.post(
    "/workspaces/{workspace_id}/mariuses",
    response_model=MariusCreatedOut,
    status_code=201,
)
async def create_marius(
    workspace_id: UUID,
    body: RegisterMariusIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MariusCreatedOut:
    """Add an agent to the workspace (FR-007g).

    A name, what it is told to be, what it can do, and where it works. Nothing is dialled
    out to and nothing is pushed down: the machine the agent runs on comes and asks for
    work, so there is no setup step for this route to perform (FR-040a)."""
    await _require_owned_workspace(container, user, workspace_id)
    skill_ids, skills = await _without_builtins(
        container, workspace_id, body.skill_ids, body.skills
    )
    marius = await container.agents.create(
        workspace_id,
        body.name,
        # The workplace the person picked becomes, one layer down, a *placement*: the
        # business layer is not allowed to know that where an agent works is a CLI on a
        # machine (Constitution III). This line is where that translation happens, and it
        # is the only place it happens.
        placement_id=body.workplace_id,
        instructions=body.instructions,
        description=body.description,
        skills=skills,
        skill_ids=skill_ids,
        # Renamed on the way in: the caller says *runtime*, the business layer says what it
        # is allowed to know about — the place this agent works (Điều III).
        placement_options=body.runtime_options,
        owner_user_id=str(user.id),
    )
    if body.is_workspace_agent:
        # Seat the newcomer as host right away (#32) — an existing host is demoted to
        # a plain agent.
        await container.workspace_agent.designate(workspace_id, marius.id)
        marius = await container.mariuses.get(marius.id) or marius
    # Adding an agent is a connection step only (#43): it names no project and must
    # not conjure one. The patron commissions the first project explicitly (#49).
    await container.control_bus.publish(
        f"ws:{workspace_id}",
        "marius.status_changed",
        # *Created*, not *approved*. There was an approval step once and this said so; the
        # step went away, every agent has been live from its first second since, and the
        # word outlived the thing it described. Its pair on the other door is `deleted`,
        # and between them they are the whole of what this event has ever meant.
        {"marius_id": str(marius.id), "status": "created"},
    )
    rendered = (await _as_shown(container, [marius], str(user.id)))[0]
    return MariusCreatedOut.model_validate(rendered.model_dump())


@router.get("/workspaces/{workspace_id}/mariuses", response_model=list[MariusOut])
async def list_directory(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[MariusOut]:
    await _require_owned_workspace(container, user, workspace_id)
    items = await container.mariuses.list_directory(workspace_id)
    return await _as_shown(container, items, str(user.id))


@router.get(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/runs",
    response_model=list[RunOut],
)
async def list_marius_runs(
    workspace_id: UUID, marius_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[RunOut]:
    """The agent's run history — the system↔agent interaction log the detail view tracks.

    Each run is one system-initiated dispatch to the agent (assignment, mention, commission,
    …) with its outcome; the durable per-run trace is fetched separately via `/v1/runs/{id}/
    events`. Owner-scoped: the workspace must be the caller's and the agent must live in it,
    so a cross-workspace id 404s rather than leaking another tenant's runs.
    """
    await _require_owned_workspace(container, user, workspace_id)
    marius = await container.mariuses.get(marius_id)
    if marius is None or marius.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    runs = await container.runs.list_by_marius(marius_id)
    return [RunOut.model_validate(r) for r in runs]


# ---------------------------------------------------------------------- labels
@router.patch(
    "/workspaces/{workspace_id}/mariuses/{marius_id}",
    response_model=MariusOut,
)
async def update_marius(
    workspace_id: UUID,
    marius_id: UUID,
    body: UpdateMariusIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MariusOut:
    role = await require_member(container, user, workspace_id)
    existing = await container.mariuses.get(marius_id)
    if existing is None or existing.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    # Its owner, or a workspace owner (spec 005 FR-022).
    await container.mariuses.may_edit(marius_id, str(user.id), role)
    skill_ids, skills = await _without_builtins(
        container, workspace_id, body.skill_ids, body.skills
    )
    marius = await container.mariuses.update(
        marius_id,
        name=body.name,
        instructions=body.instructions,
        description=body.description,
        skills=skills,
        skill_ids=skill_ids,
        adapter_type=body.adapter_type,
        adapter_config=body.adapter_config,
        # Renamed on the way in, the same as on the create route: the caller says *runtime*,
        # the business layer says what it is allowed to know about — the place this agent
        # works (Điều III).
        placement_options=body.runtime_options,
    )
    return (await _as_shown(container, [marius], str(user.id)))[0]


@router.patch(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/access",
    response_model=MariusOut,
)
async def set_agent_access(
    workspace_id: UUID,
    marius_id: UUID,
    body: AgentAccessIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MariusOut:
    """Who may run this agent (spec 005 FR-021, FR-022). The agent's owner only — a workspace
    owner gets 403 too. Everybody in the workspace hears `marius.access_changed`, so each
    person's pickers re-read what they may run."""
    await require_member(container, user, workspace_id)
    existing = await container.mariuses.get(marius_id)
    if existing is None or existing.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    try:
        access = AgentAccess(body.access)
    except ValueError as exc:
        raise BadRequest("unknown_agent_access", access=body.access) from exc
    marius = await container.mariuses.set_access(
        marius_id,
        by_user_id=str(user.id),
        access=access,
        user_ids=[str(u) for u in body.user_ids],
    )
    await announce_access_changed(container.control_bus, workspace_id, marius_id)
    return (await _as_shown(container, [marius], str(user.id)))[0]


@router.post(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/take-over",
    response_model=MariusOut,
)
async def take_over_agent(
    workspace_id: UUID, marius_id: UUID, container: ContainerDep, user: CurrentUser
) -> MariusOut:
    """An owner takes over an agent whose owner left (spec 005 FR-016, FR-010): it runs again,
    under the caller, keeping everything it was. Letters about it are addressed again, and the
    workspace hears `marius.access_changed`."""
    await require_action(container, user, workspace_id, Action.TAKE_OVER_AGENTS)
    existing = await container.mariuses.get(marius_id)
    if existing is None or existing.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    marius = await container.mariuses.take_over(marius_id, by_user_id=str(user.id))
    # Measured now rather than at the next tick of a long backoff: it may work again at once.
    await container.liveness.placement_changed([marius_id])
    for project, _, _ in await container.projects.list_with_seat_counts(workspace_id):
        await container.inbox.regroup_project(project.id)
    await announce_access_changed(container.control_bus, workspace_id, marius_id)
    marius = await container.mariuses.get(marius_id) or marius
    return (await _as_shown(container, [marius], str(user.id)))[0]


@router.get(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/options",
    response_model=list[PlacementOptionOut],
)
async def list_agent_options(
    workspace_id: UUID,
    marius_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
) -> list[PlacementOptionOut]:
    """What may be changed about how this agent runs (FR-007k).

    Deliberately not read off `/workplaces`. That list exists for choosing where to *put* a
    new agent: it holds only the places still taking work, and it never says which place an
    existing agent sits at. Built on it, this screen would show *nothing to choose* for an
    agent whose CLI somebody uninstalled — when what that tool takes is perfectly well known
    and will matter again the moment it is put back.

    An empty list is an ordinary answer: this agent's place offers nothing to pick, and it
    runs on whatever its tool defaults to.
    """
    await _require_owned_workspace(container, user, workspace_id)
    existing = await container.mariuses.get(marius_id)
    if existing is None or existing.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    return [
        _option_out(option) for option in await container.mariuses.options_offered(marius_id)
    ]


@router.post(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/designate",
    response_model=MariusOut,
)
async def designate_workspace_agent(
    workspace_id: UUID, marius_id: UUID, container: ContainerDep, user: CurrentUser
) -> MariusOut:
    """Hand the Workspace Agent seat to this Marius (#32). A sitting host is demoted
    to a plain agent — kept, not revoked. Idempotent for the current host."""
    await _require_owned_workspace(container, user, workspace_id)
    marius = await container.workspace_agent.designate(workspace_id, marius_id)
    await container.control_bus.publish(
        f"ws:{workspace_id}",
        "workspace_agent.designated",
        {"marius_id": str(marius_id)},
    )
    return (await _as_shown(container, [marius], str(user.id)))[0]


@router.post(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/placement",
    response_model=MariusOut,
)
async def place_host(
    workspace_id: UUID,
    marius_id: UUID,
    body: PlaceHostIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MariusOut:
    """Put the workspace's host on the runtime its owner chose (spec 003 FR-125–FR-128).

    The host is the one agent made with nowhere to work, and nothing places it but this.
    Any other agent is refused (`placement_is_fixed`): its runtime was chosen when it was made
    and FR-007 keeps it there.

    A host that already works somewhere is refused with `agent_already_placed`, and the
    refusal says *where*: a second window finishing the last step a moment after the first
    can then tell its person what was chosen, instead of only that something was (FR-127).
    Read off the placement here, because the layer that refused is not allowed to know a place
    is a CLI on a machine (Constitution III).
    """
    await _require_owned_workspace(container, user, workspace_id)
    try:
        marius = await container.workspace_agent.place_host(
            workspace_id,
            marius_id,
            # A workplace the person picked becomes a *placement* one layer down — the same
            # translation `create_marius` makes, for the same reason (Constitution III).
            body.workplace_id,
            instructions=body.instructions,
            name=body.name,
            by_user_id=str(user.id),
        )
    except Conflict as refused:
        if refused.code != "agent_already_placed":
            raise
        where = (await container.daemon_workplaces.where_agents_work([marius_id])).get(marius_id)
        if where is None:
            raise
        raise Conflict(
            "agent_already_placed", cli_kind=where.cli_kind, machine_name=where.machine_name
        ) from refused
    return (await _as_shown(container, [marius], str(user.id)))[0]


@router.post(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/install-skills",
    response_model=InstallSkillsOut,
)
async def install_skills(
    workspace_id: UUID,
    marius_id: UUID,
    body: InstallSkillsIn,
    container: ContainerDep,
    user: CurrentUser,
) -> InstallSkillsOut:
    """Link additional skills to an agent (issue #74, FR-011c).

    The skill_ids are merged into the agent's existing links (de-duped, order preserved).
    Nothing is pushed: a skill travels down with the work it is needed for, inside the claim
    packet the daemon fetches (FR-011b). Linking one is therefore the whole of the act — the
    agent installs it on its next run and confirms out of band via
    ``POST /agent/skills/{slug}/installed``.
    """
    role = await require_member(container, user, workspace_id)
    marius = await container.mariuses.get(marius_id)
    if marius is None or marius.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    await container.mariuses.may_edit(marius_id, str(user.id), role)

    # Merge requested skill_ids into the existing links (de-dup, preserve order). Built-ins
    # come out of both halves: they are on every run already, and an agent's own list holds
    # only what a person chose (spec 003 FR-123).
    requested, _ = await _without_builtins(container, workspace_id, list(body.skill_ids), None)
    existing, _ = await _without_builtins(container, workspace_id, list(marius.skill_ids), None)
    merged = list(dict.fromkeys([*(existing or []), *(requested or [])]))

    # Resolve merged → display NAMES (Marius.skills mirrors skill_ids so pills show), and the
    # REQUESTED subset → the skills to (re)push. Pushing EVERY requested skill — not only the
    # newly-linked ones — lets an already-linked skill whose content changed be reinstalled on
    # the agent; the old "newly-added only" behaviour meant a fixed skill never reached it (#74).
    resolved = list(await container.skills.resolve(merged))
    by_id = {str(sk.id): sk for sk in resolved}
    requested_skills = [by_id[i] for i in requested or [] if i in by_id]
    merged_names = [sk.name for sk in resolved]
    pushed_slugs = [sk.slug for sk in requested_skills]

    marius = await container.mariuses.update(
        marius_id, skill_ids=merged, skills=merged_names
    )

    # No install state is written here any more, because there is no install to be in a state
    # about. A skill granted to an agent is written onto the machine that runs it, as part of
    # the work packet, every run (FR-011b) — so *granted* and *present on disk* stopped being
    # two facts that could disagree, and the loop that used to reconcile them had nothing left
    # to reconcile (FR-011c).

    await container.control_bus.publish(
        f"ws:{workspace_id}",
        "marius.skills_updated",
        {"marius_id": str(marius_id), "installed": pushed_slugs},
    )
    return InstallSkillsOut(
        marius_id=marius.id,
        skill_ids=merged,
        installed=pushed_slugs,
    )


@router.delete(
    "/workspaces/{workspace_id}/mariuses/{marius_id}", status_code=204
)
async def delete_marius(
    workspace_id: UUID, marius_id: UUID, container: ContainerDep, user: CurrentUser
) -> None:
    """Remove an agent from the directory. The Workspace Agent can be removed too —
    doing so just vacates its host seat (#50)."""
    role = await require_member(container, user, workspace_id)
    marius = await container.mariuses.get(marius_id)
    if marius is None or marius.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    await container.mariuses.may_edit(marius_id, str(user.id), role)
    await container.mariuses.delete(marius_id)
    await container.control_bus.publish(
        f"ws:{workspace_id}",
        "marius.status_changed",
        {"marius_id": str(marius_id), "status": "deleted"},
    )


# ------------------------------------------------------------- direct chat
async def _owned_agent(container: Container, user, workspace_id: UUID, marius_id: UUID) -> None:  # noqa: ANN001
    """The agent is the caller's, or it is not there at all (Constitution I)."""
    await _require_owned_workspace(container, user, workspace_id)
    marius = await container.mariuses.get(marius_id)
    if marius is None or marius.workspace_id != workspace_id:
        raise NotFound("agent_not_found")


def _chat_out(marius_id: UUID, view) -> AgentChatOut:  # noqa: ANN001 - AgentChatView
    return AgentChatOut(
        marius_id=marius_id,
        agent_online=view.agent_online,
        state=str(view.state),
        transcript=list(view.transcript),
    )


@router.get(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/chat", response_model=AgentChatOut
)
async def get_agent_chat(
    workspace_id: UUID, marius_id: UUID, container: ContainerDep, user: CurrentUser
) -> AgentChatOut:
    """The patron's direct conversation with this agent (FR-007p). Reading it creates
    nothing: an agent nobody has written to has an empty transcript, not a row."""
    await _owned_agent(container, user, workspace_id, marius_id)
    await container.agent_chat.require_runnable(marius_id, str(user.id))
    return _chat_out(marius_id, await container.agent_chat.view(marius_id))


@router.post(
    "/workspaces/{workspace_id}/mariuses/{marius_id}/chat/messages",
    response_model=AgentChatOut,
)
async def send_agent_chat(
    workspace_id: UUID,
    marius_id: UUID,
    body: AgentChatSendIn,
    container: ContainerDep,
    user: CurrentUser,
) -> AgentChatOut:
    """Write to the agent. Returns at once with the conversation *thinking*; the reply
    streams on ``.../chat/stream`` and lands in the transcript when the turn ends. 409 when
    the agent cannot be reached or is still answering."""
    await _owned_agent(container, user, workspace_id, marius_id)
    await container.agent_chat.require_runnable(marius_id, str(user.id))
    return _chat_out(
        marius_id,
        await container.agent_chat.send(marius_id, body.message, user_id=str(user.id)),
    )


# ---------------------------------------------------------------------- skills
@router.get("/workspaces/{workspace_id}/skills", response_model=list[SkillOut])
async def list_skills(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[SkillOut]:
    await _require_owned_workspace(container, user, workspace_id)
    items = await container.skills.list_skills(workspace_id)
    return [SkillOut.model_validate(s) for s in items if s.source != BUILTIN]


@router.get(
    "/workspaces/{workspace_id}/skills/{skill_id}", response_model=SkillOut
)
async def get_skill(
    workspace_id: UUID, skill_id: UUID, container: ContainerDep, user: CurrentUser
) -> SkillOut:
    await _require_owned_workspace(container, user, workspace_id)
    skill = await container.skills.get_skill(skill_id)
    # A built-in reads as absent here like anywhere a person looks (FR-123): there is no list
    # that names one, so there is no honest way to have arrived at its id.
    if skill is None or skill.workspace_id != workspace_id or skill.source == BUILTIN:
        raise NotFound("skill_not_found")
    return SkillOut.model_validate(skill)


@router.post(
    "/workspaces/{workspace_id}/skills/manual",
    response_model=SkillOut,
    status_code=201,
)
async def create_manual_skill(
    workspace_id: UUID, body: ManualSkillIn, container: ContainerDep, user: CurrentUser
) -> SkillOut:
    await _require_owned_workspace(container, user, workspace_id)
    skill = await container.skills.create_manual(
        workspace_id=workspace_id, name=body.name, description=body.description
    )
    return SkillOut.model_validate(skill)


@router.post(
    "/workspaces/{workspace_id}/skills/import",
    response_model=SkillOut,
    status_code=201,
)
async def import_skill(
    workspace_id: UUID, body: ImportSkillIn, container: ContainerDep, user: CurrentUser
) -> SkillOut:
    await _require_owned_workspace(container, user, workspace_id)
    try:
        skill = await container.skills.import_from_url(
            workspace_id=workspace_id, url=body.source_url
        )
    except CodedError as e:
        # The import failed on what the URL pointed at, so the answer is 404 — but the
        # reason travels with its code, not flattened into a sentence.
        raise NotFound(e.code, **e.params) from e
    return SkillOut.model_validate(skill)


@router.put(
    "/workspaces/{workspace_id}/skills/{skill_id}", response_model=SkillOut
)
async def update_skill(
    workspace_id: UUID,
    skill_id: UUID,
    body: UpdateSkillIn,
    container: ContainerDep,
    user: CurrentUser,
) -> SkillOut:
    await _require_owned_workspace(container, user, workspace_id)
    existing = await container.skills.get_skill(skill_id)
    # Built-ins read as absent, as in `get_skill` (FR-123).
    if existing is None or existing.workspace_id != workspace_id or existing.source == BUILTIN:
        raise NotFound("skill_not_found")
    skill = await container.skills.update_files(skill_id, body.files)
    return SkillOut.model_validate(skill)


@router.delete(
    "/workspaces/{workspace_id}/skills/{skill_id}", status_code=204
)
async def delete_skill(
    workspace_id: UUID, skill_id: UUID, container: ContainerDep, user: CurrentUser
) -> None:
    """Delete a workspace skill (built-in skills are protected)."""
    await _require_owned_workspace(container, user, workspace_id)
    skill = await container.skills.get_skill(skill_id)
    # Built-ins read as absent, as in `get_skill` (FR-123).
    if skill is None or skill.workspace_id != workspace_id or skill.source == BUILTIN:
        raise NotFound("skill_not_found")
    await container.skills.delete_skill(skill_id)
