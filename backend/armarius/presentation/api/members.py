"""Who is in a workspace, and changing that (spec 005 FR-006, FR-010…FR-012, research R10).

Every member may read the list: it is also the interface's id → name table, so a name can
stand beside everything a person did. Changing roles and removing people needs at least a
coordinator at the door; whatever involves the owner role needs an owner, which the use case
decides because it is the one that knows the target's current role.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter

from armarius.domain.entities.membership import Action, WorkspaceRole
from armarius.presentation.api.access import caller_id, require_action, require_member
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.deps import ContainerDep
from armarius.presentation.schemas import MemberOut, MemberRoleIn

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


@router.patch("/workspaces/{workspace_id}/members/{user_id}", response_model=MemberOut)
async def change_role(
    workspace_id: UUID,
    user_id: UUID,
    body: MemberRoleIn,
    container: ContainerDep,
    user: CurrentUser,
) -> MemberOut:
    actor_role = await require_action(container, user, workspace_id, Action.MANAGE_PEOPLE)
    await container.members.change_role(
        workspace_id, actor_role=actor_role, target_id=user_id, role=WorkspaceRole(body.role)
    )
    changed = next(
        m for m in await container.members.list_members(workspace_id) if m.user_id == user_id
    )
    return MemberOut(
        user_id=changed.user_id,
        name=changed.name,
        email=changed.email,
        role=str(changed.role),
        joined_at=changed.joined_at,
    )


@router.delete("/workspaces/{workspace_id}/members/{user_id}", status_code=204)
async def remove_member(
    workspace_id: UUID, user_id: UUID, container: ContainerDep, user: CurrentUser
) -> None:
    actor_role = await require_action(container, user, workspace_id, Action.MANAGE_PEOPLE)
    await container.members.remove_member(workspace_id, actor_role=actor_role, target_id=user_id)


@router.post("/workspaces/{workspace_id}/leave", status_code=204)
async def leave_workspace(workspace_id: UUID, container: ContainerDep, user: CurrentUser) -> None:
    await require_member(container, user, workspace_id)
    who = caller_id(user)
    assert who is not None  # require_member has already turned away a caller with no id
    await container.members.leave(workspace_id, who)
