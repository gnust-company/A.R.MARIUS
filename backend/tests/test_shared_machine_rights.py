"""Quyền trên máy dùng chung (đặc tả 004 FR-006f, T010a).

Máy của B (Thành viên của workspace A) phục vụ cả workspace A lẫn workspace riêng của B.
Chủ workspace A chỉ được động tới **phía A** của máy ấy:

- gỡ máy khỏi A: được, và máy vẫn phục vụ workspace riêng của B;
- gỡ hẳn máy, hay chỉnh trần lượt chạy (đếm chung cho mọi workspace): 403
  `machine_owner_required`, vì hai việc ấy tác động sang workspace của B;
- B làm được cả ba.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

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


async def _served(machine_id: UUID) -> set[UUID]:
    async with get_sessionmaker()() as session:
        return set(
            (
                await session.execute(
                    select(MachineWorkspaceModel.workspace_id).where(
                        MachineWorkspaceModel.machine_id == machine_id
                    )
                )
            ).scalars()
        )


async def test_an_owner_of_a_workspace_touches_only_its_own_side_of_someone_elses_machine():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a = p["A"].personal_workspace_id
        url = f"/v1/workspaces/{ws_a}/machines/{machine_id}"

        ceiling = await c.patch(url, headers=p["A"].headers, json={"max_concurrent": 3})
        outright = await c.delete(url, headers=p["A"].headers)
        assert ceiling.status_code == 403, ceiling.text
        assert ceiling.json()["code"] == "machine_owner_required"
        assert outright.status_code == 403, outright.text
        assert outright.json()["code"] == "machine_owner_required"
        assert await _served(machine_id) == {ws_a, p["B"].personal_workspace_id}

        out = await c.delete(f"{url}/membership", headers=p["A"].headers)
        assert out.status_code == 204, out.text
        assert await _served(machine_id) == {p["B"].personal_workspace_id}


async def test_the_machine_owner_does_all_three():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        ws_a = p["A"].personal_workspace_id
        url = f"/v1/workspaces/{ws_a}/machines/{machine_id}"

        ceiling = await c.patch(url, headers=p["B"].headers, json={"max_concurrent": 3})
        assert ceiling.status_code == 200, ceiling.text
        out = await c.delete(f"{url}/membership", headers=p["B"].headers)
        assert out.status_code == 204, out.text
        # Out of A, so B removes it outright from B's own workspace.
        home = f"/v1/workspaces/{p['B'].personal_workspace_id}/machines/{machine_id}"
        gone = await c.delete(home, headers=p["B"].headers)
        assert gone.status_code == 204, gone.text
        assert await _served(machine_id) == set()


async def test_a_member_who_is_neither_is_refused_by_role_on_this_workspaces_side():
    async with _client() as c:
        p = await team(c)
        machine_id = await _b_machine(p)
        url = f"/v1/workspaces/{p['A'].personal_workspace_id}/machines/{machine_id}/membership"
        by_k = await c.delete(url, headers=p["K"].headers)
        by_c = await c.delete(url, headers=p["C"].headers)
    assert by_k.status_code == 403 and by_k.json()["code"] == "role_required", by_k.text
    assert by_c.status_code == 404, by_c.text
