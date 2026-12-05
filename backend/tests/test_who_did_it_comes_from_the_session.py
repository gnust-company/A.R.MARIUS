"""Ai làm gì lấy từ phiên đăng nhập, không từ thân yêu cầu (đặc tả 005 FR-050, R10; T044, M16).

B gửi bình luận mà thân yêu cầu tự khai tác giả là A, tự khai là agent; B tạo đầu việc mà thân
yêu cầu tự khai người tạo là A. Cả hai đều ghi B. Bác một đầu việc Trưởng dự án đề xuất ghi
người bác vào nhật ký đầu việc. Không bản ghi nào trong bài mang người làm khác rỗng (SC-007).
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.task import TaskStatus
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.people import team
from tests.support.work import a_project, a_task


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_a_comment_is_signed_by_whoever_is_signed_in():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        task = await a_task(project)
        r = await c.post(
            f"/v1/tasks/{task}/comments",
            headers=p["B"].headers,
            json={
                "body": "Tôi là A đây",
                "author_kind": "agent",
                "author_user_id": str(p["A"].user_id),
            },
        )
    assert r.status_code == 201, r.text
    assert r.json()["author_user_id"] == str(p["B"].user_id)
    assert r.json()["author_kind"] == "human"


async def test_a_task_is_made_by_whoever_is_signed_in():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        r = await c.post(
            f"/v1/projects/{project}/tasks",
            headers=p["B"].headers,
            json={
                "title": "Việc của B",
                "description": "Làm thử.",
                "created_by_user_id": str(p["A"].user_id),
            },
        )
    assert r.status_code == 201, r.text
    async with SqlAlchemyUnitOfWork() as uow:
        made = await uow.tasks.get(UUID(r.json()["id"]))
    assert made is not None and made.created_by_user_id == str(p["B"].user_id)


async def test_turning_down_a_leaders_proposal_records_who_did():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        draft = await a_task(project, title="Đề xuất")
        async with SqlAlchemyUnitOfWork() as uow:
            row = await uow.tasks.get(draft)
            assert row is not None
            row.status = TaskStatus.DRAFT
            await uow.tasks.update(row)
            await uow.commit()
        r = await c.post(f"/v1/tasks/{draft}/reject", headers=p["A"].headers)
        assert r.status_code == 200, r.text
    async with SqlAlchemyUnitOfWork() as uow:
        logs = await uow.task_logs.list_by_task(draft)
    by_people = [entry for entry in logs if str(entry.actor_kind) == "user"]
    assert by_people, "the rejection left no trace of who made it"
    assert all(entry.actor_user_id == str(p["A"].user_id) for entry in by_people)
