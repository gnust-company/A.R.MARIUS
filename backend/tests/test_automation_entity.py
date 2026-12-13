"""Thực thể Automation: bảng chuyển trạng thái và bảng quyền (đặc tả 006 T006, R13, FR-060a)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from armarius.domain.entities.automation import (
    Automation,
    AutomationKind,
    AutomationStatus,
    IllegalAutomationTransition,
    PauseReason,
    Visibility,
    new_status_for,
)
from armarius.domain.entities.membership import WorkspaceRole
from armarius.shared.clock import utcnow

CREATOR = uuid4()
OWNER = uuid4()
OTHER = uuid4()

_ALL = list(AutomationStatus)
_LEGAL = {
    (AutomationStatus.ACTIVE, AutomationStatus.PAUSED),
    (AutomationStatus.ACTIVE, AutomationStatus.ARCHIVED),
    (AutomationStatus.PAUSED, AutomationStatus.ACTIVE),
    (AutomationStatus.PAUSED, AutomationStatus.ARCHIVED),
}


@pytest.mark.parametrize("start", _ALL)
@pytest.mark.parametrize("target", _ALL)
def test_every_cell_of_the_status_table(start: AutomationStatus, target: AutomationStatus):
    a = Automation(status=start)
    if start is target:
        a.move_to(target, now=utcnow())  # staying put is never refused
        assert a.status is start
    elif (start, target) in _LEGAL:
        a.move_to(target, now=utcnow())
        assert a.status is target
    else:
        with pytest.raises(IllegalAutomationTransition):
            a.move_to(target, now=utcnow())
        assert a.status is start


def test_archiving_stamps_the_moment_and_clears_the_next_run():
    now = utcnow()
    a = Automation(status=AutomationStatus.ACTIVE, next_run_at=now)
    a.move_to(AutomationStatus.ARCHIVED, now=now)
    assert a.archived_at == now and a.next_run_at is None


def test_a_pause_keeps_its_reason_and_enabling_drops_it():
    now = utcnow()
    a = Automation()
    a.move_to(AutomationStatus.PAUSED, reason=PauseReason.CREATOR_LEFT.value, now=now)
    assert a.status_reason_code == "creator_left"
    a.move_to(AutomationStatus.ACTIVE, now=now)
    assert a.status_reason_code is None


def test_a_workflow_starts_paused_until_it_is_enabled_and_a_basic_one_starts_active():
    assert new_status_for(AutomationKind.WORKFLOW) == (AutomationStatus.PAUSED, "not_enabled_yet")
    assert new_status_for(AutomationKind.BASIC) == (AutomationStatus.ACTIVE, None)


# ── who may see, who may manage ─────────────────────────────────────────────────────────

_CASES = [
    # (who, role, visibility, may_view, may_manage)
    (CREATOR, WorkspaceRole.MEMBER, Visibility.PRIVATE, True, True),
    (CREATOR, WorkspaceRole.MEMBER, Visibility.WORKSPACE, True, True),
    (OWNER, WorkspaceRole.OWNER, Visibility.PRIVATE, True, True),
    (OWNER, WorkspaceRole.OWNER, Visibility.WORKSPACE, True, True),
    (OTHER, WorkspaceRole.MEMBER, Visibility.PRIVATE, False, False),
    (OTHER, WorkspaceRole.MEMBER, Visibility.WORKSPACE, True, False),
    (OTHER, WorkspaceRole.COORDINATOR, Visibility.PRIVATE, False, False),
    (OTHER, WorkspaceRole.COORDINATOR, Visibility.WORKSPACE, True, False),
    # Not a member of the workspace at all: nothing, whatever the setting.
    (OTHER, None, Visibility.WORKSPACE, False, False),
    (CREATOR, None, Visibility.PRIVATE, False, False),
]


@pytest.mark.parametrize(("who", "role", "visibility", "view", "manage"), _CASES)
def test_every_cell_of_the_permission_table(who, role, visibility, view, manage):  # noqa: ANN001
    a = Automation(created_by_user_id=CREATOR, visibility=visibility)
    assert a.may_view(who, role) is view
    assert a.may_manage(who, role) is manage


def test_only_the_creator_chooses_who_may_look_not_even_an_owner():
    a = Automation(created_by_user_id=CREATOR)
    assert a.may_set_visibility(CREATOR)
    assert not a.may_set_visibility(OWNER)
    assert not a.may_set_visibility(None)
