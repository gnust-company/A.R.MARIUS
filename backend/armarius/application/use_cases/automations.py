"""Make, read and change automations (spec 006, T009).

A Basic automation holds its own run settings (R1): the place its runs go to, the skills they
are handed, what the place offers to choose, and the prompt. It is not an agent and makes none:
nothing about an automation is listed among, seated with or mistaken for the workspace's agents.

Rights are read once per call and asked of the entity (`may_view`, `may_manage`), never
re-derived here:

- cannot see it → **not found**, the same answer as no such automation (Constitution I);
- may see it but not manage it → **403** `automation_manage_required`;
- the place is read **as the person making the change** (FR-011), and only when the place
  changes: a member editing the prompt of an automation an owner put on somebody else's machine
  is not refused for a choice they did not make (R13).
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.automation_runner import (
    BASIC_CAN_PUBLISH_FILES,
    AutomationRunner,
    Trigger,
)
from armarius.application.use_cases.automation_webhook import AutomationWebhookService
from armarius.application.use_cases.enrollment import PlacementNotReady
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.automation import (
    DEFAULT_TIMEZONE,
    NAME_MAX,
    Automation,
    AutomationKind,
    AutomationRun,
    AutomationRunStatus,
    AutomationStatus,
    BlockResult,
    Delivery,
    PauseReason,
    RunFile,
    RunSource,
    TriggerMode,
    Visibility,
    new_status_for,
)
from armarius.domain.entities.membership import WorkspaceRole
from armarius.domain.entities.placement import PLACEMENT_CARRIES_NOTHING
from armarius.domain.services import automation_prompt, workflow_graph
from armarius.domain.services.webhook_event import clean_filters
from armarius.domain.services.workflow_graph import BlockType, GraphError
from armarius.infrastructure.security.automation_secrets import (
    SecretKind,
    derive,
    lookup_hash,
    new_nonce,
)
from armarius.infrastructure.security.rate_limit import Allowance, FixedWindow
from armarius.shared.clock import utcnow
from armarius.shared.errors import (
    BadRequest,
    CodedError,
    Conflict,
    Forbidden,
    NotFound,
    TooManyRequests,
)

#: How many upcoming runs a schedule preview shows (FR-040).
PREVIEW_COUNT = 5

#: Called after an automation is made or changed, with its workspace and id. The container wires
#: it to the workspace's event channel; the list screens re-read on it (Constitution IV).
Announce = Callable[[UUID, UUID], Awaitable[None]]
#: Called with an automation's id when it stops being open to the workspace: streams held open
#: by people who may no longer see it close (R13).
Revoke = Callable[[UUID], Awaitable[None]]
#: Longest input text a manual run takes.
INPUT_TEXT_MAX = 20_000


class InvalidSchedule(BadRequest):
    """The cron expression or the timezone cannot be read (FR-040) — 422."""


class AutomationInvalid(BadRequest):
    """What was sent cannot be made into an automation (empty name, missing prompt…) — 422."""


class WorkflowInvalid(AutomationInvalid):
    """A draft graph that did not pass the check, refused by Enable — 422 with its errors
    (FR-036). The errors ride in the body as codes tied to blocks and edges, not as text."""

    def __init__(self, code: str, errors: list[GraphError]) -> None:
        super().__init__(code, count=len(errors))
        self.errors = [e.as_dict() for e in errors]

    def to_payload(self) -> dict[str, object]:
        return {**super().to_payload(), "errors": self.errors}


#: Largest draft graph accepted, in characters of JSON. Forty blocks fit many times over.
GRAPH_SIZE_MAX = 512 * 1024


@dataclass
class AutomationView:
    """One automation as one caller may see it."""

    automation: Automation
    can_manage: bool
    can_set_visibility: bool
    place_id: UUID | None = None
    skill_ids: list[str] = field(default_factory=list)
    options: dict[str, str] = field(default_factory=dict)
    last_run: AutomationRun | None = None
    # Workflow: what is wrong with the draft as it stands, for its managers (FR-036).
    draft_errors: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class RunDetail:
    """One run as a viewer sees it (FR-071)."""

    run: AutomationRun
    automation: Automation
    can_manage: bool
    agent_run_ids: list[UUID] = field(default_factory=list)
    files: list[RunFile] = field(default_factory=list)
    blocks: list[BlockResult] = field(default_factory=list)


@dataclass
class BasicSpec:
    """What a person sends to make or change a Basic automation. `None` means *leave it*."""

    name: str | None = None
    place_id: UUID | None = None
    skill_ids: list[str] | None = None
    options: dict[str, str] | None = None
    prompt: str | None = None
    trigger_mode: TriggerMode | None = None
    cron: str | None = None
    timezone: str | None = None
    visibility: Visibility | None = None
    # Webhook mode only (FR-055): `[{"event": "pull_request", "actions": ["opened"]}]`.
    event_filters: list[dict[str, Any]] | None = None


# ── schedules ────────────────────────────────────────────────────────────────────────────


def read_schedule(cron: str | None, timezone: str | None) -> tuple[str, ZoneInfo]:
    """A five-field cron and a real IANA zone, or a refusal naming which one is wrong."""
    expression = " ".join((cron or "").split())
    if len(expression.split(" ")) != 5 or not croniter.is_valid(expression):
        raise InvalidSchedule("cron_invalid")
    try:
        zone = ZoneInfo((timezone or "").strip())
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidSchedule("timezone_unknown") from exc
    return expression, zone


def upcoming(cron: str, timezone: str, *, after: datetime, count: int) -> list[datetime]:
    """The next `count` times the schedule fires, in UTC, strictly after `after`.

    Computed in the automation's own zone, so *8:00 on weekdays* means 8:00 there, daylight
    saving included, and converted to UTC for storage.
    """
    expression, zone = read_schedule(cron, timezone)
    walker = croniter(expression, after.astimezone(zone))
    return [walker.get_next(datetime).astimezone(UTC) for _ in range(count)]


def schedule_preview(cron: str, timezone: str, *, now: datetime | None = None) -> list[datetime]:
    return upcoming(cron, timezone, after=now or utcnow(), count=PREVIEW_COUNT)


def next_run_for(a: Automation, now: datetime) -> datetime | None:
    """When an automation fires next: only an active one on a schedule ever does."""
    if a.status is not AutomationStatus.ACTIVE or a.trigger_mode is not TriggerMode.SCHEDULE:
        return None
    if not a.cron:
        return None
    return upcoming(a.cron, a.timezone, after=now, count=1)[0]


# ── the service ──────────────────────────────────────────────────────────────────────────


class AutomationService:
    def __init__(
        self,
        uow_factory: UowFactory,
        *,
        announce: Announce | None = None,
        revoke: Revoke | None = None,
        runner: AutomationRunner | None = None,
        webhooks: AutomationWebhookService | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._api_limit = FixedWindow(
            Allowance(60, timedelta(minutes=1)), keys_kept=10000, clock=clock
        )
        self._webhooks = webhooks
        self._uow = uow_factory
        self._announce = announce
        self._revoke = revoke
        self._runner = runner
        self._now = clock

    # ── reads ────────────────────────────────────────────────────────────────

    async def list_for(
        self, workspace_id: UUID, user_id: UUID, role: WorkspaceRole, *, archived: bool = False
    ) -> list[AutomationView]:
        async with self._uow() as uow:
            found = await uow.automations.list_visible(
                workspace_id, user_id, role, archived=archived
            )
            latest = await uow.automation_runs.latest_of([a.id for a in found])
        return [
            AutomationView(
                automation=a,
                can_manage=a.may_manage(user_id, role),
                can_set_visibility=a.may_set_visibility(user_id),
                last_run=latest.get(a.id),
            )
            for a in found
        ]

    async def view(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> AutomationView:
        async with self._uow() as uow:
            a = await self._visible(uow, automation_id, user_id, role)
            latest = await uow.automation_runs.latest_of([a.id])
            can_manage = a.may_manage(user_id, role)
            errors: list[GraphError] = []
            if a.kind is AutomationKind.WORKFLOW and can_manage:
                errors = await _graph_errors(uow, a, a.draft_graph, user_id)
        return AutomationView(
            automation=a,
            can_manage=can_manage,
            can_set_visibility=a.may_set_visibility(user_id),
            place_id=a.place_id,
            skill_ids=list(a.skill_ids),
            options=dict(a.place_options),
            last_run=latest.get(a.id),
            draft_errors=[e.as_dict() for e in errors],
        )

    async def workspace_of(self, automation_id: UUID) -> UUID | None:
        """Which workspace an automation is in — for the door's membership check, nothing else."""
        async with self._uow() as uow:
            a = await uow.automations.get(automation_id)
        return a.workspace_id if a else None

    # ── writes ───────────────────────────────────────────────────────────────

    async def create_basic(
        self, workspace_id: UUID, user_id: UUID, role: WorkspaceRole, spec: BasicSpec
    ) -> AutomationView:
        now = self._now()
        name = _name(spec.name)
        prompt = _prompt(spec.prompt)
        trigger = spec.trigger_mode or TriggerMode.SCHEDULE
        timezone = (spec.timezone or DEFAULT_TIMEZONE).strip()
        cron = _schedule_for(trigger, spec.cron, timezone)
        if spec.place_id is None:
            raise AutomationInvalid("automation_place_required")
        status, reason = new_status_for(AutomationKind.BASIC)
        a = Automation(
            workspace_id=workspace_id,
            kind=AutomationKind.BASIC,
            name=name,
            created_by_user_id=user_id,
            status=status,
            status_reason_code=reason,
            visibility=spec.visibility or Visibility.PRIVATE,
            trigger_mode=trigger,
            cron=cron,
            timezone=timezone,
            prompt=prompt,
            created_at=now,
            updated_at=now,
        )
        a.next_run_at = next_run_for(a, now)
        if spec.event_filters is not None:
            a.event_filters = _filters(spec.event_filters)
        _keep_webhook_in_step(a)
        async with self._uow() as uow:
            if await uow.workspaces.get(workspace_id) is None:
                raise NotFound("workspace_not_found")
            skills = await _skills_of(uow, workspace_id, spec.skill_ids or [])
            placement, chosen = await _usable_place(
                uow, workspace_id, spec.place_id, user_id, spec.options or {}
            )
            a.place_id = placement.id
            a.skill_ids = list(skills.keys())
            a.place_options = chosen
            await uow.automations.add(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(a.id, user_id, role)

    async def create_workflow(
        self,
        workspace_id: UUID,
        user_id: UUID,
        role: WorkspaceRole,
        *,
        name: str | None,
        trigger_mode: TriggerMode | None,
        cron: str | None,
        timezone: str | None,
        visibility: Visibility | None = None,
    ) -> AutomationView:
        """An empty Workflow, paused until its first graph is enabled (FR-005)."""
        now = self._now()
        trigger = trigger_mode or TriggerMode.SCHEDULE
        zone = (timezone or DEFAULT_TIMEZONE).strip()
        status, reason = new_status_for(AutomationKind.WORKFLOW)
        a = Automation(
            workspace_id=workspace_id,
            kind=AutomationKind.WORKFLOW,
            name=_name(name),
            created_by_user_id=user_id,
            status=status,
            status_reason_code=reason,
            visibility=visibility or Visibility.PRIVATE,
            trigger_mode=trigger,
            cron=_schedule_for(trigger, cron, zone),
            timezone=zone,
            draft_graph={"schema": 1, "blocks": [], "edges": []},
            created_at=now,
            updated_at=now,
        )
        _keep_webhook_in_step(a)
        async with self._uow() as uow:
            if await uow.workspaces.get(workspace_id) is None:
                raise NotFound("workspace_not_found")
            await uow.automations.add(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(a.id, user_id, role)

    async def update_basic(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None, spec: BasicSpec
    ) -> AutomationView:
        now = self._now()
        closed_to_workspace = False
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if spec.visibility is not None and spec.visibility is not a.visibility:
                if not a.may_set_visibility(user_id):
                    raise Forbidden("automation_visibility_creator_only")
                closed_to_workspace = spec.visibility is Visibility.PRIVATE
                a.visibility = spec.visibility
            if spec.name is not None:
                a.name = _name(spec.name)
            if spec.timezone is not None:
                a.timezone = spec.timezone.strip()
            if spec.trigger_mode is not None:
                a.trigger_mode = spec.trigger_mode
            if spec.event_filters is not None:
                a.event_filters = _filters(spec.event_filters)
            _keep_webhook_in_step(a)
            if spec.cron is not None:
                a.cron = spec.cron
            if a.trigger_mode is TriggerMode.SCHEDULE:
                a.cron = _schedule_for(TriggerMode.SCHEDULE, a.cron, a.timezone)
            else:
                read_schedule("0 0 * * *", a.timezone)  # the zone still has to be real
            if a.kind is AutomationKind.BASIC:
                if spec.prompt is not None:
                    a.prompt = _prompt(spec.prompt)
                await self._update_run_settings(uow, a, user_id, spec)
            elif any(
                v is not None for v in (spec.prompt, spec.place_id, spec.skill_ids, spec.options)
            ):
                raise AutomationInvalid("automation_basic_only")
            a.next_run_at = next_run_for(a, now)
            a.updated_at = now
            await uow.automations.update(a)
            await uow.commit()
        if closed_to_workspace and self._revoke is not None:
            await self._revoke(a.id)
        await self._changed(a)
        return await self.view(automation_id, user_id, role)

    # ── Workflow graphs (FR-030 – FR-036, R9) ─────────────────────────────────

    async def save_graph(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None, graph: Any
    ) -> AutomationView:
        """Keep the draft, whatever is wrong with it, and say what is (FR-036). The live graph —
        what runs — changes only through Enable."""
        if not isinstance(graph, dict):
            raise AutomationInvalid("schema_invalid")
        if len(_json(graph)) > GRAPH_SIZE_MAX:
            raise AutomationInvalid("workflow_graph_too_large", most=GRAPH_SIZE_MAX)
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if a.kind is not AutomationKind.WORKFLOW:
                raise AutomationInvalid("automation_workflow_only")
            a.config_warnings = [w for w in a.config_warnings if w.get("code") != "skill_removed"]
            a.draft_graph = graph
            a.updated_at = self._now()
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(automation_id, user_id, role)

    async def deactivate(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole, *, archive: bool
    ) -> AutomationView:
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if not archive and a.status is AutomationStatus.PAUSED:
                raise Conflict("automation_paused")
            a.move_to(
                AutomationStatus.ARCHIVED if archive else AutomationStatus.PAUSED, now=self._now()
            )
            await uow.automations.update(a)
            await uow.commit()
        await self._stop(a, "automation_archived" if archive else "automation_paused", archive)
        return await self.view(automation_id, user_id, role)

    async def _stop(self, a: Automation, reason: str, running: bool) -> None:
        if self._runner:
            await self._runner.cancel_queued(a.id, reason=reason)
            if running:
                async with self._uow() as uow:
                    active = await uow.automation_runs.open_runs(a.id)
                for run in active:
                    await self._runner.cancel(run.id, reason=reason)
        await self._changed(a)

    async def creator_left(self, workspace_id: UUID, user_id: UUID) -> None:
        async with self._uow() as uow:
            rows = await uow.automations.created_by_in(workspace_id, user_id)
            affected = [a for a in rows if a.status is not AutomationStatus.ARCHIVED]
            for a in affected:
                a.move_to(
                    AutomationStatus.PAUSED, reason=PauseReason.CREATOR_LEFT.value, now=self._now()
                )
                await uow.automations.update(a)
            await uow.commit()
        for a in affected:
            await self._stop(a, "creator_left", True)

    async def take_over(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole
    ) -> AutomationView:
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if role is not WorkspaceRole.OWNER:
                raise Forbidden("automation_manage_required")
            if a.status_reason_code != "creator_left":
                raise Conflict("automation_transition_refused")
            a.created_by_user_id = user_id
            a.move_to(AutomationStatus.PAUSED, now=self._now())
            if a.webhook_nonce:
                a.webhook_nonce = new_nonce()
                a.webhook_token_hash = lookup_hash(
                    derive(SecretKind.WEBHOOK, a.id, a.webhook_nonce)
                )
            if a.api_nonce:
                a.api_nonce = new_nonce()
                a.api_key_hash = lookup_hash(derive(SecretKind.API_KEY, a.id, a.api_nonce))
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(automation_id, user_id, role)

    async def pause_if_failing(self, run: AutomationRun) -> Automation | None:
        if run.automation_id is None or run.status not in (
            AutomationRunStatus.COMPLETED,
            AutomationRunStatus.FAILED,
        ):
            return None
        now = self._now()
        async with self._uow() as uow:
            a = await uow.automations.get_for_update(run.automation_id)
            if not a or a.status is not AutomationStatus.ACTIVE:
                return None
            total, failed = await uow.automation_runs.outcomes_since(a.id, now - timedelta(days=7))
            if total < 50 or failed * 10 < total * 9:
                return None
            a.move_to(AutomationStatus.PAUSED, reason=PauseReason.FAILING_TOO_OFTEN.value, now=now)
            await uow.automations.update(a)
            await uow.commit()
        await self._stop(a, "automation_paused", False)
        return a

    async def enable(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> AutomationView:
        """Make the draft live and the automation active (FR-005, FR-036).

        A Workflow's draft must pass the whole check, with each Agent block's place read as the
        person enabling it — but only for blocks whose place changed since the live graph, as
        everywhere else (R13). A Basic automation, or a Workflow with nothing to check, just
        moves from paused to active.
        """
        now = self._now()
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if a.status_reason_code == "creator_left":
                raise Conflict("creator_left")
            if a.kind is AutomationKind.WORKFLOW:
                errors = await _graph_errors(uow, a, a.draft_graph, user_id)
                if errors:
                    raise WorkflowInvalid("workflow_invalid", errors)
                a.live_graph = a.draft_graph
                a.graph_version += 1
            if a.status is AutomationStatus.PAUSED:
                a.move_to(AutomationStatus.ACTIVE, now=now)
            a.next_run_at = next_run_for(a, now)
            a.updated_at = now
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        if self._runner is not None:
            await self._runner.advance(a.id)
        return await self.view(automation_id, user_id, role)

    # ── secrets (R7, FR-050, FR-054) ──────────────────────────────────────────

    async def secret(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None, kind: SecretKind
    ) -> str:
        """A secret's full value, to copy. Managers only; never in a list or a detail."""
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
        nonce = _nonce_of(a, kind)
        if nonce is None:
            raise NotFound("automation_secret_not_set", kind=kind.value)
        return derive(kind, a.id, nonce)

    async def rotate(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None, kind: SecretKind
    ) -> str:
        """A new nonce: the old value stops matching at once (SC-005)."""
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if _nonce_of(a, kind) is None:
                raise NotFound("automation_secret_not_set", kind=kind.value)
            nonce = new_nonce()
            if kind is SecretKind.WEBHOOK:
                a.webhook_nonce = nonce
                a.webhook_token_hash = lookup_hash(derive(kind, a.id, nonce))
            elif kind is SecretKind.API_KEY:
                a.api_nonce = nonce
                a.api_key_hash = lookup_hash(derive(kind, a.id, nonce))
            else:
                a.signing_nonce = nonce
            a.updated_at = self._now()
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        return derive(kind, a.id, nonce)

    async def set_api(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole, *, enabled: bool
    ) -> AutomationView:
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if a.kind is not AutomationKind.WORKFLOW:
                raise AutomationInvalid("automation_workflow_only")
            if enabled and not a.api_enabled:
                a.api_nonce = new_nonce()
                a.api_key_hash = lookup_hash(derive(SecretKind.API_KEY, a.id, a.api_nonce))
            if not enabled:
                a.api_nonce = a.api_key_hash = None
            a.api_enabled = enabled
            a.updated_at = self._now()
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(automation_id, user_id, role)

    async def check_api(self, automation_id: UUID, key: str, *, charge: bool = True) -> None:
        if not key:
            raise NotFound("automation_not_found")
        async with self._uow() as uow:
            a = await uow.automations.get(automation_id)
            if (
                a is None
                or a.kind is not AutomationKind.WORKFLOW
                or a.status is AutomationStatus.ARCHIVED
                or not a.api_enabled
                or not a.api_key_hash
                or not hmac.compare_digest(a.api_key_hash, lookup_hash(key))
            ):
                raise NotFound("automation_not_found")
        if charge and (wait := self._api_limit.charge(str(automation_id))):
            raise TooManyRequests("rate_limited", retry_after=wait)

    async def set_signing(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None, *, enabled: bool
    ) -> AutomationView:
        """Turn the signing secret on or off (FR-054). On again is a new secret."""
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
            if enabled and a.signing_nonce is None:
                a.signing_nonce = new_nonce()
            elif not enabled:
                a.signing_nonce = None
            a.updated_at = self._now()
            await uow.automations.update(a)
            await uow.commit()
        await self._changed(a)
        return await self.view(automation_id, user_id, role)

    # ── deliveries (FR-056) ──────────────────────────────────────────────────

    async def deliveries_of(
        self,
        automation_id: UUID,
        user_id: UUID,
        role: WorkspaceRole | None,
        *,
        before: datetime | None = None,
        limit: int = 50,
    ) -> list[Delivery]:
        async with self._uow() as uow:
            a = await self._visible(uow, automation_id, user_id, role)
            return list(
                await uow.automation_deliveries.list_by_automation(
                    a.id, before=before, limit=max(1, min(limit, 200))
                )
            )

    async def workspace_of_delivery(self, delivery_id: UUID) -> UUID | None:
        async with self._uow() as uow:
            d = await uow.automation_deliveries.get(delivery_id)
            a = await uow.automations.get(d.automation_id) if d and d.automation_id else None
        return a.workspace_id if a else None

    async def delivery(
        self, delivery_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> tuple[Delivery, bool]:
        """One delivery and whether the caller manages its automation."""
        async with self._uow() as uow:
            d = await uow.automation_deliveries.get(delivery_id)
            a = await uow.automations.get(d.automation_id) if d and d.automation_id else None
        if d is None or a is None or not a.may_view(user_id, role):
            raise NotFound("automation_delivery_not_found")
        return d, a.status is not AutomationStatus.ARCHIVED and a.may_manage(user_id, role)

    async def replay(
        self, delivery_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> Delivery:
        """A new delivery and a new run from an old payload (FR-056). A delivery whose signature
        failed, or that never got as far as a payload, cannot be replayed."""
        original, _ = await self.delivery(delivery_id, user_id, role)
        async with self._uow() as uow:
            assert original.automation_id is not None
            a = await self._managed(uow, original.automation_id, user_id, role)
        if original.signature == "invalid" or original.response_status in ("invalid", "rejected"):
            raise Conflict("delivery_not_replayable")
        assert self._webhooks is not None, "the webhook service is wired in the container"
        return await self._webhooks.replay(original, a)

    # ── runs ─────────────────────────────────────────────────────────────────

    async def prompt_preview(
        self, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> str:
        """The message a manual run would send now, frame and all (R8)."""
        async with self._uow() as uow:
            a = await self._visible(uow, automation_id, user_id, role)
        return automation_prompt.compose(
            a.prompt or "",
            source=RunSource.MANUAL,
            at=self._now(),
            timezone=a.timezone,
            can_publish_files=a.kind is AutomationKind.BASIC and BASIC_CAN_PUBLISH_FILES,
        )

    async def run_now(
        self,
        automation_id: UUID,
        user_id: UUID,
        role: WorkspaceRole | None,
        *,
        input_text: str | None = None,
    ) -> AutomationRun:
        """A manual run (FR-004). Queued behind an open run; refused while paused."""
        async with self._uow() as uow:
            a = await self._managed(uow, automation_id, user_id, role)
        if a.status is AutomationStatus.PAUSED:
            raise Conflict("automation_paused")
        text = (input_text or "").strip() or None
        if text is not None and len(text) > INPUT_TEXT_MAX:
            raise AutomationInvalid("input_text_too_long", max=INPUT_TEXT_MAX)
        assert self._runner is not None, "the runner is wired in the container"
        return await self._runner.enqueue(
            a.id,
            Trigger(source=RunSource.MANUAL, started_by_user_id=user_id, input_text=text),
        )

    async def runs_of(
        self,
        automation_id: UUID,
        user_id: UUID,
        role: WorkspaceRole | None,
        *,
        before: datetime | None = None,
        limit: int = 50,
    ) -> list[AutomationRun]:
        async with self._uow() as uow:
            a = await self._visible(uow, automation_id, user_id, role)
            return list(
                await uow.automation_runs.list_by_automation(
                    a.id, before=before, limit=max(1, min(limit, 200))
                )
            )

    async def workspace_of_run(self, automation_run_id: UUID) -> UUID | None:
        async with self._uow() as uow:
            run = await uow.automation_runs.get(automation_run_id)
        return run.workspace_id if run else None

    async def visible_run_parent(
        self, automation_run_id: UUID, user_id: UUID, role: WorkspaceRole
    ) -> Automation:
        """Check trace access without loading every sibling run, file and block result."""
        async with self._uow() as uow:
            run = await uow.automation_runs.get(automation_run_id)
            if run is None or run.automation_id is None:
                raise NotFound("automation_run_not_found")
            parent = await uow.automations.get(run.automation_id)
            if parent is None or not parent.may_view(user_id, role):
                raise NotFound("automation_run_not_found")
            return parent

    async def run_detail(
        self, automation_run_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> RunDetail:
        async with self._uow() as uow:
            run = await uow.automation_runs.get(automation_run_id)
            if run is None or run.automation_id is None:
                raise NotFound("automation_run_not_found")
            a = await uow.automations.get(run.automation_id)
            if a is None or not a.may_view(user_id, role):
                raise NotFound("automation_run_not_found")
            agent_runs = await uow.runs.list_by_automation_run(run.id)
            files = list(await uow.automation_run_files.list_by_run(run.id))
            blocks = list(await uow.automation_block_results.list_by_run(run.id))
        return RunDetail(
            run=run,
            automation=a,
            can_manage=a.may_manage(user_id, role),
            agent_run_ids=[r.id for r in agent_runs],
            files=files,
            blocks=blocks,
        )

    async def cancel_run(
        self, automation_run_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> AutomationRun:
        detail = await self.run_detail(automation_run_id, user_id, role)
        if not detail.can_manage:
            raise Forbidden("automation_manage_required")
        assert self._runner is not None, "the runner is wired in the container"
        return await self._runner.cancel(automation_run_id)

    # ── helpers ──────────────────────────────────────────────────────────────

    async def _update_run_settings(
        self, uow: UnitOfWork, a: Automation, user_id: UUID, spec: BasicSpec
    ) -> None:
        """Place, skills and options of a Basic automation — settings of the automation itself."""
        assert a.workspace_id is not None
        if spec.skill_ids is not None:
            a.skill_ids = list((await _skills_of(uow, a.workspace_id, spec.skill_ids)).keys())
            # A person saving the skills has seen the warning about a deleted one (T055).
            a.config_warnings = [
                w for w in a.config_warnings if w.get("code") != "skill_removed"
            ]
        if spec.place_id is not None and spec.place_id != a.place_id:
            # The place is checked as the person changing it, and only because it changed (R13).
            placement, chosen = await _usable_place(
                uow, a.workspace_id, spec.place_id, user_id, spec.options or {}
            )
            a.place_id = placement.id
            a.place_options = chosen
        elif spec.options is not None and a.place_id is not None:
            # Same place, new settings: what the place offers decides, as on an agent (FR-007k).
            placement = await uow.placements.get(a.workspace_id, a.place_id)
            if placement is not None:
                chosen = {str(k): str(v) for k, v in spec.options.items()}
                placement.refuse_unchosen(chosen)
                a.place_options = chosen

    async def _visible(
        self, uow: UnitOfWork, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> Automation:
        a = await uow.automations.get(automation_id)
        if a is None or not a.may_view(user_id, role):
            raise NotFound("automation_not_found")
        return a

    async def _managed(
        self, uow: UnitOfWork, automation_id: UUID, user_id: UUID, role: WorkspaceRole | None
    ) -> Automation:
        a = await uow.automations.get_for_update(automation_id)
        if a is None or not a.may_view(user_id,role):
            raise NotFound("automation_not_found")
        if not a.may_manage(user_id, role):
            raise Forbidden("automation_manage_required")
        if a.status is AutomationStatus.ARCHIVED:
            raise AutomationInvalid("automation_archived")
        return a

    async def _changed(self, a: Automation) -> None:
        if self._announce is not None and a.workspace_id is not None:
            await self._announce(a.workspace_id, a.id)


# ── small rules ──────────────────────────────────────────────────────────────────────────


def _keep_webhook_in_step(a: Automation) -> None:
    """A webhook automation has a URL; anything else has none (FR-003, FR-050).

    Switching into webhook mode makes a new URL; switching out drops it at once, so the old URL
    answers 404 from that moment, and switching back makes another new one.
    """
    if a.trigger_mode is TriggerMode.WEBHOOK:
        if a.webhook_nonce is None:
            a.webhook_nonce = new_nonce()
            a.webhook_token_hash = lookup_hash(derive(SecretKind.WEBHOOK, a.id, a.webhook_nonce))
    else:
        a.webhook_nonce = None
        a.webhook_token_hash = None


def _nonce_of(a: Automation, kind: SecretKind) -> str | None:
    return {
        SecretKind.WEBHOOK: a.webhook_nonce,
        SecretKind.API_KEY: a.api_nonce,
        SecretKind.SIGNING: a.signing_nonce,
    }[kind]


def _filters(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cleaned filters, refused as 422 like any other part of an automation that cannot be read."""
    try:
        return clean_filters(raw)
    except BadRequest as exc:
        raise AutomationInvalid("event_filters_invalid", **exc.params) from exc


def _name(raw: str | None) -> str:
    name = (raw or "").strip()
    if not name:
        raise AutomationInvalid("automation_name_required")
    if len(name) > NAME_MAX:
        raise AutomationInvalid("automation_name_too_long", most=NAME_MAX)
    return name


def _prompt(raw: str | None) -> str:
    # Kept exactly as written — only checked for being there (FR-013).
    if raw is None or not raw.strip():
        raise AutomationInvalid("automation_prompt_required")
    return raw


def _schedule_for(trigger: TriggerMode, cron: str | None, timezone: str) -> str | None:
    if trigger is TriggerMode.SCHEDULE:
        expression, _ = read_schedule(cron, timezone)
        return expression
    read_schedule("0 0 * * *", timezone)  # a webhook automation still has a real timezone
    return cron.strip() if cron and cron.strip() else None


async def _skills_of(
    uow: UnitOfWork, workspace_id: UUID, skill_ids: Sequence[str]
) -> Mapping[str, str]:
    """id → name for skills of this workspace, in the order given (FR-012)."""
    wanted: list[UUID] = []
    for raw in dict.fromkeys(skill_ids):
        try:
            wanted.append(UUID(str(raw)))
        except ValueError as exc:
            raise AutomationInvalid("skill_not_in_workspace") from exc
    found = {s.id: s for s in await uow.skills.list_by_ids(wanted)}
    out: dict[str, str] = {}
    for sid in wanted:
        skill = found.get(sid)
        if skill is None or skill.workspace_id not in (workspace_id, None):
            raise AutomationInvalid("skill_not_in_workspace")
        out[str(sid)] = skill.name
    return out


async def _usable_place(
    uow: UnitOfWork,
    workspace_id: UUID,
    place_id: UUID,
    user_id: UUID,
    options: Mapping[str, Any],
):  # noqa: ANN202 - Placement, kept out of the import list on purpose
    """The place, read as `user_id` (FR-011, FR-025): refused the way agent creation refuses."""
    placement = await uow.placements.get(workspace_id, place_id, for_user_id=user_id)
    if placement is None:
        raise NotFound("placement_not_found")
    if not placement.ready:
        raise PlacementNotReady(
            "placement_not_ready", reason=placement.not_ready_reason or "unknown"
        )
    chosen = {str(k): str(v) for k, v in options.items()}
    placement.refuse_unchosen(chosen)
    if not placement.carried_by:
        raise PlacementNotReady("placement_not_ready", reason=PLACEMENT_CARRIES_NOTHING)
    return placement, chosen


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


async def _graph_errors(
    uow: UnitOfWork, a: Automation, graph: Any, user_id: UUID
) -> list[GraphError]:
    """The whole check of FR-036 on `graph`, the database questions answered first.

    The place of an Agent block is read as `user_id`, and only when it differs from the same
    block's place in the live graph (R13): an owner may have put a block on a machine the person
    now editing the prompt could not choose, and that is not this person's error.
    """
    assert a.workspace_id is not None
    parsed, _ = workflow_graph.read(graph)
    live, _ = workflow_graph.read(a.live_graph) if a.live_graph else (None, [])
    agents = [b for b in parsed.blocks.values() if b.type in (BlockType.AGENT, BlockType.ROUTER)]
    reasons: dict[str, str | None] = {}
    for b in agents:
        place = b.config.get("place_id")
        before = live.blocks.get(b.key) if live else None
        if not isinstance(place, str) or not place:
            continue
        if before is not None and before.config.get("place_id") == place:
            continue
        reasons[b.key] = await _place_problem(uow, a.workspace_id, place, user_id, b.config)
    wanted = {
        s for b in agents if b.type == BlockType.AGENT
        if isinstance(b.config.get("skill_ids"), list)
        for s in b.config["skill_ids"] if isinstance(s, str) and s
    }
    known = set(await _known_skills(uow, a.workspace_id, wanted))
    return workflow_graph.check(
        graph,
        place_check=lambda b: reasons.get(b.key),
        skill_check=lambda s: s in known,
    )


async def _place_problem(
    uow: UnitOfWork, workspace_id: UUID, place: str, user_id: UUID, config: Mapping[str, Any]
) -> str | None:
    try:
        place_id = UUID(place)
    except ValueError:
        return "placement_not_found"
    options = config.get("options") or {}
    try:
        await _usable_place(
            uow, workspace_id, place_id, user_id, options if isinstance(options, Mapping) else {}
        )
    except CodedError as exc:
        return exc.code
    return None


async def _known_skills(uow: UnitOfWork, workspace_id: UUID, wanted: set[str]) -> list[str]:
    ids: list[UUID] = []
    for raw in wanted:
        try:
            ids.append(UUID(raw))
        except ValueError:
            continue
    found = await uow.skills.list_by_ids(ids) if ids else []
    return [str(s.id) for s in found if s.workspace_id in (workspace_id, None)]
