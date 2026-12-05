"""Membership — one person in one workspace, with a role (spec 005 FR-001, FR-010).

A workspace used to have exactly one person: the column `workspaces.owner_user_id`. That
column could not hold a second owner, a coordinator, or anybody who simply works there, so
the people of a workspace now live in their own table and each of them carries a role.

**The permission table lives here and nowhere else.** FR-010 is a grid of what each role may
do; it is written once below as `_ALLOWED`, and every check — the server's doors and the
role-matrix test — asks `Membership.can(action)` rather than re-deriving a row of the grid
in place. The interface keeps its own copy (`frontend/src/lib/permissions.ts`) because it
has to hide buttons before any call is made; the server's answer is still the one that
counts.

Two kinds of rule are deliberately *not* here, because a role does not decide them:

- who may **run** an agent is the agent's own access setting (FR-021, FR-022) — not even an
  owner runs an agent that was not opened to them;
- who may place an agent on a machine is the machine's owner or a workspace owner (FR-025),
  checked where placements are resolved, because the business layers have no word for a
  machine (Constitution III).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class WorkspaceRole(StrEnum):
    """The three roles of spec 005, highest first.

    Named `coordinator`, not `admin`: the owner found *admin* misleading, and the middle
    role here does less than Multica's admin does (spec 005, *Sáu chỗ lệch Multica* 6).
    """

    OWNER = "owner"
    COORDINATOR = "coordinator"
    MEMBER = "member"

    @property
    def rank(self) -> int:
        return _RANK[self]

    def at_least(self, other: WorkspaceRole) -> bool:
        """True when this role is `other` or higher."""
        return self.rank >= other.rank


_RANK: dict[WorkspaceRole, int] = {
    WorkspaceRole.MEMBER: 0,
    WorkspaceRole.COORDINATOR: 1,
    WorkspaceRole.OWNER: 2,
}


class Action(StrEnum):
    """One row of the FR-010 table each."""

    WORK = "work"  # view the workspace; projects, tasks, inbox
    USE_OWN_PLACES = "use_own_places"  # link a computer of one's own and create agents on it
    MANAGE_WORKSPACE = "manage_workspace"  # rename, settings
    MANAGE_PEOPLE = "manage_people"  # invite, change roles between coordinator/member, remove them
    MANAGE_OWNERS = "manage_owners"  # promote to, demote from, or remove an owner
    DELETE_WORKSPACE = "delete_workspace"
    PLACE_ON_OTHERS_PLACES = "place_on_others_places"  # FR-025
    EDIT_OTHERS_AGENTS = "edit_others_agents"  # FR-022
    TAKE_OVER_AGENTS = "take_over_agents"  # FR-016
    MANAGE_OTHERS_PLACES = "manage_others_places"  # FR-028
    RECEIVE_EVERY_LETTER = "receive_every_letter"  # FR-031


_EVERYONE = frozenset({WorkspaceRole.OWNER, WorkspaceRole.COORDINATOR, WorkspaceRole.MEMBER})
_MANAGERS = frozenset({WorkspaceRole.OWNER, WorkspaceRole.COORDINATOR})
_OWNERS = frozenset({WorkspaceRole.OWNER})

# FR-010, row by row. The coordinator is above the member on exactly the two management rows
# and nowhere else (decided 2026-12-05).
_ALLOWED: dict[Action, frozenset[WorkspaceRole]] = {
    Action.WORK: _EVERYONE,
    Action.USE_OWN_PLACES: _EVERYONE,
    Action.MANAGE_WORKSPACE: _MANAGERS,
    Action.MANAGE_PEOPLE: _MANAGERS,
    Action.MANAGE_OWNERS: _OWNERS,
    Action.DELETE_WORKSPACE: _OWNERS,
    Action.PLACE_ON_OTHERS_PLACES: _OWNERS,
    Action.EDIT_OTHERS_AGENTS: _OWNERS,
    Action.TAKE_OVER_AGENTS: _OWNERS,
    Action.MANAGE_OTHERS_PLACES: _OWNERS,
    Action.RECEIVE_EVERY_LETTER: _OWNERS,
}


def role_can(role: WorkspaceRole, action: Action) -> bool:
    """Whether `role` may do `action` under FR-010."""
    return role in _ALLOWED[action]


def least_role_for(action: Action) -> WorkspaceRole:
    """The lowest role FR-010 allows `action` to — what a refusal tells the caller to have."""
    return min(_ALLOWED[action], key=lambda r: r.rank)


@dataclass
class Membership:
    """A person in a workspace. The key is (`workspace_id`, `user_id`)."""

    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRole = WorkspaceRole.MEMBER
    invited_by: UUID | None = None
    joined_at: datetime | None = field(default=None)

    def can(self, action: Action) -> bool:
        return role_can(self.role, action)
