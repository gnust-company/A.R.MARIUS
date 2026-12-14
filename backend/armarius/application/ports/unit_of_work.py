"""Unit of Work port — a transactional boundary aggregating the repositories.

Use cases depend on this abstraction, not on SQLAlchemy. The infrastructure layer
provides a concrete implementation bound to an async DB session.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from types import TracebackType

from armarius.application.ports.queue_view import QueueView
from armarius.domain.repositories.repositories import (
    AgentChatRepository,
    ApprovalRepository,
    ArtifactRepository,
    AutoApprovalRepository,
    AutomationDeliveryRepository,
    AutomationRepository,
    AutomationRunRepository,
    BlockResultRepository,
    ChecklistItemRepository,
    CommentRepository,
    InboxRepository,
    InvitationRepository,
    LeaderChatRepository,
    MariusGrantRepository,
    MariusRepository,
    MembershipRepository,
    OnboardingRepository,
    OrchestrationSweepRepository,
    PlacementRepository,
    PlanRepository,
    ProjectContextRepository,
    ProjectRepository,
    RoleRepository,
    RunEventRepository,
    RunFileRepository,
    RunRepository,
    SeatGrantRepository,
    SessionRepository,
    SkillRepository,
    TaskDependencyRepository,
    TaskLogRepository,
    TaskPushReasonRepository,
    TaskRepository,
    UserRepository,
    WakeupRepository,
    WorkspaceRepository,
)


class UnitOfWork(ABC):
    workspaces: WorkspaceRepository
    leader_chats: LeaderChatRepository
    agent_chats: AgentChatRepository
    onboardings: OnboardingRepository
    projects: ProjectRepository
    project_contexts: ProjectContextRepository
    plans: PlanRepository
    placements: PlacementRepository
    queue: QueueView
    roles: RoleRepository
    seat_grants: SeatGrantRepository
    approvals: ApprovalRepository
    auto_approvals: AutoApprovalRepository
    mariuses: MariusRepository
    tasks: TaskRepository
    push_reasons: TaskPushReasonRepository
    criteria: ChecklistItemRepository
    task_logs: TaskLogRepository
    dependencies: TaskDependencyRepository
    inbox: InboxRepository
    comments: CommentRepository
    sessions: SessionRepository
    runs: RunRepository
    run_events: RunEventRepository
    artifacts: ArtifactRepository
    wakeups: WakeupRepository
    orchestration_sweeps: OrchestrationSweepRepository
    users: UserRepository
    memberships: MembershipRepository
    marius_grants: MariusGrantRepository
    invitations: InvitationRepository
    skills: SkillRepository
    automations: AutomationRepository
    automation_runs: AutomationRunRepository
    automation_run_files: RunFileRepository
    automation_deliveries: AutomationDeliveryRepository
    automation_block_results: BlockResultRepository

    @abstractmethod
    async def __aenter__(self) -> UnitOfWork: ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    @abstractmethod
    async def commit(self) -> None: ...

    @abstractmethod
    async def rollback(self) -> None: ...
