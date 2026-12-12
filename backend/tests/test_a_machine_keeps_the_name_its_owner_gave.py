"""Naming a machine (spec 005 FR-028, T062; decided by the owner 2026-12-12).

A name a person gives is **the machine's** name: one name in every workspace the machine
serves, and only **the machine's owner** may give it, for the same reason as spec 004 FR-006f.
B's machine serves workspace A (where B is a member) and B's own workspace.

- B names it: the new name shows on the Machines screen of **both** workspaces and in the
  runtime picker;
- the owner of workspace A naming B's machine: 403 `machine_owner_required`, name unchanged;
- an empty name: 400 `machine_name_empty`;
- the app linking the machine again (sending its hostname again) keeps the name B gave.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.daemon.models import MachineWorkspaceModel, WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _b_machine(p: dict[str, Session]) -> UUID:
    place = await ready_workplace(
        p["A"].personal_workspace_id, machine_name="hostname-cua-b", owner_user_id=p["B"].user_id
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


async def _name_in(c: AsyncClient, who: Session, workspace_id: UUID, machine_id: UUID) -> str:
    machines = await c.get(f"/v1/workspaces/{workspace_id}/machines", headers=who.headers)
    assert machines.status_code == 200, machines.text
    return next(m["display_name"] for m in machines.json() if m["id"] == str(machine_id))


async def test_the_machine_owner_names_it_once_for_every_workspace_it_serves():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a, ws_b = p["A"].personal_workspace_id, p["B"].personal_workspace_id

        named = await c.patch(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}",
            headers=p["B"].headers,
            json={"name": "  Máy bàn của Bình  "},
        )
        assert named.status_code == 200, named.text
        assert named.json()["display_name"] == "Máy bàn của Bình"
        assert await _name_in(c, p["A"], ws_a, machine_id) == "Máy bàn của Bình"
        assert await _name_in(c, p["B"], ws_b, machine_id) == "Máy bàn của Bình"

        # The runtime picker shows *CLI + machine name* (spec 002 FR-003): the new name.
        offered = await c.get(f"/v1/workspaces/{ws_a}/workplaces", headers=p["A"].headers)
        assert offered.status_code == 200, offered.text
        assert [w["machine_name"] for w in offered.json()] == ["Máy bàn của Bình"]

        # Naming leaves the ceiling alone, and the ceiling leaves the name alone.
        ceiling = await c.patch(
            f"/v1/workspaces/{ws_b}/machines/{machine_id}",
            headers=p["B"].headers,
            json={"max_concurrent": 2},
        )
        assert ceiling.status_code == 200, ceiling.text
        assert ceiling.json()["display_name"] == "Máy bàn của Bình"
        assert ceiling.json()["max_concurrent"] == 2


async def test_an_owner_of_a_workspace_does_not_rename_someone_elses_machine():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a = p["A"].personal_workspace_id
        renamed = await c.patch(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}",
            headers=p["A"].headers,
            json={"name": "Tên A đặt"},
        )
        by_k = await c.patch(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}",
            headers=p["K"].headers,
            json={"name": "Tên K đặt"},
        )
        by_c = await c.patch(
            f"/v1/workspaces/{ws_a}/machines/{machine_id}",
            headers=p["C"].headers,
            json={"name": "Tên C đặt"},
        )
        assert renamed.status_code == 403, renamed.text
        assert renamed.json()["code"] == "machine_owner_required"
        assert by_k.status_code == 403, by_k.text
        assert by_c.status_code == 404, by_c.text
        assert await _name_in(c, p["A"], ws_a, machine_id) == "hostname-cua-b"


async def test_an_empty_name_is_refused():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        url = f"/v1/workspaces/{p['B'].personal_workspace_id}/machines/{machine_id}"
        blank = await c.patch(url, headers=p["B"].headers, json={"name": "   "})
        nothing = await c.patch(url, headers=p["B"].headers, json={})
        assert blank.status_code == 400, blank.text
        assert blank.json()["code"] == "machine_name_empty"
        # Nothing asked, nothing changed: the machine as it is.
        assert nothing.status_code == 200, nothing.text
        assert nothing.json()["display_name"] == "hostname-cua-b"


async def test_relinking_from_the_app_keeps_the_name_its_owner_gave():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_b = p["B"].personal_workspace_id
        named = await c.patch(
            f"/v1/workspaces/{ws_b}/machines/{machine_id}",
            headers=p["B"].headers,
            json={"name": "Máy bàn của Bình"},
        )
        assert named.status_code == 200, named.text

        relinked = await c.post(
            "/v1/machines/self-link",
            headers=p["B"].headers,
            json={
                "machine_id": str(machine_id),
                "display_name": "hostname-moi",
                "platform": "linux/amd64",
            },
        )
        assert relinked.status_code == 200, relinked.text
        assert await _name_in(c, p["B"], ws_b, machine_id) == "Máy bàn của Bình"


async def test_relinking_a_machine_nobody_named_still_takes_its_reported_name():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        relinked = await c.post(
            "/v1/machines/self-link",
            headers=p["B"].headers,
            json={
                "machine_id": str(machine_id),
                "display_name": "hostname-moi",
                "platform": "linux/amd64",
            },
        )
        assert relinked.status_code == 200, relinked.text
        assert await _name_in(c, p["B"], p["B"].personal_workspace_id, machine_id) == "hostname-moi"


async def test_a_name_and_a_ceiling_in_one_request_change_together_or_not_at_all():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_b = p["B"].personal_workspace_id
        url = f"/v1/workspaces/{ws_b}/machines/{machine_id}"

        # An out-of-range ceiling refuses the whole request: the name is not changed either.
        refused = await c.patch(
            url, headers=p["B"].headers, json={"name": "Tên mới", "max_concurrent": 999}
        )
        assert refused.status_code == 400, refused.text
        assert refused.json()["code"] == "machine_ceiling_out_of_range"
        assert await _name_in(c, p["B"], ws_b, machine_id) == "hostname-cua-b"

        # So does an empty name: the ceiling is not changed either.
        blank = await c.patch(url, headers=p["B"].headers, json={"name": " ", "max_concurrent": 3})
        assert blank.status_code == 400, blank.text
        machines = (await c.get(f"/v1/workspaces/{ws_b}/machines", headers=p["B"].headers)).json()
        assert next(m for m in machines if m["id"] == str(machine_id))["max_concurrent"] == 1

        both = await c.patch(
            url, headers=p["B"].headers, json={"name": "Tên mới", "max_concurrent": 3}
        )
        assert both.status_code == 200, both.text
        assert both.json()["display_name"] == "Tên mới"
        assert both.json()["max_concurrent"] == 3
