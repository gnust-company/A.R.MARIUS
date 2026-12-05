"""Đổi vai, gỡ người, rời đi, và workspace luôn còn một owner (đặc tả 005 T018, FR-010…FR-012).

Coordinator chỉ di chuyển người giữa hai vai coordinator và member. Mọi thứ dính tới vai owner
là việc của owner. Owner cuối cùng không hạ vai, không rời, không bị gỡ được.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.membership import Membership, WorkspaceRole
from armarius.domain.entities.workspace import Workspace
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _role(c, ws, session, user_id, role):  # noqa: ANN001, ANN202
    return c.patch(
        f"/v1/workspaces/{ws}/members/{user_id}", headers=session.headers, json={"role": role}
    )


async def _roles(c, ws, session) -> dict[str, str]:  # noqa: ANN001
    r = await c.get(f"/v1/workspaces/{ws}/members", headers=session.headers)
    return {m["email"]: m["role"] for m in r.json()}


async def test_a_coordinator_moves_people_between_coordinator_and_member_only():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        r = await _role(c, ws, p["K"], p["B"].user_id, "coordinator")
        assert r.status_code == 200 and r.json()["role"] == "coordinator"
        r = await _role(c, ws, p["K"], p["B"].user_id, "member")
        assert r.status_code == 200

        r = await _role(c, ws, p["K"], p["B"].user_id, "owner")
        assert r.status_code == 403 and r.json()["params"] == {"at_least": "owner"}
        r = await _role(c, ws, p["K"], p["A"].user_id, "member")
        assert r.status_code == 403 and r.json()["code"] == "role_required"
        r = await c.delete(f"/v1/workspaces/{ws}/members/{p['A'].user_id}", headers=p["K"].headers)
        assert r.status_code == 403


async def test_a_member_changes_nobody_and_an_outsider_learns_nothing():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        r = await _role(c, ws, p["B"], p["K"].user_id, "member")
        assert r.status_code == 403 and r.json()["params"] == {"at_least": "coordinator"}
        r = await _role(c, ws, p["C"], p["B"].user_id, "coordinator")
        assert r.status_code == 404 and r.json()["code"] == "workspace_not_found"


async def test_an_owner_promotes_and_the_new_owner_may_then_step_down():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        assert (await _role(c, ws, p["A"], p["B"].user_id, "owner")).status_code == 200
        # Two owners now: either may step down.
        assert (await _role(c, ws, p["B"], p["A"].user_id, "member")).status_code == 200
        roles = await _roles(c, ws, p["B"])
        assert roles[p["A"].person.email] == "member" and roles[p["B"].person.email] == "owner"


async def test_the_last_owner_cannot_step_down_leave_or_be_removed():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        r = await _role(c, ws, p["A"], p["A"].user_id, "coordinator")
        assert r.status_code == 409 and r.json()["code"] == "last_owner"
        r = await c.post(f"/v1/workspaces/{ws}/leave", headers=p["A"].headers)
        assert r.status_code == 409 and r.json()["code"] == "last_owner"
        r = await c.delete(f"/v1/workspaces/{ws}/members/{p['A'].user_id}", headers=p["A"].headers)
        assert r.status_code == 409


async def test_removal_and_leaving_take_effect_at_once_and_are_announced():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        bus = app.state.container.control_bus
        heard, stop = bus.register(f"patron:{p['B'].user_id}")

        r = await c.delete(f"/v1/workspaces/{ws}/members/{p['B'].user_id}", headers=p["K"].headers)
        assert r.status_code == 204
        event = heard.get_nowait()
        stop()
        assert event.type == "membership.revoked" and event.data == {"workspace_id": str(ws)}
        gone = await c.get(f"/v1/workspaces/{ws}/projects", headers=p["B"].headers)
        assert gone.status_code == 404

        r = await c.post(f"/v1/workspaces/{ws}/leave", headers=p["K"].headers)
        assert r.status_code == 204
        listed = await c.get("/v1/workspaces", headers=p["K"].headers)
        assert str(ws) not in {w["id"] for w in listed.json()}
        # Coming back takes a new invitation: the old row is gone, not hidden.
        assert (await _roles(c, ws, p["A"])).keys() == {p["A"].person.email}


async def test_removing_someone_not_in_the_workspace_says_so():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        r = await c.delete(f"/v1/workspaces/{ws}/members/{uuid4()}", headers=p["A"].headers)
        assert r.status_code == 404 and r.json()["code"] == "member_not_found"


async def test_two_owners_demoting_each_other_at_once_leave_one_owner(postgres_uow_factory):
    """FR-011 under a real race: on Postgres both demotions run in separate transactions."""
    from armarius.application.use_cases.members import MemberService
    from armarius.domain.entities.user import User
    from armarius.shared.errors import Conflict

    make = postgres_uow_factory
    ws = Workspace(name="Race", slug="race", created_at=utcnow())
    people = [
        User.create(email=f"o{i}@armarius.dev", username=f"o{i}", full_name=f"O{i}", password="x")
        for i in range(2)
    ]
    async with make() as uow:
        for u in people:
            await uow.users.add(u)
        await uow.workspaces.add(ws)
        for u in people:
            await uow.memberships.add(
                Membership(
                    workspace_id=ws.id, user_id=u.id, role=WorkspaceRole.OWNER, joined_at=utcnow()
                )
            )
        await uow.commit()

    service = MemberService(make)
    a, b = people
    results = await asyncio.gather(
        service.change_role(
            ws.id, actor_role=WorkspaceRole.OWNER, target_id=a.id, role=WorkspaceRole.MEMBER
        ),
        service.change_role(
            ws.id, actor_role=WorkspaceRole.OWNER, target_id=b.id, role=WorkspaceRole.MEMBER
        ),
        return_exceptions=True,
    )
    refused = [r for r in results if isinstance(r, Conflict)]
    assert len(refused) == 1 and refused[0].code == "last_owner", results
    async with make() as uow:
        owners = [m for m in await uow.memberships.list(ws.id) if m.role is WorkspaceRole.OWNER]
    assert len(owners) == 1
