"""Automation — a small job of a workspace that runs by itself, outside any project (spec 006).

An automation has one **kind**, chosen when it is made and never changed (FR-002): *basic* (a
place to run on, skills, a prompt — held by the automation itself, not by any agent) or *workflow*
(a graph of internal blocks). It has one
**trigger mode** (FR-003): a schedule or a webhook; a manual run is always possible on top.

Two rules live here and nowhere else, so that every door asks them rather than re-deriving them:

- **who may see it and who may manage it** (FR-060, FR-060a, research R13): its creator and the
  workspace's owners manage it; everybody else in the workspace sees it only when its creator
  opened it to the workspace;
- **which status moves are legal** (data-model, *Chuyển trạng thái*): an archived automation
  never comes back, and a Workflow is created paused until it is first enabled (FR-005).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from armarius.domain.entities.membership import WorkspaceRole
from armarius.shared.errors import Conflict

#: Longest name an automation may have (data-model).
NAME_MAX = 120
#: The timezone an automation gets when its creator picks none (data-model).
DEFAULT_TIMEZONE = "Asia/Ho_Chi_Minh"


class AutomationKind(StrEnum):
    BASIC = "basic"
    WORKFLOW = "workflow"


class AutomationStatus(StrEnum):
    ACTIVE = "active"
    PAUSED = "paused"
    ARCHIVED = "archived"


class TriggerMode(StrEnum):
    SCHEDULE = "schedule"
    WEBHOOK = "webhook"


class Visibility(StrEnum):
    """Who besides its managers may see an automation (FR-060a)."""

    PRIVATE = "private"  # its managers only — what a new automation starts as
    WORKSPACE = "workspace"  # every member may look; still only managers may act


class PauseReason(StrEnum):
    """Why an automation is paused, when the system paused it. Codes, never sentences."""

    NOT_ENABLED_YET = "not_enabled_yet"  # a Workflow that was never enabled (FR-005)
    CREATOR_LEFT = "creator_left"  # FR-062
    FAILING_TOO_OFTEN = "failing_too_often"  # FR-065


class RunSource(StrEnum):
    SCHEDULE = "schedule"
    WEBHOOK = "webhook"
    MANUAL = "manual"
    REPLAY = "replay"
    API = "api"


class AutomationRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"

    @property
    def is_open(self) -> bool:
        return self in (AutomationRunStatus.QUEUED, AutomationRunStatus.RUNNING)


class IllegalAutomationTransition(Conflict):
    """The status move asked for is not in the table (e.g. archived → active)."""


# The table, written once. A move not listed here is refused.
_ALLOWED: dict[AutomationStatus, frozenset[AutomationStatus]] = {
    AutomationStatus.ACTIVE: frozenset({AutomationStatus.PAUSED, AutomationStatus.ARCHIVED}),
    AutomationStatus.PAUSED: frozenset({AutomationStatus.ACTIVE, AutomationStatus.ARCHIVED}),
    AutomationStatus.ARCHIVED: frozenset(),
}


@dataclass
class Automation:
    id: UUID = field(default_factory=uuid4)
    workspace_id: UUID | None = None
    kind: AutomationKind = AutomationKind.BASIC
    name: str = ""
    created_by_user_id: UUID | None = None
    status: AutomationStatus = AutomationStatus.ACTIVE
    status_reason_code: str | None = None
    visibility: Visibility = Visibility.PRIVATE
    trigger_mode: TriggerMode = TriggerMode.SCHEDULE
    cron: str | None = None
    timezone: str = DEFAULT_TIMEZONE
    next_run_at: datetime | None = None
    # Basic: the person's own words, sent as written (FR-013). Empty for a Workflow.
    prompt: str | None = None
    # Basic: where each run goes (FR-011), an opaque place id as agent creation uses (R13); the
    # automation holds it directly and may change it. Empty for a Workflow, whose Agent blocks
    # each carry their own in the graph.
    place_id: UUID | None = None
    # Basic: the workspace skills each run is handed (FR-012), and what the place offers to
    # choose, such as a model (FR-007k of spec 002).
    skill_ids: list[str] = field(default_factory=list)
    place_options: dict[str, str] = field(default_factory=dict)
    draft_graph: dict[str, Any] | None = None
    live_graph: dict[str, Any] | None = None
    graph_version: int = 0
    webhook_nonce: str | None = None
    webhook_token_hash: str | None = None
    signing_nonce: str | None = None
    event_filters: list[dict[str, Any]] = field(default_factory=list)
    # Codes with their parameters (Constitution VII), e.g. a skill deleted from the workspace.
    config_warnings: list[dict[str, Any]] = field(default_factory=list)
    api_enabled: bool = False
    api_nonce: str | None = None
    api_key_hash: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    archived_at: datetime | None = None

    # ── who ───────────────────────────────────────────────────────────────────

    def may_manage(self, user_id: UUID | None, role: WorkspaceRole | None) -> bool:
        """Its creator or an owner of the workspace (FR-060). `role` is the caller's role in
        *this* automation's workspace, or None when they are not a member at all."""
        if user_id is None or role is None:
            return False
        return role is WorkspaceRole.OWNER or self.created_by_user_id == user_id

    def may_view(self, user_id: UUID | None, role: WorkspaceRole | None) -> bool:
        """A manager, or any member when its creator opened it to the workspace (FR-060a)."""
        if self.may_manage(user_id, role):
            return True
        return role is not None and self.visibility is Visibility.WORKSPACE

    def may_set_visibility(self, user_id: UUID | None) -> bool:
        """Only its creator chooses who may look at it — not even an owner (FR-060a)."""
        return user_id is not None and self.created_by_user_id == user_id

    # ── status ────────────────────────────────────────────────────────────────

    def move_to(
        self, target: AutomationStatus, *, reason: str | None = None, now: datetime
    ) -> None:
        if target is self.status:
            # Pausing what is paused keeps the newer reason; nothing else changes.
            if target is AutomationStatus.PAUSED:
                self.status_reason_code = reason
                self.updated_at = now
            return
        if target not in _ALLOWED[self.status]:
            raise IllegalAutomationTransition(
                "automation_transition_refused", status=str(self.status), target=str(target)
            )
        self.status = target
        self.status_reason_code = reason if target is AutomationStatus.PAUSED else None
        if target is AutomationStatus.ARCHIVED:
            self.archived_at = now
        if target is not AutomationStatus.ACTIVE:
            self.next_run_at = None
        self.updated_at = now


