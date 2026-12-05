"""Luật của một lời mời (đặc tả 005 T011, FR-003…FR-005).

Nhận lời mời cần **cả** link lẫn đúng email: Armarius không xác minh email khi đăng ký, nên
chỉ trùng email thì người lạ đăng ký trước bằng email ấy là vào được.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from armarius.domain.entities.invitation import (
    Invitation,
    InvitationForOtherEmail,
    InvitationGone,
    InvitationStatus,
    RoleNotInvitable,
)
from armarius.domain.entities.membership import WorkspaceRole

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)


def _issue(email: str = "Binh.Member@Example.com", role=WorkspaceRole.MEMBER):  # noqa: ANN001
    return Invitation.issue(
        workspace_id=uuid4(), email=email, role=role, invited_by=uuid4(), now=NOW
    )


def test_it_runs_out_after_exactly_seven_days():
    invitation, _ = _issue()
    assert invitation.is_live(NOW + timedelta(days=7) - timedelta(seconds=1))
    assert not invitation.is_live(NOW + timedelta(days=7))


def test_the_address_is_matched_without_regard_to_case_or_spaces():
    invitation, token = _issue()
    invitation.accept(token, user_id=uuid4(), user_email="  binh.member@example.COM ", now=NOW)
    assert invitation.status is InvitationStatus.ACCEPTED


def test_the_right_address_without_the_link_is_not_enough():
    invitation, _ = _issue()
    with pytest.raises(InvitationGone):
        invitation.accept(
            "a-guessed-token", user_id=uuid4(), user_email="binh.member@example.com", now=NOW
        )


def test_the_link_in_the_wrong_hands_is_refused():
    invitation, token = _issue()
    with pytest.raises(InvitationForOtherEmail):
        invitation.accept(token, user_id=uuid4(), user_email="someone@else.com", now=NOW)


def test_a_dead_link_says_gone_before_it_says_whom_it_was_for():
    """A lapsed link tells nobody anything about the address it was made out to."""
    invitation, token = _issue()
    with pytest.raises(InvitationGone):
        invitation.accept(
            token, user_id=uuid4(), user_email="someone@else.com", now=NOW + timedelta(days=8)
        )


def test_nobody_is_invited_straight_in_as_an_owner():
    with pytest.raises(RoleNotInvitable):
        _issue(role=WorkspaceRole.OWNER)


def test_renewing_kills_the_old_link():
    invitation, old = _issue()
    new = invitation.renew(role=WorkspaceRole.COORDINATOR, invited_by=uuid4(), now=NOW)
    assert new != old
    assert not invitation.matches(old) and invitation.matches(new)
    assert invitation.role is WorkspaceRole.COORDINATOR


def test_only_a_hash_of_the_link_is_kept():
    invitation, token = _issue()
    assert token not in invitation.token_hash and len(invitation.token_hash) == 64
