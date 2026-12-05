"""Bảng quyền FR-010 nằm đúng một chỗ, và chỗ ấy khớp với đặc tả (đặc tả 005 T004, SC-003).

Bảng dưới đây chép tay từ FR-010 của `specs/005-thanh-vien-workspace/spec.md`. Cố ý chép lại
chứ không import: một bài kiểm đọc lại chính bảng nó kiểm thì sửa sai một ô ở `membership.py`
vẫn xanh.
"""

from __future__ import annotations

import pytest

from armarius.domain.entities.membership import (
    Action,
    WorkspaceRole,
    least_role_for,
    role_can,
)

OWN, K, M = WorkspaceRole.OWNER, WorkspaceRole.COORDINATOR, WorkspaceRole.MEMBER

# (thao tác, owner, coordinator, member) — đúng thứ tự dòng của FR-010.
FR_010 = [
    (Action.WORK, True, True, True),
    (Action.USE_OWN_PLACES, True, True, True),
    (Action.MANAGE_WORKSPACE, True, True, False),
    (Action.MANAGE_PEOPLE, True, True, False),
    (Action.MANAGE_OWNERS, True, False, False),
    (Action.DELETE_WORKSPACE, True, False, False),
    (Action.PLACE_ON_OTHERS_PLACES, True, False, False),
    (Action.EDIT_OTHERS_AGENTS, True, False, False),
    (Action.TAKE_OVER_AGENTS, True, False, False),
    (Action.MANAGE_OTHERS_PLACES, True, False, False),
    (Action.RECEIVE_EVERY_LETTER, True, False, False),
]


def test_every_row_of_the_table_is_written_down_here():
    assert {row[0] for row in FR_010} == set(Action)


@pytest.mark.parametrize(("action", "owner", "coordinator", "member"), FR_010)
def test_each_cell_matches_the_spec(action, owner, coordinator, member):
    assert role_can(OWN, action) is owner
    assert role_can(K, action) is coordinator
    assert role_can(M, action) is member


def test_the_coordinator_is_above_the_member_on_the_two_management_rows_only():
    above = {a for a in Action if role_can(K, a) and not role_can(M, a)}
    assert above == {Action.MANAGE_WORKSPACE, Action.MANAGE_PEOPLE}


def test_a_refusal_names_the_lowest_role_that_would_do():
    assert least_role_for(Action.MANAGE_PEOPLE) is K
    assert least_role_for(Action.DELETE_WORKSPACE) is OWN
    assert least_role_for(Action.WORK) is M


def test_roles_rank_owner_over_coordinator_over_member():
    assert OWN.at_least(K) and K.at_least(M) and OWN.at_least(M)
    assert not M.at_least(K) and not K.at_least(OWN)
