"""Định tuyến thư chờ công nhận theo **nhóm nhận** (đặc tả 005 FR-031, R4; trước: 001 FR-034).

Trước đặc tả 005, thư chờ công nhận đi tới đúng một người: người đã cấp agent vào ghế. Từ đặc
tả 005 nó đi tới một nhóm — người duyệt dự án, chủ của agent làm việc, các owner — và **người
cấp ghế không còn là lý do để nhận thư**. Hai bài kiểm ở đây soi hai thứ:

  1. Qua giao tiếp thật: cấp ghế xong thì ghế vẫn **ghi người cấp** — đó vẫn là dấu vết ai
     đặt agent vào việc, dù nó thôi quyết định ai ký.
  2. Dưới tầng giao tiếp: dựng một ghế mà người cấp **không** nằm trong nhóm, rồi kiểm thư đi
     đúng nhóm và người cấp không có thư. Ghế không ghi người cấp cũng không còn chặn thư.
"""

from __future__ import annotations

from uuid import uuid4

from armarius.domain.entities.inbox_item import InboxItemKind, InboxItemStatus
from tests.support.planning import client, operating_project


async def test_granting_a_seat_records_who_granted_it() -> None:
    """Quan hệ *ai cấp agent nào* phải được ghi ngay lúc cấp ghế, không suy lại sau."""
    async with client() as c:
        p = await operating_project(c, "route-a@armarius.dev")
        me = await c.get("/auth/me", headers=p.headers)
        assert me.status_code == 200, me.text
        my_id = str(me.json()["id"])

        seats = await c.get(f"/v1/projects/{p.project_id}/grants", headers=p.headers)
        assert seats.status_code == 200, seats.text
        rows = seats.json()

    assert rows, "dự án đang vận hành thì phải có ghế đã cấp"
    for row in rows:
        assert row["granted_by_user_id"] == my_id, row


async def test_the_acceptance_letter_goes_to_the_group_not_to_the_seat_granter(
    uow_factory,
) -> None:
    from armarius.application.use_cases.approvals import ApprovalService

    people = await _people(uow_factory, "owner", "patron", "agent_owner", "granter")
    project_id, task_id = await _seed_task_in_review(
        uow_factory,
        owner=people["owner"],
        patron=people["patron"],
        agent_owner=people["agent_owner"],
        granted_by=people["granter"],
        members=list(people.values()),
    )

    await ApprovalService(uow_factory).sign_as_leader(task_id, marius_id=uuid4(), approve=True)

    async with uow_factory() as uow:
        letters = [
            i
            for i in await uow.inbox.list_pending_for_project(project_id)
            if i.kind is InboxItemKind.OUTPUT_ACCEPTANCE
        ]
        granter_sees = await uow.inbox.list_for_recipient(
            people["granter"], status=InboxItemStatus.PENDING
        )
    assert len(letters) == 1, "một thư cho cả nhóm, không phải một bản cho mỗi người"
    # The store keeps who, not in which order; the screen orders by why (patron first).
    assert set(letters[0].recipient_user_ids) == {
        people["patron"],
        people["agent_owner"],
        people["owner"],
    }
    assert granter_sees == []


async def test_a_seat_with_no_granter_no_longer_stops_the_letter(uow_factory) -> None:
    """Ghế thiếu người cấp từng làm hỏng việc ký (`signer_unknown_no_granter`). Giờ nhóm nhận
    không đọc ghế, nên thư vẫn tới đúng nhóm."""
    from armarius.application.use_cases.approvals import ApprovalService

    people = await _people(uow_factory, "owner")
    project_id, task_id = await _seed_task_in_review(
        uow_factory,
        owner=people["owner"],
        patron=people["owner"],
        agent_owner=None,
        granted_by=None,
        members=[people["owner"]],
    )

    await ApprovalService(uow_factory).sign_as_leader(task_id, marius_id=uuid4(), approve=True)

    async with uow_factory() as uow:
        waiting = await uow.inbox.list_for_recipient(
            people["owner"], status=InboxItemStatus.PENDING, project_id=project_id
        )
    assert [i.kind for i in waiting] == [InboxItemKind.OUTPUT_ACCEPTANCE]


# ── dựng dữ liệu ────────────────────────────────────────────────────────────


async def _people(uow_factory, *labels: str) -> dict[str, str]:
    from armarius.domain.entities.user import User

    made: dict[str, str] = {}
    async with uow_factory() as uow:
        for label in labels:
            tag = uuid4().hex[:8]
            user = User.create(
                email=f"{label.replace('_', '-')}-{tag}@armarius.dev",
                username=f"{label}{tag}",
                full_name=label,
                password="x",
            )
            await uow.users.add(user)
            made[label] = str(user.id)
        await uow.commit()
    return made


async def _seed_task_in_review(
    uow_factory,
    *,
    owner: str,
    patron: str,
    agent_owner: str | None,
    granted_by: str | None,
    members: list[str],
) -> tuple[object, object]:
    """Một workspace có `owner` là owner và những người còn lại là member, một dự án do
    `patron` đứng ra, một ghế do `granted_by` cấp cho agent của `agent_owner`, và một đầu việc
    đang *chờ rà soát* do agent ấy làm."""
    from uuid import UUID

    from armarius.domain.entities.marius import Marius
    from armarius.domain.entities.membership import Membership, WorkspaceRole
    from armarius.domain.entities.project import Project
    from armarius.domain.entities.role import Role
    from armarius.domain.entities.seat_grant import SeatGrant
    from armarius.domain.entities.task import Task, TaskStatus
    from armarius.domain.entities.workspace import Workspace
    from armarius.shared.clock import utcnow

    async with uow_factory() as uow:
        ws = await uow.workspaces.add(
            Workspace(name="WS", slug=f"ws-{uuid4().hex[:8]}", owner_user_id=owner)
        )
        for who in dict.fromkeys(members):
            await uow.memberships.add(
                Membership(
                    workspace_id=ws.id,
                    user_id=UUID(who),
                    role=WorkspaceRole.OWNER if who == owner else WorkspaceRole.MEMBER,
                    joined_at=utcnow(),
                )
            )
        project = await uow.projects.add(
            Project(
                workspace_id=ws.id,
                name="P",
                slug=f"p-{uuid4().hex[:8]}",
                key="PR",
                patron_user_id=patron,
            )
        )
        await uow.commit()
        role = await uow.roles.add(
            Role(project_id=project.id, key="backend", title="Backend", seats=1)
        )
        worker = await uow.mariuses.add(
            Marius(
                workspace_id=ws.id,
                name=f"Dev-{uuid4().hex[:6]}",
                adapter_type="echo",
                owner_user_id=agent_owner,
            )
        )
        await uow.commit()
        await uow.seat_grants.add(
            SeatGrant(
                project_id=project.id,
                role_id=role.id,
                marius_id=worker.id,
                granted_by_user_id=granted_by,
            )
        )
        task = await uow.tasks.add(
            Task(
                project_id=project.id,
                title="Kết xuất báo cáo",
                description="Gom số liệu rồi kết xuất.",
                status=TaskStatus.IN_REVIEW,
                assigned_marius_id=worker.id,
            )
        )
        await uow.commit()
        return project.id, task.id
