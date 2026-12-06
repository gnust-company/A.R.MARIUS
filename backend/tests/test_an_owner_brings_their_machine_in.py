"""Chủ máy tự thêm máy vào một workspace mình là thành viên (đặc tả 004 FR-006b, T010b).

B là Thành viên của workspace A và có máy riêng (nối khi B là Chủ workspace riêng của B):

- B thêm máy mình vào A → có chỗ làm ở A, máy không phải nối lại, cùng token;
- gọi lần hai không đẻ thêm gì;
- Chủ workspace A gọi với máy của B → 404 (không xác nhận máy người khác có tồn tại);
- B gọi ở workspace mình không là thành viên → 404;
- `GET /v1/me/machines` của K không có máy của B; của B thì có.
"""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.events.topic_bus import machine_topic
from armarius.main import app
from tests.support.machines import auth, link_machine_to
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_a_member_brings_their_own_machine_into_a_workspace():
    async with _client() as c:
        p = await team(c)
        home = str(p["B"].personal_workspace_id)
        ws_a = str(p["A"].personal_workspace_id)
        machine = await link_machine_to(c, p["B"].headers, home, hostname="may-binh")
        url = f"/v1/workspaces/{ws_a}/machines/{machine.machine_id}/membership"

        mine_b = await c.get("/v1/me/machines", headers=p["B"].headers)
        mine_k = await c.get("/v1/me/machines", headers=p["K"].headers)
        assert mine_b.status_code == 200, mine_b.text
        assert [m["id"] for m in mine_b.json()] == [str(machine.machine_id)]
        assert mine_b.json()[0]["linked_by"] == "manual"
        assert mine_k.json() == []

        by_owner = await c.put(url, headers=p["A"].headers)
        assert by_owner.status_code == 404, by_owner.text
        assert by_owner.json()["code"] == "machine_not_found"
        by_c = await c.put(
            f"/v1/workspaces/{ws_a}/machines/{machine.machine_id}/membership",
            headers=p["C"].headers,
        )
        assert by_c.status_code == 404, by_c.text

        bus = app.state.container.control_bus
        before = len(bus.backlog(machine_topic(machine.machine_id)))
        brought = await c.put(url, headers=p["B"].headers)
        assert brought.status_code == 200, brought.text
        again = await c.put(url, headers=p["B"].headers)
        assert again.status_code == 200, again.text
        resyncs = [
            e
            for e in bus.backlog(machine_topic(machine.machine_id))[before:]
            if e.type == "workplaces.resync"
        ]
        assert len(resyncs) == 1, "bringing it in twice must tell the machine once"

        # The daemon reports again (as the resync asks) with the same token: it now has a
        # workplace in A, without having been linked again.
        synced = await c.put(
            "/daemon/workplaces",
            json={
                "workplaces": [
                    {
                        "cli_kind": "claude_code",
                        "cli_version": "1.0.0",
                        "protocol_family": "one_shot",
                    }
                ],
                "symlink_capable": True,
            },
            headers=auth(machine.token),
        )
        in_a = [w for w in synced.json()["workplaces"] if w["workspace_id"] == ws_a]
        assert len(in_a) == 1 and in_a[0]["ready"], synced.json()
        listed = await c.get(f"/v1/workspaces/{ws_a}/machines", headers=p["A"].headers)
        assert [m["id"] for m in listed.json()] == [str(machine.machine_id)]


async def test_a_workspace_the_owner_does_not_belong_to_reads_as_not_there():
    async with _client() as c:
        p = await team(c)
        machine = await link_machine_to(
            c, p["C"].headers, str(p["C"].personal_workspace_id), hostname="may-chi"
        )
        tried = await c.put(
            f"/v1/workspaces/{p['A'].personal_workspace_id}/machines/{machine.machine_id}/membership",
            headers=p["C"].headers,
        )
    assert tried.status_code == 404, tried.text
