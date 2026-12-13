"""The schedule loop (spec 006 T016, R4)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from armarius.application.use_cases.automation_runner import AutomationRunner
from armarius.application.use_cases.automation_scheduler import AutomationScheduler
from armarius.domain.entities.automation import AutomationRunStatus, RunSource
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import AutomationModel
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import SettableClock, a_basic_automation, report, take
from tests.support.people import team


async def _scheduled(cron: str, first: datetime) -> tuple[UUID, str]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb, cron=cron, timezone="UTC")
    async with get_sessionmaker()() as s:
        await s.execute(
            update(AutomationModel)
            .where(AutomationModel.id == UUID(made["id"]))
            .values(next_run_at=first)
        )
        await s.commit()
    return UUID(made["id"]), mb


def _loop(clock: SettableClock) -> AutomationScheduler:
    container = app.state.container
    runner = AutomationRunner(
        container.uow_factory,
        container.registry,
        stop_runs=container.wake_engine.stop_runs,
        clock=clock,
    )
    return AutomationScheduler(container.uow_factory, runner, clock=clock)


async def _runs(automation_id: UUID):  # noqa: ANN202
    async with app.state.container.uow_factory() as uow:
        return list(reversed(await uow.automation_runs.list_by_automation(automation_id)))


async def test_every_minute_for_three_minutes_is_three_runs():
    start = datetime(2026, 12, 14, 1, 0, tzinfo=UTC)
    automation_id, mb = await _scheduled("* * * * *", start)
    clock = SettableClock(start)
    loop = _loop(clock)
    for minute in range(3):
        clock.set(start.replace(minute=minute, second=5))
        assert await loop.sweep() == 1
        # The machine does each run before the next minute comes round.
        [g] = await take(mb)
        await report(mb, g, f"Bản tin phút {minute}.")
        # A second sweep in the same minute finds nothing due.
        assert await loop.sweep() == 0
    runs = await _runs(automation_id)
    assert [r.source for r in runs] == [RunSource.SCHEDULE] * 3
    assert [r.status for r in runs] == [AutomationRunStatus.COMPLETED] * 3
    assert [r.trigger_at.minute for r in runs] == [0, 1, 2]


async def test_two_times_lost_while_the_server_was_down_are_one_missed_row():
    # Hourly; due at 08:00, the server comes back at 09:05 — 08:00 and 09:00 were both lost.
    due = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
    automation_id, _mb = await _scheduled("0 * * * *", due)
    clock = SettableClock(datetime(2026, 12, 14, 9, 5, tzinfo=UTC))
    assert await _loop(clock).sweep() == 1
    [missed] = await _runs(automation_id)
    assert missed.status is AutomationRunStatus.SKIPPED
    assert missed.reason_code == "schedule_missed"
    assert missed.missed_count == 2
    async with app.state.container.uow_factory() as uow:
        a = await uow.automations.get(automation_id)
    # The schedule carries on from now; nothing is run late.
    assert a.next_run_at == datetime(2026, 12, 14, 10, 0, tzinfo=UTC)
    async with app.state.container.uow_factory() as uow:
        assert await uow.runs.list_by_automation_run(missed.id) == []


async def test_a_minute_late_is_still_run():
    due = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
    automation_id, _mb = await _scheduled("0 * * * *", due)
    clock = SettableClock(datetime(2026, 12, 14, 8, 1, 30, tzinfo=UTC))
    assert await _loop(clock).sweep() == 1
    [run] = await _runs(automation_id)
    assert run.status is AutomationRunStatus.RUNNING


async def test_two_sweeps_at_once_start_one_run():
    due = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
    automation_id, _mb = await _scheduled("0 * * * *", due)
    clock = SettableClock(datetime(2026, 12, 14, 8, 0, 10, tzinfo=UTC))
    claimed = await asyncio.gather(_loop(clock).sweep(), _loop(clock).sweep())
    assert sorted(claimed) == [0, 1]
    assert len(await _runs(automation_id)) == 1


async def test_a_paused_automation_is_not_fired():
    due = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
    automation_id, _mb = await _scheduled("0 * * * *", due)
    async with get_sessionmaker()() as s:
        await s.execute(
            update(AutomationModel)
            .where(AutomationModel.id == automation_id)
            .values(status="paused")
        )
        await s.commit()
    clock = SettableClock(datetime(2026, 12, 14, 8, 0, 10, tzinfo=UTC))
    assert await _loop(clock).sweep() == 0
    assert await _runs(automation_id) == []
