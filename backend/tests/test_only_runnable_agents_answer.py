"""Chỉ ai được chạy agent mới gọi được nó, ở mọi đường *chạy* (đặc tả 005 FR-021, FR-023, R6; T034).

Agent X là của B và *chỉ mình tôi*. A là owner của workspace — vai cao nhất — mà vẫn không
chạy được X (FR-022). A thử đủ các đường: tạo đầu việc giao cho X, giao lại cho X, xếp X vào
dự án, xếp X làm Trưởng dự án, nhắc `@X` trong bình luận, đánh thức X trên một đầu việc, chat với X. Đường nào cũng phải trả
403 `agent_not_runnable` và không lệnh đánh thức nào được đặt cho X. B mở X cho cả workspace
thì A làm được.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from armarius.infrastructure.database.models import WakeupModel
from armarius.main import app
from tests.support.agents import invite_agent
from tests.support.app_db import app_uow
from tests.support.people import team
from tests.support.work import a_project, a_task


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _wakes_for(marius_id: str) -> int:
    async with app_uow() as uow:
        session = uow._session  # noqa: SLF001 — the tests' own back door
        assert session is not None
        return (
            await session.execute(
                select(func.count())
                .select_from(WakeupModel)
                .where(WakeupModel.marius_id == UUID(marius_id))
            )
        ).scalar_one()


async def _every_door(c: AsyncClient, ws: UUID, headers: dict, x: dict) -> dict[str, object]:
    project = await a_project(ws, name="Cửa")
    task = await a_task(project, title="Việc thử")
    x_id = x["id"]
    out: dict[str, object] = {}
    r = await c.post(
        f"/v1/projects/{project}/tasks",
        headers=headers,
        json={"title": "Việc mới", "description": "Làm thử.", "assigned_marius_id": x_id},
    )
    out["create_with_assignee"] = r
    out["assign"] = await c.post(
        f"/v1/tasks/{task}/assign", headers=headers, json={"marius_id": x_id}
    )
    out["seat_member"] = await c.post(
        f"/v1/projects/{project}/members", headers=headers, json={"marius_id": x_id}
    )
    made = await c.post(
        f"/v1/workspaces/{ws}/projects",
        headers=headers,
        json={
            "name": f"Cửa hai {x['name']}",
            "leader": {"description": "Điều phối.", "marius_id": None},
        },
    )
    assert made.status_code == 201, made.text
    other = made.json()["id"]
    out["seat_leader"] = await c.post(
        f"/v1/projects/{other}/leader", headers=headers, json={"marius_id": x_id}
    )
    out["mention"] = await c.post(
        f"/v1/tasks/{task}/comments", headers=headers, json={"body": f"@{x['name']} xem giúp"}
    )
    # The task page's *wake* button runs the agent it names just as surely as assigning it.
    out["wake"] = await c.post(
        f"/v1/tasks/{task}/wake", headers=headers, json={"marius_id": x_id}
    )
    out["chat"] = await c.post(
        f"/v1/workspaces/{ws}/mariuses/{x_id}/chat/messages",
        headers=headers,
        json={"message": "Chào"},
    )
    return out


async def test_the_workspace_owner_cannot_run_a_members_private_agent():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        x = await invite_agent(c, str(ws), p["B"].headers, name="Xrieng")
        before = await _wakes_for(x["id"])
        refused = await _every_door(c, ws, p["A"].headers, x)
        after = await _wakes_for(x["id"])

    for door, r in refused.items():
        assert r.status_code == 403, (door, r.status_code, r.text[:200])
        assert r.json()["code"] == "agent_not_runnable", door
        assert r.json()["params"]["agent"] == "Xrieng", door
    assert after == before, "a refused door still woke the agent"


async def test_once_the_owner_opens_it_the_same_doors_let_a_through():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        x = await invite_agent(c, str(ws), p["B"].headers, name="Xmo")
        opened = await c.patch(
            f"/v1/workspaces/{ws}/mariuses/{x['id']}/access",
            headers=p["B"].headers,
            json={"access": "workspace"},
        )
        assert opened.status_code == 200, opened.text
        let_through = await _every_door(c, ws, p["A"].headers, x)

    for door, r in let_through.items():
        assert r.status_code != 403, (door, r.text[:200])
        if door != "chat":  # chat may still answer 409 if the agent is busy or offline
            assert r.status_code < 400, (door, r.status_code, r.text[:200])


async def test_an_agent_of_another_workspace_is_not_found_not_named():
    """Naming an agent from a workspace the caller is not in gets *not found*, the way every
    door answers an outsider (Constitution I, FR-002) — not a refusal that names the agent."""
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        foreign = await invite_agent(c, str(p["C"].personal_workspace_id), p["C"].headers, name="Xngoai")
        project = await a_project(ws, name="Cửa ngoài")
        task = await a_task(project, title="Việc thử")
        before = await _wakes_for(foreign["id"])
        doors = {
            "wake": await c.post(
                f"/v1/tasks/{task}/wake", headers=p["A"].headers, json={"marius_id": foreign["id"]}
            ),
            "assign": await c.post(
                f"/v1/tasks/{task}/assign", headers=p["A"].headers, json={"marius_id": foreign["id"]}
            ),
            # Creating a task with an assignee used to skip the lookup `assign` does.
            "create_with_assignee": await c.post(
                f"/v1/projects/{project}/tasks",
                headers=p["A"].headers,
                json={
                    "title": "Việc mới",
                    "description": "Thử.",
                    "assigned_marius_id": foreign["id"],
                },
            ),
            "create_with_made_up_assignee": await c.post(
                f"/v1/projects/{project}/tasks",
                headers=p["A"].headers,
                json={
                    "title": "Việc mới hai",
                    "description": "Thử.",
                    "assigned_marius_id": "00000000-0000-4000-8000-000000000001",
                },
            ),
        }
        after = await _wakes_for(foreign["id"])

    for door, r in doors.items():
        assert r.status_code == 404, (door, r.status_code, r.text[:200])
        assert r.json()["code"] == "agent_not_found", door
        assert "Xngoai" not in r.text, door
    assert after == before
