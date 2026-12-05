"""SQL repositories for the people of a workspace and the invitations into it (spec 005)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from armarius.domain.entities.invitation import Invitation, InvitationStatus
from armarius.domain.entities.membership import Membership, WorkspaceRole
from armarius.domain.repositories.repositories import (
    InvitationRepository,
    MariusGrantRepository,
    MembershipRepository,
)
from armarius.infrastructure.database.models import (
    MariusAccessGrantModel,
    WorkspaceInvitationModel,
    WorkspaceMemberModel,
)
from armarius.shared.clock import as_utc


def _membership(m: WorkspaceMemberModel) -> Membership:
    return Membership(
        workspace_id=m.workspace_id,
        user_id=m.user_id,
        role=WorkspaceRole(m.role),
        invited_by=m.invited_by,
        joined_at=as_utc(m.joined_at),
    )


def _invitation(m: WorkspaceInvitationModel) -> Invitation:
    return Invitation(
        id=m.id,
        workspace_id=m.workspace_id,
        email=m.email,
        role=WorkspaceRole(m.role),
        invited_by=m.invited_by,
        token_hash=m.token_hash,
        expires_at=as_utc(m.expires_at) or m.expires_at,
        status=InvitationStatus(m.status),
        accepted_by=m.accepted_by,
        created_at=as_utc(m.created_at),
        updated_at=as_utc(m.updated_at),
    )


class SqlMembershipRepository(MembershipRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, membership: Membership) -> Membership:
        self._s.add(
            WorkspaceMemberModel(
                workspace_id=membership.workspace_id,
                user_id=membership.user_id,
                role=str(membership.role),
                invited_by=membership.invited_by,
                joined_at=membership.joined_at,
            )
        )
        await self._s.flush()
        return membership

    async def get(self, workspace_id: UUID, user_id: UUID) -> Membership | None:
        m = await self._s.get(WorkspaceMemberModel, (workspace_id, user_id))
        return _membership(m) if m else None

    async def list(self, workspace_id: UUID) -> Sequence[Membership]:
        rows = (
            await self._s.execute(
                select(WorkspaceMemberModel)
                .where(WorkspaceMemberModel.workspace_id == workspace_id)
                .order_by(WorkspaceMemberModel.joined_at)
            )
        ).scalars()
        return [_membership(m) for m in rows]

    async def of_user(self, user_id: UUID) -> Sequence[Membership]:
        rows = (
            await self._s.execute(
                select(WorkspaceMemberModel)
                .where(WorkspaceMemberModel.user_id == user_id)
                .order_by(WorkspaceMemberModel.joined_at)
            )
        ).scalars()
        return [_membership(m) for m in rows]

    async def with_role(
        self, workspace_ids: Sequence[UUID], role: WorkspaceRole
    ) -> Sequence[Membership]:
        if not workspace_ids:
            return []
        rows = (
            await self._s.execute(
                select(WorkspaceMemberModel).where(
                    WorkspaceMemberModel.workspace_id.in_(list(workspace_ids)),
                    WorkspaceMemberModel.role == str(role),
                )
            )
        ).scalars()
        return [_membership(m) for m in rows]

    async def lock_owners(self, workspace_id: UUID) -> Sequence[Membership]:
        # FOR UPDATE on Postgres; SQLite has no row locks and serialises writers instead.
        rows = (
            await self._s.execute(
                select(WorkspaceMemberModel)
                .where(
                    WorkspaceMemberModel.workspace_id == workspace_id,
                    WorkspaceMemberModel.role == str(WorkspaceRole.OWNER),
                )
                .with_for_update()
            )
        ).scalars()
        return [_membership(m) for m in rows]

    async def set_role(self, workspace_id: UUID, user_id: UUID, role: WorkspaceRole) -> None:
        await self._s.execute(
            update(WorkspaceMemberModel)
            .where(
                WorkspaceMemberModel.workspace_id == workspace_id,
                WorkspaceMemberModel.user_id == user_id,
            )
            .values(role=str(role))
        )
        await self._s.flush()

    async def remove(self, workspace_id: UUID, user_id: UUID) -> None:
        await self._s.execute(
            delete(WorkspaceMemberModel).where(
                WorkspaceMemberModel.workspace_id == workspace_id,
                WorkspaceMemberModel.user_id == user_id,
            )
        )
        await self._s.flush()


class SqlInvitationRepository(InvitationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, invitation: Invitation) -> Invitation:
        self._s.add(
            WorkspaceInvitationModel(
                id=invitation.id,
                workspace_id=invitation.workspace_id,
                email=invitation.email,
                role=str(invitation.role),
                token_hash=invitation.token_hash,
                invited_by=invitation.invited_by,
                status=str(invitation.status),
                expires_at=invitation.expires_at,
                accepted_by=invitation.accepted_by,
                created_at=invitation.created_at,
                updated_at=invitation.updated_at,
            )
        )
        await self._s.flush()
        return invitation

    async def get(self, invitation_id: UUID) -> Invitation | None:
        m = await self._s.get(WorkspaceInvitationModel, invitation_id)
        return _invitation(m) if m else None

    async def get_by_token_hash(self, token_hash: str) -> Invitation | None:
        m = (
            await self._s.execute(
                select(WorkspaceInvitationModel).where(
                    WorkspaceInvitationModel.token_hash == token_hash
                )
            )
        ).scalar_one_or_none()
        return _invitation(m) if m else None

    async def pending_for(self, workspace_id: UUID, email: str) -> Invitation | None:
        m = (
            await self._s.execute(
                select(WorkspaceInvitationModel).where(
                    WorkspaceInvitationModel.workspace_id == workspace_id,
                    WorkspaceInvitationModel.email == email,
                    WorkspaceInvitationModel.status == str(InvitationStatus.PENDING),
                )
            )
        ).scalar_one_or_none()
        return _invitation(m) if m else None

    async def list_pending(self, workspace_id: UUID) -> Sequence[Invitation]:
        rows = (
            await self._s.execute(
                select(WorkspaceInvitationModel)
                .where(
                    WorkspaceInvitationModel.workspace_id == workspace_id,
                    WorkspaceInvitationModel.status == str(InvitationStatus.PENDING),
                )
                .order_by(WorkspaceInvitationModel.created_at)
            )
        ).scalars()
        return [_invitation(m) for m in rows]

    async def live_for_email(self, email: str, now: datetime) -> Sequence[Invitation]:
        rows = (
            await self._s.execute(
                select(WorkspaceInvitationModel)
                .where(
                    WorkspaceInvitationModel.email == email,
                    WorkspaceInvitationModel.status == str(InvitationStatus.PENDING),
                    WorkspaceInvitationModel.expires_at > now,
                )
                .order_by(WorkspaceInvitationModel.expires_at)
            )
        ).scalars()
        return [_invitation(m) for m in rows]

    async def count_since(
        self,
        *,
        since: datetime,
        invited_by: UUID | None = None,
        workspace_id: UUID | None = None,
        email: str | None = None,
    ) -> int:
        query = (
            select(func.count())
            .select_from(WorkspaceInvitationModel)
            .where(WorkspaceInvitationModel.created_at >= since)
        )
        if invited_by is not None:
            query = query.where(WorkspaceInvitationModel.invited_by == invited_by)
        if workspace_id is not None:
            query = query.where(WorkspaceInvitationModel.workspace_id == workspace_id)
        if email is not None:
            query = query.where(WorkspaceInvitationModel.email == email)
        return int((await self._s.execute(query)).scalar_one())

    async def update(self, invitation: Invitation) -> Invitation:
        await self._s.execute(
            update(WorkspaceInvitationModel)
            .where(WorkspaceInvitationModel.id == invitation.id)
            .values(
                role=str(invitation.role),
                token_hash=invitation.token_hash,
                invited_by=invitation.invited_by,
                status=str(invitation.status),
                expires_at=invitation.expires_at,
                accepted_by=invitation.accepted_by,
                updated_at=invitation.updated_at,
            )
        )
        await self._s.flush()
        return invitation


class SqlMariusGrantRepository(MariusGrantRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def of(self, marius_ids: Sequence[UUID]) -> dict[UUID, set[str]]:
        found: dict[UUID, set[str]] = {i: set() for i in marius_ids}
        if not marius_ids:
            return found
        rows = (
            await self._s.execute(
                select(MariusAccessGrantModel).where(
                    MariusAccessGrantModel.marius_id.in_(list(marius_ids))
                )
            )
        ).scalars()
        for row in rows:
            found.setdefault(row.marius_id, set()).add(str(row.user_id))
        return found

    async def replace(self, marius_id: UUID, user_ids: Sequence[str]) -> None:
        await self._s.execute(
            delete(MariusAccessGrantModel).where(MariusAccessGrantModel.marius_id == marius_id)
        )
        for user_id in dict.fromkeys(user_ids):
            self._s.add(MariusAccessGrantModel(marius_id=marius_id, user_id=UUID(str(user_id))))
        await self._s.flush()
