"""Workspace mới tự có máy của người tạo (đặc tả 004 FR-006, SC-008, T009, T011).

- chủ có một máy hai CLI, tạo workspace mới → hai chỗ làm ở workspace mới, **chưa sẵn sàng**
  (`awaiting_report`) cho tới khi daemon gửi lại danh sách; máy nhận đúng một tin
  `workplaces.resync`, không mang dữ liệu;
- daemon gửi lại thì hai chỗ làm ấy mở;
- người khác tạo workspace thì không có máy của chủ này;
- chủ máy **nhận lời mời** vào workspace của người khác (vai Thành viên) → không có chỗ làm nào
  của máy ở đó: lời mời không mở máy ra cho người khác (SC-008).
"""

from __future__ import annotations

from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.events.topic_bus import machine_topic
from armarius.main import app
from tests.support.machines import LinkedMachine, auth, link_machine

TWO_CLIS = [
    {"cli_kind": "claude_code", "cli_version": "1.0.0", "protocol_family": "one_shot"},
    {"cli_kind": "kimi_code", "cli_version": "2.5.3", "protocol_family": "acp"},
]


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _resyncs(machine: LinkedMachine) -> list:
    bus = app.state.container.control_bus
    return [
        e for e in bus.backlog(machine_topic(machine.machine_id)) if e.type == "workplaces.resync"
    ]


async def _report(c: AsyncClient, machine: LinkedMachine):  # noqa: ANN202
    r = await c.put(
        "/daemon/workplaces",
        json={"workplaces": TWO_CLIS, "symlink_capable": True},
        headers=auth(machine.token),
    )
    assert r.status_code == 200, r.text
    return r.json()["workplaces"]


async def _machines(c: AsyncClient, ws: str, headers: dict) -> list:  # noqa: ANN202
    r = await c.get(f"/v1/workspaces/{ws}/machines", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_workspace_its_owner_makes_has_their_machine_waiting_for_its_report() -> None:
    async with _client() as c:
        machine = await link_machine(c, f"new-ws-{uuid4().hex[:6]}@armarius.dev")
        await _report(c, machine)
        before = len(_resyncs(machine))

        made = await c.post("/v1/workspaces", json={"name": "Mới tinh"}, headers=machine.headers)
        assert made.status_code == 201, made.text
        fresh = made.json()["id"]

        (listed,) = await _machines(c, fresh, machine.headers)
        assert listed["id"] == str(machine.machine_id)
        places = {w["cli_kind"]: w for w in listed["workplaces"]}
        assert set(places) == {"claude_code", "kimi_code"}
        assert all(not w["ready"] for w in places.values())
        assert {w["not_ready_reason"] for w in places.values()} == {"awaiting_report"}

        heard = _resyncs(machine)
        assert len(heard) == before + 1
        assert heard[-1].data == {}

        # The daemon answers the resync with its list, and the places open.
        reported = await _report(c, machine)
        here = [w for w in reported if w["workspace_id"] == fresh]
        assert len(here) == 2 and all(w["ready"] for w in here)
        assert {w["id"] for w in here} == {w["id"] for w in places.values()}


async def test_someone_elses_new_workspace_gets_none_of_this_machine() -> None:
    async with _client() as c:
        machine = await link_machine(c, f"mine-{uuid4().hex[:6]}@armarius.dev")
        await _report(c, machine)
        other = await link_machine(c, f"theirs-{uuid4().hex[:6]}@armarius.dev", hostname="khac")

        made = await c.post(
            "/v1/workspaces", json={"name": "Của người khác"}, headers=other.headers
        )
        listed = await _machines(c, made.json()["id"], other.headers)
        assert str(machine.machine_id) not in {m["id"] for m in listed}


async def test_accepting_an_invitation_brings_no_machine_along() -> None:
    async with _client() as c:
        host = await link_machine(c, f"host-{uuid4().hex[:6]}@armarius.dev", hostname="chu")
        guest_email = f"guest-{uuid4().hex[:6]}@armarius.dev"
        guest = await link_machine(c, guest_email, hostname="khach")
        await _report(c, guest)

        invited = await c.post(
            f"/v1/workspaces/{host.workspace_id}/invitations",
            headers=host.headers,
            json={"email": guest_email, "role": "member"},
        )
        assert invited.status_code in (200, 201), invited.text
        token = invited.json()["link"].rsplit("/invite/", 1)[1]
        accepted = await c.post(f"/v1/invitations/by-token/{token}/accept", headers=guest.headers)
        assert accepted.status_code in (200, 201, 204), accepted.text

        listed = await _machines(c, host.workspace_id, host.headers)
        assert str(guest.machine_id) not in {m["id"] for m in listed}
        reported = await _report(c, guest)
        assert host.workspace_id not in {w["workspace_id"] for w in reported}
