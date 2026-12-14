"""SQLAlchemy Unit of Work — binds the repositories to one async session/transaction."""

from __future__ import annotations

from types import TracebackType

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.infrastructure.daemon.placement import SqlPlacementRepository
from armarius.infrastructure.daemon.queue_view import SqlQueueView
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.persistence.automation_repositories import (
    SqlAutomationDeliveryRepository,
    SqlAutomationRepository,
    SqlAutomationRunRepository,
    SqlBlockResultRepository,
    SqlRunFileRepository,
)
from armarius.infrastructure.persistence.membership_repositories import (
    SqlInvitationRepository,
    SqlMariusGrantRepository,
    SqlMembershipRepository,
)
from armarius.infrastructure.persistence.repositories import (
    SqlAgentChatRepository,
    SqlApprovalRepository,
    SqlArtifactRepository,
    SqlAutoApprovalRepository,
    SqlChecklistItemRepository,
    SqlCommentRepository,
    SqlInboxRepository,
    SqlLeaderChatRepository,
    SqlMariusRepository,
    SqlOnboardingRepository,
    SqlOrchestrationSweepRepository,
    SqlPlanRepository,
    SqlProjectContextRepository,
    SqlProjectRepository,
    SqlRoleRepository,
    SqlRunEventRepository,
    SqlRunRepository,
    SqlSeatGrantRepository,
    SqlSessionRepository,
    SqlSkillRepository,
    SqlTaskDependencyRepository,
    SqlTaskLogRepository,
    SqlTaskPushReasonRepository,
    SqlTaskRepository,
    SqlUserRepository,
    SqlWakeupRepository,
    SqlWorkspaceRepository,
)


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession] | None = None) -> None:
        self._sessionmaker = sessionmaker or get_sessionmaker()
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> SqlAlchemyUnitOfWork:
        self._session = self._sessionmaker()
        s = self._session
        self.workspaces = SqlWorkspaceRepository(s)
        self.leader_chats = SqlLeaderChatRepository(s)
        self.agent_chats = SqlAgentChatRepository(s)
        self.onboardings = SqlOnboardingRepository(s)
        self.projects = SqlProjectRepository(s)
        self.project_contexts = SqlProjectContextRepository(s)
        self.plans = SqlPlanRepository(s)
        self.placements = SqlPlacementRepository(s)
        self.queue = SqlQueueView(s)
        self.roles = SqlRoleRepository(s)
        self.seat_grants = SqlSeatGrantRepository(s)
        self.approvals = SqlApprovalRepository(s)
        self.auto_approvals = SqlAutoApprovalRepository(s)
        self.mariuses = SqlMariusRepository(s)
        self.tasks = SqlTaskRepository(s)
        self.push_reasons = SqlTaskPushReasonRepository(s)
        self.criteria = SqlChecklistItemRepository(s)
        self.task_logs = SqlTaskLogRepository(s)
        self.dependencies = SqlTaskDependencyRepository(s)
        self.inbox = SqlInboxRepository(s)
        self.comments = SqlCommentRepository(s)
        self.sessions = SqlSessionRepository(s)
        self.runs = SqlRunRepository(s)
        self.run_events = SqlRunEventRepository(s)
        self.artifacts = SqlArtifactRepository(s)
        self.wakeups = SqlWakeupRepository(s)
        self.orchestration_sweeps = SqlOrchestrationSweepRepository(s)
        self.users = SqlUserRepository(s)
        self.memberships = SqlMembershipRepository(s)
        self.marius_grants = SqlMariusGrantRepository(s)
        self.invitations = SqlInvitationRepository(s)
        self.skills = SqlSkillRepository(s)
        self.automations = SqlAutomationRepository(s)
        self.automation_runs = SqlAutomationRunRepository(s)
        self.automation_run_files = SqlRunFileRepository(s)
        self.automation_deliveries = SqlAutomationDeliveryRepository(s)
        self.automation_block_results = SqlBlockResultRepository(s)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._session is not None
        try:
            if exc_type is not None:
                await self._session.rollback()
        finally:
            await self._session.close()
            self._session = None

    async def commit(self) -> None:
        assert self._session is not None
        await self._session.commit()

    async def rollback(self) -> None:
        assert self._session is not None
        await self._session.rollback()


def make_uow() -> SqlAlchemyUnitOfWork:
    """UoW factory used across the application layer."""
    return SqlAlchemyUnitOfWork()
