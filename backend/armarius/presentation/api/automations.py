"""Person-facing doors of automations (spec 006, T010, contracts/server-api.md).

Every door goes through `require_member` first, then asks the automation itself who may see and
who may manage it. An automation the caller may not see answers **not found**, the same as no
such automation (Constitution I); one they may see but not manage answers **403**
`automation_manage_required`. No answer here ever carries a secret (FR-050).
"""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Response

from armarius.application.use_cases.automations import (
    AutomationView,
    BasicSpec,
    RunDetail,
    schedule_preview,
)
from armarius.domain.entities.automation import (
    AutomationKind,
    AutomationRun,
    BlockResult,
    Delivery,
    TriggerMode,
    Visibility,
)
from armarius.domain.entities.membership import WorkspaceRole
from armarius.infrastructure.security.automation_secrets import SecretKind, derive
from armarius.presentation.api.access import caller_id, require_member
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.container import Container
from armarius.presentation.deps import ContainerDep
from armarius.presentation.schemas import (
    AutomationCreateIn,
    AutomationLastRunOut,
    AutomationListItemOut,
    AutomationOut,
    AutomationPatchIn,
    AutomationRunFileOut,
    AutomationRunIn,
    AutomationRunOut,
    AutomationSecretOut,
    DeliveryOut,
    PromptPreviewOut,
    SchedulePreviewIn,
    SchedulePreviewOut,
    SigningIn,
    WorkflowGraphIn,
)
from armarius.shared.errors import NotFound

router = APIRouter(prefix="/v1", tags=["automations"])


@router.get("/workspaces/{workspace_id}/automations", response_model=list[AutomationListItemOut])
async def list_automations(
    workspace_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
    archived: bool = False,
) -> list[AutomationListItemOut]:
    role = await require_member(container, user, workspace_id)
    who = caller_id(user)
    assert who is not None
    views = await container.automations.list_for(workspace_id, who, role, archived=archived)
    return [_list_item(v) for v in views]


