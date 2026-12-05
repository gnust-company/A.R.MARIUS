"""Một thư, nhiều người nhận; trả lời một lần là đóng cho cả nhóm (đặc tả 005 FR-031, R4).

T024, T026, T027. Dự án nằm trong workspace của A; K là người duyệt; agent làm việc là của B.
Thư chờ công nhận vì thế tới K (người duyệt), B (chủ agent) và A (owner). D là thành viên
thường không dính vai nào — D không thấy thư và ký thì nhận *không tìm thấy*.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

from httpx import AsyncClient

from armarius.domain.entities.marius import AgentAccess
from armarius.domain.entities.membership import WorkspaceRole
from armarius.infrastructure.events.topic_bus import patron_topic
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.approvals import task_awaiting_acceptance
from tests.support.people import Person, Session, join, sign_up, team
from tests.support.planning import OperatingProject, client, operating_project

D = Person("D", "Dũng Thường", "dung.member@armarius.dev", "plain-member-pass-1234")


async def _setup(c: AsyncClient) -> tuple[dict[str, Session], OperatingProject, str]:
    people = await team(c)
    people["D"] = await sign_up(c, D)
    ws = people["A"].personal_workspace_id
    await join(ws, people["D"], WorkspaceRole.MEMBER)
    p = await operating_project(c, "", owner=(people["A"].headers, str(ws)))
    async with SqlAlchemyUnitOfWork() as uow:
        worker = await uow.mariuses.get(UUID(p.worker_id))
        assert worker is not None
        worker.owner_user_id = str(people["B"].user_id)
        # Open to the workspace, so the Leader may still give it work under patron K
        # (spec 005 FR-024): this file is about letters, not about who may run an agent.
        worker.access = AgentAccess.WORKSPACE
        await uow.mariuses.update(worker)
        project = await uow.projects.get(UUID(p.project_id))
        assert project is not None
        project.patron_user_id = str(people["K"].user_id)
        await uow.projects.update(project)
        await uow.commit()
    task_id = await task_awaiting_acceptance(c, p)
    signed = await c.post(
        f"/agent/tasks/{task_id}/approval", headers=p.leader_headers, json={"approve": True}
    )
    assert signed.status_code == 200, signed.text
    return people, p, task_id


def _acceptance(rows: list[dict]) -> list[dict]:
    return [i for i in rows if i["kind"] == "output_acceptance"]


async def test_one_letter_three_recipients_each_counts_it_once():
    async with client() as c:
        people, _, task_id = await _setup(c)
        seen = {
            k: _acceptance((await c.get("/v1/inbox", headers=people[k].headers)).json())
            for k in ("A", "K", "B", "D")
        }

    for k in ("A", "K", "B"):
        assert len(seen[k]) == 1, (k, seen[k])
    assert seen["A"][0]["id"] == seen["K"][0]["id"] == seen["B"][0]["id"]
    assert seen["D"] == []
    letter = seen["A"][0]
    assert letter["task_id"] == task_id
    assert letter["recipient_marks"] == {
        str(people["K"].user_id): ["patron"],
        str(people["B"].user_id): ["agent_owner"],
        str(people["A"].user_id): ["owner"],
    }


async def test_the_agent_owner_signs_and_the_letter_closes_for_everyone():
    async with client() as c:
        people, p, task_id = await _setup(c)
        signed = await c.post(
            f"/v1/tasks/{task_id}/approval", headers=people["B"].headers, json={"approve": True}
        )
        assert signed.status_code == 200, signed.text
        assert signed.json()["status"] == "done"

        closed = {
            k: _acceptance((await c.get("/v1/inbox?status=all", headers=people[k].headers)).json())
            for k in ("A", "K", "B")
        }
        pending = {
            k: _acceptance((await c.get("/v1/inbox", headers=people[k].headers)).json())
            for k in ("A", "K", "B")
        }

    for k in ("A", "K", "B"):
        assert pending[k] == [], k
        assert closed[k][0]["status"] == "resolved"
        assert closed[k][0]["answered_by_user_id"] == str(people["B"].user_id)
        assert closed[k][0]["answered_by_name"] == people["B"].person.full_name


async def test_a_late_signer_is_told_someone_already_answered():
    async with client() as c:
        people, _, task_id = await _setup(c)
        first = await c.post(
            f"/v1/tasks/{task_id}/approval", headers=people["K"].headers, json={"approve": True}
        )
        assert first.status_code == 200, first.text
        late = await c.post(
            f"/v1/tasks/{task_id}/approval", headers=people["A"].headers, json={"approve": True}
        )

    assert late.status_code == 409, late.text
    assert late.json()["code"] == "already_answered"


async def test_a_member_outside_the_group_cannot_sign():
    async with client() as c:
        people, _, task_id = await _setup(c)
        r = await c.post(
            f"/v1/tasks/{task_id}/approval", headers=people["D"].headers, json={"approve": True}
        )
        still = await c.get(f"/v1/tasks/{task_id}", headers=people["A"].headers)

    assert r.status_code == 404, r.text
    assert still.json()["status"] == "in_review"


async def test_a_member_outside_the_group_cannot_answer_the_letter():
    async with client() as c:
        people, _, _ = await _setup(c)
        letter = _acceptance((await c.get("/v1/inbox", headers=people["A"].headers)).json())[0]
        r = await c.post(f"/v1/inbox/{letter['id']}/resolve", headers=people["D"].headers)
    assert r.status_code == 404, r.text


async def test_every_recipient_hears_the_letter_arrive_and_close():
    """Hiến pháp IV: mỗi người nhận nghe trên kênh `patron:` của riêng mình, không ai hỏi lại."""
    async with client() as c:
        people, _, task_id = await _setup(c)
        bus = app.state.container.control_bus
        arrived = {
            k: [e.type for e in bus.backlog(patron_topic(people[k].user_id))]
            for k in ("A", "K", "B", "D")
        }
        signed = await c.post(
            f"/v1/tasks/{task_id}/approval", headers=people["B"].headers, json={"approve": True}
        )
        assert signed.status_code == 200, signed.text
        after = {
            k: [e.type for e in bus.backlog(patron_topic(people[k].user_id))]
            for k in ("A", "K", "B", "D")
        }

    for k in ("A", "K", "B"):
        assert "inbox.item_added" in arrived[k], (k, arrived[k])
        assert after[k].count("inbox.item_resolved") > arrived[k].count("inbox.item_resolved"), k
    assert "inbox.item_added" not in arrived["D"]


async def test_two_recipients_signing_at_once_close_it_once(postgres_uow_factory):
    """M12 trên Postgres thật: hai giao dịch, một thư. Một người thắng, người kia nhận
    `already_answered`, và chỉ một chữ ký của người được ghi."""
    from armarius.application.use_cases.approvals import ApprovalService
    from armarius.domain.entities.approval import SignerKind
    from armarius.domain.entities.inbox_item import InboxItemKind
    from armarius.domain.entities.marius import Marius
    from armarius.domain.entities.membership import Membership
    from armarius.domain.entities.project import Project
    from armarius.domain.entities.task import Task, TaskStatus
    from armarius.domain.entities.user import User
    from armarius.domain.entities.workspace import Workspace
    from armarius.shared.clock import utcnow
    from armarius.shared.errors import Conflict

    make = postgres_uow_factory
    tag = uuid4().hex[:8]
    a, b = (
        User.create(
            email=f"{n}-{tag}@armarius.dev", username=f"{n}{tag}", full_name=n, password="x"
        )
        for n in ("race-a", "race-b")
    )
    ws = Workspace(name="Race", slug=f"race-{tag}", created_at=utcnow())
    async with make() as uow:
        for u in (a, b):
            await uow.users.add(u)
        await uow.workspaces.add(ws)
        await uow.memberships.add(
            Membership(
                workspace_id=ws.id, user_id=a.id, role=WorkspaceRole.OWNER, joined_at=utcnow()
            )
        )
        await uow.memberships.add(
            Membership(
                workspace_id=ws.id, user_id=b.id, role=WorkspaceRole.MEMBER, joined_at=utcnow()
            )
        )
        project = await uow.projects.add(
            Project(
                workspace_id=ws.id, name="P", slug=f"p-{tag}", key="RC", patron_user_id=str(a.id)
            )
        )
        worker = await uow.mariuses.add(
            Marius(workspace_id=ws.id, name=f"Dev-{tag}", owner_user_id=str(b.id))
        )
        task = await uow.tasks.add(
            Task(
                project_id=project.id,
                title="Đua ký",
                status=TaskStatus.IN_REVIEW,
                assigned_marius_id=worker.id,
            )
        )
        await uow.commit()

    service = ApprovalService(make)
    await service.sign_as_leader(task.id, marius_id=uuid4(), approve=True)

    results = await asyncio.gather(
        service.sign_as_patron(task.id, user_id=str(a.id), approve=True),
        service.sign_as_patron(task.id, user_id=str(b.id), approve=True),
        return_exceptions=True,
    )

    refused = [r for r in results if isinstance(r, Conflict)]
    assert len(refused) == 1 and refused[0].code == "already_answered", results
    async with make() as uow:
        signatures = [
            s
            for s in await uow.approvals.list_for_task(task.id)
            if s.signer_kind is SignerKind.PATRON
        ]
        letters = [
            i
            for i in await uow.inbox.list_for_task(task.id)
            if i.kind is InboxItemKind.OUTPUT_ACCEPTANCE
        ]
    assert len(signatures) == 1
    assert len(letters) == 1 and letters[0].answered_by_user_id == signatures[0].signer_user_id
