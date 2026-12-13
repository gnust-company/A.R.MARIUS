"""Hybrid SSE — the server→browser streams (API_CONTRACT §2, §8; spec 001).

  - ``GET /v1/workspaces/{ws}/events``   — always-on workspace control-plane stream.
  - ``GET /v1/tasks/{task_id}/stream``   — per-task live run trace, opened on demand.
  - ``GET /v1/projects/{id}/events``     — project board: phase, task status, stall flags.
  - ``GET /v1/inbox/events``             — the caller's own inbox: new items, resolutions.

Both are **Web-App-only** (JWT-scoped; agents never read SSE), frame one event per
``event:``/``data:``/``id:`` block, and honour ``Last-Event-ID`` (header or
``?last_event_id=``) for resume by replaying everything the client missed.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from uuid import UUID

from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse

from armarius.infrastructure.events.topic_bus import (
    automation_topic,
    patron_topic,
    project_topic,
)
from armarius.infrastructure.events.workspace_trace import EVENT_MEMBERSHIP_REVOKED
from armarius.presentation.api.access import require_member
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.container import EVENT_AUTOMATION_ACCESS_REVOKED
from armarius.presentation.deps import ContainerDep
from armarius.shared.errors import NotFound

router = APIRouter(prefix="/v1", tags=["events"])


def _resume_from(request: Request) -> int:
    """Last-Event-ID — browsers resend it as a header; we also accept a query param."""
    raw = request.headers.get("last-event-id") or request.query_params.get("last_event_id")
    try:
        return int(raw) if raw is not None else 0
    except ValueError:
        return 0


def _is_live(request: Request) -> bool:
    """Default: an always-on live stream. ``?live=0`` is a finite **catch-up** response —
    it replays everything after ``Last-Event-ID`` and closes (a long-poll fallback for
    clients/proxies that cannot hold a persistent SSE connection)."""
    return request.query_params.get("live", "1").lower() not in ("0", "false", "no")


def _frame(event) -> dict:
    return {"id": str(event.seq), "event": event.type, "data": json.dumps(event.data)}


async def _require_own_workspace(
    container, user, workspace_id: UUID | None, not_found: str
) -> None:
    """Every stream is workspace-scoped: not a member reads as *not found*, never
    *forbidden*, so a caller cannot probe for the existence of another workspace's rows
    (Constitution I, spec 005 R2)."""
    await require_member(container, user, workspace_id, not_found=not_found)


def _revoked(queue: asyncio.Queue, workspace_id: UUID) -> bool:
    """Whether the person's own channel has said they lost `workspace_id` (spec 005 FR-015).

    Drained without waiting: it is checked between the stream's own events, never instead of
    them.
    """
    while True:
        try:
            event = queue.get_nowait()
        except asyncio.QueueEmpty:
            return False
        if event.type == EVENT_MEMBERSHIP_REVOKED and event.data.get("workspace_id") == str(
            workspace_id
        ):
            return True


async def _stream(
    container,
    request: Request,
    topic: str,
    *,
    member: tuple[UUID, UUID] | None = None,
    closes_on: str | None = None,
) -> EventSourceResponse:
    """Serve `topic` as server-sent events.

    `member` is (user, workspace) for every stream that hangs off a workspace. A stream
    checks membership when it opens, and a person removed while one is open must not keep
    listening until they happen to reload (spec 005 FR-015, R9) — so the stream also listens
    on that person's own channel and closes when `membership.revoked` names its workspace.

    `closes_on` names an event of the topic itself after which this listener's stream ends:
    the event is delivered, so the screen knows why, and nothing after it is (spec 006, R13).
    """
    after = _resume_from(request)
    live = _is_live(request)
    bus = container.control_bus

    async def generator() -> AsyncIterator[dict]:
        # Attach the live queue BEFORE snapshotting the backlog so nothing slips through
        # the hand-off; de-duplicate the overlap by seq.
        queue, unregister = bus.register(topic)
        revocations, stop_watching = (
            bus.register(patron_topic(member[0])) if member else (None, lambda: None)
        )
        try:
            last = after
            for event in bus.backlog(topic, after_seq=last):
                last = event.seq
                yield _frame(event)
            if not live:
                # Catch-up mode: the backlog is a snapshot, so an event published while we
                # were yielding it landed on the live queue but not the snapshot. Drain the
                # queue (de-duplicated by seq) so this finite response is gap-free, then close.
                while True:
                    try:
                        event = queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    if event.seq <= last:
                        continue
                    last = event.seq
                    yield _frame(event)
                return
            while True:
                if member and revocations is not None and _revoked(revocations, member[1]):
                    break
                # Poll with a short timeout so a disconnected client is noticed even while
                # the topic is idle. Cancelling a queue.get() (unlike a generator) is safe.
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=1.0)
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    continue
                if event.seq <= last:
                    continue
                last = event.seq
                yield _frame(event)
                if closes_on is not None and event.type == closes_on:
                    break
        finally:
            unregister()
            stop_watching()

    return EventSourceResponse(generator())


@router.get("/workspaces/{workspace_id}/events")
async def workspace_events(
    workspace_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    await _require_own_workspace(container, user, workspace_id, "workspace_not_found")
    return await _stream(
        container, request, f"ws:{workspace_id}", member=(user.id, workspace_id)
    )


@router.get("/tasks/{task_id}/stream")
async def task_stream(
    task_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    task = await container.tasks.get(task_id)
    if task is None:
        raise NotFound("task_not_found")
    project = await container.projects.get_project(task.project_id)
    if project is None:
        raise NotFound("task_not_found")
    await _require_own_workspace(container, user, project.workspace_id, "task_not_found")
    return await _stream(
        container, request, f"task:{task_id}", member=(user.id, project.workspace_id)
    )


@router.get("/projects/{project_id}/leader-chat/stream")
async def leader_chat_stream(
    project_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    """Live trace of the project's Chat-with-Leader turn (#82) — the Leader's reply
    streams here as ``assistant.delta`` events, plus ``chat.state``/``leader.message``."""
    project = await container.projects.get_project(project_id)
    if project is None:
        raise NotFound("project_not_found")
    await _require_own_workspace(container, user, project.workspace_id, "project_not_found")
    await container.leader_chat.may_talk(project_id, str(user.id))
    return await _stream(
        container,
        request,
        f"leader-chat:{project_id}",
        member=(user.id, project.workspace_id),
    )


@router.get("/workspaces/{workspace_id}/mariuses/{marius_id}/chat/stream")
async def agent_chat_stream(
    workspace_id: UUID,
    marius_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    """Live turn of the patron's direct conversation with one agent (FR-007p): the reply
    streams as ``assistant.delta``, then ``agent.message`` and ``chat.state``."""
    await _require_own_workspace(container, user, workspace_id, "workspace_not_found")
    marius = await container.mariuses.get(marius_id)
    if marius is None or marius.workspace_id != workspace_id:
        raise NotFound("agent_not_found")
    await container.agent_chat.require_runnable(marius_id, str(user.id))
    return await _stream(
        container, request, f"agent-chat:{marius_id}", member=(user.id, workspace_id)
    )


@router.get("/projects/{project_id}/events")
async def project_events(
    project_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    """Project board channel (spec 001) — phase changes, task status, stall flags."""
    project = await container.projects.get_project(project_id)
    if project is None:
        raise NotFound("project_not_found")
    await _require_own_workspace(container, user, project.workspace_id, "project_not_found")
    return await _stream(
        container, request, project_topic(project_id), member=(user.id, project.workspace_id)
    )


@router.get("/inbox/events")
async def inbox_events(
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    """The caller's inbox channel (spec 001). Keyed by the authenticated user, so there
    is no id to tamper with and no way to subscribe to someone else's inbox."""
    return await _stream(container, request, patron_topic(user.id))


@router.get("/automations/{automation_id}/events")
async def automation_events(
    automation_id: UUID,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> EventSourceResponse:
    """One automation's channel (spec 006, R13): its runs moving.

    Opened only by someone who may see the automation. Someone who sees it only because it was
    opened to the workspace has their stream closed the moment it is made private again.
    """
    workspace_id = await container.automations.workspace_of(automation_id)
    if workspace_id is None:
        raise NotFound("automation_not_found")
    role = await require_member(container, user, workspace_id, not_found="automation_not_found")
    view = await container.automations.view(automation_id, user.id, role)
    return await _stream(
        container,
        request,
        automation_topic(automation_id),
        member=(user.id, workspace_id),
        closes_on=None if view.can_manage else EVENT_AUTOMATION_ACCESS_REVOKED,
    )
