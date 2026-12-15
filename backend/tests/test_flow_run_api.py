"""Workflow API contract, FR-042 through FR-046."""

import asyncio
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from armarius.domain.entities.run import RunStatus
from armarius.infrastructure.database.engine import get_engine
from armarius.main import app
from armarius.shared.config import settings
from tests.support.agents import ready_workplace
from tests.support.automations import (
    a_basic_automation,
    a_workflow,
    lines_graph,
    report,
    take,
    wf_block,
    wf_wire,
)
from tests.support.people import team


async def test_workflow_api():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        b = p["B"].headers
        made = await a_workflow(c, b, ws)
        base = f"/v1/automations/{made['id']}"
        url = f"/v1/flows/{made['id']}/run"
        body = {"input_value": "hello"}
        assert (await c.post(url, json=body)).status_code == 404
        assert (await c.put(base + "/api", headers=b, json={"enabled": True})).status_code == 200
        key = (await c.get(base + "/secrets/api_key", headers=b)).json()["value"]
        headers = {"x-api-key": key}
        assert (await c.post(url, json=body, headers=headers)).status_code == 409
        graph = {
            "schema": 1,
            "blocks": [wf_block("i", "input"), wf_block("o", "output")],
            "edges": [wf_wire("i", "text", "o", "text")],
        }
        await c.put(base + "/graph", headers=b, json={"graph": graph})
        assert (await c.post(base + "/enable", headers=b)).status_code == 200
        r = await c.post(url, json=body, headers=headers)
        assert r.status_code == 200, r.text
        assert r.json()["output_text"] == "hello"
        get = url + "s/" + r.json()["run_id"]
        assert (await c.get(get, headers=headers)).json() == r.json()
        assert (await c.get(url + "s/" + str(uuid4()), headers=headers)).status_code == 404
        assert (
            await c.post(url, json=body, headers={**headers, "Accept": "text/plain"})
        ).text == "hello"
        assert (
            await c.post(url, json={"input_value": "á" * 33000}, headers=headers)
        ).status_code == 422
        rotated = await c.post(base + "/secrets/api_key/rotate", headers=b)
        assert rotated.headers["cache-control"] == "no-store"
        assert (await c.get(get, headers=headers)).status_code == 404
        current = {"x-api-key": rotated.json()["value"]}
        await c.put(base + "/api", headers=b, json={"enabled": False})
        assert (await c.get(get, headers=current)).status_code == 404
        await c.put(base + "/api", headers=b, json={"enabled": True})
        new = (await c.get(base + "/secrets/api_key", headers=b)).json()["value"]
        await c.post(base + "/archive", headers=b)
        assert (await c.post(url, json=body, headers={"x-api-key": new})).status_code == 404
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        basic = await a_basic_automation(c, b, ws, mb)
        assert (
            await c.put(f"/v1/automations/{basic['id']}/api", headers=b, json={"enabled": True})
        ).status_code == 422


async def test_flow_timeout_and_notification(monkeypatch: pytest.MonkeyPatch):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        b = p["B"].headers
        made = await a_workflow(c, b, ws)
        base = f"/v1/automations/{made['id']}"
        url = f"/v1/flows/{made['id']}/run"
        await c.put(base + "/graph", headers=b, json={"graph": lines_graph(mb)})
        await c.post(base + "/enable", headers=b)
        await c.put(base + "/api", headers=b, json={"enabled": True})
        key = (await c.get(base + "/secrets/api_key", headers=b)).json()["value"]
        headers = {"x-api-key": key, "accept": "text/plain"}
        monkeypatch.setattr(settings, "flow_wait_seconds", 0.01)
        r = await c.post(url, headers=headers, json={"input_value": "hello"})
        assert r.status_code == 202
        (job,) = await take(mb)
        await report(mb, job, "done")
        assert (await c.get(url + "s/" + r.text, headers=headers)).text == "done"
        monkeypatch.setattr(settings, "flow_wait_seconds", 3)
        pending = asyncio.create_task(c.post(url, headers=headers, json={"input_value": "hello"}))
        async with asyncio.timeout(2):
            while not (jobs := await take(mb)):  # noqa: ASYNC110
                await asyncio.sleep(0.02)
        engine = get_engine().sync_engine
        queries = []

        def capture(*args):
            queries.append(args[2])

        # Let enqueue finish, then measure an idle interval before the terminal event.
        await asyncio.sleep(0.05)
        event.listen(engine, "before_cursor_execute", capture)
        try:
            await asyncio.sleep(0.25)
            assert not queries
        finally:
            event.remove(engine, "before_cursor_execute", capture)
        await report(mb, jobs[0], "done again")
        assert (await pending).text == "done again"
        monkeypatch.setattr(settings, "flow_wait_seconds", 0.01)
        running = await c.post(url, headers={"x-api-key": key}, json={"input_value": "hello"})
        assert running.status_code == 202
        (job,) = await take(mb)
        await report(mb, job, status=RunStatus.FAILED, error="unavailable")
        path = url + "s/" + running.json()["run_id"]
        failure = await c.get(path, headers=headers)
        assert failure.status_code == 502 and failure.text == "failed:block_failed"
        assert (await c.get(path, headers={"x-api-key": key})).json()["status"] == "failed"


async def test_flow_budget_per_workflow():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        b = p["B"].headers
        made = await a_workflow(c, b, p["A"].personal_workspace_id)
        base = f"/v1/automations/{made['id']}"
        await c.put(base + "/api", headers=b, json={"enabled": True})
        key = (await c.get(base + "/secrets/api_key", headers=b)).json()["value"]
        for _ in range(59):
            assert not app.state.container.automations._api_limit.charge(made["id"])
        url = f"/v1/flows/{made['id']}/run"
        for expected in (409, 429):
            reply = await c.post(url, headers={"x-api-key": key}, json={"input_value": "hello"})
            assert reply.status_code == expected, reply.text