@router.post(
    "/workspaces/{workspace_id}/automations", response_model=AutomationOut, status_code=201
)
async def create_automation(
    workspace_id: UUID, body: AutomationCreateIn, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    # Every member may make one (FR-060).
    role = await require_member(container, user, workspace_id)
    who = caller_id(user)
    assert who is not None
    trigger = TriggerMode(body.trigger_mode)
    visibility = Visibility(body.visibility)
    if AutomationKind(body.kind) is AutomationKind.WORKFLOW:
        view = await container.automations.create_workflow(
            workspace_id,
            who,
            role,
            name=body.name,
            trigger_mode=trigger,
            cron=body.cron,
            timezone=body.timezone,
            visibility=visibility,
        )
    else:
        view = await container.automations.create_basic(
            workspace_id,
            who,
            role,
            BasicSpec(
                name=body.name,
                place_id=body.place_id,
                skill_ids=body.skill_ids,
                options=body.options,
                prompt=body.prompt,
                trigger_mode=trigger,
                cron=body.cron,
                timezone=body.timezone,
                visibility=visibility,
                event_filters=body.event_filters,
            ),
        )
    return _full(view)


@router.post(
    "/workspaces/{workspace_id}/automations/schedule-preview",
    response_model=SchedulePreviewOut,
)
async def preview_schedule(
    workspace_id: UUID, body: SchedulePreviewIn, container: ContainerDep, user: CurrentUser
) -> SchedulePreviewOut:
    await require_member(container, user, workspace_id)
    return SchedulePreviewOut(next=schedule_preview(body.cron, body.timezone))


@router.get("/automations/{automation_id}", response_model=AutomationOut)
async def get_automation(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.view(automation_id, who, role))


@router.patch("/automations/{automation_id}", response_model=AutomationOut)
async def update_automation(
    automation_id: UUID, body: AutomationPatchIn, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    view = await container.automations.update_basic(
        automation_id,
        who,
        role,
        BasicSpec(
            name=body.name,
            place_id=body.place_id,
            skill_ids=body.skill_ids,
            options=body.options,
            prompt=body.prompt,
            trigger_mode=TriggerMode(body.trigger_mode) if body.trigger_mode else None,
            cron=body.cron,
            timezone=body.timezone,
            visibility=Visibility(body.visibility) if body.visibility else None,
            event_filters=body.event_filters,
        ),
    )
    return _full(view)


@router.get("/automations/{automation_id}/prompt-preview", response_model=PromptPreviewOut)
async def preview_prompt(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> PromptPreviewOut:
    """What a manual run would send to the agent right now — the *see the message* button (R8)."""
    who, role = await _caller_in(container, user, automation_id)
    return PromptPreviewOut(
        prompt=await container.automations.prompt_preview(automation_id, who, role)
    )


# ── secrets, signing, deliveries (R7, FR-050, FR-054, FR-056) ────────────────────────────


@router.get("/automations/{automation_id}/secrets/{kind}", response_model=AutomationSecretOut)
async def read_secret(
    automation_id: UUID,
    kind: SecretKind,
    container: ContainerDep,
    user: CurrentUser,
    response: Response,
) -> AutomationSecretOut:
    who, role = await _caller_in(container, user, automation_id)
    value = await container.automations.secret(automation_id, who, role, kind)
    response.headers["Cache-Control"] = "no-store"
    return _secret_out(kind, value)


@router.post(
    "/automations/{automation_id}/secrets/{kind}/rotate", response_model=AutomationSecretOut
)
async def rotate_secret(
    automation_id: UUID,
    kind: SecretKind,
    container: ContainerDep,
    user: CurrentUser,
    response: Response,
) -> AutomationSecretOut:
    """A new value; the old one stops working at once (SC-005)."""
    who, role = await _caller_in(container, user, automation_id)
    value = await container.automations.rotate(automation_id, who, role, kind)
    response.headers["Cache-Control"] = "no-store"
    return _secret_out(kind, value)


@router.put("/automations/{automation_id}/graph", response_model=AutomationOut)
async def save_graph(
    automation_id: UUID, body: WorkflowGraphIn, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    """Keep a Workflow's draft; always 200, with what is wrong in `draft_errors` (FR-036)."""
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.save_graph(automation_id, who, role, body.graph))


@router.post("/automations/{automation_id}/take-over", response_model=AutomationOut)
async def take_over_automation(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.take_over(automation_id, who, role))


@router.post("/automations/{automation_id}/archive", response_model=AutomationOut)
async def archive_automation(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.deactivate(automation_id, who, role, archive=True))


@router.post("/automations/{automation_id}/pause", response_model=AutomationOut)
async def pause_automation(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.deactivate(automation_id, who, role, archive=False))


@router.post("/automations/{automation_id}/enable", response_model=AutomationOut)
async def enable_automation(
    automation_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    """Make the draft live and the automation active; 422 `workflow_invalid` with `errors[]`."""
    who, role = await _caller_in(container, user, automation_id)
    return _full(await container.automations.enable(automation_id, who, role))


@router.put("/automations/{automation_id}/api", response_model=AutomationOut)
async def set_api(
    automation_id: UUID, body: SigningIn, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(
        await container.automations.set_api(automation_id, who, role, enabled=body.enabled)
    )


@router.put("/automations/{automation_id}/signing", response_model=AutomationOut)
async def set_signing(
    automation_id: UUID, body: SigningIn, container: ContainerDep, user: CurrentUser
) -> AutomationOut:
    who, role = await _caller_in(container, user, automation_id)
    return _full(
        await container.automations.set_signing(automation_id, who, role, enabled=body.enabled)
    )


@router.get("/automations/{automation_id}/deliveries", response_model=list[DeliveryOut])
async def list_deliveries(
    automation_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
    before: datetime | None = None,
    limit: int = 50,
) -> list[DeliveryOut]:
    who, role = await _caller_in(container, user, automation_id)
    found = await container.automations.deliveries_of(
        automation_id, who, role, before=before, limit=limit
    )
    return [_delivery_out(d, brief=True) for d in found]


@router.get("/automation-deliveries/{delivery_id}", response_model=DeliveryOut)
async def get_delivery(
    delivery_id: UUID, container: ContainerDep, user: CurrentUser
) -> DeliveryOut:
    who, role = await _caller_in_delivery(container, user, delivery_id)
    d, manages = await container.automations.delivery(delivery_id, who, role)
    return _delivery_out(d, can_manage=manages)


@router.post("/automation-deliveries/{delivery_id}/replay", response_model=DeliveryOut)
async def replay_delivery(
    delivery_id: UUID, container: ContainerDep, user: CurrentUser
) -> DeliveryOut:
    """A new delivery and a new run from this one's payload (FR-056)."""
    who, role = await _caller_in_delivery(container, user, delivery_id)
    return _delivery_out(
        await container.automations.replay(delivery_id, who, role), can_manage=True
    )


# ── runs ─────────────────────────────────────────────────────────────────────────────────


@router.post(
    "/automations/{automation_id}/runs", response_model=AutomationRunOut, status_code=201
)
async def run_automation(
    automation_id: UUID,
    body: AutomationRunIn,
    container: ContainerDep,
    user: CurrentUser,
) -> AutomationRunOut:
    """Run it now (FR-004). Queued behind a run already open; 409 while paused."""
    who, role = await _caller_in(container, user, automation_id)
    run = await container.automations.run_now(
        automation_id, who, role, input_text=body.input_text
    )
    return _run_out(run, can_manage=True)


@router.get("/automations/{automation_id}/runs", response_model=list[AutomationRunOut])
async def list_automation_runs(
    automation_id: UUID,
    container: ContainerDep,
    user: CurrentUser,
    before: datetime | None = None,
    limit: int = 50,
) -> list[AutomationRunOut]:
    who, role = await _caller_in(container, user, automation_id)
    runs = await container.automations.runs_of(
        automation_id, who, role, before=before, limit=limit
    )
    return [_run_out(r, brief=True) for r in runs]


@router.get("/automation-runs/{automation_run_id}", response_model=AutomationRunOut)
async def get_automation_run(
    automation_run_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationRunOut:
    who, role = await _caller_in_run(container, user, automation_run_id)
    return _detail_out(await container.automations.run_detail(automation_run_id, who, role))


@router.post("/automation-runs/{automation_run_id}/cancel", response_model=AutomationRunOut)
async def cancel_automation_run(
    automation_run_id: UUID, container: ContainerDep, user: CurrentUser
) -> AutomationRunOut:
    """Stop a queued or running run (FR-073). Sends no letter."""
    who, role = await _caller_in_run(container, user, automation_run_id)
    await container.automations.cancel_run(automation_run_id, who, role)
    return _detail_out(await container.automations.run_detail(automation_run_id, who, role))


@router.get("/automation-runs/{automation_run_id}/files/{file_id}/content")
async def download_automation_file(
    automation_run_id: UUID, file_id: UUID, container: ContainerDep, user: CurrentUser
) -> Response:
    """One file a run handed back, as an attachment, for whoever may see the run (FR-015)."""
    who, role = await _caller_in_run(container, user, automation_run_id)
    try:
        await container.automations.run_detail(automation_run_id, who, role)
        may_view = True
    except LookupError:
        may_view = False
    file, data = await container.automation_files.content(
        automation_run_id, file_id, may_view=may_view
    )
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file.name)}"},
    )


# ── helpers ──────────────────────────────────────────────────────────────────────────────


def _secret_out(kind: SecretKind, value: str) -> AutomationSecretOut:
    return AutomationSecretOut(
        kind=kind.value,
        value=value,
        url_path=f"/v1/hooks/automations/{value}" if kind is SecretKind.WEBHOOK else None,
    )


def _delivery_out(d: Delivery, *, brief: bool = False, can_manage: bool = False) -> DeliveryOut:
    assert d.automation_id is not None
    replayable = d.signature != "invalid" and d.response_status not in ("invalid", "rejected")
    return DeliveryOut(
        id=d.id,
        automation_id=d.automation_id,
        received_at=d.received_at,
        event=d.event,
        action=d.action,
        signature=d.signature,
        idempotency_key=d.idempotency_key,
        response_status=d.response_status,
        http_status=d.http_status,
        reason_code=d.reason_code,
        automation_run_id=d.automation_run_id,
        duplicate_of=d.duplicate_of,
        replay_of=d.replay_of,
        payload=None if brief else d.payload,
        headers={} if brief else dict(d.headers),
        can_replay=can_manage and replayable,
    )


async def _caller_in_delivery(
    container: Container, user: object, delivery_id: UUID
) -> tuple[UUID, WorkspaceRole]:
    workspace_id = await container.automations.workspace_of_delivery(delivery_id)
    if workspace_id is None:
        raise NotFound("automation_delivery_not_found")
    role = await require_member(
        container, user, workspace_id, not_found="automation_delivery_not_found"
    )
    who = caller_id(user)
    assert who is not None
    return who, role


async def _caller_in_run(
    container: Container, user: object, run_id: UUID
) -> tuple[UUID, WorkspaceRole]:
    workspace_id = await container.automations.workspace_of_run(run_id)
    if workspace_id is None:
        raise NotFound("automation_run_not_found")
    role = await require_member(
        container, user, workspace_id, not_found="automation_run_not_found"
    )
    who = caller_id(user)
    assert who is not None
    return who, role


def _run_out(
    run: AutomationRun, *, brief: bool = False, can_manage: bool = False
) -> AutomationRunOut:
    assert run.automation_id is not None
    return AutomationRunOut(
        id=run.id,
        automation_id=run.automation_id,
        source=run.source.value,
        status=run.status.value,
        reason_code=run.reason_code,
        reason_params=run.reason_params,
        started_by_user_id=run.started_by_user_id,
        trigger_at=run.trigger_at,
        input_text=None if brief else run.input_text,
        input_payload=None if brief else run.input_payload,
        output_text=None if brief else run.output_text,
        excerpt=_excerpt(run.output_text),
        missed_count=run.missed_count,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        can_manage=can_manage,
    )


def _detail_out(detail: RunDetail) -> AutomationRunOut:
    out = _run_out(detail.run, can_manage=detail.can_manage)
    out.agent_run_ids = list(detail.agent_run_ids)
    out.files = [AutomationRunFileOut.model_validate(f, from_attributes=True) for f in detail.files]
    out.blocks = [_block_out(b) for b in detail.blocks]
    out.graph = detail.run.graph
    return out


#: Longest text of one port a block result shows (data-model); the rest stays in the database.
_SHOWN = 64 * 1024


def _shown(values: dict | None) -> dict | None:
    if values is None:
        return None
    out: dict = {}
    cut = list(values.get("_truncated") or [])
    for port, value in values.items():
        if port == "_truncated":
            continue
        if isinstance(value, str) and len(value) > _SHOWN:
            out[port] = value[:_SHOWN]
            cut.append(port)
        else:
            out[port] = value
    if cut:
        out["_truncated"] = sorted(set(cut))
    return out


def _block_out(b: BlockResult) -> dict:
    return {
        "block_key": b.block_key,
        "iteration": b.iteration,
        "status": b.status.value,
        "input": _shown(b.input),
        "output": _shown(b.output),
        "run_id": str(b.run_id) if b.run_id else None,
        "reason_code": b.reason_code,
        "reason_params": b.reason_params,
        "started_at": b.started_at.isoformat() if b.started_at else None,
        "finished_at": b.finished_at.isoformat() if b.finished_at else None,
    }



async def _caller_in(
    container: Container, user: object, automation_id: UUID
) -> tuple[UUID, WorkspaceRole]:
    """The caller and their role in the automation's workspace — or *not found*, whether the
    automation does not exist or sits in a workspace they are not in (Constitution I)."""
    workspace_id = await container.automations.workspace_of(automation_id)
    if workspace_id is None:
        raise NotFound("automation_not_found")
    role = await require_member(container, user, workspace_id, not_found="automation_not_found")
    who = caller_id(user)
    assert who is not None
    return who, role


def _last_run(view: AutomationView) -> AutomationLastRunOut | None:
    run = view.last_run
    if run is None:
        return None
    return AutomationLastRunOut(
        id=run.id,
        status=run.status.value,
        source=run.source.value,
        reason_code=run.reason_code,
        reason_params=run.reason_params,
        created_at=run.created_at,
        finished_at=run.finished_at,
        excerpt=_excerpt(run.output_text),
    )


# Markdown marks that mean nothing in a one-line excerpt: heading hashes and list bullets at the
# start of a line, emphasis and code ticks anywhere. The result itself is still shown as Markdown.
_LINE_MARKS = re.compile(r"^\s{0,3}(?:#{1,6}\s+|[-*+]\s+|>\s?|\d+\.\s+)", re.MULTILINE)
_INLINE_MARKS = re.compile(r"(\*\*|__|\*|`+|~~)")


def _excerpt(text: str | None, limit: int = 160) -> str | None:
    """The opening of a result, flattened to one line and stripped of Markdown, for a list row."""
    if not text:
        return text
    plain = _INLINE_MARKS.sub("", _LINE_MARKS.sub("", text))
    flat = " ".join(plain.split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def _list_item(view: AutomationView) -> AutomationListItemOut:
    a = view.automation
    assert a.workspace_id is not None and a.created_by_user_id is not None
    return AutomationListItemOut(
        id=a.id,
        workspace_id=a.workspace_id,
        name=a.name,
        kind=a.kind.value,
        trigger_mode=a.trigger_mode.value,
        cron=a.cron,
        timezone=a.timezone,
        status=a.status.value,
        status_reason_code=a.status_reason_code,
        visibility=a.visibility.value,
        created_by=a.created_by_user_id,
        can_manage=view.can_manage,
        next_run_at=a.next_run_at,
        last_run=_last_run(view),
    )


def _full(view: AutomationView) -> AutomationOut:
    a = view.automation
    item = _list_item(view)
    return AutomationOut(
        **item.model_dump(),
        can_set_visibility=view.can_set_visibility,
        prompt=a.prompt,
        place_id=view.place_id,
        skill_ids=view.skill_ids,
        options=view.options,
        draft_graph=a.draft_graph,
        live_graph=a.live_graph,
        graph_version=a.graph_version,
        draft_errors=view.draft_errors,
        event_filters=a.event_filters,
        config_warnings=a.config_warnings,
        api_enabled=a.api_enabled,
        has_webhook=a.webhook_nonce is not None,
        webhook_hint=(
            derive(SecretKind.WEBHOOK, a.id, a.webhook_nonce)[-4:]
            if a.webhook_nonce is not None and view.can_manage
            else None
        ),
        signing_enabled=a.signing_nonce is not None,
        created_at=a.created_at,
        updated_at=a.updated_at,
    )
