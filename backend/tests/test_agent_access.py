"""Agent có chủ, chủ quyết ai được dùng (đặc tả 005 FR-020 → FR-023, R6; T031, T032, T033).

A là owner, K là coordinator, B là member, C ở ngoài. Agent X là của B. Bài kiểm ba thứ:

- luật `can_run` theo đúng R6: chủ, hoặc *cả workspace* và là thành viên, hoặc *vài người* và
  có tên trong danh sách; agent tạm ngừng thì không ai chạy được; vai không mở thêm gì, kể cả
  owner;
- agent mới là của người tạo và *chỉ mình tôi*; Livia của workspace mới mở cho cả workspace;
- cửa đổi mức truy cập chỉ cho chủ agent, danh sách agent trả `can_run` của người hỏi, và đọc
  quyền cho cả trang bằng một số câu SQL không tăng theo số agent.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event

from armarius.application.use_cases.access import can_run
from armarius.domain.entities.marius import AgentAccess, Marius, may_run
from armarius.infrastructure.database.engine import get_engine
from armarius.infrastructure.events.topic_bus import TopicEventBus
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import invite_agent
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _ws(p: dict[str, Session]) -> UUID:
    return p["A"].personal_workspace_id


async def _agent_of(c: AsyncClient, p: dict[str, Session], key: str, name: str) -> str:
    made = await invite_agent(c, str(_ws(p)), p[key].headers, name=name)
    return made["id"]


async def _set(agent_id: str, **fields: object) -> None:
    async with SqlAlchemyUnitOfWork() as uow:
        agent = await uow.mariuses.get(UUID(agent_id))
        assert agent is not None
        for k, v in fields.items():
            setattr(agent, k, v)
        await uow.mariuses.update(agent)
        await uow.commit()


# ── the rule itself ──────────────────────────────────────────────────────────────────────


def test_the_rule_without_a_database():
    owner, other = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
    agent = Marius(name="X", owner_user_id=owner)
    assert may_run(agent, owner, is_member=True, granted=set())
    assert not may_run(agent, other, is_member=True, granted=set())
    agent.access = AgentAccess.WORKSPACE
    assert may_run(agent, other, is_member=True, granted=set())
    assert not may_run(agent, other, is_member=False, granted=set())
    agent.access = AgentAccess.SELECTED
    assert not may_run(agent, other, is_member=True, granted=set())
    assert may_run(agent, other, is_member=True, granted={other})
    agent.suspended_at = utcnow()
    assert not may_run(agent, owner, is_member=True, granted=set())


@pytest.mark.parametrize(
    ("access", "expected"),
    [
        # who may run B's agent:            A      K      B      C
        (AgentAccess.PRIVATE, {"A": False, "K": False, "B": True, "C": False}),
        (AgentAccess.WORKSPACE, {"A": True, "K": True, "B": True, "C": False}),
        (AgentAccess.SELECTED, {"A": False, "K": True, "B": True, "C": False}),
    ],
)
async def test_who_runs_bs_agent(access: AgentAccess, expected: dict[str, bool]):
    async with _client() as c:
        p = await team(c)
        agent_id = await _agent_of(c, p, "B", "Xa")
    await _set(agent_id, access=access)
    async with SqlAlchemyUnitOfWork() as uow:
        await uow.marius_grants.replace(UUID(agent_id), [str(p["K"].user_id)])
        await uow.commit()
        agent = await uow.mariuses.get(UUID(agent_id))
        assert agent is not None
        got = {k: await can_run(uow, p[k].user_id, agent) for k in "AKBC"}
    assert got == expected


async def test_a_suspended_agent_runs_for_nobody_not_even_its_owner():
    async with _client() as c:
        p = await team(c)
        agent_id = await _agent_of(c, p, "B", "Xs")
    await _set(agent_id, access=AgentAccess.WORKSPACE, suspended_at=utcnow())
    async with SqlAlchemyUnitOfWork() as uow:
        agent = await uow.mariuses.get(UUID(agent_id))
        assert agent is not None
        assert [await can_run(uow, p[k].user_id, agent) for k in "AKB"] == [False] * 3


# ── made by a person: theirs, and private (T032) ─────────────────────────────────────────


async def test_a_new_agent_belongs_to_its_maker_and_is_private():
    async with _client() as c:
        p = await team(c)
        made = await invite_agent(c, str(_ws(p)), p["B"].headers, name="Xn")
    assert made["owner_user_id"] == str(p["B"].user_id)
    assert made["access"] == "private"
    assert made["can_run"] is True


async def test_the_workspace_host_is_open_to_the_whole_workspace():
    async with _client() as c:
        p = await team(c)
        workspaces = await c.get("/v1/workspaces", headers=p["K"].headers)
        host_id = next(w["workspace_agent_id"] for w in workspaces.json() if w["id"] == str(_ws(p)))
        listed = await c.get(f"/v1/workspaces/{_ws(p)}/mariuses", headers=p["K"].headers)
    host = next(a for a in listed.json() if a["id"] == host_id)
    assert host["access"] == "workspace"
    assert host["can_run"] is True


# ── the doors (T033) ─────────────────────────────────────────────────────────────────────


async def test_the_list_says_what_each_person_may_run():
    async with _client() as c:
        p = await team(c)
        agent_id = await _agent_of(c, p, "B", "Xl")
        as_a = await c.get(f"/v1/workspaces/{_ws(p)}/mariuses", headers=p["A"].headers)
        as_b = await c.get(f"/v1/workspaces/{_ws(p)}/mariuses", headers=p["B"].headers)
    row_a = next(a for a in as_a.json() if a["id"] == agent_id)
    row_b = next(a for a in as_b.json() if a["id"] == agent_id)
    # The owner of the workspace still sees it — the directory lists everything (FR-022).
    assert (row_a["can_run"], row_b["can_run"]) == (False, True)
    assert row_a["owner_user_id"] == str(p["B"].user_id)
    assert row_a["suspended"] is False


async def test_only_the_agents_owner_changes_who_may_use_it():
    async with _client() as c:
        p = await team(c)
        agent_id = await _agent_of(c, p, "B", "Xo")
        url = f"/v1/workspaces/{_ws(p)}/mariuses/{agent_id}/access"
        by_owner_of_workspace = await c.patch(
            url, headers=p["A"].headers, json={"access": "workspace"}
        )
        by_coordinator = await c.patch(url, headers=p["K"].headers, json={"access": "workspace"})
        by_outsider = await c.patch(url, headers=p["C"].headers, json={"access": "workspace"})
        by_its_owner = await c.patch(
            url,
            headers=p["B"].headers,
            json={"access": "selected", "user_ids": [str(p["K"].user_id)]},
        )
        to_a_stranger = await c.patch(
            url,
            headers=p["B"].headers,
            json={"access": "selected", "user_ids": [str(p["C"].user_id)]},
        )
        as_k = await c.get(f"/v1/workspaces/{_ws(p)}/mariuses", headers=p["K"].headers)

    assert by_owner_of_workspace.status_code == 403
    assert by_owner_of_workspace.json()["code"] == "agent_owner_only"
    assert by_coordinator.status_code == 403
    assert by_outsider.status_code == 404
    assert by_its_owner.status_code == 200, by_its_owner.text
    assert by_its_owner.json()["access"] == "selected"
    assert by_its_owner.json()["granted_user_ids"] == [str(p["K"].user_id)]
    assert to_a_stranger.status_code == 400
    assert next(a for a in as_k.json() if a["id"] == agent_id)["can_run"] is True


async def test_changing_access_tells_the_workspace_once():
    async with _client() as c:
        p = await team(c)
        agent_id = await _agent_of(c, p, "B", "Xe")
        bus: TopicEventBus = app.state.container.control_bus
        before = len(bus.backlog(f"ws:{_ws(p)}"))
        r = await c.patch(
            f"/v1/workspaces/{_ws(p)}/mariuses/{agent_id}/access",
            headers=p["B"].headers,
            json={"access": "workspace"},
        )
        assert r.status_code == 200, r.text
        events = [
            e for e in bus.backlog(f"ws:{_ws(p)}")[before:] if e.type == "marius.access_changed"
        ]
    assert len(events) == 1
    assert events[0].data == {"marius_id": agent_id}


async def test_editing_someone_elses_agent_is_for_owners():
    async with _client() as c:
        p = await team(c)
        b_agent = await _agent_of(c, p, "B", "Xb")
        url = f"/v1/workspaces/{_ws(p)}/mariuses/{b_agent}"
        by_k = await c.patch(url, headers=p["K"].headers, json={"description": "K đổi"})
        by_a = await c.patch(url, headers=p["A"].headers, json={"description": "A đổi"})
        by_b = await c.patch(url, headers=p["B"].headers, json={"description": "B đổi"})
    assert by_k.status_code == 403 and by_k.json()["code"] == "role_required"
    assert by_a.status_code == 200, by_a.text
    assert by_b.status_code == 200, by_b.text


async def test_listing_twenty_agents_reads_rights_in_as_many_queries_as_two():
    async with _client() as c:
        p = await team(c)
        for i in range(2):
            await _agent_of(c, p, "B", f"Hai{i}")
        two = await _count_queries(c, p)
        for i in range(18):
            await _agent_of(c, p, "B", f"Muoi{i}")
        twenty = await _count_queries(c, p)
    assert twenty == two, (two, twenty)


async def _count_queries(c: AsyncClient, p: dict[str, Session]) -> int:
    seen: list[str] = []

    def count(conn, cursor, statement, *args):  # noqa: ANN001, ANN202
        seen.append(statement)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        r = await c.get(f"/v1/workspaces/{_ws(p)}/mariuses", headers=p["A"].headers)
        assert r.status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", count)
    return len(seen)
