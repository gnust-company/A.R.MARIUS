"""Every change to a machine is heard where it serves (spec 005 T063, Constitution IV).

The Machines screen and the runtime picker re-read on `machine.workplaces_reported`. A change
made through the Machines screen itself — taking a machine out of a workspace, removing it
outright, renaming it or setting its ceiling — has to be announced too, or a screen open in
another window keeps showing what is no longer there.

B's machine serves workspace A (where B is a member) and B's own workspace.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.daemon.models import MachineWorkspaceModel, WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.events.workspace_trace import EVENT_WORKPLACES_REPORTED
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _heard(workspace_id: UUID) -> int:
    bus = app.state.container.control_bus
    return sum(1 for e in bus.backlog(f"ws:{workspace_id}") if e.type == EVENT_WORKPLACES_REPORTED)


async def _b_machine(p: dict[str, Session]) -> UUID:
    place = await ready_workplace(
        p["A"].personal_workspace_id, machine_name="may-chung", owner_user_id=p["B"].user_id
    )
    async with get_sessionmaker()() as session:
        machine_id = (await session.get(WorkplaceModel, UUID(place))).machine_id
        session.add(
            MachineWorkspaceModel(
                machine_id=machine_id,
                workspace_id=p["B"].personal_workspace_id,
                created_at=utcnow(),
            )
        )
        await session.commit()
    return machine_id


async def test_taking_a_machine_out_is_heard_in_the_workspace_it_left():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a = p["A"].personal_workspace_id
        before = _heard(ws_a)
        out = await c.delete(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}/membership", headers=p["A"].headers
        )
        assert out.status_code == 204, out.text
        assert _heard(ws_a) == before + 1


async def test_removing_a_machine_outright_is_heard_everywhere_it_served():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a, ws_b = p["A"].personal_workspace_id, p["B"].personal_workspace_id
        before = (_heard(ws_a), _heard(ws_b))
        gone = await c.delete(
            f"/v1/workspaces/{ws_b}/machines/{machine_id}", headers=p["B"].headers
        )
        assert gone.status_code == 204, gone.text
        assert (_heard(ws_a), _heard(ws_b)) == (before[0] + 1, before[1] + 1)


async def test_a_new_ceiling_is_heard_everywhere_it_serves():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a, ws_b = p["A"].personal_workspace_id, p["B"].personal_workspace_id
        before = (_heard(ws_a), _heard(ws_b))
        tuned = await c.patch(
            f"/v1/workspaces/{ws_b}/machines/{machine_id}",
            headers=p["B"].headers,
            json={"max_concurrent": 2},
        )
        assert tuned.status_code == 200, tuned.text
        assert (_heard(ws_a), _heard(ws_b)) == (before[0] + 1, before[1] + 1)


async def test_a_refused_change_is_not_heard():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a = p["A"].personal_workspace_id
        before = _heard(ws_a)
        refused = await c.patch(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}",
            headers=p["A"].headers,
            json={"max_concurrent": 2},
        )
        assert refused.status_code == 403, refused.text
        assert _heard(ws_a) == before
