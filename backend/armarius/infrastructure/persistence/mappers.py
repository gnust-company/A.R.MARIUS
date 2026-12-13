"""ORM ↔ domain entity mapping. Keeps the domain free of SQLAlchemy."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from armarius.domain.entities.agent_chat import AgentConversation
from armarius.domain.entities.approval import Approval, ApprovalResult, SignerKind
from armarius.domain.entities.artifact import Artifact
from armarius.domain.entities.auto_approval import AutoApproval
from armarius.domain.entities.checklist_item import AcceptanceResult, ChecklistItem
from armarius.domain.entities.comment import AuthorKind, Comment
from armarius.domain.entities.inbox_item import (
    InboxItem,
    InboxItemKind,
    InboxItemStatus,
)
from armarius.domain.entities.leader_chat import (
    ChatState,
    ProjectLeaderConversation,
)
from armarius.domain.entities.marius import AgentAccess, Liveness, Marius
from armarius.domain.entities.onboarding import OnboardingSession, OnboardingStatus
from armarius.domain.entities.orchestration_sweep import OrchestrationSweep
from armarius.domain.entities.plan import Plan, PlanItem, PlanStatus
from armarius.domain.entities.project import (
    Project,
    ProjectStatus,
    default_project_settings,
)
from armarius.domain.entities.project_context import ContextApprovalStatus, ProjectContext
from armarius.domain.entities.push_reason import TaskPushReason
from armarius.domain.entities.role import Role
from armarius.domain.entities.run import Run, RunEvent, RunStatus, WakeSource
from armarius.domain.entities.seat_grant import SeatGrant
from armarius.domain.entities.session import AgentTaskSession
from armarius.domain.entities.skill import Skill
from armarius.domain.entities.task import Task, TaskDrive, TaskPriority, TaskStatus
from armarius.domain.entities.task_dependency import TaskDependency
from armarius.domain.entities.task_log import ActorKind, TaskLogEntry, TaskLogKind
from armarius.domain.entities.user import User, UserRole
from armarius.domain.entities.wakeup import WakeupRequest, WakeupStatus
from armarius.domain.entities.workspace import Workspace
from armarius.domain.services.escalation import EscalationLevel
from armarius.domain.services.orchestration_cadence import Snag, SnagKind
from armarius.domain.services.wake_reason import from_payload as causes_from_payload
from armarius.infrastructure.database.models import (
    AgentConversationModel,
    ArtifactModel,
    ChecklistItemModel,
    CommentModel,
    InboxItemModel,
    MariusModel,
    OnboardingSessionModel,
    OrchestrationSweepModel,
    PlanItemModel,
    PlanModel,
    ProjectAutoApprovalModel,
    ProjectContextModel,
    ProjectLeaderConversationModel,
    ProjectModel,
    RoleModel,
    RunEventModel,
    RunModel,
    SeatGrantModel,
    SessionModel,
    SkillModel,
    TaskApprovalModel,
    TaskDependencyModel,
    TaskLogModel,
    TaskModel,
    TaskPushReasonModel,
    UserModel,
    WakeupModel,
    WorkspaceModel,
)
from armarius.shared.clock import as_utc


def workspace_to_entity(m: WorkspaceModel) -> Workspace:
    return Workspace(
        id=m.id,
        name=m.name,
        slug=m.slug,
        owner_user_id=m.owner_user_id,
        workspace_agent_id=m.workspace_agent_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def project_to_entity(m: ProjectModel) -> Project:
    return Project(
        id=m.id,
        workspace_id=m.workspace_id,
        name=m.name,
        slug=m.slug,
        key=m.key or "",
        description=m.description,
        objective=m.objective,
        success_metrics=dict(m.success_metrics) if m.success_metrics else None,
        target_date=m.target_date,
        github_url=m.github_url,
        context=m.context,
        settings=dict(m.settings) if m.settings else default_project_settings(),
        status=ProjectStatus(m.status) if m.status else ProjectStatus.SETUP,
        next_task_seq=m.next_task_seq if m.next_task_seq is not None else 1,
        created_by_user_id=m.created_by_user_id,
        patron_user_id=str(m.patron_user_id) if m.patron_user_id else None,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def role_to_entity(m: RoleModel) -> Role:
    return Role(
        id=m.id,
        project_id=m.project_id,
        key=m.key,
        title=m.title,
        seats=m.seats,
        is_leader=m.is_leader,
        description=m.description or "",
        skill_ids=[str(x) for x in (m.skill_ids or [])],
        created_at=m.created_at,
    )


def seat_grant_to_entity(m: SeatGrantModel) -> SeatGrant:
    return SeatGrant(
        id=m.id,
        project_id=m.project_id,
        role_id=m.role_id,
        marius_id=m.marius_id,
        granted_by_user_id=m.granted_by_user_id,
        granted_at=m.granted_at,
        created_at=m.created_at,
    )


def marius_to_entity(m: MariusModel) -> Marius:
    return Marius(
        id=m.id,
        workspace_id=m.workspace_id,
        name=m.name,
        role=m.role,
        instructions=m.instructions or "",
        system_instructions=m.system_instructions or "",
        description=m.description or "",
        skills=list(m.skills or []),
        skill_ids=[str(x) for x in (m.skill_ids or [])],
        adapter_type=m.adapter_type,
        adapter_config=dict(m.adapter_config or {}),
        placement_options=dict(m.runtime_options or {}),
        owner_user_id=m.owner_user_id,
        access=AgentAccess(m.access or "private"),
        suspended_at=as_utc(m.suspended_at),
        liveness=Liveness(m.liveness),
        # The four the liveness rules do arithmetic on, read back through `as_utc`. The
        # column is declared with a timezone, which PostgreSQL honours and SQLite does not,
        # so the same row comes back aware from one engine and naive from the other — and
        # subtracting one from `utcnow()` raises rather than being merely wrong. Normalising
        # here, at the boundary, is what `shared.clock` exists to say: the rules above are
        # entitled to assume every moment they are handed says which moment it is.
        last_seen_at=as_utc(m.last_seen_at),
        probe_attempts=m.probe_attempts or 0,
        backoff_step=m.backoff_step or 0,
        next_probe_at=as_utc(m.next_probe_at),
        offline_since=as_utc(m.offline_since),
        turn_started_at=as_utc(m.turn_started_at),
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def _task_priority(value: str | None) -> TaskPriority:
    try:
        return TaskPriority(value)
    except ValueError:
        return TaskPriority.MEDIUM


def task_to_entity(m: TaskModel) -> Task:
    return Task(
        id=m.id,
        project_id=m.project_id,
        identifier=m.identifier,
        title=m.title,
        description=m.description,
        status=TaskStatus(m.status),
        status_reason=m.status_reason,
        priority=_task_priority(m.priority),
        due_date=m.due_date,
        definition_of_done=m.definition_of_done,
        plan_item_id=m.plan_item_id,
        drive=TaskDrive(m.drive) if m.drive else None,
        drive_expires_at=m.drive_expires_at,
        drive_code=m.drive_code,
        stalled=bool(m.stalled),
        stalled_reason=m.stalled_reason,
        assigned_marius_id=m.assigned_marius_id,
        created_by_user_id=m.created_by_user_id,
        created_by_marius_id=m.created_by_marius_id,
        next_action=m.next_action,
        in_progress_at=m.in_progress_at,
        completed_at=m.completed_at,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def checklist_item_to_entity(m: ChecklistItemModel) -> ChecklistItem:
    return ChecklistItem(
        id=m.id,
        task_id=m.task_id,
        text=m.text,
        done=bool(m.done),
        order=m.order_index,
        result=AcceptanceResult(m.result),
        evidence_artifact_id=m.evidence_artifact_id,
    )


def task_dependency_to_entity(m: TaskDependencyModel) -> TaskDependency:
    return TaskDependency(
        id=m.id,
        task_id=m.task_id,
        blocks_task_id=m.blocks_task_id,
    )


def comment_to_entity(m: CommentModel) -> Comment:
    return Comment(
        id=m.id,
        task_id=m.task_id,
        author_kind=AuthorKind(m.author_kind),
        author_marius_id=m.author_marius_id,
        author_user_id=m.author_user_id,
        body=m.body,
        mentions=[UUID(x) for x in (m.mentions or [])],
        created_at=m.created_at,
    )


def leader_chat_to_entity(
    m: ProjectLeaderConversationModel,
) -> ProjectLeaderConversation:
    return ProjectLeaderConversation(
        id=m.id,
        project_id=m.project_id,
        leader_marius_id=m.leader_marius_id,
        session_params=dict(m.session_params or {}),
        transcript=list(m.transcript or []),
        state=ChatState(m.state),
        driving_run_id=m.driving_run_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def agent_chat_to_entity(m: AgentConversationModel) -> AgentConversation:
    return AgentConversation(
        id=m.id,
        marius_id=m.marius_id,
        transcript=list(m.transcript or []),
        state=ChatState(m.state),
        driving_run_id=m.driving_run_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def onboarding_to_entity(m: OnboardingSessionModel) -> OnboardingSession:
    return OnboardingSession(
        id=m.id,
        workspace_id=m.workspace_id,
        status=OnboardingStatus(m.status),
        transcript=list(m.transcript or []),
        collected=dict(m.collected or {}),
        created_project_id=m.created_project_id,
        driving_run_id=m.driving_run_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def session_to_entity(m: SessionModel) -> AgentTaskSession:
    return AgentTaskSession(
        id=m.id,
        project_id=m.project_id,
        marius_id=m.marius_id,
        adapter_type=m.adapter_type,
        task_id=m.task_id,
        session_params_json=dict(m.session_params_json or {}),
        session_display_id=m.session_display_id,
        last_run_id=m.last_run_id,
        last_error=m.last_error,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def run_to_entity(m: RunModel) -> Run:
    return Run(
        id=m.id,
        project_id=m.project_id,
        marius_id=m.marius_id,
        task_id=m.task_id,
        adapter_type=m.adapter_type,
        wake_source=WakeSource(m.wake_source),
        trigger_causes=causes_from_payload(m.trigger_causes),
        trigger_detail=m.trigger_detail,
        status=RunStatus(m.status),
        external_run_id=m.external_run_id,
        session_id_before=m.session_id_before,
        conversation_key=m.conversation_key,
        session_id_after=m.session_id_after,
        usage_json=dict(m.usage_json or {}),
        error=m.error,
        next_action=m.next_action,
        continuation_attempt=m.continuation_attempt,
        automation_run_id=m.automation_run_id,
        accepted_at=m.accepted_at,
        started_at=m.started_at,
        finished_at=m.finished_at,
        last_output_at=m.last_output_at,
        created_at=m.created_at,
    )


def run_event_to_entity(
    m: RunEventModel, *, full: tuple[str, int] | None = None
) -> RunEvent:
    """One stored event. `full` is what the store kept apart, when it kept anything."""
    return RunEvent(
        id=m.id,
        run_id=m.run_id,
        seq=m.seq,
        type=m.type,
        payload=dict(m.payload or {}),
        truncated=bool(m.truncated),
        original_byte_size=m.original_byte_size,
        omission_reason=m.omission_reason,
        redacted=bool(m.redacted),
        full_field=full[0] if full else None,
        full_byte_size=full[1] if full else None,
        created_at=m.created_at,
    )


def artifact_to_entity(m: ArtifactModel) -> Artifact:
    return Artifact(
        id=m.id,
        project_id=m.project_id,
        task_id=m.task_id,
        marius_id=m.marius_id,
        name=m.name,
        kind=m.kind,
        uri=m.uri,
        content_sha256=m.content_sha256,
        content_hash=m.content_hash,
        size_bytes=m.size_bytes,
        created_at=m.created_at,
    )


def wakeup_to_entity(m: WakeupModel) -> WakeupRequest:
    return WakeupRequest(
        id=m.id,
        project_id=m.project_id,
        marius_id=m.marius_id,
        task_id=m.task_id,
        source=WakeSource(m.source),
        causes=causes_from_payload(m.causes),
        reason=m.reason,
        prompt=m.prompt,
        fresh_prompt=m.fresh_prompt,
        status=WakeupStatus(m.status),
        run_id=m.run_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def skill_to_entity(m: SkillModel) -> Skill:
    return Skill(
        id=m.id,
        workspace_id=m.workspace_id,
        slug=m.slug,
        name=m.name,
        description=m.description or "",
        source=m.source,
        source_url=m.source_url or "",
        files=dict(m.files or {}),
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def user_to_entity(m: UserModel) -> User:
    return User(
        id=m.id,
        email=m.email,
        username=m.username,
        full_name=m.full_name,
        hashed_password=m.hashed_password,
        role=UserRole(m.role),
        is_active=m.is_active,
        is_verified=m.is_verified,
        created_at=m.created_at,
        updated_at=m.updated_at,
        last_login_at=m.last_login_at,
        onboarding_step=m.onboarding_step or 0,
        onboarded_at=m.onboarded_at,
    )


def task_log_to_entity(m: TaskLogModel) -> TaskLogEntry:
    return TaskLogEntry(
        id=m.id,
        task_id=m.task_id,
        seq=m.seq,
        kind=TaskLogKind(m.kind),
        actor_kind=ActorKind(m.actor_kind),
        actor_marius_id=m.actor_marius_id,
        actor_user_id=m.actor_user_id,
        before=m.before_value,
        after=m.after_value,
        reason=m.reason,
        detail=dict(m.detail or {}),
        created_at=m.created_at,
    )


def inbox_item_to_entity(
    m: InboxItemModel, recipients: Sequence[UUID] = ()
) -> InboxItem:
    return InboxItem(
        id=m.id,
        workspace_id=m.workspace_id,
        recipient_user_ids=[str(u) for u in recipients],
        project_id=m.project_id,
        task_id=m.task_id,
        kind=InboxItemKind(m.kind),
        status=InboxItemStatus(m.status),
        title=m.title,
        body=m.body,
        reminder_tier=m.reminder_tier,
        attempt_dossier=dict(m.attempt_dossier or {}),
        created_at=m.created_at,
        last_reminded_at=m.last_reminded_at,
        resolved_at=m.resolved_at,
        answered_by_user_id=str(m.answered_by_user_id) if m.answered_by_user_id else None,
        automation_id=m.automation_id,
        automation_run_id=m.automation_run_id,
    )


def project_context_to_entity(m: ProjectContextModel) -> ProjectContext:
    return ProjectContext(
        id=m.id,
        project_id=m.project_id,
        version=m.version,
        objective=m.objective or "",
        background=m.background or "",
        constraints=m.constraints or "",
        scope=m.scope or "",
        principles=m.principles or "",
        approval_status=ContextApprovalStatus(m.approval_status),
        approved_at=m.approved_at,
        approved_by_user_id=m.approved_by_user_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def plan_item_to_entity(m: PlanItemModel) -> PlanItem:
    return PlanItem(
        id=m.id,
        plan_id=m.plan_id,
        title=m.title or "",
        description=m.description or "",
        order=m.order_index,
        depends_on=[UUID(x) for x in (m.depends_on or [])],
        definition_of_done=m.definition_of_done or "",
        created_at=m.created_at,
    )


def plan_to_entity(m: PlanModel, items: list[PlanItemModel] | None = None) -> Plan:
    return Plan(
        id=m.id,
        project_id=m.project_id,
        version=m.version,
        summary=m.summary or "",
        risks=m.risks or "",
        milestones=m.milestones or "",
        status=PlanStatus(m.status),
        patron_note=m.patron_note,
        submitted_at=m.submitted_at,
        decided_at=m.decided_at,
        decided_by_user_id=m.decided_by_user_id,
        created_at=m.created_at,
        updated_at=m.updated_at,
        items=[plan_item_to_entity(i) for i in (items or [])],
    )


def approval_to_entity(m: TaskApprovalModel) -> Approval:
    return Approval(
        id=m.id,
        task_id=m.task_id,
        superseded=bool(m.superseded),
        signer_kind=SignerKind(m.signer_kind),
        signer_marius_id=m.signer_marius_id,
        signer_user_id=m.signer_user_id,
        result=ApprovalResult(m.result),
        reason=m.reason,
        is_auto=bool(m.is_auto),
        signed_at=m.signed_at,
    )


def auto_approval_to_entity(m: ProjectAutoApprovalModel) -> AutoApproval:
    return AutoApproval(
        id=m.id,
        project_id=m.project_id,
        user_id=m.user_id,
        enabled=bool(m.enabled),
        created_at=m.created_at,
        updated_at=m.updated_at,
    )


def snag_to_row(snag: Snag) -> dict[str, object]:
    """One snag as it is stored. Plain JSON — a sweep row must stay readable to a person
    with a database client and no application to run it through."""
    return {
        "kind": str(snag.kind),
        "task_id": str(snag.task_id),
        "identifier": snag.identifier,
        "title": snag.title,
        "detail": snag.detail,
        "mark_hours": snag.mark_hours,
    }


def snag_from_row(row: dict[str, object]) -> Snag:
    # Rows written before *silent* was retired still say so, and reading history must not
    # raise — which is exactly why the enum member outlived the rule that produced it.
    return Snag(
        kind=SnagKind(str(row.get("kind", SnagKind.SILENT))),
        task_id=UUID(str(row["task_id"])),
        identifier=str(row.get("identifier", "")),
        title=str(row.get("title", "")),
        detail=str(row.get("detail", "")),
        mark_hours=int(str(mark)) if (mark := row.get("mark_hours")) is not None else None,
    )


def orchestration_sweep_to_entity(m: OrchestrationSweepModel) -> OrchestrationSweep:
    return OrchestrationSweep(
        id=m.id,
        project_id=m.project_id,
        swept_at=m.swept_at,
        snags=[snag_from_row(r) for r in (m.snags or [])],
        woke_leader=bool(m.woke_leader),
        skipped_reason=m.skipped_reason,
        next_interval_seconds=int(m.next_interval_seconds or 0),
        reported_marks={str(k): int(str(v)) for k, v in (m.reported_marks or {}).items()},
    )


def push_reason_to_entity(m: TaskPushReasonModel) -> TaskPushReason:
    return TaskPushReason(
        id=m.id,
        task_id=m.task_id,
        ref=m.ref,
        level=EscalationLevel(int(m.level or 0)),
        attempts=int(m.attempts or 0),
        handover_attempts=int(m.handover_attempts or 0),
        leader_reached_at=m.leader_reached_at,
        cause=m.cause,
        last_attempt_at=m.last_attempt_at,
        next_retry_at=m.next_retry_at,
        created_at=m.created_at,
        updated_at=m.updated_at,
    )
