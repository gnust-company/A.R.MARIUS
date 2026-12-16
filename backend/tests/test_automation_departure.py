"""Transfer a departed creator's automation, retaining history (FR-062)."""

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation, a_workflow, wf_block, wf_wire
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


async def test_takeover_rotates_workflow_api_key_and_keeps_history():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        owner = p["A"].headers
        member = p["B"].headers
        made = await a_workflow(c, member, ws, trigger_mode="webhook", cron=None)
        base = f"/v1/automations/{made['id']}"
        flow = f"/v1/flows/{made['id']}/run"
        graph = {
            "schema": 1,
            "blocks": [wf_block("in", "input"), wf_block("out", "output")],
            "edges": [wf_wire("in", "text", "out", "text")],
        }
        await c.put(base + "/graph", headers=member, json={"graph": graph})
        assert (await c.post(base + "/enable", headers=member)).is_success
        await c.put(base + "/api", headers=member, json={"enabled": True})

        async def api_headers(headers):
            secret = await c.get(base + "/secrets/api_key", headers=headers)
            return {"x-api-key": secret.json()["value"]}

        old = await api_headers(member)
        body = {"input_value": "hello"}
        ran = await c.post(flow, headers=old, json=body)
        assert ran.status_code == 200
        await c.delete(f"/v1/workspaces/{ws}/members/{p['B'].user_id}", headers=owner)
        assert (await c.post(flow, headers=old, json=body)).status_code == 409
        takeover = await c.post(base + "/take-over", headers=owner)
        assert takeover.json()["status"] == "paused"
        assert takeover.json()["live_graph"] == graph
        new = await api_headers(owner)
        assert old != new
        assert (await c.post(flow, headers=old, json=body)).status_code == 404
        assert (await c.post(flow, headers=new, json=body)).status_code == 409
        assert (await c.post(base + "/enable", headers=owner)).is_success
        history = await c.get(flow + "s/" + ran.json()["run_id"], headers=new)
        assert history.json()["output_text"] == "hello"
        assert (await c.post(flow, headers=new, json=body)).status_code == 200
