"""Spec 006 T057. Losing access closes even an idle run trace."""

import asyncio
from types import SimpleNamespace
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.infrastructure.events.topic_bus import patron_topic
from armarius.infrastructure.events.workspace_trace import EVENT_MEMBERSHIP_REVOKED
from armarius.main import app
from armarius.presentation.api.trace import stream_run_events
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, take
from tests.support.people import team


class Request:
    async def is_disconnected(self) -> bool:
        return False


async def test_private_then_membership_revoked():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb, visibility="workspace")
        container = app.state.container
        await container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL)
        )
        (job,) = await take(mb)

        async def listen(person: str) -> list:
            response = await stream_run_events(
                job.run_id, Request(), container, SimpleNamespace(id=p[person].user_id)
            )
            return [frame async for frame in response.body_iterator]

        viewer, owner = [asyncio.create_task(listen(person)) for person in ("K", "A")]
        try:
            async with asyncio.timeout(3):
                while len(container.event_bus._subs.get(job.run_id, ())) != 2:  # noqa: ASYNC110
                    await asyncio.sleep(0.01)
            r = await c.patch(
                f"/v1/automations/{made['id']}",
                headers=p["B"].headers,
                json={"visibility": "private"},
            )
            assert r.status_code == 200
            await asyncio.wait_for(viewer, 1)
            assert not owner.done()
            await container.event_bus.publish(job.run_id, {"type": "still_visible"})
            await asyncio.sleep(0.05)
            await container.control_bus.publish(
                patron_topic(p["A"].user_id), EVENT_MEMBERSHIP_REVOKED, {"workspace_id": str(ws)}
            )
            assert "still_visible" in str(await asyncio.wait_for(owner, 1))
            assert not container.event_bus._subs.get(job.run_id)
        finally:
            viewer.cancel()
            owner.cancel()
            await asyncio.gather(viewer, owner, return_exceptions=True)
