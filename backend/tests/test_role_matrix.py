"""Mọi dòng của bảng FR-010 gọi qua cửa thật bằng ba vai (đặc tả 005 T019, SC-003).

`test_role_table.py` kiểm bảng nằm đúng một chỗ. Bài này kiểm các **cửa** hỏi đúng bảng ấy: mỗi
dòng một thao tác thật, gọi bằng owner, coordinator và member, rồi so với ô của bảng.

Dòng nào chưa có cửa (vì thuộc phần sau của đặc tả 005) đánh dấu `xfail` kèm lý do; phần ấy
làm xong thì gỡ `xfail` và bài phải xanh.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import pytest
from httpx import ASGITransport, AsyncClient, Response

from armarius.domain.entities.membership import Action, WorkspaceRole, role_can
from armarius.main import app
from tests.support.people import Session, team
from tests.support.work import a_project

Door = Callable[[AsyncClient, dict[str, Session], Session], Awaitable[Response]]


def _ws(p: dict[str, Session]):  # noqa: ANN202
    return p["A"].personal_workspace_id


async def _work(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    project_id = await a_project(_ws(p))
    return await c.get(f"/v1/projects/{project_id}/tasks", headers=me.headers)


async def _manage_workspace(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    return await c.patch(f"/v1/workspaces/{_ws(p)}", headers=me.headers, json={"name": "Đổi"})


async def _manage_people(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    # Invite someone, then move a member between the two non-owner roles.
    r = await c.post(
        f"/v1/workspaces/{_ws(p)}/invitations",
        headers=me.headers,
        json={"email": f"matrix-{me.person.key.lower()}@armarius.dev", "role": "member"},
    )
    if r.status_code != 201:
        return r
    target = p["B"] if me.person.key != "B" else p["K"]
    return await c.patch(
        f"/v1/workspaces/{_ws(p)}/members/{target.user_id}",
        headers=me.headers,
        json={"role": "coordinator" if target is p["B"] else "member"},
    )


async def _manage_owners(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    target = p["B"] if me.person.key != "B" else p["K"]
    return await c.patch(
        f"/v1/workspaces/{_ws(p)}/members/{target.user_id}",
        headers=me.headers,
        json={"role": "owner"},
    )


async def _receive_every_letter(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """A letter from a project somebody else answers for, about an agent somebody else owns.

    Only the owners' share of the group reaches the caller here, so the row reads straight off
    their inbox. *Not allowed* has no status code of its own on this row — the letter is simply
    not there — so a missing letter is reported the way the other rows refuse.
    """
    from armarius.domain.entities.project import ProjectStatus

    project_id = await a_project(_ws(p))
    await app.state.container.projects.propose_phase(
        project_id, target_phase=ProjectStatus.MAINTAINING, reason="Ma trận vai."
    )
    inbox = await c.get("/v1/inbox", headers=me.headers)
    if any(i["project_id"] == str(project_id) for i in inbox.json()):
        return inbox
    return Response(403, json={"code": "role_required", "params": {"at_least": "owner"}})


async def _edit_others_agents(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """Edit an agent somebody else in the workspace made (FR-022)."""
    from tests.support.agents import invite_agent

    maker = p["B"] if me.person.key != "B" else p["A"]
    agent = await invite_agent(c, str(_ws(p)), maker.headers, name=f"Cua{me.person.key}")
    return await c.patch(
        f"/v1/workspaces/{_ws(p)}/mariuses/{agent['id']}",
        headers=me.headers,
        json={"description": "Sửa từ ma trận vai."},
    )


async def _use_own_places(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """Put an agent on a machine of one's own (FR-025)."""
    from tests.support.agents import ready_workplace

    place = await ready_workplace(_ws(p), machine_name="cua-minh", owner_user_id=me.user_id)
    return await c.post(
        f"/v1/workspaces/{_ws(p)}/mariuses",
        headers=me.headers,
        json={"name": f"Minh{me.person.key}", "instructions": "", "workplace_id": place},
    )


def _someone_else(p: dict[str, Session], me: Session) -> Session:
    return p["B"] if me.person.key != "B" else p["K"]


