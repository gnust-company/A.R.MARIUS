"""Tạo và sửa automation Basic (đặc tả 006 T009; FR-005, FR-010–FR-012, FR-040, FR-060a; R13).

A là owner có máy MA, K là coordinator không có máy, B là member có máy MB, C ở ngoài.

- Chỗ chạy theo đúng luật tạo agent (FR-011 = FR-025 của đặc tả 005): ai cũng dùng máy của mình,
  owner dùng được máy người khác, người khác thì *chỗ đặt không dùng được*.
- Chỉ kiểm chỗ chạy khi nó **đổi** (R13): B sửa prompt automation của mình mà A đã đặt lên MA
  thì không bị chặn.
- Lịch cron 5 trường và múi giờ IANA; xem trước 5 lần chạy theo giờ của automation.
- Chỉ người tạo đổi mức hiển thị, kể cả owner cũng không.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _setup(c: AsyncClient) -> tuple[dict[str, Session], UUID, str, str]:
    p = await team(c)
    ws = p["A"].personal_workspace_id
    ma = await ready_workplace(ws, owner_user_id=p["A"].user_id, machine_name="MA")
    mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
    return p, ws, ma, mb


async def test_a_member_without_a_machine_cannot_put_one_on_somebody_elses():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        r = await c.post(
            f"/v1/workspaces/{ws}/automations",
            headers=p["K"].headers,
            json={
                "name": "Tin sáng",
                "kind": "basic",
                "place_id": mb,
                "prompt": "Tóm tắt tin.",
                "cron": "0 8 * * 1-5",
            },
        )
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "placement_not_ready"
        assert r.json()["params"]["reason"] == "not_on_your_machine"
        # Nothing was left behind.
        listed = await c.get(f"/v1/workspaces/{ws}/automations", headers=p["K"].headers)
        assert listed.json() == []


async def test_an_owner_may_use_a_members_machine_and_no_agent_is_made():
    """The automation holds its place itself; the workspace's agents are untouched."""
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        async with SqlAlchemyUnitOfWork() as uow:
            agents_before = len(await uow.mariuses.list_by_workspace(UUID(str(ws))))
        made = await a_basic_automation(c, p["A"].headers, ws, mb)
        assert made["status"] == "active"
        assert made["place_id"] == mb
        assert made["can_manage"] and made["can_set_visibility"]
        assert made["next_run_at"] is not None
        async with SqlAlchemyUnitOfWork() as uow:
            stored = await uow.automations.get(UUID(made["id"]))
            agents_after = len(await uow.mariuses.list_by_workspace(UUID(str(ws))))
        assert stored is not None and str(stored.place_id) == mb
        assert agents_after == agents_before


