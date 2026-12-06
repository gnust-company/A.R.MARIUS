"""Gỡ một thành viên kéo theo những gì (đặc tả 005 FR-015 → FR-017, FR-033, R9; T050–T052).

A là owner; K là coordinator; B là member có máy riêng. Trên máy của B có agent của B (đang giữ
việc, đang chạy một lượt) và agent của K. B duyệt một dự án có thư đang chờ, và đang chờ Trưởng
dự án trả lời một câu chat. Gỡ B thì:

- máy của B thôi phục vụ workspace **này**, nhưng vẫn sống ở workspace riêng của B, cùng token
  (đặc tả 004 FR-006b, SC-008); agent của K *chưa có chỗ làm*;
- agent của B tạm ngừng: ngoại tuyến, đầu việc nó giữ đi đúng đường như agent ngoại tuyến, lượt
  chạy của nó bị dừng có lý do, cổng nhận việc không giao lượt mới cho nó;
- dự án B duyệt chuyển người duyệt sang A; thư đang chờ có A, không còn B; 0 thư mất;
- lượt chat B đang chờ được giải phóng;
- bình luận của B giữ nguyên tác giả.

Rồi A *nhận lại* agent của B: chạy lại được, giữ chỉ dẫn và skill; K thì không được nhận lại.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from armarius.domain.entities.inbox_item import InboxItemKind, InboxItemStatus
from armarius.domain.entities.leader_chat import ChatState
from armarius.domain.entities.marius import AgentAccess, Liveness
from armarius.domain.entities.project import ProjectStatus
from armarius.domain.entities.run import RunStatus
from armarius.domain.entities.task import TaskStatus
from armarius.infrastructure.daemon.models import (
    MachineModel,
    MachineWorkspaceModel,
    RunClaimModel,
)
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import RunModel
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.machines import auth, link_machine_to, serve_also
from tests.support.people import team
from tests.support.runs import open_run
from tests.support.work import a_project, a_task


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _world(c: AsyncClient):  # noqa: ANN202
    p = await team(c)
    ws = str(p["A"].personal_workspace_id)
    machine = await link_machine_to(c, p["B"].headers, ws, hostname="may-binh")
    # B's machine also serves B's own workspace (spec 004): leaving A must not kill it there.
    await serve_also(c, machine, str(p["B"].personal_workspace_id))
    agents = {}
    for key, name in (("B", "XBinh"), ("K", "XKhoa")):
        r = await c.post(
            f"/v1/workspaces/{ws}/mariuses",
            headers=p[key].headers if key == "B" else p["A"].headers,
            json={
                "name": name,
                "instructions": "Làm đúng việc được giao.",
                "workplace_id": machine.workplace_id,
            },
        )
        assert r.status_code == 201, r.text
        agents[key] = r.json()["id"]
    # The second agent is K's: an owner put it on B's machine for K (FR-025).
    async with SqlAlchemyUnitOfWork() as uow:
        k_agent = await uow.mariuses.get(UUID(agents["K"]))
        assert k_agent is not None
        k_agent.owner_user_id = str(p["K"].user_id)
        await uow.mariuses.update(k_agent)
        b_agent = await uow.mariuses.get(UUID(agents["B"]))
        assert b_agent is not None
        b_agent.access = AgentAccess.WORKSPACE
        b_agent.skills = ["viet-bao-cao"]
        b_agent.liveness = Liveness.ONLINE
        await uow.mariuses.update(b_agent)
        await uow.commit()

    project = await a_project(ws, name="Hoa")
    async with SqlAlchemyUnitOfWork() as uow:
        row = await uow.projects.get(project)
        assert row is not None
        row.patron_user_id = str(p["B"].user_id)
        await uow.projects.update(row)
        await uow.commit()
    task = await a_task(project, assigned_to=agents["B"], title="Việc của XBinh")
    async with SqlAlchemyUnitOfWork() as uow:
        t = await uow.tasks.get(task)
        assert t is not None
        t.status = TaskStatus.IN_PROGRESS
        await uow.tasks.update(t)
        await uow.commit()
    run = await open_run(marius_id=agents["B"], task_id=task, project_id=project)
    await app.state.container.projects.propose_phase(
        project, target_phase=ProjectStatus.MAINTAINING, reason="Xong đợt đầu."
    )
    comment = await c.post(
        f"/v1/tasks/{task}/comments", headers=p["B"].headers, json={"body": "B góp ý"}
    )
    assert comment.status_code == 201, comment.text
    return p, ws, machine, agents, project, task, run


async def _remove_b(c: AsyncClient, p, ws: str) -> None:  # noqa: ANN001
    r = await c.delete(f"/v1/workspaces/{ws}/members/{p['B'].user_id}", headers=p["A"].headers)
    assert r.status_code == 204, r.text


async def test_removing_b_takes_their_machine_agents_and_letters_with_them():
    async with _client() as c:
        p, ws, machine, agents, project, task, run = await _world(c)
        letters_before = await _letters(project)
        await _remove_b(c, p, ws)
        listed = await c.get(f"/v1/workspaces/{ws}/mariuses", headers=p["A"].headers)
        on_a = await c.get(f"/v1/workspaces/{ws}/machines", headers=p["A"].headers)
        beat = await c.post(
            "/daemon/heartbeat", json={"free_slots": 1, "running": []},
            headers=auth(machine.token),
        )

    rows = {a["id"]: a for a in listed.json()}
    # B's machine left this workspace, so K's agent on it has nowhere to work here …
    assert machine.machine_id not in {m["id"] for m in on_a.json()}
    # … but the machine is B's and lives on in B's own workspace, same token (spec 004 SC-008).
    assert beat.status_code == 200, beat.text
    async with get_sessionmaker()() as session:
        assert await session.get(MachineModel, machine.machine_id) is not None
        served = set(
            (
                await session.execute(
                    select(MachineWorkspaceModel.workspace_id).where(
                        MachineWorkspaceModel.machine_id == machine.machine_id
                    )
                )
            ).scalars()
        )
        assert served == {p["B"].personal_workspace_id}
        held = (
            (await session.execute(select(RunClaimModel).where(RunClaimModel.run_id == run.run_id)))
            .scalars()
            .first()
        )
        stopped = await session.get(RunModel, run.run_id)
    assert rows[agents["K"]]["runtime"] is None
    # B's agent: suspended, offline, its run stopped with a reason, its task down the ladder.
    assert rows[agents["B"]]["suspended"] is True
    assert rows[agents["B"]]["liveness"] == "offline"
    assert rows[agents["B"]]["can_run"] is False
    assert held is None
    assert stopped is not None and stopped.status == RunStatus.FAILED.value
    assert stopped.error == "owner_left_workspace"
    async with SqlAlchemyUnitOfWork() as uow:
        t = await uow.tasks.get(task)
        moved = await uow.projects.get(project)
        comments = await uow.comments.list_by_task(task)
    assert t is not None and t.status is TaskStatus.BLOCKED
    # The project and its waiting letter went to the owner; nothing was lost (SC-004).
    assert moved is not None and moved.patron_user_id == str(p["A"].user_id)
    letters_after = await _letters(project)
    assert len(letters_after) == len(letters_before) >= 1
    for letter in letters_after:
        assert str(p["B"].user_id) not in letter.recipient_user_ids
        assert str(p["A"].user_id) in letter.recipient_user_ids
    # What B did stays B's (FR-015).
    assert [c.author_user_id for c in comments] == [str(p["B"].user_id)]


async def test_a_chat_turn_b_was_waiting_on_is_freed():
    async with _client() as c:
        p, ws, _, agents, _, _, _ = await _world(c)
        async with SqlAlchemyUnitOfWork() as uow:
            from armarius.domain.entities.agent_chat import AgentConversation

            now = utcnow()
            conversation = AgentConversation(
                marius_id=UUID(agents["K"]), created_at=now, updated_at=now
            )
            conversation.append(
                "patron", "B hỏi", now, author_user_id=str(p["B"].user_id), author_name="B"
            )
            conversation.state = ChatState.THINKING
            await uow.agent_chats.add(conversation)
            await uow.commit()
        await _remove_b(c, p, ws)
    async with SqlAlchemyUnitOfWork() as uow:
        after = await uow.agent_chats.get_by_agent(UUID(agents["K"]))
    assert after is not None and after.state == ChatState.IDLE


async def test_an_owner_takes_over_the_agent_and_it_works_again():
    async with _client() as c:
        p, ws, _, agents, _, _, _ = await _world(c)
        await _remove_b(c, p, ws)
        url = f"/v1/workspaces/{ws}/mariuses/{agents['B']}/take-over"
        by_k = await c.post(url, headers=p["K"].headers)
        by_a = await c.post(url, headers=p["A"].headers)
        again = await c.post(url, headers=p["A"].headers)

    assert by_k.status_code == 403 and by_k.json()["code"] == "role_required"
    assert by_a.status_code == 200, by_a.text
    body = by_a.json()
    assert body["owner_user_id"] == str(p["A"].user_id)
    assert body["suspended"] is False
    assert body["can_run"] is True
    assert body["instructions"] == "Làm đúng việc được giao."
    assert body["skills"] == ["viet-bao-cao"]
    assert body["access"] == "workspace"
    # Once it has an owner again, there is nothing left to take over.
    assert again.status_code == 409 and again.json()["code"] == "agent_has_an_owner"


async def test_the_workspace_host_is_handed_on_not_suspended():
    async with _client() as c:
        p, ws, _, _, _, _, _ = await _world(c)
        workspaces = await c.get("/v1/workspaces", headers=p["A"].headers)
        host = next(w["workspace_agent_id"] for w in workspaces.json() if w["id"] == ws)
        async with SqlAlchemyUnitOfWork() as uow:
            agent = await uow.mariuses.get(UUID(host))
            assert agent is not None
            agent.owner_user_id = str(p["B"].user_id)
            await uow.mariuses.update(agent)
            await uow.commit()
        await _remove_b(c, p, ws)
    async with SqlAlchemyUnitOfWork() as uow:
        after = await uow.mariuses.get(UUID(host))
    assert after is not None
    assert after.suspended_at is None
    assert after.owner_user_id == str(p["A"].user_id)


async def _letters(project_id: UUID) -> list:  # noqa: ANN202
    async with SqlAlchemyUnitOfWork() as uow:
        return [
            i
            for i in await uow.inbox.list_pending_for_project(project_id)
            if i.kind is InboxItemKind.PHASE_DECISION and i.status is InboxItemStatus.PENDING
        ]
