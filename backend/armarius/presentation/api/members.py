"""Who is in a workspace (spec 005 FR-006, research R10).

Every member may read the list: it is also the interface's id → name table, so a name can
stand beside everything a person did.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from armarius.presentation.api.access import require_member
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.deps import ContainerDep
from armarius.presentation.schemas import MemberOut

router = APIRouter(prefix="/v1", tags=["members"])


@router.get("/workspaces/{workspace_id}/members", response_model=list[MemberOut])
async def list_members(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[MemberOut]:
    await require_member(container, user, workspace_id)
    return [
        MemberOut(
            user_id=m.user_id,
            name=m.name,
            email=m.email,
            role=str(m.role),
            joined_at=m.joined_at,
        )
        for m in await container.members.list_members(workspace_id)
    ]
