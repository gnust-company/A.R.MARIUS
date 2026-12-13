"""The doors onto an automation's runs (spec 006 T017, FR-004, FR-070–FR-073, R13)."""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import AutomationModel
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, report, take
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _setup(c: AsyncClient):  # noqa: ANN202
    p = await team(c)
    ws = p["A"].personal_workspace_id
    mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
    made = await a_basic_automation(c, p["B"].headers, ws, mb)
    return p, mb, made


async def test_a_manual_run_with_input_text_runs_lists_and_shows_its_result():
    async with _client() as c:
        p, mb, made = await _setup(c)
        r = await c.post(
            f"/v1/automations/{made['id']}/runs",
            headers=p["B"].headers,
            json={"input_text": "Chỉ lấy tin trong nước"},
        )
        assert r.status_code == 201, r.text
        run = r.json()
        assert run["status"] == "running" and run["source"] == "manual"
        assert run["started_by_user_id"] == str(p["B"].user_id)

        [g] = await take(mb)
        assert "Input text:\nChỉ lấy tin trong nước" in g.prompt
        await report(mb, g, "Đang tìm…", "# Bản tin\n- **Giá điện** giảm.")

        listed = await c.get(f"/v1/automations/{made['id']}/runs", headers=p["B"].headers)
        assert listed.status_code == 200
        [row] = listed.json()
        assert row["status"] == "completed"
        assert row["output_text"] is None and row["excerpt"] == "Bản tin Giá điện giảm."

        detail = await c.get(f"/v1/automation-runs/{run['id']}", headers=p["B"].headers)
        assert detail.status_code == 200
        body = detail.json()
        assert body["output_text"] == "# Bản tin\n- **Giá điện** giảm."
        assert body["input_text"] == "Chỉ lấy tin trong nước"
        assert body["agent_run_ids"] == [str(g.run_id)] and body["can_manage"] is True

        # The log of the agent run opens for whoever may see the automation.
        events = await c.get(f"/v1/runs/{g.run_id}/events", headers=p["B"].headers)
        assert events.status_code == 200, events.text


async def test_a_paused_automation_refuses_a_manual_run():
    async with _client() as c:
        p, _mb, made = await _setup(c)
        async with get_sessionmaker()() as s:
            await s.execute(
                update(AutomationModel)
                .where(AutomationModel.id == UUID(made["id"]))
                .values(status="paused")
            )
            await s.commit()
        r = await c.post(f"/v1/automations/{made['id']}/runs", headers=p["B"].headers, json={})
        assert r.status_code == 409 and r.json()["code"] == "automation_paused"


async def test_only_a_manager_runs_or_cancels_and_a_viewer_only_reads():
    async with _client() as c:
        p, _mb, made = await _setup(c)
        r = await c.post(f"/v1/automations/{made['id']}/runs", headers=p["B"].headers, json={})
        run_id = r.json()["id"]
        # K (coordinator) cannot see a private automation of B's at all.
        assert (
            await c.post(f"/v1/automations/{made['id']}/runs", headers=p["K"].headers, json={})
        ).status_code == 404
        assert (
            await c.get(f"/v1/automation-runs/{run_id}", headers=p["K"].headers)
        ).status_code == 404
        # Opened to the workspace, K may read but not act.
        assert (
            await c.patch(
                f"/v1/automations/{made['id']}",
                headers=p["B"].headers,
                json={"visibility": "workspace"},
            )
        ).status_code == 200
        assert (await c.get(f"/v1/automation-runs/{run_id}", headers=p["K"].headers)).json()[
            "can_manage"
        ] is False
        refused = await c.post(
            f"/v1/automations/{made['id']}/runs", headers=p["K"].headers, json={}
        )
        assert refused.status_code == 403 and refused.json()["code"] == "automation_manage_required"
        refused = await c.post(f"/v1/automation-runs/{run_id}/cancel", headers=p["K"].headers)
        assert refused.status_code == 403
        # A, an owner, manages it.
        cancelled = await c.post(f"/v1/automation-runs/{run_id}/cancel", headers=p["A"].headers)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["reason_code"] == "cancelled_by_user"
        # C, outside the workspace, learns nothing.
        assert (
            await c.get(f"/v1/automation-runs/{run_id}", headers=p["C"].headers)
        ).status_code == 404


async def test_the_log_of_a_private_automations_run_opens_only_when_it_is_shared():
    async with _client() as c:
        p, mb, made = await _setup(c)
        await c.post(f"/v1/automations/{made['id']}/runs", headers=p["B"].headers, json={})
        [g] = await take(mb)
        await report(mb, g, "Xong.")
        log = f"/v1/runs/{g.run_id}/events"
        assert (await c.get(log, headers=p["K"].headers)).status_code == 404
        assert (await c.get(f"/v1/runs/{g.run_id}", headers=p["C"].headers)).status_code == 404
        await c.patch(
            f"/v1/automations/{made['id']}",
            headers=p["B"].headers,
            json={"visibility": "workspace"},
        )
        assert (await c.get(log, headers=p["K"].headers)).status_code == 200
        assert (await c.get(log, headers=p["C"].headers)).status_code == 404
