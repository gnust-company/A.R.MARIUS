"""Invitations into a workspace (spec 005 FR-003…FR-005, research R3).

Two halves:

- the workspace's side, for owners and coordinators: issue, list, withdraw;
- the invited person's side: how many are waiting (without the link, that is all they
  learn), what one says (with the link), and taking it up.

Taking one up needs the link **and** an account at the invited address. There is no door
that accepts by id: an id is not a secret, and an account at an address is not proof of
owning it here, since Armarius does not verify addresses (decided 2026-12-05).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Request

from armarius.domain.entities.membership import Action, WorkspaceRole
from armarius.presentation.api.access import require_action
from armarius.presentation.api.auth import CurrentUser
from armarius.presentation.api.web_origin import web_origin
from armarius.presentation.deps import ContainerDep
from armarius.presentation.schemas import (
    InvitationAcceptedOut,
    InvitationCreatedOut,
    InvitationOut,
    InvitationPreviewOut,
    InviteIn,
    PendingInvitationsOut,
)

router = APIRouter(prefix="/v1", tags=["invitations"])


# ── the workspace's side ──────────────────────────────────────────────────────────────


@router.post(
    "/workspaces/{workspace_id}/invitations",
    response_model=InvitationCreatedOut,
    status_code=201,
)
async def invite(
    workspace_id: UUID,
    body: InviteIn,
    request: Request,
    container: ContainerDep,
    user: CurrentUser,
) -> InvitationCreatedOut:
    """Invite an address, or renew the invitation it already has. The link is in this answer
    and nowhere else: the server keeps only a hash of its secret."""
    await require_action(container, user, workspace_id, Action.MANAGE_PEOPLE)
    issued = await container.members.invite(
        workspace_id, inviter_id=user.id, email=body.email, role=WorkspaceRole(body.role)
    )
    inv = issued.invitation
    return InvitationCreatedOut(
        id=inv.id,
        email=inv.email,
        role=str(inv.role),
        expires_at=inv.expires_at,
        link=f"{web_origin(request)}/invite/{issued.token}",
    )


@router.get("/workspaces/{workspace_id}/invitations", response_model=list[InvitationOut])
async def list_invitations(
    workspace_id: UUID, container: ContainerDep, user: CurrentUser
) -> list[InvitationOut]:
    await require_action(container, user, workspace_id, Action.MANAGE_PEOPLE)
    return [
        InvitationOut(id=i.id, email=i.email, role=str(i.role), expires_at=i.expires_at)
        for i in await container.members.list_pending(workspace_id)
    ]


@router.delete("/workspaces/{workspace_id}/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(
    workspace_id: UUID, invitation_id: UUID, container: ContainerDep, user: CurrentUser
) -> None:
    await require_action(container, user, workspace_id, Action.MANAGE_PEOPLE)
    await container.members.revoke(workspace_id, invitation_id)


# ── the invited person's side ─────────────────────────────────────────────────────────


@router.get("/invitations", response_model=PendingInvitationsOut)
async def pending_invitations(container: ContainerDep, user: CurrentUser) -> PendingInvitationsOut:
    summary = await container.members.pending_summary(user)
    return PendingInvitationsOut(
        pending_count=summary.count, earliest_expires_at=summary.earliest_expires_at
    )


@router.get("/invitations/by-token/{token}", response_model=InvitationPreviewOut)
async def preview_invitation(
    token: str, container: ContainerDep, user: CurrentUser
) -> InvitationPreviewOut:
    preview = await container.members.preview(token, user)
    return InvitationPreviewOut(
        workspace_id=preview.workspace_id,
        workspace_name=preview.workspace_name,
        role=str(preview.role),
        invited_by_name=preview.invited_by_name,
        expires_at=preview.expires_at,
    )


@router.post("/invitations/by-token/{token}/accept", response_model=InvitationAcceptedOut)
async def accept_invitation(
    token: str, container: ContainerDep, user: CurrentUser
) -> InvitationAcceptedOut:
    membership = await container.members.accept(token, user)
    return InvitationAcceptedOut(workspace_id=membership.workspace_id, role=str(membership.role))
