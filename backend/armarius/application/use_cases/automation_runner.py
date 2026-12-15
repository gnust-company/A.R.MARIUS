"""Running automations: the queue, the start, the ending (spec 006, R2, R3, R5).

One automation runs one run at a time. A trigger that arrives while a run is open is either
skipped (a schedule: cron's own habit) or queued (anything a person or an outside system sent:
a webhook must not be dropped). `advance` is the only thing that starts a run, and it does so
under a lock on the automation's row, so two triggers landing together cannot start two runs.

A run of a Basic automation is one `runs` row with **no agent** (R1): it is sent straight to the
place the automation chose, and the place is checked when the run starts, not when it was asked
for — a machine that was online at 08:00 and is gone by the time the queue reaches it is a
skipped run, not a run that hangs.

A run of a Workflow walks its graph one block at a time (R9). The places of **all** its Agent
blocks are checked when it starts (FR-037), so a run never stops halfway for a machine that was
already gone. Each step is a pure walk (`workflow_walk`) over the block results written so far;
an Agent block sends one `runs` row and the walk resumes when that run ends.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from armarius.application.ports.adapter import AdapterRegistry, ExecContext
from armarius.application.use_cases.run_reply import last_said_in
from armarius.application.use_cases.types import UowFactory
from armarius.application.use_cases.workflow_walk import Ask, End, RunFacts, Walk
from armarius.domain.entities.automation import (
    AutomationKind,
    AutomationRun,
    AutomationRunStatus,
    AutomationStatus,
    BlockResult,
    BlockStatus,
    RunSource,
)
from armarius.domain.entities.run import ACTIVE_RUN_STATUSES, Run, RunStatus, WakeSource
from armarius.domain.entities.wakeup import WakeupRequest, WakeupStatus
from armarius.domain.services import automation_prompt, workflow_graph
from armarius.domain.services.workflow_graph import BlockType, GraphInvalid
from armarius.shared.clock import utcnow
from armarius.shared.errors import Conflict, NotFound
from armarius.shared.logging import get_logger

logger = get_logger(__name__)

#: Most runs one automation may have waiting (FR-052).
QUEUE_LIMIT = 20
#: Whether a Basic run is told it may hand back files. The `automation publish` tool reaches the
#: daemon with T022; until then a run is not told about a tool it does not have.
BASIC_CAN_PUBLISH_FILES = True
#: Longest one automation run may take, waiting for a slot included (FR-034).
RUN_TIME_LIMIT = timedelta(minutes=60)


class ReasonCode:
    """Why a run ended the way it did. Codes, never sentences (Constitution VII)."""

    PREVIOUS_STILL_RUNNING = "previous_still_running"
    QUEUE_FULL = "queue_full"
    PLACE_OFFLINE = "runtime_offline"
    PLACE_GONE = "runtime_gone"
    AGENT_RUN_FAILED = "agent_run_failed"
    TIMEOUT = "automation_run_timeout"
    CANCELLED_BY_USER = "cancelled_by_user"
    SCHEDULE_MISSED = "schedule_missed"
    AUTOMATION_PAUSED = "automation_paused"
    GRAPH_INVALID = "workflow_invalid"


@dataclass(frozen=True)
class Trigger:
    """What started a run, and what came in with it."""

    source: RunSource
    started_by_user_id: UUID | None = None
    trigger_at: datetime | None = None
    input_text: str | None = None
    input_payload: Any = None
    event: str | None = None
    action: str | None = None
    delivery_id: UUID | None = None


RunListener = Callable[[AutomationRun], Awaitable[None]]
BlockListener = Callable[[AutomationRun, BlockResult], Awaitable[None]]
StopRuns = Callable[..., Awaitable[Any]]


class AutomationRunner:
    def __init__(
        self,
        uow_factory: UowFactory,
        registry: AdapterRegistry,
        *,
        stop_runs: StopRuns | None = None,
        clock: Callable[[], datetime] = utcnow,
        queue_limit: int = QUEUE_LIMIT,
        time_limit: timedelta = RUN_TIME_LIMIT,
    ) -> None:
        self._uow = uow_factory
        self._registry = registry
        self._stop_runs = stop_runs
        self._now = clock
        self._queue_limit = queue_limit
        self._time_limit = time_limit
        # Told of every change to a run: the screen's live channel (T018).
        self._on_change: list[RunListener] = []
        # Told once, when a run reaches an ending a person should hear about (T020).
        self._on_end: list[RunListener] = []
        # Told of every block result a Workflow run writes: the canvas (T037).
        self._on_block: list[BlockListener] = []
        # One lock per automation for what must read and write as one step: counting the queue
        # before adding to it, and checking nothing runs before starting. The row lock does this
        # on Postgres; this does it on SQLite, which ignores FOR UPDATE, and costs nothing on a
        # single server process (review of PR #326).
        self._locks: dict[UUID, asyncio.Lock] = {}

    def _lock(self, automation_id: UUID) -> asyncio.Lock:
        return self._locks.setdefault(automation_id, asyncio.Lock())

    def when_a_run_changes(self, listener: RunListener) -> None:
        self._on_change.append(listener)

    def when_a_run_ends(self, listener: RunListener) -> None:
        self._on_end.append(listener)

    def when_a_block_changes(self, listener: BlockListener) -> None:
        self._on_block.append(listener)

    # ── triggers ─────────────────────────────────────────────────────────────

    async def enqueue(
        self, automation_id: UUID, trigger: Trigger, *, api_digest: str | None = None
    ) -> AutomationRun:
        """Record a trigger as a run — queued, or skipped with its reason — then try to start it."""
        now = self._now()
        async with self._lock(automation_id), self._uow() as uow:
            # Locked like `_start_next`: two triggers landing together must not both count the
            # queue as having room, then both join it (FR-052).
            a = await uow.automations.get_for_update(automation_id)
            if a is None:
                raise NotFound("automation_not_found")
            if trigger.source is RunSource.API:
                if (
                    not a.api_enabled
                    or not api_digest
                    or a.api_key_hash != api_digest
                    or a.status is AutomationStatus.ARCHIVED
                    or a.kind is not AutomationKind.WORKFLOW
                ):
                    raise NotFound("automation_not_found")
            if a.status is AutomationStatus.ARCHIVED:
                raise NotFound("automation_not_found")
            if a.status is AutomationStatus.PAUSED:
                raise Conflict("automation_paused")
            open_runs = await uow.automation_runs.open_runs(automation_id)
            run = AutomationRun(
                automation_id=a.id,
                workspace_id=a.workspace_id,
                source=trigger.source,
                started_by_user_id=trigger.started_by_user_id,
                delivery_id=trigger.delivery_id,
                trigger_at=trigger.trigger_at or now,
                input_text=trigger.input_text,
                input_payload=_payload_of(trigger),
                graph_version=a.graph_version if a.kind is AutomationKind.WORKFLOW else None,
                created_at=now,
            )
            queued = [r for r in open_runs if r.status is AutomationRunStatus.QUEUED]
            if trigger.source is RunSource.SCHEDULE and open_runs:
                _end(run, AutomationRunStatus.SKIPPED, ReasonCode.PREVIOUS_STILL_RUNNING, now)
            elif len(queued) >= self._queue_limit:
                _end(run, AutomationRunStatus.SKIPPED, ReasonCode.QUEUE_FULL, now)
            await uow.automation_runs.add(run)
            await uow.commit()
        await self._changed(run)
        if run.status is AutomationRunStatus.SKIPPED:
            await self._ended(run)
            return run
        await self.advance(automation_id)
        return await self.get(run.id) or run

    async def record_missed(
        self, automation_id: UUID, *, trigger_at: datetime, missed_count: int
    ) -> AutomationRun:
        """One row for every scheduled time lost while the server was down (FR-041)."""
        now = self._now()
        async with self._uow() as uow:
            a = await uow.automations.get(automation_id)
            if a is None:
                raise NotFound("automation_not_found")
            run = AutomationRun(
                automation_id=a.id,
                workspace_id=a.workspace_id,
                source=RunSource.SCHEDULE,
                trigger_at=trigger_at,
                missed_count=missed_count,
                created_at=now,
            )
            _end(
                run,
                AutomationRunStatus.SKIPPED,
                ReasonCode.SCHEDULE_MISSED,
                now,
                params={"missed_count": missed_count},
            )
            await uow.automation_runs.add(run)
            await uow.commit()
        await self._changed(run)
        await self._ended(run)
        return run

    async def get(self, automation_run_id: UUID) -> AutomationRun | None:
        async with self._uow() as uow:
            return await uow.automation_runs.get(automation_run_id)

    # ── the start ────────────────────────────────────────────────────────────

    async def advance(self, automation_id: UUID) -> None:
        """Start the oldest queued run, if nothing is running and the automation is active."""
        while True:
            started = await self._start_next(automation_id)
            if started is None:
                return
            run, dispatch = started
            if dispatch is None:
                # Skipped at the start; the next queued run may still go.
                continue
            if dispatch == "workflow":
                await self.step(run.id)
                return
            await self._hand_over(run, *dispatch)
            return

    async def _start_next(
        self, automation_id: UUID
    ) -> tuple[AutomationRun, tuple[str, ExecContext] | str | None] | None:
        now = self._now()
        async with self._lock(automation_id), self._uow() as uow:
            a = await uow.automations.get_for_update(automation_id)
            if a is None or a.status is not AutomationStatus.ACTIVE:
                await uow.commit()
                return None
            open_runs = await uow.automation_runs.open_runs(automation_id)
            if any(r.status is AutomationRunStatus.RUNNING for r in open_runs):
                await uow.commit()
                return None
            nxt = next((r for r in open_runs if r.status is AutomationRunStatus.QUEUED), None)
            if nxt is None:
                await uow.commit()
                return None
            if a.kind is AutomationKind.WORKFLOW:
                problem = await self._workflow_cannot_start(uow, a)
                if problem is None:
                    nxt.status = AutomationRunStatus.RUNNING
                    nxt.started_at = now
                    nxt.graph = a.live_graph
                    nxt.graph_version = a.graph_version
                    await uow.automation_runs.update(nxt)
                    await uow.commit()
                    await self._changed(nxt)
                    return nxt, "workflow"
                code, params = problem
                _end(nxt, AutomationRunStatus.SKIPPED, code, now, params=params)
                await uow.automation_runs.update(nxt)
                await uow.commit()
                await self._changed(nxt)
                await self._ended(nxt)
                return nxt, None

            placement = (
                await uow.placements.get(a.workspace_id, a.place_id, reachable_now=True)
                if a.place_id
                else None
            )
            if placement is None or not placement.ready:
                code = ReasonCode.PLACE_GONE if placement is None else ReasonCode.PLACE_OFFLINE
                _end(nxt, AutomationRunStatus.SKIPPED, code, now)
                await uow.automation_runs.update(nxt)
                await uow.commit()
                skipped = nxt
            else:
                prompt = automation_prompt.compose(
                    a.prompt or "",
                    source=nxt.source,
                    at=nxt.trigger_at or now,
                    timezone=a.timezone,
                    given=_given(nxt),
                    can_publish_files=BASIC_CAN_PUBLISH_FILES,
                )
                agent_run = Run(
                    adapter_type=placement.carried_by,
                    wake_source=WakeSource.AUTOMATION,
                    trigger_detail="automation",
                    status=RunStatus.QUEUED,
                    automation_run_id=nxt.id,
                    created_at=now,
                )
                nxt.status = AutomationRunStatus.RUNNING
                nxt.started_at = now
                await uow.runs.add(agent_run)
                await uow.wakeups.add(
                    WakeupRequest(
                        source=WakeSource.AUTOMATION,
                        reason="automation",
                        prompt=prompt,
                        status=WakeupStatus.DISPATCHED,
                        run_id=agent_run.id,
                        created_at=now,
                    )
                )
                await uow.automation_runs.update(nxt)
                await uow.commit()
                ctx = ExecContext(
                    prompt=prompt,
                    adapter_config={},
                    run_id=agent_run.id,
                    place_id=a.place_id,
                    workspace_id=a.workspace_id,
                    timeout_seconds=int(self._time_limit.total_seconds()),
                )
                await self._changed(nxt)
                return nxt, (placement.carried_by, ctx)
        await self._changed(skipped)
        await self._ended(skipped)
        return skipped, None

    async def _hand_over(self, run: AutomationRun, carried_by: str, ctx: ExecContext) -> None:
        """Put the run on the place's shelf. A refusal at the door ends the run at once."""
        error: str | None = None
        try:
            adapter = self._registry.get(carried_by)
            result = await adapter.dispatch(ctx)
            if result.status in ACTIVE_RUN_STATUSES:
                return
            error = result.error or str(result.status)
        except Exception as exc:  # the door threw; nothing is coming for this run
            logger.exception("automation run %s could not be handed over", run.id)
            error = str(exc)
        await self._close_agent_runs(run.id, cause=error or ReasonCode.AGENT_RUN_FAILED)
        await self._finish(
            run.id,
            AutomationRunStatus.FAILED,
            ReasonCode.AGENT_RUN_FAILED,
            params={"error": (error or "")[:300]},
        )

    # ── a Workflow's walk (R9) ───────────────────────────────────────────────

    async def _workflow_cannot_start(self, uow, a) -> tuple[str, dict[str, Any] | None] | None:  # noqa: ANN001
        """Why a Workflow run cannot start now, or None. Every Agent block's place is checked
        here, before any block runs: a run is skipped whole rather than stopped halfway (FR-037).
        """
        try:
            graph, _ = workflow_graph.read(a.live_graph)
            workflow_graph.plan(a.live_graph)
        except GraphInvalid:
            return ReasonCode.GRAPH_INVALID, None
        for block in graph.blocks.values():
            if block.type not in (BlockType.AGENT, BlockType.ROUTER):
                continue
            placement = await uow.placements.get(
                a.workspace_id, _uuid(block.config.get("place_id")), reachable_now=True
            )
            if placement is None:
                return ReasonCode.PLACE_GONE, {"block": block.key}
            if not placement.ready:
                return ReasonCode.PLACE_OFFLINE, {"block": block.key}
        return None

    async def step(self, automation_run_id: UUID) -> None:
        """Walk a Workflow run as far as it can go now: send its next Agent block, or end it."""
        while True:
            run = await self.get(automation_run_id)
            if run is None or run.status is not AutomationRunStatus.RUNNING or run.graph is None:
                return
            assert run.automation_id is not None
            async with self._lock(run.automation_id):
                taken = await self._walk_once(automation_run_id)
            if taken is None:
                return
            run, written, send, end = taken
            for result in written:
                await self._block_changed(run, result)
            if end is not None:
                await self._finish(
                    run.id,
                    AutomationRunStatus.COMPLETED if end.completed else AutomationRunStatus.FAILED,
                    end.reason,
                    output=end.output,
                    params=end.params,
                )
                return
            if send is None:
                return  # an Agent block is at work; its run's end steps the walk again
            if await self._send_block(run, *send):
                return
            # Refused at the door: that block failed, and the next walk ends the run on it.

    async def _walk_once(self, automation_run_id: UUID):  # noqa: ANN202
        now = self._now()
        async with self._uow() as uow:
            run = await uow.automation_runs.get(automation_run_id)
            if run is None or run.status is not AutomationRunStatus.RUNNING or run.graph is None:
                await uow.commit()
                return None
            a = await uow.automations.get(run.automation_id)
            graph, _ = workflow_graph.read(run.graph)
            try:
                plan = workflow_graph.plan(run.graph)
            except GraphInvalid:
                await uow.commit()
                return run, [], None, End(False, reason=ReasonCode.GRAPH_INVALID)
            results = {(r.block_key, r.iteration): r for r in
                       await uow.automation_block_results.list_by_run(run.id)}
            written: list[BlockResult] = []
            answers = {}
            # An Agent block whose run has ended — while we were away, too — gets its result.
            for r in results.values():
                if r.status is BlockStatus.RUNNING and r.run_id is not None:
                    agent_run = await uow.runs.get(r.run_id)
                    if agent_run is None or agent_run.status in ACTIVE_RUN_STATUSES:
                        continue
                    if agent_run.status is RunStatus.COMPLETED:
                        answers[r.block_key,r.iteration] = await last_said_in(uow, r.run_id) or ""
                    else:
                        r.status = BlockStatus.FAILED
                        r.reason_code = ReasonCode.AGENT_RUN_FAILED
                        r.reason_params = (
                            {"error": (agent_run.error or "")[:300]} if agent_run.error else None
                        )
                    r.finished_at = now
                    written.append(r)
            payload = run.input_payload if isinstance(run.input_payload, dict) else None
            facts = RunFacts(
                automation_run_id=run.id,
                input_text=run.input_text,
                payload=(payload or {}).get("body"),
                trigger_at=run.trigger_at or now,
                timezone=a.timezone if a else "UTC",
                now=now,
            )
            outcome = Walk(graph, plan, results, facts, answers).go()
            for r in written + outcome.writes:
                await uow.automation_block_results.save(r)
            written += outcome.writes
            send = None
            if outcome.ask is not None and a is not None:
                send = await self._open_block_run(uow, run, a, outcome.ask, now)
                written.append(send[0])
            await uow.commit()
        return run, written, (send[1:] if send else None), outcome.end

    async def _open_block_run(self, uow, run: AutomationRun, a, ask: Ask, now: datetime):  # noqa: ANN001, ANN202
        """The `runs` row of one Agent block, written down with its block result."""
        place_id = _uuid(ask.block.config.get("place_id"))
        placement = await uow.placements.get(a.workspace_id, place_id, reachable_now=True)
        result = BlockResult(
            automation_run_id=run.id,
            block_key=ask.block.key,
            iteration=ask.iteration,
            status=BlockStatus.RUNNING,
            input=ask.shown_input,
            started_at=now,
        )
        if placement is None or not placement.ready:
            # Gone since the run started: the block fails, and the next walk ends the run on it.
            result.status = BlockStatus.FAILED
            result.reason_code = (
                ReasonCode.PLACE_GONE if placement is None else ReasonCode.PLACE_OFFLINE
            )
            result.finished_at = now
            await uow.automation_block_results.save(result)
            return result, None, None
        prompt = automation_prompt.compose(
            ask.prompt,
            source=run.source,
            at=run.trigger_at or now,
            timezone=a.timezone,
            can_publish_files=False,  # an Agent block of a Workflow hands back text only (FR-016)
        )
        agent_run = Run(
            adapter_type=placement.carried_by,
            wake_source=WakeSource.AUTOMATION,
            trigger_detail="automation",
            status=RunStatus.QUEUED,
            automation_run_id=run.id,
            created_at=now,
        )
        await uow.runs.add(agent_run)
        await uow.wakeups.add(
            WakeupRequest(
                source=WakeSource.AUTOMATION,
                reason="automation",
                prompt=prompt,
                status=WakeupStatus.DISPATCHED,
                run_id=agent_run.id,
                created_at=now,
            )
        )
        result.run_id = agent_run.id
        await uow.automation_block_results.save(result)
        ctx = ExecContext(
            prompt=prompt,
            adapter_config={},
            run_id=agent_run.id,
            place_id=place_id,
            workspace_id=a.workspace_id,
            timeout_seconds=int(self._time_limit.total_seconds()),
        )
        return result, placement.carried_by, ctx

    async def _send_block(self, run: AutomationRun, carried_by: str | None, ctx) -> bool:  # noqa: ANN001
        """Hand an Agent block's run over. False when it was refused and the block failed."""
        if carried_by is None or ctx is None:
            return False
        error: str | None = None
        try:
            result = await self._registry.get(carried_by).dispatch(ctx)
            if result.status in ACTIVE_RUN_STATUSES:
                return True
            error = result.error or str(result.status)
        except Exception as exc:  # the door threw; nothing is coming for this run
            logger.exception("an agent block of automation run %s could not be handed over", run.id)
            error = str(exc)
        async with self._uow() as uow:
            found = await uow.automation_block_results.by_agent_run(ctx.run_id)
            if found is not None and found.status is BlockStatus.RUNNING:
                found.status = BlockStatus.FAILED
                found.reason_code = ReasonCode.AGENT_RUN_FAILED
                found.reason_params = {"error": (error or "")[:300]}
                found.finished_at = self._now()
                await uow.automation_block_results.save(found)
            await uow.commit()
        await self._close_agent_runs(run.id, cause=error or ReasonCode.AGENT_RUN_FAILED)
        if found is not None:
            await self._block_changed(run, found)
        return False

    async def resume(self) -> list[UUID]:
        """Step every Workflow run left running — after a restart, say. Safe to call any time."""
        async with self._uow() as uow:
            open_runs = await uow.automation_runs.running_started_before(self._now())
        stepped = [r.id for r in open_runs if r.graph is not None]
        for run_id in stepped:
            try:
                await self.step(run_id)
            except Exception:  # one run's trouble must not keep the others waiting
                logger.exception("could not resume workflow run %s", run_id)
        return stepped

    async def _block_changed(self, run: AutomationRun, result: BlockResult) -> None:
        for listener in self._on_block:
            try:
                await listener(run, result)
            except Exception:  # a canvas not told is not a reason to lose the run
                logger.exception("could not announce a block of automation run %s", run.id)

    # ── the ending ───────────────────────────────────────────────────────────

    async def run_ended(self, run_id: UUID) -> None:
        """A `runs` row ended. If it carried an automation run, read its result and close it."""
        async with self._uow() as uow:
            agent_run = await uow.runs.get(run_id)
            if agent_run is None or agent_run.automation_run_id is None:
                return
            ar = await uow.automation_runs.get(agent_run.automation_run_id)
            if ar is None or not ar.status.is_open:
                return
            text = await last_said_in(uow, run_id)
        if ar.graph is not None:
            # One Agent block of a Workflow ended; the walk reads its result and goes on.
            await self.step(ar.id)
            return
        if agent_run.status is RunStatus.COMPLETED:
            await self._finish(ar.id, AutomationRunStatus.COMPLETED, None, output=text)
        else:
            await self._finish(
                ar.id,
                AutomationRunStatus.FAILED,
                ReasonCode.AGENT_RUN_FAILED,
                output=text or None,
                params={"error": (agent_run.error or "")[:300]} if agent_run.error else None,
            )

    async def cancel(
        self, automation_run_id: UUID, *, reason: str = ReasonCode.CANCELLED_BY_USER
    ) -> AutomationRun:
        """Stop a queued or running run (FR-073). Sends no letter."""
        run = await self.get(automation_run_id)
        if run is None:
            raise NotFound("automation_run_not_found")
        if not run.status.is_open:
            return run
        await self._close_agent_runs(run.id, cause=reason)
        return await self._finish(run.id, AutomationRunStatus.CANCELLED, reason) or run

    async def cancel_queued(self, automation_id: UUID, *, reason: str) -> None:
        """Drop every waiting run, e.g. when the automation is paused (FR-005a). No letters."""
        now = self._now()
        dropped: list[AutomationRun] = []
        async with self._uow() as uow:
            for r in await uow.automation_runs.open_runs(automation_id):
                if r.status is AutomationRunStatus.QUEUED:
                    _end(r, AutomationRunStatus.CANCELLED, reason, now)
                    await uow.automation_runs.update(r)
                    dropped.append(r)
            await uow.commit()
        for r in dropped:
            await self._changed(r)

    async def sweep_timeouts(self) -> list[UUID]:
        """Cut runs past their time limit (FR-034): their agent runs stopped, the run failed."""
        cutoff = self._now() - self._time_limit
        async with self._uow() as uow:
            late = await uow.automation_runs.running_started_before(cutoff)
        for run in late:
            await self._close_agent_runs(run.id, cause=ReasonCode.TIMEOUT)
            await self._finish(run.id, AutomationRunStatus.FAILED, ReasonCode.TIMEOUT)
        return [r.id for r in late]

    async def _close_agent_runs(self, automation_run_id: UUID, *, cause: str) -> None:
        async with self._uow() as uow:
            live = [
                r.id
                for r in await uow.runs.list_by_automation_run(automation_run_id)
                if r.status in ACTIVE_RUN_STATUSES
            ]
        if live and self._stop_runs is not None:
            await self._stop_runs(live, cause=cause)

    async def _finish(
        self,
        automation_run_id: UUID,
        status: AutomationRunStatus,
        reason: str | None,
        *,
        output: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> AutomationRun | None:
        """Close an open run once. A second ending for the same run changes nothing."""
        now = self._now()
        async with self._uow() as uow:
            run = await uow.automation_runs.get(automation_run_id)
            if run is None or not run.status.is_open:
                return run
            _end(run, status, reason, now, params=params)
            if output is not None:
                run.output_text = output
            await uow.automation_runs.update(run)
            closed: list[BlockResult] = []
            if run.graph is not None:
                # Blocks still marked at work stop with the run (cancelled, timed out).
                for r in await uow.automation_block_results.list_by_run(run.id):
                    if r.status is BlockStatus.RUNNING:
                        r.status = BlockStatus.FAILED
                        if r.reason_code is None:
                            # A Loop still at work fails with the run, for the same reason: carry
                            # its params too, or the block reads "block ? failed" on screen.
                            r.reason_code = reason
                            r.reason_params = params
                        r.finished_at = now
                        await uow.automation_block_results.save(r)
                        closed.append(r)
            await uow.commit()
        for r in closed:
            await self._block_changed(run, r)
        await self._changed(run)
        if status is not AutomationRunStatus.CANCELLED:
            await self._ended(run)
        if run.automation_id is not None:
            await self.advance(run.automation_id)
        return run

    async def _changed(self, run: AutomationRun) -> None:
        for listener in self._on_change:
            try:
                await listener(run)
            except Exception:  # a screen not told is not a reason to lose the run
                logger.exception("could not announce automation run %s", run.id)

    async def _ended(self, run: AutomationRun) -> None:
        for listener in self._on_end:
            try:
                await listener(run)
            except Exception:
                logger.exception("could not tell anyone automation run %s ended", run.id)


def _end(
    run: AutomationRun,
    status: AutomationRunStatus,
    reason: str | None,
    now: datetime,
    *,
    params: dict[str, Any] | None = None,
) -> None:
    run.status = status
    run.reason_code = reason
    run.reason_params = params
    run.finished_at = now


def _payload_of(trigger: Trigger) -> Any:
    if trigger.input_payload is None and not trigger.event:
        return None
    return {
        "event": trigger.event,
        "action": trigger.action,
        "body": trigger.input_payload,
    }


def _given(run: AutomationRun) -> automation_prompt.RunInput:
    payload = run.input_payload if isinstance(run.input_payload, dict) else None
    return automation_prompt.RunInput(
        text=run.input_text,
        event=(payload or {}).get("event"),
        action=(payload or {}).get("action"),
        payload=(payload or {}).get("body"),
    )



def _uuid(raw: Any) -> UUID | None:
    try:
        return UUID(str(raw))
    except (TypeError, ValueError):
        return None
