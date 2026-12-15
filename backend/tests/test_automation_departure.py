"""Transfer a departed creator's automation, retaining history (FR-062)."""

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation
from tests.support.people import team


async def test_departure_and_takeover():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        owner = p["A"].headers
        place = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        a, path = await a_webhook_automation(c, p["B"].headers, ws, place)
        base = f"/v1/automations/{a['id']}"
        runner = app.state.container.automation_runner
        run = await runner.enqueue(UUID(a["id"]), Trigger(source=RunSource.MANUAL))
        r = await c.delete(f"/v1/workspaces/{ws}/members/{p['B'].user_id}", headers=owner)
        assert r.is_success, r.text
        assert (await runner.get(run.id)).reason_code == "creator_left"
        assert (await c.get(base, headers=owner)).json()["status_reason_code"] == "creator_left"
        assert (await c.post(base + "/enable", headers=owner)).status_code == 409
        r = await c.post(base + "/take-over", headers=owner)
        assert r.json()["status"] == "paused" and r.json()["can_set_visibility"]
        assert (await c.get(base + "/secrets/webhook", headers=owner)).json()["url_path"] != path
        assert (await c.post(path, json={})).status_code == 404
