"""A run with no agent goes the whole way: shelf, machine, packet, record, close (spec 006 T056).

An automation's run is a `runs` row with no agent (R1). The four places of the run path that
used to assume an agent are walked here in order, through the daemon's own doors:

1. dispatch puts it on the shelf of the automation's place;
2. the packet carries the automation's skills and options, and none of the built-ins;
3. the machine takes it, reports it, and ends it — and the run closes;
4. the run's token opens no `/agent/*` door, since every one of them needs an agent.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import AutomationRunStatus, RunSource
from armarius.domain.entities.run import RunStatus
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, report, take
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_a_run_with_no_agent_goes_the_whole_way_and_its_token_opens_no_agent_door():
    container = app.state.container
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        skill = await c.post(
            f"/v1/workspaces/{ws}/skills/manual",
            headers=p["A"].headers,
            json={"name": "Đọc nguồn tin", "description": "Cách đọc nguồn tin"},
        )
        assert skill.status_code == 201, skill.text
        made = await a_basic_automation(c, p["B"].headers, ws, mb, skill_ids=[skill.json()["id"]])
        agents_before = len(
            (await c.get(f"/v1/workspaces/{ws}/mariuses", headers=p["A"].headers)).json()
        )

        run = await container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL, started_by_user_id=p["B"].user_id)
        )
        assert run.status is AutomationRunStatus.RUNNING

        granted = await take(mb)
        assert len(granted) == 1
        g = granted[0]
        assert g.marius_id is None and g.task_id is None and g.project_id is None
        # The person's words first, the English frame under them.
        assert g.prompt.startswith(made["prompt"])
        assert "This run was started by an Armarius automation" in g.prompt
        # Exactly the automation's skill: no built-in rides along.
        assert [s.name for s in g.skills] == [skill.json()["slug"]]

        # Every `/agent/*` door needs an agent; this token has none behind it.
        me = await c.get("/agent/me", headers={"Authorization": f"Bearer {g.run_token}"})
        assert me.status_code == 404
        assert me.json()["code"] == "run_not_found"

        await report(mb, g, "Đang đọc tin…", "Bản tin hôm nay: trời nắng.")

        async with container.uow_factory() as uow:
            agent_runs = await uow.runs.list_by_automation_run(run.id)
            closed = await uow.automation_runs.get(run.id)
            wake = await uow.wakeups.get_for_run(agent_runs[0].id)
        assert [r.status for r in agent_runs] == [RunStatus.COMPLETED]
        assert agent_runs[0].marius_id is None
        assert wake is not None and str(wake.status) == "done"
        assert closed is not None and closed.status is AutomationRunStatus.COMPLETED
        # The last thing said, not everything said (R3).
        assert closed.output_text == "Bản tin hôm nay: trời nắng."

        # Nothing about this made an agent.
        after = (await c.get(f"/v1/workspaces/{ws}/mariuses", headers=p["A"].headers)).json()
        assert len(after) == agents_before
