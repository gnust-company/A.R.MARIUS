"""The people of a workspace: who is in it, and how someone new gets in (spec 005 US1).

Inviting needs no email server (FR-004): an invitation is a row plus a link the inviter
copies by hand. Taking it up needs both the link and an account at the invited address,
because Armarius does not verify addresses at sign-up (decided 2026-12-05). Without the
link, a person at that address is told only that an invitation is waiting.

Changing roles, removing people and leaving (US2) live here too. Removing someone takes them
out of the member table and closes their streams; what else follows — their machines, their
agents, their letters (R9) — comes with the part of spec 005 that needs all of those in place.

**A workspace always keeps an owner (FR-011).** Every change that could take the last one away
first locks the workspace's owner rows, then counts. Two owners demoting each other at the same
moment therefore cannot both see the other still there: the second waits for the first and
reads its result.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.invitation import (
    Invitation,
    InvitationForOtherEmail,
    InvitationGone,
    RoleNotInvitable,
    hash_token,
    normalise_email,
)
from armarius.domain.entities.membership import Action, Membership, WorkspaceRole, role_can
from armarius.domain.entities.user import User
from armarius.infrastructure.events.topic_bus import TopicEventBus
from armarius.infrastructure.events.workspace_trace import (
    announce_invitation_received,
    announce_member_changed,
    announce_membership_revoked,
)
from armarius.shared.clock import utcnow
from armarius.shared.errors import (
    BadRequest,
    Conflict,
    Forbidden,
    Gone,
    NotFound,
    TooManyRequests,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from armarius.application.use_cases.departure import DepartureService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InvitationCap:
    """At most `limit` new invitations per `window`, counted per one of three keys (R3).

    The numbers are Multica's. They exist so an invitation form cannot be turned into a tool
    for finding out which addresses have accounts here (FR-005).
    """

    limit: int
    window: timedelta


PER_INVITER = InvitationCap(limit=10, window=timedelta(minutes=10))
PER_WORKSPACE = InvitationCap(limit=50, window=timedelta(hours=24))
PER_EMAIL = InvitationCap(limit=6, window=timedelta(hours=24))


@dataclass(frozen=True)
class MemberView:
    user_id: UUID
    name: str
    email: str
    role: WorkspaceRole
    joined_at: datetime | None


@dataclass(frozen=True)
class IssuedInvitation:
    """An invitation and the plain token for its link. The token is shown once, here."""

    invitation: Invitation
    token: str


@dataclass(frozen=True)
class PendingSummary:
    """What a signed-in person learns without the link: how many, and nothing more (FR-004)."""

    count: int
    earliest_expires_at: datetime | None


@dataclass(frozen=True)
class InvitationPreview:
    """What the invitation page shows to the right person holding the right link."""

    workspace_id: UUID
    workspace_name: str
    role: WorkspaceRole
    invited_by_name: str
    expires_at: datetime


class MemberService:
    def __init__(
        self,
        uow_factory: UowFactory,
        control_bus: TopicEventBus | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._uow = uow_factory
        self._bus = control_bus
        self._now = clock
        self._departure: DepartureService | None = None

    # ── who is here ───────────────────────────────────────────────────────────────────

    async def list_members(self, workspace_id: UUID) -> list[MemberView]:
        """Everyone in the workspace with their name and address (FR-006).

        The interface builds its id → name table from this (research R10), so a name shows
        beside everything a person did.
        """
        async with self._uow() as uow:
            views: list[MemberView] = []
            for m in await uow.memberships.list(workspace_id):
                person = await uow.users.get(m.user_id)
                views.append(
                    MemberView(
                        user_id=m.user_id,
                        name=person.full_name if person else "",
                        email=person.email if person else "",
                        role=m.role,
                        joined_at=m.joined_at,
                    )
                )
            return views

    # ── roles, removal, leaving (US2) ─────────────────────────────────────────────────

    async def change_role(
        self,
        workspace_id: UUID,
        *,
        actor_role: WorkspaceRole,
        target_id: UUID,
        role: WorkspaceRole,
    ) -> Membership:
        """Give `target_id` a new role (FR-010, FR-011).

        Anything that touches the owner role — making an owner, or changing one — is an
        owner's to do. Between coordinator and member a coordinator may move people too.
        """
        async with self._uow() as uow:
            target = await uow.memberships.get(workspace_id, target_id)
            if target is None:
                raise NotFound("member_not_found")
            _may_touch(actor_role, target.role, role)
            if target.role is role:
                return target
            if target.role is WorkspaceRole.OWNER:
                await _keep_an_owner(uow, workspace_id, leaving=target_id)
            await uow.memberships.set_role(workspace_id, target_id, role)
            await uow.commit()
            target.role = role
        await announce_member_changed(self._bus, workspace_id)
        return target

    async def remove_member(
        self, workspace_id: UUID, *, actor_role: WorkspaceRole, target_id: UUID
    ) -> None:
        """Take `target_id` out of the workspace (FR-015). What they made stays, with their
        name on it; what follows for their machines, agents and letters is research R9."""
        async with self._uow() as uow:
            target = await uow.memberships.get(workspace_id, target_id)
            if target is None:
                raise NotFound("member_not_found")
            _may_touch(actor_role, target.role, target.role)
            await self._take_out(uow, workspace_id, target)
            await uow.commit()
        await self._announce_gone(workspace_id, target_id)

    async def leave(self, workspace_id: UUID, user_id: UUID) -> None:
        """Leave a workspace (FR-012). Coming back takes a new invitation."""
        async with self._uow() as uow:
            me = await uow.memberships.get(workspace_id, user_id)
            if me is None:
                raise NotFound("workspace_not_found")
            await self._take_out(uow, workspace_id, me)
            await uow.commit()
        await self._announce_gone(workspace_id, user_id)

    async def _take_out(self, uow: UnitOfWork, workspace_id: UUID, member: Membership) -> None:
        if member.role is WorkspaceRole.OWNER:
            await _keep_an_owner(uow, workspace_id, leaving=member.user_id)
        await uow.memberships.remove(workspace_id, member.user_id)

    def attach_departure(self, departure: DepartureService) -> None:
        """What follows a person leaving (spec 005 FR-016). Attached after construction:
        it needs the liveness clock, the wake engine and the inbox, which are built later."""
        self._departure = departure

    async def _announce_gone(self, workspace_id: UUID, user_id: UUID) -> None:
        # The consequences first, the announcement last: by the time the person's screens
        # are told they are out, their machines, agents, chats and letters already say so.
        if self._departure is not None:
            await self._departure.carry_out(workspace_id, user_id)
        await announce_member_changed(self._bus, workspace_id)
        await announce_membership_revoked(self._bus, workspace_id, [user_id])

    # ── inviting ──────────────────────────────────────────────────────────────────────

    async def invite(
        self, workspace_id: UUID, *, inviter_id: UUID, email: str, role: WorkspaceRole
    ) -> IssuedInvitation:
        """Invite `email` as `role`, or renew the invitation it already has (FR-003, FR-005)."""
        now = self._now()
        address = normalise_email(email)
        async with self._uow() as uow:
            existing_user = await uow.users.get_by_email(address)
            if existing_user is not None:
                if await uow.memberships.get(workspace_id, existing_user.id) is not None:
                    raise Conflict("already_member")
            pending = await uow.invitations.pending_for(workspace_id, address)
            try:
                if pending is not None:
                    token = pending.renew(role=role, invited_by=inviter_id, now=now)
                    invitation = await uow.invitations.update(pending)
                else:
                    await self._within_caps(uow, workspace_id, inviter_id, address, now)
                    invitation, token = Invitation.issue(
                        workspace_id=workspace_id,
                        email=address,
                        role=role,
                        invited_by=inviter_id,
                        now=now,
                    )
                    await uow.invitations.add(invitation)
            except RoleNotInvitable as exc:
                raise BadRequest("invitation_role_not_allowed") from exc
            await uow.commit()
        await announce_member_changed(self._bus, workspace_id)
        if existing_user is not None:
            await announce_invitation_received(self._bus, existing_user.id)
        return IssuedInvitation(invitation=invitation, token=token)

    async def _within_caps(
        self, uow: UnitOfWork, workspace_id: UUID, inviter_id: UUID, email: str, now: datetime
    ) -> None:
        checks = (
            (PER_INVITER, {"invited_by": inviter_id}),
            (PER_WORKSPACE, {"workspace_id": workspace_id}),
            (PER_EMAIL, {"email": email}),
        )
        for cap, key in checks:
            used = await uow.invitations.count_since(since=now - cap.window, **key)
            if used >= cap.limit:
                raise TooManyRequests(
                    "too_many_invitations", retry_after=cap.window.total_seconds()
                )

    async def list_pending(self, workspace_id: UUID) -> Sequence[Invitation]:
        async with self._uow() as uow:
            return await uow.invitations.list_pending(workspace_id)

    async def revoke(self, workspace_id: UUID, invitation_id: UUID) -> None:
        now = self._now()
        async with self._uow() as uow:
            invitation = await uow.invitations.get(invitation_id)
            if invitation is None or invitation.workspace_id != workspace_id:
                raise NotFound("invitation_not_found")
            try:
                invitation.revoke(now)
            except InvitationGone as exc:
                raise Gone("invitation_gone") from exc
            await uow.invitations.update(invitation)
            await uow.commit()
        await announce_member_changed(self._bus, workspace_id)

    # ── being invited ─────────────────────────────────────────────────────────────────

    async def pending_summary(self, user: User) -> PendingSummary:
        """How many live invitations wait for this person's address — and nothing else.

        No workspace name, no inviter, no id: an account at an address is not proof of being
        that person, since addresses are not verified here (FR-004).
        """
        async with self._uow() as uow:
            live = await uow.invitations.live_for_email(normalise_email(user.email), self._now())
        return PendingSummary(
            count=len(live),
            earliest_expires_at=min((i.expires_at for i in live), default=None),
        )

    async def preview(self, token: str, user: User) -> InvitationPreview:
        """The invitation behind `token`, if `user` is the person it was made out to."""
        now = self._now()
        async with self._uow() as uow:
            invitation = await self._taken_by(uow, token, user, now)
            workspace = await uow.workspaces.get(invitation.workspace_id)
            inviter = await uow.users.get(invitation.invited_by)
        if workspace is None:
            raise Gone("invitation_gone")
        return InvitationPreview(
            workspace_id=invitation.workspace_id,
            workspace_name=workspace.name,
            role=invitation.role,
            invited_by_name=inviter.full_name if inviter else "",
            expires_at=invitation.expires_at,
        )

    async def accept(self, token: str, user: User) -> Membership:
        """Take the invitation up: `user` joins the workspace with the invited role (FR-004)."""
        now = self._now()
        async with self._uow() as uow:
            invitation = await self._taken_by(uow, token, user, now)
            invitation.accept(token, user_id=user.id, user_email=user.email, now=now)
            await uow.invitations.update(invitation)
            membership = await uow.memberships.get(invitation.workspace_id, user.id)
            if membership is None:
                membership = await uow.memberships.add(
                    Membership(
                        workspace_id=invitation.workspace_id,
                        user_id=user.id,
                        role=invitation.role,
                        invited_by=invitation.invited_by,
                        joined_at=now,
                    )
                )
            await uow.commit()
        await announce_member_changed(self._bus, invitation.workspace_id)
        return membership

    async def _taken_by(self, uow: UnitOfWork, token: str, user: User, now: datetime) -> Invitation:
        invitation = await uow.invitations.get_by_token_hash(hash_token(token))
        if invitation is None:
            raise Gone("invitation_gone")
        try:
            invitation.check_taker(token, user.email, now)
        except InvitationGone as exc:
            raise Gone("invitation_gone") from exc
        except InvitationForOtherEmail as exc:
            raise Forbidden("invitation_for_other_email") from exc
        return invitation


def _may_touch(actor: WorkspaceRole, current: WorkspaceRole, new: WorkspaceRole) -> None:
    """FR-010: a coordinator moves people between coordinator and member; anything that
    involves the owner role takes an owner."""
    if WorkspaceRole.OWNER in (current, new) and not role_can(actor, Action.MANAGE_OWNERS):
        raise Forbidden("role_required", at_least=str(WorkspaceRole.OWNER))


async def _keep_an_owner(uow: UnitOfWork, workspace_id: UUID, *, leaving: UUID) -> None:
    """Refuse when `leaving` is the only owner left (FR-011), holding the owners' rows so a
    concurrent demotion has to wait and then see this one."""
    owners = await uow.memberships.lock_owners(workspace_id)
    if not any(o.user_id != leaving for o in owners):
        raise Conflict("last_owner")
