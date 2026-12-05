"""Trưởng dự án dùng quyền của người duyệt dự án (đặc tả 005 FR-024, R6; T035).

Dự án do A duyệt; Trưởng dự án là agent của A. Agent Y là của B và *chỉ mình tôi*. Trưởng dự
án tìm cách giao việc cho Y, hay nhắc `@Y` trong bình luận → bị từ chối như chính A bị từ chối,
bằng mã tiếng Anh cho agent (Hiến pháp VII), và không đầu việc nào được giao. B mở Y cho A → được.
"""

from __future__ import annotations

from httpx import AsyncClient

from tests.support.agents import invite_agent
from tests.support.people import team
from tests.support.planning import OperatingProject, client, operating_project


async def _setup(c: AsyncClient):  # noqa: ANN202
    people = await team(c)
    ws = people["A"].personal_workspace_id
    p = await operating_project(c, "", owner=(people["A"].headers, str(ws)))
    y = await invite_agent(c, str(ws), people["B"].headers, name="Yrieng")
    return people, ws, p, y


async def _leader_gives_y_work(c: AsyncClient, p: OperatingProject, y: dict):  # noqa: ANN202
    return await c.post(
        f"/agent/projects/{p.project_id}/tasks",
        headers=p.leader_headers,
        json={
            "title": "Việc cho Y",
            "description": "Làm phần còn lại của hạng mục.",
            "assignee_marius_id": y["id"],
            "plan_item_id": p.item_id(0),
        },
    )


async def test_the_leader_cannot_use_an_agent_its_patron_cannot():
    async with client() as c:
        people, _, p, y = await _setup(c)
        before = await c.get(f"/v1/projects/{p.project_id}/tasks", headers=people["A"].headers)
        refused = await _leader_gives_y_work(c, p, y)
        after = await c.get(f"/v1/projects/{p.project_id}/tasks", headers=people["A"].headers)

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "agent_not_runnable"
    # English, because an agent reads it (Constitution VII).
    assert refused.json()["detail"].startswith("Agent Yrieng is not open")
    assert len(after.json()) == len(before.json()), "a refused task was still created"


async def test_the_leader_cannot_wake_it_by_name_either():
    async with client() as c:
        people, ws, p, y = await _setup(c)
        own = await c.post(
            f"/agent/projects/{p.project_id}/tasks",
            headers=p.leader_headers,
            json={
                "title": "Việc của thợ",
                "description": "Làm hạng mục một.",
                "assignee_marius_id": p.worker_id,
                "plan_item_id": p.item_id(0),
            },
        )
        assert own.status_code == 201, own.text
        r = await c.post(
            f"/agent/tasks/{own.json()['id']}/comment",
            headers=p.leader_headers,
            json={"body": "@Yrieng xem giúp phần này"},
        )
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "agent_not_runnable"


async def test_once_b_opens_it_to_the_patron_the_leader_may_use_it():
    async with client() as c:
        people, ws, p, y = await _setup(c)
        opened = await c.patch(
            f"/v1/workspaces/{ws}/mariuses/{y['id']}/access",
            headers=people["B"].headers,
            json={"access": "selected", "user_ids": [str(people["A"].user_id)]},
        )
        assert opened.status_code == 200, opened.text
        given = await _leader_gives_y_work(c, p, y)
    assert given.status_code == 201, given.text
    assert given.json()["assigned_marius_id"] == y["id"]
