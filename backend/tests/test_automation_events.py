"""An automation's live channel (spec 006 T018, R13, Constitution IV)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from armarius.presentation.api.events import automation_events
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, report, take
from tests.support.people import team


class _Request:
    query_params: dict[str, str] = {}
    headers: dict[str, str] = {}

    async def is_disconnected(self) -> bool:
        return False


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _frames(body: str) -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    event = None
    for line in body.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and event:
            out.append((event, json.loads(line.split(":", 1)[1].strip())))
    return out


async def test_every_move_of_a_run_is_on_the_automations_channel():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)
        run = await app.state.container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL)
        )
        [g] = await take(mb)
        await report(mb, g, "Xong.")
        r = await c.get(f"/v1/automations/{made['id']}/events?live=0", headers=p["B"].headers)
        assert r.status_code == 200
        moves = [d["status"] for e, d in _frames(r.text) if e == "automation.run_changed"]
        assert moves[-2:] == ["running", "completed"]
        assert all(
            d["automation_run_id"] == str(run.id)
            for e, d in _frames(r.text)
            if e == "automation.run_changed"
        )
        # The workspace hears that something changed, never what.
        w = await c.get(f"/v1/workspaces/{ws}/events?live=0", headers=p["K"].headers)
        changed = [d for e, d in _frames(w.text) if e == "automation.changed"]
        assert {"automation_id": made["id"]} in changed
        # Somebody who may not see the automation cannot open its channel.
        r = await c.get(f"/v1/automations/{made['id']}/events?live=0", headers=p["K"].headers)
        assert r.status_code == 404


async def test_a_viewers_stream_closes_within_a_second_when_it_is_made_private():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb, visibility="workspace")
        container = app.state.container

        async def opened(person: str):  # noqa: ANN202
            response = await automation_events(
                UUID(made["id"]), _Request(), container, SimpleNamespace(id=p[person].user_id)
            )
            stream = response.body_iterator
            return stream, asyncio.ensure_future(stream.__anext__())

        k_stream, k_next = await opened("K")
        a_stream, a_next = await opened("A")
        await asyncio.sleep(0.05)
        r = await c.patch(
            f"/v1/automations/{made['id']}", headers=p["B"].headers, json={"visibility": "private"}
        )
        assert r.status_code == 200
        # K is told, and then the stream ends.
        frame = await asyncio.wait_for(k_next, timeout=1.0)
        assert frame["event"] == "automation.access_revoked"
        try:
            await asyncio.wait_for(k_stream.__anext__(), timeout=1.0)
            closed = False
        except StopAsyncIteration:
            closed = True
        assert closed, "a viewer kept hearing an automation made private"
        # A, an owner, still manages it and keeps listening.
        frame = await asyncio.wait_for(a_next, timeout=1.0)
        assert frame["event"] == "automation.access_revoked"
        following = asyncio.ensure_future(a_stream.__anext__())
        await container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL)
        )
        frame = await asyncio.wait_for(following, timeout=2.0)
        assert frame["event"] == "automation.run_changed"
        await a_stream.aclose()