async def test_the_place_is_checked_only_when_it_changes():
    async with _client() as c:
        p, ws, ma, mb = await _setup(c)
        mine = await a_basic_automation(c, p["B"].headers, ws, mb)
        # A (owner) moves B's automation onto A's own machine…
        moved = await c.patch(
            f"/v1/automations/{mine['id']}", headers=p["A"].headers, json={"place_id": ma}
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["place_id"] == ma
        # …and B, who could not have chosen MA, may still edit the prompt: the place did not change.
        edited = await c.patch(
            f"/v1/automations/{mine['id']}",
            headers=p["B"].headers,
            json={"prompt": "Tóm tắt tin điện mặt trời, ngắn gọn."},
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["prompt"] == "Tóm tắt tin điện mặt trời, ngắn gọn."
        # Choosing MA themselves is another matter.
        back = await c.patch(
            f"/v1/automations/{mine['id']}", headers=p["B"].headers, json={"place_id": mb}
        )
        assert back.status_code == 200, back.text
        refused = await c.patch(
            f"/v1/automations/{mine['id']}", headers=p["B"].headers, json={"place_id": ma}
        )
        assert refused.status_code == 400
        assert refused.json()["params"]["reason"] == "not_on_your_machine"


async def test_a_schedule_that_cannot_be_read_is_refused_by_name():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        base = {"name": "X", "kind": "basic", "place_id": mb, "prompt": "Y"}
        for body, code in (
            ({"cron": "0 8 * *"}, "cron_invalid"),
            ({"cron": "every morning"}, "cron_invalid"),
            ({"cron": "0 8 * * 1-5", "timezone": "Mars/Olympus"}, "timezone_unknown"),
        ):
            r = await c.post(
                f"/v1/workspaces/{ws}/automations", headers=p["B"].headers, json=base | body
            )
            assert r.status_code == 422, r.text
            assert r.json()["code"] == code


async def test_the_preview_shows_five_runs_at_eight_in_the_automations_own_zone():
    async with _client() as c:
        p, ws, _ma, _mb = await _setup(c)
        r = await c.post(
            f"/v1/workspaces/{ws}/automations/schedule-preview",
            headers=p["B"].headers,
            json={"cron": "0 8 * * 1-5", "timezone": "Asia/Ho_Chi_Minh"},
        )
        assert r.status_code == 200, r.text
        times = [datetime.fromisoformat(t) for t in r.json()["next"]]
        assert len(times) == 5
        # 08:00 in Hà Nội is 01:00 UTC, on weekdays only.
        assert all(t.astimezone(UTC).hour == 1 and t.astimezone(UTC).minute == 0 for t in times)
        assert all(t.astimezone(UTC).weekday() < 5 for t in times)
        assert times == sorted(times)


async def test_only_the_creator_chooses_who_may_look_not_even_an_owner():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        mine = await a_basic_automation(c, p["B"].headers, ws, mb)
        r = await c.patch(
            f"/v1/automations/{mine['id']}",
            headers=p["A"].headers,
            json={"visibility": "workspace"},
        )
        assert r.status_code == 403, r.text
        assert r.json()["code"] == "automation_visibility_creator_only"
        ok = await c.patch(
            f"/v1/automations/{mine['id']}",
            headers=p["B"].headers,
            json={"visibility": "workspace"},
        )
        assert ok.status_code == 200 and ok.json()["visibility"] == "workspace"


async def test_a_skill_of_another_workspace_is_refused():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        foreign = await c.post(
            f"/v1/workspaces/{p['C'].personal_workspace_id}/skills/manual",
            headers=p["C"].headers,
            json={"name": "Sổ tay riêng", "description": "Của người ngoài"},
        )
        assert foreign.status_code == 201, foreign.text
        r = await c.post(
            f"/v1/workspaces/{ws}/automations",
            headers=p["B"].headers,
            json={
                "name": "X",
                "kind": "basic",
                "place_id": mb,
                "prompt": "Y",
                "cron": "0 8 * * *",
                "skill_ids": [foreign.json()["id"]],
            },
        )
        assert r.status_code == 422, r.text
        assert r.json()["code"] == "skill_not_in_workspace"


async def test_skills_of_the_workspace_are_kept_on_the_automation():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        skill = await c.post(
            f"/v1/workspaces/{ws}/skills/manual",
            headers=p["A"].headers,
            json={"name": "Đọc tin", "description": "Cách đọc nguồn tin"},
        )
        assert skill.status_code == 201, skill.text
        made = await a_basic_automation(c, p["B"].headers, ws, mb, skill_ids=[skill.json()["id"]])
        assert made["skill_ids"] == [skill.json()["id"]]


async def test_a_workflow_starts_paused_until_it_is_enabled():
    async with _client() as c:
        p, ws, _ma, _mb = await _setup(c)
        r = await c.post(
            f"/v1/workspaces/{ws}/automations",
            headers=p["B"].headers,
            json={"name": "Bản tin tuần", "kind": "workflow", "cron": "0 9 * * 1"},
        )
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["status"] == "paused"
        assert body["status_reason_code"] == "not_enabled_yet"
        assert body["next_run_at"] is None
        assert body["draft_graph"] == {"schema": 1, "blocks": [], "edges": []}


async def test_a_webhook_automation_needs_no_schedule():
    async with _client() as c:
        p, ws, _ma, mb = await _setup(c)
        made = await a_basic_automation(
            c, p["B"].headers, ws, mb, trigger_mode="webhook", cron=None
        )
        assert made["trigger_mode"] == "webhook"
        assert made["next_run_at"] is None
