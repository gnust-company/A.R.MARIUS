"""The inbox letter about how a run ended (spec 006 T020, FR-076, R12)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.domain.entities.run import RunStatus
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, report, take
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _about(letters: list[dict], automation_id: str) -> list[dict]:
    return [x for x in letters if x.get("automation_id") == automation_id]


async def test_the_creator_gets_a_letter_for_each_ending_and_it_opens_the_run():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)
        runner = app.state.container.automation_runner

        done = await runner.enqueue(UUID(made["id"]), Trigger(source=RunSource.MANUAL))
        [g] = await take(mb)
        await report(mb, g, "Bản tin hôm nay.")
        failed = await runner.enqueue(UUID(made["id"]), Trigger(source=RunSource.WEBHOOK))
        [g] = await take(mb)
        await report(mb, g, "Bắt đầu…", status=RunStatus.FAILED, error="quota")
        third = await runner.enqueue(UUID(made["id"]), Trigger(source=RunSource.MANUAL))
        await runner.enqueue(UUID(made["id"]), Trigger(source=RunSource.SCHEDULE))  # skipped too
        [g] = await take(mb)
        await report(mb, g, "Xong.")

        letters = _about((await c.get("/v1/inbox", headers=p["B"].headers)).json(), made["id"])
        assert len(letters) == 4
        by_run = {x["automation_run_id"]: x for x in letters}
        assert {str(done.id), str(failed.id), str(third.id)} <= set(by_run)
        first = by_run[str(done.id)]
        assert first["kind"] == "automation_run_ended"
        assert first["title"] == made["name"]
        assert first["project_id"] is None
        assert first["attempt_dossier"]["automation_run"] == {
            "source": "manual",
            "status": "completed",
            "reason_code": None,
            "reason_params": None,
            "file_count": 0,
        }
        assert by_run[str(failed.id)]["attempt_dossier"]["automation_run"]["reason_code"] == (
            "agent_run_failed"
        )
        statuses = sorted(x["attempt_dossier"]["automation_run"]["status"] for x in letters)
        assert statuses == ["completed", "completed", "failed", "skipped"]

        # Nobody else in the workspace hears about B's automation — not even an owner.
        for other in ("A", "K"):
            theirs = (await c.get("/v1/inbox", headers=p[other].headers)).json()
            assert _about(theirs, made["id"]) == []

        # B closes it like any letter.
        closed = await c.post(f"/v1/inbox/{first['id']}/resolve", headers=p["B"].headers)
        assert closed.status_code == 200 and closed.json()["status"] == "resolved"


async def test_a_cancelled_run_sends_no_letter():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)
        run = await app.state.container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL)
        )
        await app.state.container.automation_runner.cancel(run.id)
        letters = (await c.get("/v1/inbox", headers=p["B"].headers)).json()
        assert _about(letters, made["id"]) == []


async def test_a_letter_about_a_run_is_never_reminded_about():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)
        await app.state.container.automation_runner.enqueue(
            UUID(made["id"]), Trigger(source=RunSource.MANUAL)
        )
        [g] = await take(mb)
        await report(mb, g, "Xong.")
        inbox = app.state.container.inbox
        await inbox.send_due_reminders(now=utcnow() + timedelta(days=30))
        [letter] = _about((await c.get("/v1/inbox", headers=p["B"].headers)).json(), made["id"])
        assert letter["reminder_tier"] == 0