async def _place_on_others_places(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """Put an agent on somebody else's machine (FR-025). The refusal is the existing *place not
    usable* answer, which says nothing about whose machine it is (FR-027) — reported here the
    way the other rows refuse."""
    from tests.support.agents import ready_workplace

    place = await ready_workplace(
        _ws(p), machine_name="cua-nguoi", owner_user_id=_someone_else(p, me).user_id
    )
    r = await c.post(
        f"/v1/workspaces/{_ws(p)}/mariuses",
        headers=me.headers,
        json={"name": f"Nguoi{me.person.key}", "instructions": "", "workplace_id": place},
    )
    if r.status_code == 400 and r.json().get("code") == "placement_not_ready":
        return Response(403, json={"code": "role_required", "params": {"at_least": "owner"}})
    return r


async def _manage_others_places(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """Take somebody else's machine out of this workspace (FR-028).

    Since spec 004 this is the whole of an owner's say over another person's machine: its
    ceiling and removing it outright reach the other workspaces it serves, so those are its
    owner's alone (spec 004 FR-006f, `test_shared_machine_rights.py`).
    """
    from tests.support.agents import ready_workplace

    owner = _someone_else(p, me)
    await ready_workplace(_ws(p), machine_name="may-nguoi", owner_user_id=owner.user_id)
    listed = await c.get(f"/v1/workspaces/{_ws(p)}/machines", headers=me.headers)
    machine = next(m for m in listed.json() if m["owner_user_id"] == str(owner.user_id))
    return await c.delete(
        f"/v1/workspaces/{_ws(p)}/machines/{machine['id']}/membership",
        headers=me.headers,
    )


async def _take_over_agents(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    """Take over an agent whose owner left (FR-016)."""
    from uuid import UUID

    from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
    from armarius.shared.clock import utcnow
    from tests.support.agents import invite_agent

    maker = p["B"] if me.person.key != "B" else p["K"]
    agent = await invite_agent(c, str(_ws(p)), maker.headers, name=f"Bo{me.person.key}")
    async with SqlAlchemyUnitOfWork() as uow:
        row = await uow.mariuses.get(UUID(agent["id"]))
        assert row is not None
        row.suspended_at = utcnow()
        await uow.mariuses.update(row)
        await uow.commit()
    return await c.post(
        f"/v1/workspaces/{_ws(p)}/mariuses/{agent['id']}/take-over", headers=me.headers
    )


async def _delete_workspace(c: AsyncClient, p: dict[str, Session], me: Session) -> Response:
    # The caller needs somewhere else to land, or the refusal would be *last workspace*.
    await c.post("/v1/workspaces", headers=me.headers, json={"name": "Dự phòng"})
    return await c.delete(f"/v1/workspaces/{_ws(p)}", headers=me.headers)


_LATER = {
}

_DOORS: dict[Action, Door] = {
    Action.WORK: _work,
    Action.MANAGE_WORKSPACE: _manage_workspace,
    Action.MANAGE_PEOPLE: _manage_people,
    Action.MANAGE_OWNERS: _manage_owners,
    Action.DELETE_WORKSPACE: _delete_workspace,
    Action.RECEIVE_EVERY_LETTER: _receive_every_letter,
    Action.EDIT_OTHERS_AGENTS: _edit_others_agents,
    Action.USE_OWN_PLACES: _use_own_places,
    Action.PLACE_ON_OTHERS_PLACES: _place_on_others_places,
    Action.MANAGE_OTHERS_PLACES: _manage_others_places,
    Action.TAKE_OVER_AGENTS: _take_over_agents,
}


def _cases():  # noqa: ANN202
    for action in Action:
        for key, role in (
            ("A", WorkspaceRole.OWNER),
            ("K", WorkspaceRole.COORDINATOR),
            ("B", WorkspaceRole.MEMBER),
        ):
            marks = (
                [pytest.mark.xfail(reason=_LATER[action], strict=True)] if action in _LATER else []
            )
            yield pytest.param(action, key, role, id=f"{action}-{role}", marks=marks)


@pytest.mark.parametrize(("action", "key", "role"), list(_cases()))
async def test_each_cell_of_fr_010_holds_at_the_door(action: Action, key: str, role: WorkspaceRole):
    door = _DOORS.get(action)
    assert door is not None, f"chưa có cửa cho {action}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        people = await team(c)
        r = await door(c, people, people[key])
    allowed = role_can(role, action)
    if allowed:
        assert r.status_code < 400, f"{role} phải làm được {action}: {r.status_code} {r.text[:200]}"
    else:
        assert r.status_code == 403, (
            f"{role} không được làm {action}: {r.status_code} {r.text[:200]}"
        )
        assert r.json()["code"] == "role_required"
