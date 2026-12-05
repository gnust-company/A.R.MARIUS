"""Ai nhận một thư chờ duyệt (đặc tả 005 FR-031, FR-034, research R4; T023, T025).

Một hàm duy nhất trả lời *thư này đi tới ai*: người duyệt của dự án, chủ của agent liên quan,
và các owner của workspace — bỏ trùng, chỉ giữ người còn trong workspace. Trước đặc tả 005 có
ba chuỗi suy luận khác nhau, và chuỗi nào ra rỗng thì thư lặng lẽ không được viết.

Bài này đứng ở chỗ ấy: một người giữ ba vai chỉ có một dòng, chủ agent đã rời không có mặt,
dự án không ai đứng ra vẫn có thư tới owner — kèm một dòng log nói vì sao.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases import access
from armarius.application.use_cases.access import recipients_for, related_agent_for
from armarius.domain.entities.inbox_item import InboxItemKind
from armarius.domain.entities.marius import Marius
from armarius.domain.entities.membership import WorkspaceRole
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.people import Person as _Person
from tests.support.people import Session, join, sign_up, team
from tests.support.work import a_project, a_task


def _listen(monkeypatch) -> list[str]:  # noqa: ANN001
    """What `access` logs, read off the module's own logger — independent of how the rest of
    the suite has configured logging by the time this runs."""
    said: list[str] = []

    class _Logger:
        def info(self, msg: str, *args: object) -> None:
            said.append(msg % args)

        warning = info

    monkeypatch.setattr(access, "logger", _Logger())
    return said


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _agent(workspace_id: UUID, owner: Session, name: str = "Thợ") -> UUID:
    agent = Marius(workspace_id=workspace_id, name=name, owner_user_id=str(owner.user_id))
    async with SqlAlchemyUnitOfWork() as uow:
        await uow.mariuses.add(agent)
        await uow.commit()
    return agent.id


async def _set_patron(project_id: UUID, who: Session | None) -> None:
    async with SqlAlchemyUnitOfWork() as uow:
        project = await uow.projects.get(project_id)
        assert project is not None
        project.patron_user_id = str(who.user_id) if who else None
        await uow.projects.update(project)
        await uow.commit()


async def _group(project_id: UUID, agent_id: UUID | None) -> list[str]:
    async with SqlAlchemyUnitOfWork() as uow:
        project = await uow.projects.get(project_id)
        return await recipients_for(uow, project, agent_id)


async def test_patron_agent_owner_and_owner_each_get_it_once():
    async with _client() as c:
        p = await team(c)
    ws = p["A"].personal_workspace_id
    project = await a_project(ws)
    await _set_patron(project, p["K"])
    agent = await _agent(ws, p["B"])

    group = await _group(project, agent)

    assert group == [str(p["K"].user_id), str(p["B"].user_id), str(p["A"].user_id)]


async def test_one_person_in_three_roles_appears_once():
    async with _client() as c:
        p = await team(c)
    ws = p["A"].personal_workspace_id
    project = await a_project(ws)
    await _set_patron(project, p["A"])
    agent = await _agent(ws, p["A"])

    assert await _group(project, agent) == [str(p["A"].user_id)]


async def test_an_agent_owner_who_left_is_not_in_the_group():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        project = await a_project(ws)
        await _set_patron(project, p["K"])
        agent = await _agent(ws, p["B"])
        left = await c.post(f"/v1/workspaces/{ws}/leave", headers=p["B"].headers)
        assert left.status_code == 204, left.text

    group = await _group(project, agent)

    assert str(p["B"].user_id) not in group
    assert group == [str(p["K"].user_id), str(p["A"].user_id)]


async def test_a_project_nobody_answers_for_still_reaches_the_owners(monkeypatch):
    """FR-034: a project from before spec 005, made by nobody, still has its letters read."""
    async with _client() as c:
        p = await team(c)
    ws = p["A"].personal_workspace_id
    project = await a_project(ws)  # written straight to the table: no creator, no patron

    said = _listen(monkeypatch)
    group = await _group(project, None)

    assert group == [str(p["A"].user_id)]
    assert any("no patron in the workspace" in line for line in said)


async def test_a_patron_who_left_hands_the_project_to_an_owner():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        project = await a_project(ws)
        await _set_patron(project, p["B"])
        await c.post(f"/v1/workspaces/{ws}/leave", headers=p["B"].headers)

    # Leaving hands the project on to a remaining owner (spec 005 FR-016, R9), so the
    # letters have a patron again rather than falling back on the owners.
    async with SqlAlchemyUnitOfWork() as uow:
        handed = await uow.projects.get(project)
    assert handed is not None and handed.patron_user_id == str(p["A"].user_id)
    assert await _group(project, None) == [str(p["A"].user_id)]


async def test_every_owner_gets_every_letter():
    """FR-010 *Nhận mọi thư chờ duyệt của workspace*: a second owner is in every group."""
    async with _client() as c:
        p = await team(c)
        second = await sign_up(
            c, _Person("O", "Ổn Hai", "on.second@armarius.dev", "second-pass-1234")
        )
    ws = p["A"].personal_workspace_id
    await join(ws, second, WorkspaceRole.OWNER)
    project = await a_project(ws)
    await _set_patron(project, p["K"])

    group = await _group(project, None)

    assert group == [str(p["K"].user_id), str(p["A"].user_id), str(second.user_id)]


async def test_the_related_agent_follows_the_r4_table():
    """Task letters are about the agent doing the task; everything else about the Leader."""
    async with _client() as c:
        p = await team(c)
    ws = p["A"].personal_workspace_id
    project = await a_project(ws)
    worker = await _agent(ws, p["B"])
    task = await a_task(project, assigned_to=worker)

    async with SqlAlchemyUnitOfWork() as uow:
        for kind in (InboxItemKind.OUTPUT_ACCEPTANCE, InboxItemKind.ESCALATION):
            assert (
                await related_agent_for(uow, project_id=project, task_id=task, kind=kind) == worker
            )
        # An out-of-scope task is the Leader's proposal, not the worker's (R4); this project
        # has no Leader seated, so there is no agent to add.
        assert (
            await related_agent_for(
                uow, project_id=project, task_id=task, kind=InboxItemKind.MAJOR_CHANGE_APPROVAL
            )
            is None
        )


async def test_a_letter_written_for_an_old_project_reaches_the_owner():
    """T025, FR-034: the senders no longer skip a letter because a column is empty."""
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        project = await a_project(ws)
        await app.state.container.projects.propose_phase(
            project, target_phase=_maintaining(), reason="Đã xong đợt đầu."
        )
        listed = await c.get("/v1/inbox", headers=p["A"].headers)
        others = await c.get("/v1/inbox", headers=p["K"].headers)

    assert [i["kind"] for i in listed.json()] == ["phase_decision"]
    assert listed.json()[0]["recipient_marks"] == {str(p["A"].user_id): ["owner"]}
    assert others.json() == []


def _maintaining():  # noqa: ANN202
    from armarius.domain.entities.project import ProjectStatus

    return ProjectStatus.MAINTAINING
