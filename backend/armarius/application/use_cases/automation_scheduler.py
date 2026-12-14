"""The schedule loop (spec 006, R4).

Every 15 seconds: take the active scheduled automations whose `next_run_at` has come, move each
one's `next_run_at` on with a compare-and-swap, and start a run for each one this loop moved.
Only the sweep that moved the time starts the run, so two sweeps — or, one day, two servers —
never fire the same scheduled time twice.

A time more than two minutes late is not run late. The server was down or the machine stalled,
and a 08:00 daily report sent at 11:40 is not the report anyone wanted; the lost times are
written down as one skipped run with how many were lost (FR-041), and the schedule carries on
from now.

The same loop cuts runs past their time limit (FR-034): one clock, one place to read it.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from datetime import datetime, timedelta

from armarius.application.use_cases.automation_runner import AutomationRunner, Trigger
from armarius.application.use_cases.automations import next_run_for, upcoming
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.automation import Automation, RunSource
from armarius.shared.clock import utcnow
from armarius.shared.logging import get_logger

logger = get_logger(__name__)

#: How often the loop looks (R4). With the start, a run begins within ~20 s of its time.
TICK_SECONDS = 15
#: Later than this and a scheduled time is recorded as missed, not run (FR-041).
MISSED_AFTER = timedelta(minutes=2)
#: Most lost times counted for one gap; past this the number only says "a lot".
_COUNT_CAP = 1000


class AutomationScheduler:
    def __init__(
        self,
        uow_factory: UowFactory,
        runner: AutomationRunner,
        *,
        clock: Callable[[], datetime] = utcnow,
        interval_seconds: float = TICK_SECONDS,
        missed_after: timedelta = MISSED_AFTER,
    ) -> None:
        self._uow = uow_factory
        self._runner = runner
        self._now = clock
        self._interval = interval_seconds
        self._missed_after = missed_after
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        # Workflow runs the server left mid-walk go on from their last block result (R9).
        try:
            await self._runner.resume()
        except Exception:  # pragma: no cover - a failed resume must not stop the schedule
            logger.exception("could not resume workflow runs")
        while True:
            try:
                await self.sweep()
            except Exception:  # pragma: no cover - a bad tick must not kill the loop
                logger.exception("automation schedule sweep failed")
            await asyncio.sleep(self._interval)

    async def sweep(self) -> int:
        """One pass: fire what is due, record what was missed, cut what overran. Returns how many
        scheduled times this pass claimed."""
        now = self._now()
        async with self._uow() as uow:
            due = list(await uow.automations.next_due(now))
        claimed = 0
        for a in due:
            try:
                if await self._fire(a, now):
                    claimed += 1
            except Exception:
                logger.exception("could not fire automation %s", a.id)
        await self._runner.sweep_timeouts()
        return claimed

    async def _fire(self, a: Automation, now: datetime) -> bool:
        planned = a.next_run_at
        if planned is None:
            return False
        async with self._uow() as uow:
            won = await uow.automations.swap_next_run(
                a.id, expected=planned, new=next_run_for(a, now)
            )
            await uow.commit()
        if not won:
            return False
        if now - planned > self._missed_after:
            await self._runner.record_missed(
                a.id, trigger_at=planned, missed_count=_times_between(a, planned, now)
            )
        else:
            await self._runner.enqueue(
                a.id, Trigger(source=RunSource.SCHEDULE, trigger_at=planned)
            )
        return True


def _times_between(a: Automation, first: datetime, now: datetime) -> int:
    """How many scheduled times fell in `[first, now]` — `first` itself included."""
    if not a.cron:
        return 1
    count = 1
    after = first
    while count < _COUNT_CAP:
        nxt = upcoming(a.cron, a.timezone, after=after, count=1)[0]
        if nxt > now:
            break
        count += 1
        after = nxt
    return count
