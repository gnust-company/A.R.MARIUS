"""Running a Basic automation: the queue, the start, the ending (spec 006 T015, R3, R5)."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from armarius.application.use_cases.automation_runner import AutomationRunner, Trigger
from armarius.domain.entities.automation import AutomationRunStatus, RunSource
from armarius.domain.entities.run import RunStatus
from armarius.infrastructure.daemon.models import MachineModel, RunClaimModel, WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.automations import SettableClock, a_basic_automation, report, take
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _one_automation() -> tuple[UUID, str]:
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)
    return UUID(made["id"]), mb


def _runner(**kwargs) -> AutomationRunner:  # noqa: ANN003
    container = app.state.container
    runner = AutomationRunner(
        container.uow_factory,
        container.registry,
        stop_runs=container.wake_engine.stop_runs,
        **kwargs,
    )
    return runner


async def _status(run_id: UUID):  # noqa: ANN202
    async with app.state.container.uow_factory() as uow:
        return await uow.automation_runs.get(run_id)


async def test_the_result_is_the_last_message_not_all_of_them_joined():
    automation_id, mb = await _one_automation()
    runner = app.state.container.automation_runner
    run = await runner.enqueue(automation_id, Trigger(source=RunSource.MANUAL))
    [g] = await take(mb)
    await report(mb, g, "Để tôi tìm nguồn…", "Đã đọc 5 bài.", "Bản tin: giá điện mặt trời giảm.")
    done = await _status(run.id)
    assert done.status is AutomationRunStatus.COMPLETED
    assert done.output_text == "Bản tin: giá điện mặt trời giảm."


async def test_a_run_that_said_nothing_completes_with_an_empty_result():
    automation_id, mb = await _one_automation()
    run = await app.state.container.automation_runner.enqueue(
        automation_id, Trigger(source=RunSource.MANUAL)
    )
    [g] = await take(mb)
    await report(mb, g)
    done = await _status(run.id)
    assert done.status is AutomationRunStatus.COMPLETED and done.output_text == ""


async def test_a_failed_agent_run_fails_the_automation_run_and_keeps_what_was_said():
    automation_id, mb = await _one_automation()
    run = await app.state.container.automation_runner.enqueue(
        automation_id, Trigger(source=RunSource.MANUAL)
    )
    [g] = await take(mb)
    await report(mb, g, "Bắt đầu…", status=RunStatus.FAILED, error="quota exceeded")
    done = await _status(run.id)
    assert done.status is AutomationRunStatus.FAILED
    assert done.reason_code == "agent_run_failed"
    assert done.output_text == "Bắt đầu…"


async def test_two_webhooks_that_overlap_run_one_after_the_other():
    automation_id, mb = await _one_automation()
    runner = app.state.container.automation_runner
    first = await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))
    second = await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))
    assert first.status is AutomationRunStatus.RUNNING
    assert second.status is AutomationRunStatus.QUEUED
    # One run at a time: the machine is offered only the first.
    [g1] = await take(mb)
    assert await take(mb) == []
    await report(mb, g1, "Xong lượt một.")
    assert (await _status(second.id)).status is AutomationRunStatus.RUNNING
    [g2] = await take(mb)
    await report(mb, g2, "Xong lượt hai.")
    assert (await _status(first.id)).output_text == "Xong lượt một."
    assert (await _status(second.id)).output_text == "Xong lượt hai."


async def test_a_schedule_that_finds_a_run_still_open_is_skipped():
    automation_id, _mb = await _one_automation()
    runner = app.state.container.automation_runner
    await runner.enqueue(automation_id, Trigger(source=RunSource.MANUAL))
    tick = await runner.enqueue(automation_id, Trigger(source=RunSource.SCHEDULE))
    assert tick.status is AutomationRunStatus.SKIPPED
    assert tick.reason_code == "previous_still_running"


async def test_a_full_queue_skips_the_next_trigger():
    automation_id, _mb = await _one_automation()
    runner = _runner(queue_limit=2)
    await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))  # running
    await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))  # queued 1
    await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))  # queued 2
    over = await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))
    assert over.status is AutomationRunStatus.SKIPPED and over.reason_code == "queue_full"


async def test_a_machine_gone_quiet_skips_the_run_at_its_start():
    automation_id, mb = await _one_automation()
    async with get_sessionmaker()() as s:
        place = await s.get(WorkplaceModel, UUID(mb))
        await s.execute(
            update(MachineModel)
            .where(MachineModel.id == place.machine_id)
            .values(last_heartbeat_at=utcnow() - timedelta(minutes=10))
        )
        await s.commit()
    run = await app.state.container.automation_runner.enqueue(
        automation_id, Trigger(source=RunSource.MANUAL)
    )
    assert run.status is AutomationRunStatus.SKIPPED
    assert run.reason_code == "runtime_offline"
    async with app.state.container.uow_factory() as uow:
        assert await uow.runs.list_by_automation_run(run.id) == []


async def test_a_run_past_sixty_minutes_is_cut():
    automation_id, mb = await _one_automation()
    clock = SettableClock()
    runner = _runner(clock=clock)
    run = await runner.enqueue(automation_id, Trigger(source=RunSource.MANUAL))
    [g] = await take(mb)
    clock.advance(minutes=59)
    assert await runner.sweep_timeouts() == []
    clock.advance(minutes=2)
    assert await runner.sweep_timeouts() == [run.id]
    cut = await _status(run.id)
    assert cut.status is AutomationRunStatus.FAILED
    assert cut.reason_code == "automation_run_timeout"
    async with app.state.container.uow_factory() as uow:
        [agent_run] = await uow.runs.list_by_automation_run(run.id)
    assert agent_run.status is RunStatus.FAILED
    # The machine is told to stop: its hold on the run is gone.
    async with get_sessionmaker()() as s:
        assert await s.get(RunClaimModel, g.run_id) is None


async def test_cancelling_a_running_run_stops_it_and_starts_the_next():
    automation_id, mb = await _one_automation()
    runner = app.state.container.automation_runner
    first = await runner.enqueue(automation_id, Trigger(source=RunSource.MANUAL))
    second = await runner.enqueue(automation_id, Trigger(source=RunSource.MANUAL))
    await take(mb)
    cancelled = await runner.cancel(first.id)
    assert cancelled.status is AutomationRunStatus.CANCELLED
    assert cancelled.reason_code == "cancelled_by_user"
    assert (await _status(second.id)).status is AutomationRunStatus.RUNNING


async def test_triggers_landing_together_never_overfill_the_queue():
    """Review PR #326: the queue count and the insert happen under one lock (FR-052)."""
    import asyncio

    automation_id, _mb = await _one_automation()
    runner = _runner(queue_limit=2)
    await runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK))  # running
    landed = await asyncio.gather(
        *(runner.enqueue(automation_id, Trigger(source=RunSource.WEBHOOK)) for _ in range(5))
    )
    statuses = sorted(r.status.value for r in landed)
    assert statuses == ["queued", "queued", "skipped", "skipped", "skipped"]
    assert all(r.reason_code == "queue_full" for r in landed if r.status.value == "skipped")
