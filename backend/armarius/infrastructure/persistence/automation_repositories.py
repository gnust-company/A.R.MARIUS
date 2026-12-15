"""Automations and their runs, as rows (spec 006, T007).

Kept out of the big `repositories.py` the way `membership_repositories.py` is: one feature, one
file, one place to read what an automation is on disk.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from armarius.domain.entities.automation import (
    Automation,
    AutomationKind,
    AutomationRun,
    AutomationRunStatus,
    AutomationStatus,
    BlockResult,
    BlockStatus,
    Delivery,
    RunFile,
    RunSource,
    TriggerMode,
    Visibility,
)
from armarius.domain.entities.membership import WorkspaceRole
from armarius.domain.repositories.repositories import (
    AutomationDeliveryRepository,
    AutomationRepository,
    AutomationRunRepository,
    BlockResultRepository,
    DuplicateDelivery,
    RunFileRepository,
)
from armarius.infrastructure.database.models import (
    AutomationBlockResultModel,
    AutomationDeliveryModel,
    AutomationModel,
    AutomationRunFileModel,
    AutomationRunModel,
)
from armarius.shared.clock import as_utc
from armarius.shared.errors import NotFound

_OPEN = (AutomationRunStatus.QUEUED.value, AutomationRunStatus.RUNNING.value)


def _to_entity(m: AutomationModel) -> Automation:
    return Automation(
        id=m.id,
        workspace_id=m.workspace_id,
        kind=AutomationKind(m.kind),
        name=m.name,
        created_by_user_id=m.created_by_user_id,
        status=AutomationStatus(m.status),
        status_reason_code=m.status_reason_code,
        visibility=Visibility(m.visibility),
        trigger_mode=TriggerMode(m.trigger_mode),
        cron=m.cron,
        timezone=m.timezone,
        next_run_at=as_utc(m.next_run_at),
        prompt=m.prompt,
        place_id=m.place_id,
        skill_ids=[str(x) for x in (m.skill_ids or [])],
        place_options={str(k): str(v) for k, v in (m.place_options or {}).items()},
        draft_graph=m.draft_graph,
        live_graph=m.live_graph,
        graph_version=m.graph_version or 0,
        webhook_nonce=m.webhook_nonce,
        webhook_token_hash=m.webhook_token_hash,
        signing_nonce=m.signing_nonce,
        event_filters=list(m.event_filters or []),
        config_warnings=list(m.config_warnings or []),
        api_enabled=bool(m.api_enabled),
        api_nonce=m.api_nonce,
        api_key_hash=m.api_key_hash,
        created_at=as_utc(m.created_at),
        updated_at=as_utc(m.updated_at),
        archived_at=as_utc(m.archived_at),
    )


def _write(m: AutomationModel, a: Automation) -> None:
    m.workspace_id = a.workspace_id  # type: ignore[assignment]
    m.kind = a.kind.value
    m.name = a.name
    m.created_by_user_id = a.created_by_user_id  # type: ignore[assignment]
    m.status = a.status.value
    m.status_reason_code = a.status_reason_code
    m.visibility = a.visibility.value
    m.trigger_mode = a.trigger_mode.value
    m.cron = a.cron
    m.timezone = a.timezone
    m.next_run_at = a.next_run_at
    m.prompt = a.prompt
    m.place_id = a.place_id
    m.skill_ids = list(a.skill_ids)
    m.place_options = dict(a.place_options)
    m.draft_graph = a.draft_graph
    m.live_graph = a.live_graph
    m.graph_version = a.graph_version
    m.webhook_nonce = a.webhook_nonce
    m.webhook_token_hash = a.webhook_token_hash
    m.signing_nonce = a.signing_nonce
    m.event_filters = list(a.event_filters)
    m.config_warnings = list(a.config_warnings)
    m.api_enabled = a.api_enabled
    m.api_nonce = a.api_nonce
    m.api_key_hash = a.api_key_hash
    m.created_at = a.created_at
    m.updated_at = a.updated_at
    m.archived_at = a.archived_at


def _run_to_entity(m: AutomationRunModel) -> AutomationRun:
    return AutomationRun(
        id=m.id,
        automation_id=m.automation_id,
        workspace_id=m.workspace_id,
        source=RunSource(m.source),
        started_by_user_id=m.started_by_user_id,
        delivery_id=m.delivery_id,
        trigger_at=as_utc(m.trigger_at),
        input_text=m.input_text,
        input_payload=m.input_payload,
        graph_version=m.graph_version,
        graph=m.graph,
        status=AutomationRunStatus(m.status),
        reason_code=m.reason_code,
        reason_params=m.reason_params,
        output_text=m.output_text,
        missed_count=m.missed_count,
        created_at=as_utc(m.created_at),
        started_at=as_utc(m.started_at),
        finished_at=as_utc(m.finished_at),
    )


def _run_write(m: AutomationRunModel, r: AutomationRun) -> None:
    m.automation_id = r.automation_id  # type: ignore[assignment]
    m.workspace_id = r.workspace_id  # type: ignore[assignment]
    m.source = r.source.value
    m.started_by_user_id = r.started_by_user_id
    m.delivery_id = r.delivery_id
    m.trigger_at = r.trigger_at  # type: ignore[assignment]
    m.input_text = r.input_text
    m.input_payload = r.input_payload
    m.graph_version = r.graph_version
    m.graph = r.graph
    m.status = r.status.value
    m.reason_code = r.reason_code
    m.reason_params = r.reason_params
    m.output_text = r.output_text
    m.missed_count = r.missed_count
    m.created_at = r.created_at
    m.started_at = r.started_at
    m.finished_at = r.finished_at


class SqlAutomationRepository(AutomationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, automation: Automation) -> Automation:
        m = AutomationModel(id=automation.id)
        _write(m, automation)
        self._s.add(m)
        await self._s.flush()
        return automation

    async def get(self, automation_id: UUID) -> Automation | None:
        m = await self._s.get(AutomationModel, automation_id)
        return _to_entity(m) if m else None

    async def update(self, automation: Automation) -> Automation:
        m = await self._s.get(AutomationModel, automation.id)
        if m is None:
            raise NotFound("automation_not_found")
        _write(m, automation)
        await self._s.flush()
        return automation

    async def list_visible(
        self,
        workspace_id: UUID,
        user_id: UUID,
        role: WorkspaceRole,
        *,
        archived: bool = False,
    ) -> Sequence[Automation]:
        """What this person may see (FR-060a), in one query.

        An owner sees every automation of the workspace; anybody else sees their own and the
        ones opened to the workspace. Archived ones are a separate list (FR-064).
        """
        status = AutomationModel.status == AutomationStatus.ARCHIVED.value
        q = select(AutomationModel).where(
            AutomationModel.workspace_id == workspace_id,
            status if archived else ~status,
        )
        if role is not WorkspaceRole.OWNER:
            q = q.where(
                or_(
                    AutomationModel.created_by_user_id == user_id,
                    AutomationModel.visibility == Visibility.WORKSPACE.value,
                )
            )
        rows = (await self._s.execute(q.order_by(AutomationModel.created_at.desc()))).scalars()
        return [_to_entity(m) for m in rows]

    async def next_due(self, now: datetime, *, limit: int = 100) -> Sequence[Automation]:
        """Active, on a schedule, and their next run is not in the future (R4)."""
        rows = (
            await self._s.execute(
                select(AutomationModel)
                .where(
                    AutomationModel.status == AutomationStatus.ACTIVE.value,
                    AutomationModel.trigger_mode == TriggerMode.SCHEDULE.value,
                    AutomationModel.next_run_at.is_not(None),
                    AutomationModel.next_run_at <= now,
                )
                .order_by(AutomationModel.next_run_at)
                .limit(limit)
            )
        ).scalars()
        return [_to_entity(m) for m in rows]

    async def for_skill_cleanup(self, workspace_id: UUID) -> Sequence[Automation]:
        rows = await self._s.scalars(
            select(AutomationModel).where(AutomationModel.workspace_id == workspace_id)
        )
        return [_to_entity(m) for m in rows]

    async def created_by_in(self, workspace_id: UUID, user_id: UUID) -> Sequence[Automation]:
        rows = (
            await self._s.execute(
                select(AutomationModel).where(
                    AutomationModel.workspace_id == workspace_id,
                    AutomationModel.created_by_user_id == user_id,
                )
            )
        ).scalars()
        return [_to_entity(m) for m in rows]

    async def get_for_update(self, automation_id: UUID) -> Automation | None:
        m = (
            await self._s.execute(
                select(AutomationModel)
                .where(AutomationModel.id == automation_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        return _to_entity(m) if m else None

    async def swap_next_run(
        self, automation_id: UUID, *, expected: datetime, new: datetime | None
    ) -> bool:
        """Compare-and-swap on `next_run_at` (R4): of two sweeps that read the same due time,
        only one moves it, so only one starts the run."""
        moved = await self._s.execute(
            update(AutomationModel)
            .where(
                AutomationModel.id == automation_id,
                AutomationModel.next_run_at == expected,
            )
            .values(next_run_at=new)
            .execution_options(synchronize_session=False)
        )
        return (moved.rowcount or 0) == 1

    async def by_webhook_hash(self, token_hash: str) -> Automation | None:
        m = (
            await self._s.execute(
                select(AutomationModel).where(AutomationModel.webhook_token_hash == token_hash)
            )
        ).scalar_one_or_none()
        return _to_entity(m) if m else None

    async def placed_on(self, place_ids: Sequence[UUID]) -> Sequence[Automation]:
        if not place_ids:
            return []
        rows = (
            await self._s.execute(
                select(AutomationModel)
                .where(
                    AutomationModel.place_id.in_(list(place_ids)),
                    AutomationModel.status != AutomationStatus.ARCHIVED.value,
                )
                .order_by(AutomationModel.name)
            )
        ).scalars()
        return [_to_entity(m) for m in rows]


def _delivery_to_entity(m: AutomationDeliveryModel) -> Delivery:
    return Delivery(
        id=m.id,
        automation_id=m.automation_id,
        received_at=as_utc(m.received_at),
        event=m.event,
        action=m.action,
        signature=m.signature,
        idempotency_key=m.idempotency_key,
        response_status=m.response_status,
        http_status=m.http_status,
        reason_code=m.reason_code,
        reason_params=m.reason_params,
        automation_run_id=m.automation_run_id,
        duplicate_of=m.duplicate_of,
        replay_of=m.replay_of,
        payload=m.payload,
        headers=dict(m.headers or {}),
    )


def _delivery_write(m: AutomationDeliveryModel, d: Delivery) -> None:
    m.automation_id = d.automation_id  # type: ignore[assignment]
    m.received_at = d.received_at  # type: ignore[assignment]
    m.event = d.event
    m.action = d.action
    m.signature = d.signature
    m.idempotency_key = d.idempotency_key
    m.response_status = d.response_status
    m.http_status = d.http_status
    m.reason_code = d.reason_code
    m.reason_params = d.reason_params
    m.automation_run_id = d.automation_run_id
    m.duplicate_of = d.duplicate_of
    m.replay_of = d.replay_of
    m.payload = d.payload
    m.headers = dict(d.headers)


class SqlAutomationDeliveryRepository(AutomationDeliveryRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, delivery: Delivery) -> Delivery:
        m = AutomationDeliveryModel(id=delivery.id)
        _delivery_write(m, delivery)
        # In a savepoint: a duplicate key is an answer (R10), and it must not take down the rest
        # of the caller's transaction with it.
        try:
            async with self._s.begin_nested():
                self._s.add(m)
                await self._s.flush()
        except IntegrityError as exc:
            raise DuplicateDelivery(delivery.idempotency_key) from exc
        return delivery

    async def get(self, delivery_id: UUID) -> Delivery | None:
        m = await self._s.get(AutomationDeliveryModel, delivery_id)
        return _delivery_to_entity(m) if m else None

    async def update(self, delivery: Delivery) -> Delivery:
        m = await self._s.get(AutomationDeliveryModel, delivery.id)
        if m is None:
            raise NotFound("automation_delivery_not_found")
        _delivery_write(m, delivery)
        await self._s.flush()
        return delivery

    async def by_key(self, automation_id: UUID, idempotency_key: str) -> Delivery | None:
        m = (
            await self._s.execute(
                select(AutomationDeliveryModel).where(
                    AutomationDeliveryModel.automation_id == automation_id,
                    AutomationDeliveryModel.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        return _delivery_to_entity(m) if m else None

    async def list_by_automation(
        self, automation_id: UUID, *, before: datetime | None = None, limit: int = 50
    ) -> Sequence[Delivery]:
        q = select(AutomationDeliveryModel).where(
            AutomationDeliveryModel.automation_id == automation_id
        )
        if before is not None:
            q = q.where(AutomationDeliveryModel.received_at < before)
        rows = (
            await self._s.execute(
                q.order_by(AutomationDeliveryModel.received_at.desc()).limit(limit)
            )
        ).scalars()
        return [_delivery_to_entity(m) for m in rows]


class SqlAutomationRunRepository(AutomationRunRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, run: AutomationRun) -> AutomationRun:
        m = AutomationRunModel(id=run.id)
        _run_write(m, run)
        self._s.add(m)
        await self._s.flush()
        return run

    async def get(self, run_id: UUID) -> AutomationRun | None:
        m = await self._s.get(AutomationRunModel, run_id)
        return _run_to_entity(m) if m else None

    async def update(self, run: AutomationRun) -> AutomationRun:
        m = await self._s.get(AutomationRunModel, run.id)
        if m is None:
            raise NotFound("automation_run_not_found")
        _run_write(m, run)
        await self._s.flush()
        return run

    async def open_runs(self, automation_id: UUID) -> Sequence[AutomationRun]:
        """Queued and running, oldest first — what `advance` works from (R5)."""
        rows = (
            await self._s.execute(
                select(AutomationRunModel)
                .where(
                    AutomationRunModel.automation_id == automation_id,
                    AutomationRunModel.status.in_(_OPEN),
                )
                .order_by(AutomationRunModel.created_at)
            )
        ).scalars()
        return [_run_to_entity(m) for m in rows]

    async def list_by_automation(
        self, automation_id: UUID, *, before: datetime | None = None, limit: int = 50
    ) -> Sequence[AutomationRun]:
        q = select(AutomationRunModel).where(AutomationRunModel.automation_id == automation_id)
        if before is not None:
            q = q.where(AutomationRunModel.created_at < before)
        rows = (
            await self._s.execute(q.order_by(AutomationRunModel.created_at.desc()).limit(limit))
        ).scalars()
        return [_run_to_entity(m) for m in rows]

    async def latest_of(self, automation_ids: Sequence[UUID]) -> Mapping[UUID, AutomationRun]:
        """The newest run of each automation, for the list screen — one query, whatever the
        number of automations (FR-001)."""
        if not automation_ids:
            return {}
        newest = (
            select(
                AutomationRunModel.automation_id.label("aid"),
                func.max(AutomationRunModel.created_at).label("at"),
            )
            .where(AutomationRunModel.automation_id.in_(list(automation_ids)))
            .group_by(AutomationRunModel.automation_id)
            .subquery()
        )
        rows = (
            await self._s.execute(
                select(AutomationRunModel).join(
                    newest,
                    and_(
                        AutomationRunModel.automation_id == newest.c.aid,
                        AutomationRunModel.created_at == newest.c.at,
                    ),
                )
            )
        ).scalars()
        return {m.automation_id: _run_to_entity(m) for m in rows}

    async def outcomes_since(self, automation_id: UUID, since: datetime) -> tuple[int,int]:
        m = AutomationRunModel
        rows = await self._s.execute(
            select(m.status, func.count()).where(
                m.automation_id == automation_id,
                m.finished_at >= since,
                m.status.in_(["completed","failed"]),
            ).group_by(m.status)
        )
        counts = {status: count for status, count in rows}
        return sum(counts.values()), counts.get("failed",0)

    async def running_started_before(self, cutoff: datetime) -> Sequence[AutomationRun]:
        rows = (
            await self._s.execute(
                select(AutomationRunModel).where(
                    AutomationRunModel.status == AutomationRunStatus.RUNNING.value,
                    AutomationRunModel.started_at.is_not(None),
                    AutomationRunModel.started_at < cutoff,
                )
            )
        ).scalars()
        return [_run_to_entity(m) for m in rows]


def _file_to_entity(m: AutomationRunFileModel) -> RunFile:
    return RunFile(
        id=m.id,
        automation_run_id=m.automation_run_id,
        workspace_id=m.workspace_id,
        name=m.name,
        content_hash=m.content_hash,
        byte_size=m.byte_size,
        media_type=m.media_type,
        storage_key=m.storage_key,
        created_at=as_utc(m.created_at),
    )


def _block_to_entity(m: AutomationBlockResultModel) -> BlockResult:
    return BlockResult(
        automation_run_id=m.automation_run_id,
        block_key=m.block_key,
        iteration=m.iteration,
        status=BlockStatus(m.status),
        input=m.input,
        output=m.output,
        run_id=m.run_id,
        reason_code=m.reason_code,
        reason_params=m.reason_params,
        started_at=as_utc(m.started_at),
        finished_at=as_utc(m.finished_at),
    )


class SqlBlockResultRepository(BlockResultRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def list_by_run(self, automation_run_id: UUID) -> Sequence[BlockResult]:
        rows = (
            await self._s.execute(
                select(AutomationBlockResultModel)
                .where(AutomationBlockResultModel.automation_run_id == automation_run_id)
                .order_by(
                    AutomationBlockResultModel.started_at,
                    AutomationBlockResultModel.iteration,
                    AutomationBlockResultModel.block_key,
                )
            )
        ).scalars()
        return [_block_to_entity(m) for m in rows]

    async def save(self, result: BlockResult) -> BlockResult:
        m = await self._s.get(
            AutomationBlockResultModel,
            (result.automation_run_id, result.block_key, result.iteration),
        )
        if m is None:
            m = AutomationBlockResultModel(
                automation_run_id=result.automation_run_id,
                block_key=result.block_key,
                iteration=result.iteration,
            )
            self._s.add(m)
        m.status = result.status.value
        m.input = result.input
        m.output = result.output
        m.run_id = result.run_id
        m.reason_code = result.reason_code
        m.reason_params = result.reason_params
        m.started_at = result.started_at
        m.finished_at = result.finished_at
        await self._s.flush()
        return result

    async def by_agent_run(self, run_id: UUID) -> BlockResult | None:
        m = (
            await self._s.execute(
                select(AutomationBlockResultModel).where(
                    AutomationBlockResultModel.run_id == run_id
                )
            )
        ).scalars().first()
        return _block_to_entity(m) if m else None


class SqlRunFileRepository(RunFileRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, file: RunFile) -> RunFile:
        self._s.add(
            AutomationRunFileModel(
                id=file.id,
                automation_run_id=file.automation_run_id,
                workspace_id=file.workspace_id,
                name=file.name,
                content_hash=file.content_hash,
                byte_size=file.byte_size,
                media_type=file.media_type,
                storage_key=file.storage_key,
                created_at=file.created_at,
            )
        )
        await self._s.flush()
        return file

    async def get(self, file_id: UUID) -> RunFile | None:
        m = await self._s.get(AutomationRunFileModel, file_id)
        return _file_to_entity(m) if m else None

    async def list_by_run(self, automation_run_id: UUID) -> Sequence[RunFile]:
        rows = (
            await self._s.execute(
                select(AutomationRunFileModel)
                .where(AutomationRunFileModel.automation_run_id == automation_run_id)
                .order_by(AutomationRunFileModel.created_at, AutomationRunFileModel.name)
            )
        ).scalars()
        return [_file_to_entity(m) for m in rows]

    async def count_by_run(self, automation_run_ids: Sequence[UUID]) -> Mapping[UUID, int]:
        if not automation_run_ids:
            return {}
        rows = await self._s.execute(
            select(AutomationRunFileModel.automation_run_id, func.count())
            .where(AutomationRunFileModel.automation_run_id.in_(list(automation_run_ids)))
            .group_by(AutomationRunFileModel.automation_run_id)
        )
        return {run_id: int(n) for run_id, n in rows.all()}


async def purge_automation_results(session: AsyncSession, workspace_id: UUID) -> list[UUID]:
    """What points at `runs`, removed before those runs go (workspace delete).

    Returns the workspace's automation run ids, so the caller can gather the `runs` that belong
    to them: those carry no agent, task or project to be found by.
    """
    run_ids = list(
        (
            await session.execute(
                select(AutomationRunModel.id).where(
                    AutomationRunModel.workspace_id == workspace_id
                )
            )
        ).scalars()
    )
    if run_ids:
        await session.execute(
            delete(AutomationBlockResultModel).where(
                AutomationBlockResultModel.automation_run_id.in_(run_ids)
            )
        )
    return run_ids


async def purge_automation_runs(session: AsyncSession, workspace_id: UUID) -> None:
    """Runs, files and deliveries of a workspace's automations; their `runs` are gone by now."""
    run_ids = select(AutomationRunModel.id).where(AutomationRunModel.workspace_id == workspace_id)
    await session.execute(
        delete(AutomationRunFileModel).where(AutomationRunFileModel.automation_run_id.in_(run_ids))
    )
    await session.execute(
        delete(AutomationRunModel).where(AutomationRunModel.workspace_id == workspace_id)
    )
    automation_ids = select(AutomationModel.id).where(AutomationModel.workspace_id == workspace_id)
    await session.execute(
        delete(AutomationDeliveryModel).where(
            AutomationDeliveryModel.automation_id.in_(automation_ids)
        )
    )


async def purge_automations(session: AsyncSession, workspace_id: UUID) -> None:
    """The automations themselves — last, since their runs and deliveries point at them."""
    await session.execute(
        delete(AutomationModel).where(AutomationModel.workspace_id == workspace_id)
    )


__all__: list[Any] = [
    "SqlAutomationRepository",
    "SqlAutomationRunRepository",
    "SqlRunFileRepository",
    "purge_automation_results",
    "purge_automation_runs",
    "purge_automations",
]
