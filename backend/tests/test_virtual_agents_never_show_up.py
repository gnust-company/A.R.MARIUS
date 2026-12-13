"""Agent ảo của automation không bao giờ lộ ra (đặc tả 006 T008, R1, FR-010).

Agent ảo là một dòng `mariuses` thật, nên mọi chỗ đang liệt kê hay nhận agent đều *có thể* vô
tình gặp nó. Bài này không gõ tay danh sách cửa: nó đọc mọi cửa từ `app.openapi()`, như hai bài
quét của đặc tả 005, nên cửa thêm sau cũng bị canh.

Ba phép đo, bằng phiên của **chính người tạo** automation (người duy nhất có lý do để thấy nó):

1. mọi cửa `GET` trả về được: không câu trả lời nào nhắc tới id của agent ảo;
2. mọi cửa có `{marius_id}` trong đường dẫn, gọi với id của agent ảo: không cửa nào nhận;
3. mọi cửa có trường `*marius_id` trong thân (xếp ghế, giao việc…), gửi id của agent ảo:
   không cửa nào nhận.

Thêm vào đó, ba vòng nền (liveness, điều phối, canh việc kẹt) chạy một lượt mà không đụng tới
dòng của agent ảo.
"""

from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.database.models import MariusModel
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation
from tests.support.work import a_project, a_task
from tests.test_workspace_scope_sweep import _HTTP_METHODS, _resolve, _sample

_PARAM = re.compile(r"\{(\w+)\}")
# Not doors a person uses with a session: an agent's own run token, a machine's token, or a
# secret in the URL. They have their own guards.
_OUT_OF_SCOPE = ("/agent", "/daemon", "/v1/invitations/by-token", "/v1/machines/link")
_AGENT_FIELD = re.compile(r"(^|_)marius_id$")


def _client() -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


async def _register(c: AsyncClient, email: str) -> tuple[dict[str, str], str]:
    r = await c.post(
        "/auth/register",
        json={"email": email, "full_name": "Người tạo", "password": "password1234"},
    )
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['tokens']['access_token']}"}
    return h, (await c.get("/v1/workspaces", headers=h)).json()[0]["id"]


async def _world(c: AsyncClient) -> tuple[dict[str, str], dict[str, str], str, dict[str, Any]]:
    """A workspace with one real agent, a project, a task, a skill and one Basic automation."""
    h, ws = await _register(c, "virtual-guard@armarius.dev")
    place = await ready_workplace(ws)
    real = await c.post(
        f"/v1/workspaces/{ws}/mariuses",
        headers=h,
        json={"name": "Thật", "skills": [], "skill_ids": [], "workplace_id": place},
    )
    assert real.status_code == 201, real.text
    automation = await a_basic_automation(c, h, ws, place)
    async with SqlAlchemyUnitOfWork() as uow:
        (virtual,) = await uow.mariuses.for_automation(UUID(automation["id"]))
    project_id = await a_project(ws)
    task_id = await a_task(project_id, assigned_to=real.json()["id"])
    machines = (await c.get(f"/v1/workspaces/{ws}/machines", headers=h)).json()
    seeds = {
        "workspace_id": ws,
        "project_id": str(project_id),
        "task_id": str(task_id),
        "automation_id": automation["id"],
        "machine_id": machines[0]["id"],
        "user_id": (await c.get("/auth/me", headers=h)).json()["id"],
    }
    return h, seeds, str(virtual.id), {"real": real.json()["id"]}


def _routes(spec: dict) -> list[tuple[str, str, dict]]:
    found = []
    for path, item in spec["paths"].items():
        if path.startswith(_OUT_OF_SCOPE):
            continue
        for method, operation in item.items():
            if method.lower() in _HTTP_METHODS:
                found.append((path, method.lower(), operation))
    return found


def _fill(path: str, seeds: dict[str, str]) -> str | None:
    url = path
    for name in _PARAM.findall(path):
        if name not in seeds:
            return None
        url = url.replace("{" + name + "}", seeds[name])
    return url


def _body_schema(operation: dict, spec: dict) -> dict | None:
    content = operation.get("requestBody", {}).get("content", {})
    schema = content.get("application/json", {}).get("schema")
    return _resolve(schema, spec) if schema else None


async def test_no_list_anywhere_names_the_virtual_agent():
    async with _client() as c:
        h, seeds, virtual, extra = await _world(c)
        spec = app.openapi()
        looked: list[str] = []
        leaks: list[str] = []
        for path, method, _op in _routes(spec):
            if method != "get":
                continue
            url = _fill(path, seeds | {"marius_id": extra["real"]})
            if url is None:
                continue
            r = await c.get(f"{url}?live=0", headers=h)
            looked.append(path)
            if r.status_code == 200 and virtual in r.text:
                leaks.append(f"  GET {path}")
        assert len(looked) >= 40, f"only {len(looked)} GET doors reached — the sweep is cut short"
        assert not leaks, "the virtual agent shows up in:\n" + "\n".join(leaks)


async def test_no_door_naming_an_agent_in_its_path_takes_the_virtual_one():
    async with _client() as c:
        h, seeds, virtual, _extra = await _world(c)
        spec = app.openapi()
        taken: list[str] = []
        reached = 0
        for path, method, operation in _routes(spec):
            if "{marius_id}" not in path:
                continue
            url = _fill(path, seeds | {"marius_id": virtual})
            if url is None:
                continue
            schema = _body_schema(operation, spec)
            body = _sample(schema, spec) if schema else None
            r = await c.request(method.upper(), f"{url}?live=0", headers=h, json=body)
            reached += 1
            if r.status_code < 400:
                taken.append(f"  {method.upper()} {path} → {r.status_code}")
        assert reached >= 8, f"only {reached} agent doors reached"
        assert not taken, "a door took the virtual agent:\n" + "\n".join(taken)


async def test_no_door_taking_an_agent_in_its_body_takes_the_virtual_one():
    async with _client() as c:
        h, seeds, virtual, _extra = await _world(c)
        spec = app.openapi()
        taken: list[str] = []
        reached: list[str] = []
        for path, method, operation in _routes(spec):
            schema = _body_schema(operation, spec)
            if not schema:
                continue
            fields = [f for f in schema.get("properties", {}) if _AGENT_FIELD.search(f)]
            if not fields:
                continue
            url = _fill(path, seeds)
            if url is None:
                continue
            body = _sample(schema, spec)
            for field in fields:
                body[field] = virtual
            r = await c.request(method.upper(), url, headers=h, json=body)
            reached.append(f"{method.upper()} {path}")
            if r.status_code < 400:
                taken.append(f"  {method.upper()} {path} → {r.status_code}: {r.text[:120]}")
        assert reached, "no door takes an agent in its body — the sweep found nothing to check"
        assert not taken, "a door took the virtual agent:\n" + "\n".join(taken)


async def test_the_background_loops_leave_the_virtual_agent_alone():
    async with _client() as c:
        _h, _seeds, virtual, _extra = await _world(c)
    vid = UUID(virtual)

    async def row() -> tuple:
        async with SqlAlchemyUnitOfWork() as uow:
            session = uow._session  # noqa: SLF001 - the tests' own back door
            assert session is not None
            m = await session.get(MariusModel, vid)
            assert m is not None
            return (m.liveness, m.last_seen_at, m.probe_attempts, m.next_probe_at, m.updated_at)

    before = await row()
    container = app.state.container
    await container.liveness_watchdog.tick_all()
    await container.orchestrator.sweep_all()
    await container.stall_watchdog.sweep()
    await container.stall_watchdog.rebuild_drives()
    assert await row() == before
