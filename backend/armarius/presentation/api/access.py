"""The one membership check every person-facing door makes (spec 005 FR-002, research R2).

Until spec 005 every door asked *are you the owner of this workspace?*, written out by hand
in nine places across eight routers and reached from about ninety-five routes. That question
has no answer once a workspace has more than one person in it, and ninety-five hand-written
copies are ninety-five chances to forget one. So there is one question now, asked here:

- not a member → **404**, the same *not found* as a workspace that does not exist, because
  *forbidden* would confirm it exists (Constitution I);
- a member whose role is below what the door needs → **403** `role_required`, naming the
  role that would do (FR-002). A member already knows the workspace exists, so saying no
  plainly tells them nothing new.

Two guards keep it that way: a test that no file under `presentation/` compares
`owner_user_id` with the caller any more, and a sweep that calls every person-facing door as
an outsider and expects 401 or 404 from all of them (`test_every_door_refuses_outsiders.py`).
"""

from __future__ import annotations

from uuid import UUID

from armarius.domain.entities.membership import Action, WorkspaceRole, least_role_for
from armarius.presentation.container import Container
from armarius.shared.errors import Forbidden, NotFound


def caller_id(user: object) -> UUID | None:
    raw = getattr(user, "id", None)
    if raw is None:
        return None
    try:
        return raw if isinstance(raw, UUID) else UUID(str(raw))
    except ValueError:
        return None


async def require_member(
    container: Container,
    user: object,
    workspace_id: UUID | None,
    *,
    at_least: WorkspaceRole = WorkspaceRole.MEMBER,
    not_found: str = "workspace_not_found",
) -> WorkspaceRole:
    """The caller's role in `workspace_id`, or a refusal.

    `not_found` is the code an outsider gets, so a door about a project still says
    *project not found* rather than naming the workspace it hangs off.
    """
    who = caller_id(user)
    if workspace_id is None or who is None:
        raise NotFound(not_found)
    role = await container.workspaces.role_of(workspace_id, who)
    if role is None:
        raise NotFound(not_found)
    if not role.at_least(at_least):
        raise Forbidden("role_required", at_least=str(at_least))
    return role


async def require_action(
    container: Container,
    user: object,
    workspace_id: UUID | None,
    action: Action,
    *,
    not_found: str = "workspace_not_found",
) -> WorkspaceRole:
    """`require_member` with the bar taken from the FR-010 row for `action`."""
    return await require_member(
        container, user, workspace_id, at_least=least_role_for(action), not_found=not_found
    )
