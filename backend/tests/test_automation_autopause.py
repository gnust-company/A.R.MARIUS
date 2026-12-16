"""Seven-day failure threshold, FR-065."""

from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.automation import AutomationRun, AutomationRunStatus
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation
from tests.support.people import team


@pytest.mark.parametrize(
    ("count", "failed", "paused"),
    [(49, 49, False), (50, 45, True), (50, 44, False), (50, 50, True), (100, 89, False)],
)
async def test_threshold(count: int, failed: int, paused: bool):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        place = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        a = await a_basic_automation(c, p["B"].headers, ws, place)
        container = app.state.container
        now = utcnow()
        async with container.uow_factory() as uow:
            for n in range(count):
                status = AutomationRunStatus.FAILED if n < failed else AutomationRunStatus.COMPLETED
                run = AutomationRun(
                    automation_id=UUID(a["id"]),
                    workspace_id=UUID(str(ws)),
                    created_at=now,
                    trigger_at=now,
                    finished_at=now,
                    status=status,
                )
                await uow.automation_runs.add(run)
            await uow.commit()
        await container.automation_runner._ended(run)
        detail = (await c.get(f"/v1/automations/{a['id']}", headers=p["B"].headers)).json()
        assert (detail["status_reason_code"] == "failing_too_often") is paused
        items = await container.inbox.list_for(str(p["B"].user_id))
        assert any(item.kind == "automation_paused" for item in items) is paused
