"""Cửa automation cho người (đặc tả 006 T010; FR-001, FR-060, FR-060a, FR-061, Hiến pháp I).

Automation của B (member). Ma trận ai thấy, ai sửa, ở cả hai mức hiển thị:

    mức hiển thị      A (owner)   K (coordinator)   B (người tạo)   C (ngoài)
    chỉ mình tôi      xem, sửa    404               xem, sửa        404
    cả workspace      xem, sửa    xem, 403 khi sửa  xem, sửa        404

Không câu trả lời nào mang bí mật: không URL webhook, không khoá API, không signing secret.
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation
from tests.support.people import team

_SECRET_FIELDS = {
    "webhook_nonce",
    "webhook_token_hash",
    "webhook_url",
    "signing_nonce",
    "signing_secret",
    "api_nonce",
    "api_key_hash",
    "api_key",
}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize(
    ("visibility", "sees", "manages"),
    [
        ("private", {"A": True, "K": False, "B": True, "C": False}, {"A", "B"}),
        ("workspace", {"A": True, "K": True, "B": True, "C": False}, {"A", "B"}),
    ],
)
async def test_who_sees_and_who_manages(visibility, sees, manages):  # noqa: ANN001
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb, visibility=visibility)
        aid = made["id"]

        for key, expected in sees.items():
            h = p[key].headers
            listed = await c.get(f"/v1/workspaces/{ws}/automations", headers=h)
            detail = await c.get(f"/v1/automations/{aid}", headers=h)
            rename = await c.patch(f"/v1/automations/{aid}", headers=h, json={"name": f"by {key}"})
            if key == "C":
                # Not a member: the workspace and everything in it is *not found*.
                assert listed.status_code == 404
                assert detail.status_code == 404 and detail.json()["code"] == "automation_not_found"
                assert rename.status_code == 404
                continue
            ids = [row["id"] for row in listed.json()]
            assert (aid in ids) is expected, f"{key} list"
            if not expected:
                assert detail.status_code == 404, f"{key} detail"
                assert detail.json()["code"] == "automation_not_found"
                assert rename.status_code == 404, f"{key} rename"
                continue
            assert detail.status_code == 200, detail.text
            assert detail.json()["can_manage"] is (key in manages)
            if key in manages:
                assert rename.status_code == 200, rename.text
            else:
                assert rename.status_code == 403, rename.text
                assert rename.json()["code"] == "automation_manage_required"


async def test_no_answer_carries_a_secret():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(
            c, p["B"].headers, ws, mb, trigger_mode="webhook", cron=None
        )
        assert not _SECRET_FIELDS & set(made)
        listed = await c.get(f"/v1/workspaces/{ws}/automations", headers=p["B"].headers)
        assert not _SECRET_FIELDS & set(listed.json()[0])
        detail = await c.get(f"/v1/automations/{made['id']}", headers=p["B"].headers)
        assert not _SECRET_FIELDS & set(detail.json())


async def test_a_list_row_says_what_the_screen_needs():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        await a_basic_automation(c, p["B"].headers, ws, mb)
        row = (await c.get(f"/v1/workspaces/{ws}/automations", headers=p["B"].headers)).json()[0]
        assert row["kind"] == "basic"
        assert row["trigger_mode"] == "schedule"
        assert row["status"] == "active"
        assert row["created_by"] == str(p["B"].user_id)
        assert row["last_run"] is None  # nothing has run yet
        assert row["next_run_at"] is not None


async def test_the_archived_list_is_separate_and_starts_empty():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        await a_basic_automation(c, p["B"].headers, ws, mb)
        archived = await c.get(
            f"/v1/workspaces/{ws}/automations?archived=true", headers=p["B"].headers
        )
        assert archived.status_code == 200 and archived.json() == []
