"""LivenessEngine (LLD §10) — the application wrapper around the pure liveness FSM.

The pure core (`domain.services.liveness_fsm`) decides *what the state should become*;
this engine owns the **clock, the probe I/O and persistence**. There is no heartbeat
endpoint — when a Marius goes quiet past T1 the engine fires one bounded `LivenessProbe`
and folds the result back in. Any real contact funnels through `record_signal` (ONLINE +
reset). The DB transaction is never held open across the probe await.

One consequence is handled here rather than left to whoever notices: **being declared
offline has fallout** (FR-064). An agent that is gone is not going to finish what it was
holding, and a task left pointing at it looks assigned and is not. The engine does not
know what to do about that — it knows *when*, which is the part nobody else can see, so
it announces the edge and hands it to a collaborator.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol
from uuid import UUID

from armarius.application.ports.liveness_probe import LivenessProbe
from armarius.application.ports.workspace_trace import (
    WorkspaceTracePublisher,
    announce_agent_offline,
    announce_agent_online,
)
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.marius import Liveness, Marius
from armarius.domain.services.liveness_fsm import (
    LivenessAction,
    LivenessConfig,
    LivenessState,
    apply_state,
    begin_turn,
    on_placement_changed,
    on_probe_result,
    on_signal,
    plan_tick,
    register_probe,
    snapshot_of,
)
from armarius.shared.clock import utcnow
from armarius.shared.errors import NotFound
from armarius.shared.logging import get_logger

logger = get_logger(__name__)


class OfflineFallout(Protocol):
    """What happens to a workspace when one of its agents is declared gone (FR-064).

    Kept behind a port so the liveness engine stays about liveness. The engine owns the
    only thing genuinely hard to observe from outside — the *moment* an agent crosses
    into offline — and nothing about what that should cost the board.
    """

    async def agent_went_offline(self, marius_id: UUID, *, now: datetime) -> None: ...


class LivenessEngine:
    def __init__(
        self,
        uow_factory: UowFactory,
        probe: LivenessProbe,
        *,
        clock: Callable[[], datetime] = utcnow,
        cfg: LivenessConfig | None = None,
        fallout: OfflineFallout | None = None,
        workspace_trace: WorkspaceTracePublisher | None = None,
    ) -> None:
        self._uow = uow_factory
        self._probe = probe
        self._clock = clock
        self._cfg = cfg or LivenessConfig()
        self._fallout = fallout
        self._workspace_trace = workspace_trace

    def attach_fallout(self, fallout: OfflineFallout) -> None:
        """Wire the fallout handler after construction (composition root only).

        The handler needs the inbox, the Leader chat and the drive writer; the Leader
        chat needs *this* engine to know whether the Leader can take a turn. A real
        cycle, and this is the smallest honest cut through it: one setter, called once,
        in the one place that builds everything. The alternative — a half-built engine
        handed to the chat service — moves the same cycle to runtime, where it fails
        as an attribute error on a live wake instead of on the first line of boot.
        """
        self._fallout = fallout

    # ── signals (any contact resets to ONLINE) ──────────────────────────────────
    async def record_signal(
        self, marius_id: UUID, now: datetime | None = None
    ) -> Marius:
        """Fold any contact (a probe reply, /agent/me, a task reply) in as a signal."""
        now = now or self._clock()
        async with self._uow() as uow:
            marius = await uow.mariuses.get(marius_id)
            if marius is None:
                raise NotFound("agent_not_found")
            if marius.suspended_at is not None:
                # Its owner left (spec 005 FR-016): it is offline until an owner takes it over,
                # whatever reaches us from it in the meantime.
                return marius
            was = marius.liveness
            apply_state(marius, on_signal(now))
            marius.updated_at = now
            await uow.mariuses.update(marius)
            await uow.commit()
        if _crossed_into_working_order(was, marius.liveness):
            await self._announce_online(marius)
        return marius

    async def begin_turn(self, marius_id: UUID, now: datetime | None = None) -> Marius:
        """The wake engine starts a turn → WORKING (a turn counts as liveness)."""
        now = now or self._clock()
        async with self._uow() as uow:
            marius = await uow.mariuses.get(marius_id)
            if marius is None:
                raise NotFound("agent_not_found")
            apply_state(marius, begin_turn(snapshot_of(marius), now))
            marius.updated_at = now
            await uow.mariuses.update(marius)
            await uow.commit()
            return marius

    # ── an owner left (spec 005 FR-016, research R9) ────────────────────────────
    async def suspend(self, marius_ids: Sequence[UUID], now: datetime | None = None) -> None:
        """Take these agents offline now, the way the clock would: the tasks they hold go
        down the same road as any agent that vanished (`agent_went_offline`), and the
        workspace hears it. They stay offline until an owner takes them over."""
        now = now or self._clock()
        for marius_id in dict.fromkeys(marius_ids):
            async with self._uow() as uow:
                marius = await uow.mariuses.get(marius_id)
                if marius is None:
                    continue
                was = marius.liveness
                marius.liveness = Liveness.OFFLINE
                marius.offline_since = marius.offline_since or now
                marius.next_probe_at = None
                marius.turn_started_at = None
                marius.updated_at = now
                await uow.mariuses.update(marius)
                await uow.commit()
            if was is not Liveness.OFFLINE:
                await self._announce_offline(marius_id, now)
            elif self._fallout is not None:
                # Already offline by the clock, but its tasks may still be waiting on it to
                # come back; now it will not, so they go down the ladder too.
                try:
                    await self._fallout.agent_went_offline(marius_id, now=now)
                except Exception:  # pragma: no cover - logged, never raised
                    logger.exception("offline fallout failed for marius %s", marius_id)

    # ── a change of place (FR-006e) ─────────────────────────────────────────────
    async def placement_changed(
        self, marius_ids: Sequence[UUID], now: datetime | None = None
    ) -> None:
        """Measure these agents now: where they can work has just changed (FR-006e).

        The backoff between looks is right only while nothing changes. An agent made before
        anywhere existed to run it — the workspace host, made at sign-up — has been missing
        its probes all along and can be a quarter of an hour from its next one by the time a
        machine arrives; without this, it sat offline on a machine that was ready for it.

        Called **after** the change is committed, so the look reads the new place. A failure
        here is logged and swallowed, never raised: the change itself has already happened
        and is what the caller asked for, and the watchdog will measure the agent on its own
        rhythm anyway. Turning a successful attach into an error because the follow-up look
        stumbled would be the worse of the two outcomes.
        """
        now = now or self._clock()
        for marius_id in dict.fromkeys(marius_ids):
            try:
                async with self._uow() as uow:
                    marius = await uow.mariuses.get(marius_id)
                    if marius is None:
                        continue
                    apply_state(marius, on_placement_changed(snapshot_of(marius), now))
                    marius.updated_at = now
                    await uow.mariuses.update(marius)
                    await uow.commit()
                await self.advance(marius_id, now)
            except Exception:
                logger.exception("measuring marius %s after a change of place failed", marius_id)

    # ── the clock tick ──────────────────────────────────────────────────────────
    async def tick(
        self, *, workspace_id: UUID, now: datetime | None = None
    ) -> Sequence[LivenessState]:
        """Advance every Marius in a workspace off the clock; fire probes as decided."""
        now = now or self._clock()
        async with self._uow() as uow:
            mariuses = list(await uow.mariuses.list_by_workspace(workspace_id))
        return [await self.advance(m.id, now) for m in mariuses]

    async def advance(self, marius_id: UUID, now: datetime) -> LivenessState:
        """Advance one Marius: plan → (maybe) probe → fold the result back in."""
        async with self._uow() as uow:
            marius = await uow.mariuses.get(marius_id)
            if marius is None:
                raise NotFound("agent_not_found")
            if marius.suspended_at is not None:
                # Nothing to measure: a suspended agent is offline by decision, not by clock.
                return snapshot_of(marius)
            was = marius.liveness
            decision = plan_tick(snapshot_of(marius), now, self._cfg)
            if decision.action != LivenessAction.PROBE:
                apply_state(marius, decision.state)
                marius.updated_at = now
                await uow.mariuses.update(marius)
                await uow.commit()
                settled = marius.liveness
                if _crossed_into_offline(was, settled):
                    await self._announce_offline(marius_id, now)
                if _crossed_into_working_order(was, settled):
                    await self._announce_online(marius)
                return decision.state
            # A probe is due — count the attempt + space the next BEFORE firing.
            registered = register_probe(decision.state, now, self._cfg)
            apply_state(marius, registered)
            marius.updated_at = now
            await uow.mariuses.update(marius)
            await uow.commit()
            probe_target = marius

        answered = await self._probe.probe(probe_target)  # bounded I/O, no tx held

        async with self._uow() as uow:
            marius = await uow.mariuses.get(marius_id)
            if marius is None:  # pragma: no cover — vanished mid-probe
                raise NotFound("agent_not_found")
            before_fold = marius.liveness
            result = on_probe_result(
                snapshot_of(marius), now, success=answered, cfg=self._cfg
            )
            apply_state(marius, result.state)
            marius.updated_at = now
            await uow.mariuses.update(marius)
            await uow.commit()
            crossed = _crossed_into_offline(before_fold, marius.liveness)
            recovered = _crossed_into_working_order(before_fold, marius.liveness)
        # Outside the transaction: the fallout writes tasks and wakes people, and doing
        # that inside the liveness write would hold a lock across another service's I/O.
        if crossed:
            await self._announce_offline(marius_id, now)
        if recovered:
            await self._announce_online(marius)
        return result.state

    async def _announce_online(self, marius: Marius) -> None:
        """Tell the workspace channel an agent can work again. Never breaks the clock."""
        try:
            await announce_agent_online(self._workspace_trace, marius)
        except Exception:  # pragma: no cover - the clock must keep ticking
            logger.exception("online announce failed for marius %s", marius.id)

    async def _announce_offline(self, marius_id: UUID, now: datetime) -> None:
        """Hand the crossing to the fallout handler and tell the workspace channel.

        Neither may break the clock: this loop advances every agent in every workspace, and
        one project's recovery going wrong must not stop the rest from being measured at
        all — so both failures are logged and swallowed.

        Rescue first, announce second, in separate guards. Rescuing the tasks the vanished
        agent was holding is the part that cannot be recovered later; a lost notification
        costs one stale dot until the next event. Announcing first would let a publish
        failure swallow the rescue, which is the ordering bug T167 had to undo in the
        hung-run reaper.
        """
        if self._fallout is not None:
            try:
                await self._fallout.agent_went_offline(marius_id, now=now)
            except Exception:  # pragma: no cover - the clock must keep ticking
                logger.exception("offline fallout failed for marius %s", marius_id)
        if self._workspace_trace is None:
            return
        try:
            async with self._uow() as uow:
                marius = await uow.mariuses.get(marius_id)
            if marius is not None:
                await announce_agent_offline(self._workspace_trace, marius)
        except Exception:  # pragma: no cover - the clock must keep ticking
            logger.exception("offline announce failed for marius %s", marius_id)


_WORKING_ORDER = (Liveness.ONLINE, Liveness.WORKING)


def _crossed_into_working_order(before: Liveness, after: Liveness) -> bool:
    """True only on the *edge* back into being able to work.

    The mirror of ``_crossed_into_offline``, and an edge for the same reason: an agent that
    has been online all week is online on every tick, and announcing the state would put a
    re-read on every screen every thirty seconds for nothing.
    """
    return after in _WORKING_ORDER and before not in _WORKING_ORDER


def _crossed_into_offline(before: Liveness, after: Liveness) -> bool:
    """True only on the *edge* into offline.

    The edge, not the state: an agent that has been offline for a week is offline on every
    tick, and acting on the state would re-block the same tasks and re-notify the same
    Leader every thirty seconds until somebody muted the channel.
    """
    return after is Liveness.OFFLINE and before is not Liveness.OFFLINE
