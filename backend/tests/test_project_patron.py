"""Đổi người duyệt của dự án (đặc tả 005 FR-030, FR-033; T028).

Cửa `PATCH /v1/projects/{id}/patron` dành cho owner và chính người duyệt hiện tại. Người được
chọn phải là thành viên. Đổi xong thì thư đang chờ trong dự án tính lại nhóm nhận, và đúng một
tin `project.patron_changed` đi ra trên kênh của dự án (Hiến pháp IV).
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.project import ProjectStatus
from armarius.infrastructure.events.topic_bus import project_topic
from armarius.main import app
from tests.support.people import team
from tests.support.work import a_project


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _letter(project_id: UUID) -> None:
    await app.state.container.projects.propose_phase(
        project_id, target_phase=ProjectStatus.MAINTAINING, reason="Xong đợt đầu."
    )


async def test_a_project_made_through_the_door_is_answered_for_by_its_maker():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        made = await c.post(
            f"/v1/workspaces/{ws}/projects",
            headers=p["B"].headers,
            json={"name": "Hermes", "leader": {"description": "Điều phối.", "marius_id": None}},
        )
    assert made.status_code == 201, made.text
    assert made.json()["patron_user_id"] == str(p["B"].user_id)


async def test_owner_hands_the_project_to_a_member_and_the_letters_follow():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        project = await a_project(ws)
        await _letter(project)
        before_b = await c.get("/v1/inbox", headers=p["B"].headers)
        assert before_b.json() == []

        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["A"].headers,
            json={"user_id": str(p["B"].user_id)},
        )
        assert r.status_code == 200, r.text
        assert r.json()["patron_user_id"] == str(p["B"].user_id)

        after_b = await c.get("/v1/inbox", headers=p["B"].headers)
        after_a = await c.get("/v1/inbox", headers=p["A"].headers)

    assert [i["kind"] for i in after_b.json()] == ["phase_decision"]
    assert after_b.json()[0]["recipient_marks"][str(p["B"].user_id)] == ["patron"]
    # The owner still gets every letter (FR-010).
    assert [i["kind"] for i in after_a.json()] == ["phase_decision"]


async def test_the_patron_may_hand_it_on_themselves():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        project = await a_project(ws)
        await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["A"].headers,
            json={"user_id": str(p["B"].user_id)},
        )
        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["B"].headers,
            json={"user_id": str(p["K"].user_id)},
        )
    assert r.status_code == 200, r.text
    assert r.json()["patron_user_id"] == str(p["K"].user_id)


async def test_a_member_who_is_not_the_patron_is_refused():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["B"].headers,
            json={"user_id": str(p["B"].user_id)},
        )
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "role_required"
    assert r.json()["params"]["at_least"] == "owner"


async def test_handing_it_to_someone_outside_the_workspace_is_not_found():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["A"].headers,
            json={"user_id": str(p["C"].user_id)},
        )
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "member_not_found"


async def test_an_outsider_cannot_even_see_the_door():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["C"].headers,
            json={"user_id": str(p["C"].user_id)},
        )
    assert r.status_code == 404, r.text


async def test_exactly_one_patron_changed_goes_out_on_the_project_channel():
    async with _client() as c:
        p = await team(c)
        project = await a_project(p["A"].personal_workspace_id)
        bus = app.state.container.control_bus
        before = len(bus.backlog(project_topic(project)))
        r = await c.patch(
            f"/v1/projects/{project}/patron",
            headers=p["A"].headers,
            json={"user_id": str(p["K"].user_id)},
        )
        assert r.status_code == 200, r.text
        events = bus.backlog(project_topic(project))[before:]

    changed = [e for e in events if e.type == "project.patron_changed"]
    assert len(changed) == 1
    assert changed[0].data == {
        "project_id": str(project),
        "patron_user_id": str(p["K"].user_id),
    }
