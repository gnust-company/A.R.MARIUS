"""Lifecycle of a running and queued automation (FR-005a, FR-064)."""

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation, report, take
from tests.support.people import team


async def test_pause_and_archive():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        b = p["B"].headers
        place = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        a, path = await a_webhook_automation(c, b, ws, place)
        base = f"/v1/automations/{a['id']}"
        runner = app.state.container.automation_runner

        async def start():
            return await runner.enqueue(UUID(a["id"]), Trigger(source=RunSource.MANUAL))

        first = await start()
        (job,) = await take(place)
        queued = [await start(), await start()]
        assert (await c.post(base + "/pause", headers=b)).json()["status"] == "paused"
        for run in queued:
            row = await runner.get(run.id)
            assert row.status == "cancelled" and row.reason_code == "automation_paused"
        await report(place, job, "finished")
        assert (await runner.get(first.id)).status == "completed"
        assert (await c.post(base + "/enable", headers=b)).json()["status"] == "active"
        last = await start()
        assert (await c.post(base + "/archive", headers=b)).json()["status"] == "archived"
        assert (await runner.get(last.id)).status == "cancelled"
        assert (await c.post(path, json={})).status_code == 404