def new_status_for(kind: AutomationKind) -> tuple[AutomationStatus, str | None]:
    """What a freshly made automation starts as (FR-005).

    A Basic one is ready the moment it is saved. A Workflow starts paused: its graph is empty
    and nothing may run it until the Enable button has checked a graph and made it live.
    """
    if kind is AutomationKind.WORKFLOW:
        return AutomationStatus.PAUSED, PauseReason.NOT_ENABLED_YET.value
    return AutomationStatus.ACTIVE, None


@dataclass
class AutomationRun:
    id: UUID = field(default_factory=uuid4)
    automation_id: UUID | None = None
    workspace_id: UUID | None = None
    source: RunSource = RunSource.MANUAL
    started_by_user_id: UUID | None = None
    delivery_id: UUID | None = None
    trigger_at: datetime | None = None
    input_text: str | None = None
    input_payload: Any = None
    graph_version: int | None = None
    # Workflow: the live graph as it was when the run started; the run walks this one (R9).
    graph: dict[str, Any] | None = None
    status: AutomationRunStatus = AutomationRunStatus.QUEUED
    reason_code: str | None = None
    reason_params: dict[str, Any] | None = None
    output_text: str | None = None
    missed_count: int | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class BlockStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    NOT_REACHED = "not_reached"  # on a branch a Condition did not take (FR-035)


@dataclass
class BlockResult:
    """What one Workflow block did in one run, once per loop iteration (FR-071).

    `output` is kept whole: a run that resumes after a restart reads its values from here. Only
    `input` is cut, for the screen, since nothing reads it back.
    """

    automation_run_id: UUID
    block_key: str
    iteration: int = 0
    status: BlockStatus = BlockStatus.RUNNING
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    run_id: UUID | None = None
    reason_code: str | None = None
    reason_params: dict[str, Any] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


@dataclass
class Delivery:
    """One request an outside system sent to a webhook (FR-056)."""

    id: UUID = field(default_factory=uuid4)
    automation_id: UUID | None = None
    received_at: datetime | None = None
    event: str = "webhook.received"
    action: str | None = None
    signature: str = "none"
    idempotency_key: str | None = None
    response_status: str = "accepted"
    http_status: int = 200
    reason_code: str | None = None
    reason_params: dict[str, Any] | None = None
    automation_run_id: UUID | None = None
    duplicate_of: UUID | None = None
    replay_of: UUID | None = None
    payload: Any = None
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class RunFile:
    """A file handed in during a run of a Basic automation (FR-015)."""

    id: UUID = field(default_factory=uuid4)
    automation_run_id: UUID | None = None
    workspace_id: UUID | None = None
    name: str = ""
    content_hash: str = ""
    byte_size: int = 0
    media_type: str = "application/octet-stream"
    storage_key: str = ""
    created_at: datetime | None = None
