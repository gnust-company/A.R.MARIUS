"""Invitation — an email address asked into a workspace with a role (spec 005 FR-003…FR-005).

Armarius sends no email, so an invitation is a record plus a link the inviter copies and
sends by hand. Taking it up needs **both** halves (FR-004, decided 2026-12-05):

- the secret in the link, because Armarius does not verify email addresses at sign-up — a
  stranger who knew the invited address could otherwise register with it first and walk in;
- an account whose address is the invited one, because a link pasted into the wrong chat
  must not let whoever clicks it in.

Only a hash of the secret is stored, the same way machine tokens are.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from armarius.domain.entities.membership import WorkspaceRole

INVITATION_LIFETIME = timedelta(days=7)

# Roles an invitation may carry. Nobody is invited straight in as an owner: they join first
# and an owner promotes them (FR-003).
INVITABLE_ROLES = frozenset({WorkspaceRole.COORDINATOR, WorkspaceRole.MEMBER})


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"


class InvitationGone(Exception):
    """Revoked, expired, or already taken up — the link no longer leads anywhere."""


class InvitationForOtherEmail(Exception):
    """The signed-in account is not the address the invitation was made out to."""


class RoleNotInvitable(Exception):
    """An invitation may not make someone an owner (FR-003)."""


def normalise_email(email: str) -> str:
    return email.strip().lower()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass
class Invitation:
    workspace_id: UUID
    email: str
    role: WorkspaceRole
    invited_by: UUID
    token_hash: str
    expires_at: datetime
    id: UUID = field(default_factory=uuid4)
    status: InvitationStatus = InvitationStatus.PENDING
    accepted_by: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @classmethod
    def issue(
        cls,
        *,
        workspace_id: UUID,
        email: str,
        role: WorkspaceRole,
        invited_by: UUID,
        now: datetime,
    ) -> tuple[Invitation, str]:
        """A new invitation and the plain token for its link (shown once, never stored)."""
        if role not in INVITABLE_ROLES:
            raise RoleNotInvitable(role)
        token = new_token()
        invitation = cls(
            workspace_id=workspace_id,
            email=normalise_email(email),
            role=role,
            invited_by=invited_by,
            token_hash=hash_token(token),
            expires_at=now + INVITATION_LIFETIME,
            created_at=now,
            updated_at=now,
        )
        return invitation, token

    def renew(self, *, role: WorkspaceRole, invited_by: UUID, now: datetime) -> str:
        """Inviting the same address again refreshes this invitation instead of adding a
        second one (FR-005). The old link stops working."""
        if role not in INVITABLE_ROLES:
            raise RoleNotInvitable(role)
        token = new_token()
        self.role = role
        self.invited_by = invited_by
        self.token_hash = hash_token(token)
        self.expires_at = now + INVITATION_LIFETIME
        self.updated_at = now
        return token

    def is_live(self, now: datetime) -> bool:
        return self.status is InvitationStatus.PENDING and now < self.expires_at

    def matches(self, token: str) -> bool:
        return hmac.compare_digest(self.token_hash, hash_token(token))

    def check_taker(self, token: str, user_email: str, now: datetime) -> None:
        """Raise unless `token` and `user_email` together may take this invitation up.

        Liveness is checked before the address so a dead link says *gone* to everybody —
        nothing about whom it was for is learnt from a link that no longer works.
        """
        if not self.matches(token) or not self.is_live(now):
            raise InvitationGone(self.id)
        if normalise_email(user_email) != self.email:
            raise InvitationForOtherEmail(self.id)

    def accept(self, token: str, *, user_id: UUID, user_email: str, now: datetime) -> None:
        self.check_taker(token, user_email, now)
        self.status = InvitationStatus.ACCEPTED
        self.accepted_by = user_id
        self.updated_at = now

    def revoke(self, now: datetime) -> None:
        if self.status is not InvitationStatus.PENDING:
            raise InvitationGone(self.id)
        self.status = InvitationStatus.REVOKED
        self.updated_at = now
