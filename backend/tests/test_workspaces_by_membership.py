"""Một người thấy mọi workspace mình là thành viên, và vai quyết định cửa nào mở (đặc tả 005
T005, T008, FR-001, FR-002, FR-010)."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.people import team
from tests.support.work import a_project, a_task


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_a_member_sees_the_workspace_and_works_in_it():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        project_id = await a_project(ws)
        task_id = await a_task(project_id)

        listed = await c.get("/v1/workspaces", headers=people["B"].headers)
        mine = {w["id"]: w for w in listed.json()}
        assert mine[str(ws)]["my_role"] == "member"
        assert mine[str(ws)]["owner_names"] == ["An Chủ"]

        for url in (
            f"/v1/workspaces/{ws}/projects",
            f"/v1/projects/{project_id}",
            f"/v1/tasks/{task_id}",
            f"/v1/projects/{project_id}/tasks",
            f"/v1/workspaces/{ws}/mariuses",
        ):
            assert (await c.get(url, headers=people["B"].headers)).status_code == 200, url
            assert (await c.get(url, headers=people["C"].headers)).status_code == 404, url

        # The inbox is the person's own, filtered by project: nothing leaks either way, the
        # outsider simply has no letters there.
        inbox = f"/v1/inbox?project_id={project_id}"
        assert (await c.get(inbox, headers=people["B"].headers)).status_code == 200
        assert (await c.get(inbox, headers=people["C"].headers)).json() == []


async def test_the_members_list_is_for_members_only():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        r = await c.get(f"/v1/workspaces/{ws}/members", headers=people["B"].headers)
        assert r.status_code == 200, r.text
        roles = {m["email"]: m["role"] for m in r.json()}
        assert roles == {
            people["A"].person.email: "owner",
            people["K"].person.email: "coordinator",
            people["B"].person.email: "member",
        }
        outsider = await c.get(f"/v1/workspaces/{ws}/members", headers=people["C"].headers)
        assert outsider.status_code == 404
        assert outsider.json()["code"] == "workspace_not_found"


async def test_renaming_needs_a_coordinator_and_deleting_needs_an_owner():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        # A needs a second workspace, or deleting this one is refused as the last.
        await c.post("/v1/workspaces", headers=people["A"].headers, json={"name": "Spare"})

        r = await c.patch(f"/v1/workspaces/{ws}", headers=people["B"].headers, json={"name": "x"})
        assert r.status_code == 403
        assert r.json()["code"] == "role_required"
        assert r.json()["params"] == {"at_least": "coordinator"}

        r = await c.patch(f"/v1/workspaces/{ws}", headers=people["K"].headers, json={"name": "y"})
        assert r.status_code == 200 and r.json()["my_role"] == "coordinator"

        r = await c.delete(f"/v1/workspaces/{ws}", headers=people["K"].headers)
        assert r.status_code == 403 and r.json()["params"] == {"at_least": "owner"}

        r = await c.delete(f"/v1/workspaces/{ws}", headers=people["C"].headers)
        assert r.status_code == 404

        r = await c.delete(f"/v1/workspaces/{ws}", headers=people["A"].headers)
        assert r.status_code == 204
        listed = await c.get("/v1/workspaces", headers=people["B"].headers)
        assert str(ws) not in {w["id"] for w in listed.json()}


async def test_nobody_deletes_the_last_workspace_they_belong_to():
    async with _client() as c:
        people = await team(c)
        a = people["A"]
        r = await c.delete(f"/v1/workspaces/{a.personal_workspace_id}", headers=a.headers)
        assert r.status_code == 400 and r.json()["code"] == "last_workspace"
