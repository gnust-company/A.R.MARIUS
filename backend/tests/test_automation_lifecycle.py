"""Lifecycle of a running and queued automation (FR-005a, FR-064)."""

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation, machine_of, report, take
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
        waiting = await start()
        assert (await c.post(base + "/archive", headers=b)).json()["status"] == "archived"
        for original in (last, waiting):
            cancelled = await runner.get(original.id)
            assert cancelled.status == "cancelled"
            assert cancelled.reason_code == "archived"
        assert (await c.post(path, json={})).status_code == 404
        letters = (await c.get("/v1/inbox?status=all", headers=b)).json()
        assert [m["automation_run_id"] for m in letters if m["automation_id"] == a["id"]] == [
            str(first.id)
        ]


async def test_machine_removed_from_workspace_skips_next_run():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        owner = people["A"].headers
        mb = await ready_workplace(ws, owner_user_id=people["B"].user_id)
        machine = await machine_of(mb)
        automation, path = await a_webhook_automation(c, owner, ws, mb)
        removed = await c.delete(
            f"/v1/workspaces/{ws}/machines/{machine.machine_id}/membership", headers=owner
        )
        assert removed.status_code == 204
        hit = await c.post(path, json={"example": 1})
        assert hit.status_code == 200
        assert hit.json()["status"] == "skipped"
        assert hit.json()["reason_code"] == "runtime_gone"
        runs = await c.get(f"/v1/automations/{automation['id']}/runs", headers=owner)
        assert runs.json()[0]["id"] == hit.json()["run_id"]
        detail = await c.get(f"/v1/automation-runs/{hit.json()['run_id']}", headers=owner)
        assert detail.json()["agent_run_ids"] == []
