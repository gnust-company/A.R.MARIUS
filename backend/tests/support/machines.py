"""Helpers for linking a machine in tests.

Unlike ``ready_workplace``, which writes the rows straight to the database for tests that
merely need *a workplace to exist*, this walks the real device flow: the machine asks, a
person approves, the machine collects its token and reports what it found. Anything that
calls a `/daemon/*` route needs it, because those routes authenticate a **token** and a
hand-written row has none.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from httpx import AsyncClient

from armarius.infrastructure.daemon.models import MachineWorkspaceModel
from armarius.infrastructure.database.engine import get_sessionmaker


@dataclass
class LinkedMachine:
    """One machine admitted to a workspace, offering one CLI."""

    token: str
    workspace_id: str
    machine_id: UUID
    workplace_id: str
    #: The person who approved it, as an Authorization header.
    headers: dict[str, str]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def link_machine(
    c: AsyncClient,
    email: str,
    *,
    hostname: str = "thinkpad",
    cli_kind: str = "claude_code",
    protocol_family: str = "one_shot",
) -> LinkedMachine:
    """Register a person, link a machine to their workspace, and report one workplace.

    Every step goes through the real routes. A hand-written machine row would prove the
    daemon doors work on rows those doors would never have produced.
    """
    registered = await c.post(
        "/auth/register",
        json={"email": email, "full_name": "Patron", "password": "password1234"},
    )
    assert registered.status_code == 201, registered.text
    person = auth(registered.json()["tokens"]["access_token"])
    workspaces = await c.get("/v1/workspaces", headers=person)
    workspace_id = workspaces.json()[0]["id"]
    return await link_machine_to(
        c,
        person,
        workspace_id,
        hostname=hostname,
        cli_kind=cli_kind,
        protocol_family=protocol_family,
    )


async def link_machine_to(
    c: AsyncClient,
    person: dict[str, str],
    workspace_id: str,
    *,
    hostname: str = "thinkpad",
    cli_kind: str = "claude_code",
    protocol_family: str = "one_shot",
    symlink_capable: bool = True,
) -> LinkedMachine:
    """Link a machine to a workspace somebody already has, and report one workplace.

    For a test that has to do something between registering and linking — which is what a
    real person does: they sign up, look around, and only later install the daemon.

    `symlink_capable=False` reports a machine that cannot link a CLI's home, so the workplace
    exists from the first report but cannot take work.
    """
    started = await c.post(
        "/daemon/link/start",
        json={"platform": "linux", "daemon_version": "0.1.0", "hostname": hostname},
    )
    code = started.json()["code"]
    # Approving is for the person (spec 004 FR-006): the machine serves every workspace they
    # own. A workspace they only belong to, they bring it into themselves (FR-006b).
    approved = await c.post(f"/v1/machines/link/{code}/approve", json={}, headers=person)
    assert approved.status_code == 200, approved.text
    polled = (await c.post("/daemon/link/poll", json={"code": code})).json()
    token, machine_id = polled["token"], UUID(polled["machine_id"])
    async with get_sessionmaker()() as session:
        serving = await session.get(MachineWorkspaceModel, (machine_id, UUID(workspace_id)))
    if serving is None:
        brought = await c.put(
            f"/v1/workspaces/{workspace_id}/machines/{machine_id}/membership", headers=person
        )
        assert brought.status_code == 200, brought.text

    synced = await c.put(
        "/daemon/workplaces",
        json={
            "workplaces": [
                {
                    "cli_kind": cli_kind,
                    "cli_version": "1.0.0",
                    "protocol_family": protocol_family,
                    "capabilities": {"resumable": True},
                }
            ],
            "symlink_capable": symlink_capable,
        },
        headers=auth(token),
    )
    assert synced.status_code == 200, synced.text

    return LinkedMachine(
        token=token,
        workspace_id=workspace_id,
        machine_id=machine_id,
        # The workplace in *this* workspace: a machine serves every workspace its owner owns.
        workplace_id=next(
            w["id"] for w in synced.json()["workplaces"] if w["workspace_id"] == workspace_id
        ),
        headers=person,
    )


async def the_host(c: AsyncClient, person: dict[str, str], workspace_id: str) -> dict:
    """The workspace's host as the directory shows it."""
    directory = await c.get(f"/v1/workspaces/{workspace_id}/mariuses", headers=person)
    assert directory.status_code == 200, directory.text
    return next(m for m in directory.json() if m["role"] == "Workspace Agent")


async def put_host_to_work(
    c: AsyncClient,
    person: dict[str, str],
    workspace_id: str,
    workplace_id: str,
    *,
    instructions: str | None = None,
    name: str | None = None,
):
    """Choose where the host works, the way its owner does (spec 003 FR-125, FR-128).

    Linking a machine no longer places the host by itself (FR-112, revised 2026-10-12), so a
    test that needs a host with somewhere to work has to make this choice, like a person.
    Returns the raw response so a test about refusals can read them.
    """
    host = await the_host(c, person, workspace_id)
    body: dict[str, object] = {"workplace_id": workplace_id}
    if instructions is not None:
        body["instructions"] = instructions
    if name is not None:
        body["name"] = name
    return await c.post(
        f"/v1/workspaces/{workspace_id}/mariuses/{host['id']}/placement",
        headers=person,
        json=body,
    )


async def serve_also(
    c: AsyncClient,
    machine: LinkedMachine,
    workspace_id: str,
    *,
    cli_kind: str = "claude_code",
    protocol_family: str = "one_shot",
) -> str:
    """Have an already-linked machine serve one more workspace; return its workplace there.

    Writes the `machine_workspaces` row directly — the doors that add one are tested on
    their own — then has the daemon report its CLIs again, which is what fans its workplaces
    out to every workspace it serves (spec 004 FR-006a).
    """
    from armarius.shared.clock import utcnow

    async with get_sessionmaker()() as session:
        # A workspace its owner made already has the owner's machines (spec 004 FR-006).
        key = (machine.machine_id, UUID(workspace_id))
        if await session.get(MachineWorkspaceModel, key) is None:
            session.add(
                MachineWorkspaceModel(
                    machine_id=machine.machine_id,
                    workspace_id=UUID(workspace_id),
                    created_at=utcnow(),
                )
            )
            await session.commit()
    synced = await c.put(
        "/daemon/workplaces",
        json={
            "workplaces": [
                {
                    "cli_kind": cli_kind,
                    "cli_version": "1.0.0",
                    "protocol_family": protocol_family,
                    "capabilities": {"resumable": True},
                }
            ],
            "symlink_capable": True,
        },
        headers=auth(machine.token),
    )
    assert synced.status_code == 200, synced.text
    there = [w["id"] for w in synced.json()["workplaces"] if w["workspace_id"] == workspace_id]
    assert len(there) == 1, synced.json()
    return there[0]


async def stop_serving(machine: LinkedMachine, workspace_id: str) -> None:
    """Drop one `machine_workspaces` row directly, as taking the machine out would."""
    from sqlalchemy import delete

    async with get_sessionmaker()() as session:
        await session.execute(
            delete(MachineWorkspaceModel).where(
                MachineWorkspaceModel.machine_id == machine.machine_id,
                MachineWorkspaceModel.workspace_id == UUID(workspace_id),
            )
        )
        await session.commit()
