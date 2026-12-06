"""App desktop đã đăng nhập tự nối máy của mình (đặc tả 004 FR-006, research R6, T013).

`POST /v1/machines/self-link`, ba nhánh:

- `machine_id` null → máy mới, `linked_by` theo thân, phục vụ mọi workspace người gọi là
  **Chủ workspace** (workspace chỉ là Thành viên thì không);
- `machine_id` của chính người gọi → token mới, token cũ chết ngay (`/daemon/heartbeat` 401),
  tập workspace không đổi;
- `machine_id` của người khác, hay không tồn tại → 404 y như nhau;
- gọi dồn quá trần → 429.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from armarius.infrastructure.daemon.link_guard import LinkDoorGuard
from armarius.infrastructure.daemon.models import MachineModel, MachineWorkspaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from tests.support.machines import auth
from tests.support.people import team

URL = "/v1/machines/self-link"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _served(machine_id: str) -> set[UUID]:
    async with get_sessionmaker()() as session:
        rows = await session.execute(
            select(MachineWorkspaceModel.workspace_id).where(
                MachineWorkspaceModel.machine_id == UUID(machine_id)
            )
        )
        return set(rows.scalars())


async def test_a_new_machine_serves_the_workspaces_its_person_owns():
    async with _client() as c:
        p = await team(c)
        # B owns a second workspace, and is only a member of A's.
        second = (
            await c.post("/v1/workspaces", json={"name": "Thứ hai"}, headers=p["B"].headers)
        ).json()["id"]
        made = await c.post(
            URL,
            headers=p["B"].headers,
            json={
                "machine_id": None,
                "display_name": "gnust-Nitro-AN515-55",
                "platform": "linux/amd64",
                "linked_by": "desktop",
            },
        )
        assert made.status_code == 201, made.text
        body = made.json()
        assert body["token"].startswith("armd_") and body["token_expires_at"]
        assert await _served(body["machine_id"]) == {p["B"].personal_workspace_id, UUID(second)}
        async with get_sessionmaker()() as session:
            row = await session.get(MachineModel, UUID(body["machine_id"]))
        assert (
            row is not None and row.linked_by == "desktop" and row.owner_user_id == p["B"].user_id
        )
        beat = await c.post("/daemon/heartbeat", json={}, headers=auth(body["token"]))
        assert beat.status_code == 200, beat.text


async def test_linking_again_reissues_the_token_and_keeps_the_workspaces():
    async with _client() as c:
        p = await team(c)
        first = (await c.post(URL, headers=p["B"].headers, json={"display_name": "box"})).json()
        before = await _served(first["machine_id"])
        # Brought into A's workspace by its owner before relinking: relinking must keep it.
        brought = await c.put(
            f"/v1/workspaces/{p['A'].personal_workspace_id}/machines/{first['machine_id']}"
            "/membership",
            headers=p["B"].headers,
        )
        assert brought.status_code == 200, brought.text

        again = await c.post(
            URL,
            headers=p["B"].headers,
            json={"machine_id": first["machine_id"], "display_name": "box"},
        )
        assert again.status_code == 200, again.text
        assert again.json()["machine_id"] == first["machine_id"]
        assert again.json()["token"] != first["token"]
        old = await c.post("/daemon/heartbeat", json={}, headers=auth(first["token"]))
        new = await c.post("/daemon/heartbeat", json={}, headers=auth(again.json()["token"]))
        assert old.status_code == 401, old.text
        assert new.status_code == 200, new.text
        assert await _served(first["machine_id"]) == before | {p["A"].personal_workspace_id}


async def test_someone_elses_machine_reads_like_one_that_does_not_exist():
    async with _client() as c:
        p = await team(c)
        bs = (await c.post(URL, headers=p["B"].headers, json={"display_name": "b"})).json()
        theirs = await c.post(URL, headers=p["C"].headers, json={"machine_id": bs["machine_id"]})
        invented = await c.post(URL, headers=p["C"].headers, json={"machine_id": str(uuid4())})
        still = await c.post("/daemon/heartbeat", json={}, headers=auth(bs["token"]))
    assert theirs.status_code == invented.status_code == 404
    assert theirs.json()["code"] == invented.json()["code"] == "machine_not_found"
    assert still.status_code == 200, "a refused relink must not touch the owner's token"


async def test_linking_in_a_burst_is_slowed_down():
    async with _client() as c:
        p = await team(c)
        before = app.state.container.daemon_link_guard
        app.state.container.daemon_link_guard = LinkDoorGuard(self_links_per_minute=2)
        try:
            answers = [
                (await c.post(URL, headers=p["C"].headers, json={"display_name": f"x{i}"}))
                for i in range(3)
            ]
        finally:
            app.state.container.daemon_link_guard = before
    assert [a.status_code for a in answers] == [201, 201, 429]
    assert answers[2].json()["code"] == "machine_self_link_too_often"


async def test_signed_out_is_refused():
    async with _client() as c:
        assert (await c.post(URL, json={})).status_code == 401
