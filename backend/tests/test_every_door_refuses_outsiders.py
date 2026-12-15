"""Mọi cửa cho người đều từ chối người ngoài workspace (đặc tả 005 SC-002, T007, Hiến pháp I).

`test_workspace_scope_sweep.py` đã quét mọi cửa có `{workspace_id}` trong đường dẫn. Còn lại
khoảng bảy mươi cửa đi vào workspace **gián tiếp** — qua dự án, đầu việc, lượt chạy, phiên
dựng dự án — và trước đặc tả 005 mỗi cửa ấy tự so chủ bằng tay. Đặc tả 005 thay chín phép so
ấy bằng một hàm `require_member`; bài này là chốt để không cửa nào lọt ra ngoài hàm ấy, kể cả
cửa thêm sau này: danh sách cửa đọc từ chính tài liệu giao diện (`app.openapi()`), không gõ
tay.

Cũng như bài quét cũ, id là **id thật** của workspace A: nhắm vào id ngẫu nhiên thì 404 đến từ
*không có dòng ấy* dù có hàm kiểm hay không, một lần qua chẳng chứng minh được gì.

Ba nhóm cửa **cố ý nằm ngoài** bài này, mỗi nhóm có chốt riêng:

- `/agent/*` và `/daemon/*`: không dùng phiên người, có `test_agent_ws_guard.py` và
  `test_daemon_tenant_isolation.py`;
- cửa đánh địa chỉ bằng **bí mật** chứ không bằng id của workspace: lời mời theo token, mã nối
  máy. Người cầm bí mật được phép biết là có nó; luật của các cửa ấy nằm ở bài kiểm của chúng;
- Hộp thư theo `item_id`: thư thuộc về người nhận chứ không thuộc workspace, người không nằm
  trong nhóm nhận đã nhận 404 từ trước đặc tả 005.
"""

from __future__ import annotations

import re
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.domain.entities.run import RunStatus
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import OnboardingSessionModel, RunModel
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, a_webhook_automation, take
from tests.support.work import a_project, a_task
from tests.test_workspace_scope_sweep import (
    _HTTP_METHODS,
    _bootstrap,  # noqa: F401 - the fixture, re-used so both sweeps start the same way
    _call,
    _register,
    _seed,
)

_PARAM = re.compile(r"\{(\w+)\}")

# Path parameters addressed by a secret or by a recipient, not by a workspace (see above).
# `/v1/hooks`: an automation's webhook (spec 006, R10) — no person calls it, the token in the URL
# is the whole credential, and a wrong token is a 404 like any missing path.
_OUT_OF_SCOPE_PREFIXES = (
    "/agent",
    "/daemon",
    "/v1/invitations/by-token",
    "/v1/machines/link",
    "/v1/hooks",
    "/v1/flows",  # Workflow API key, covered by test_flow_run_api.py.
)
_RECIPIENT_ADDRESSED = re.compile(r"^/v1/inbox/\{item_id\}")


def _indirect_routes(spec: dict) -> list[tuple[str, str, dict]]:
    """Every person-facing route that reaches a workspace through something other than its
    id: a project, a task, a run, a setup session."""
    found: list[tuple[str, str, dict]] = []
    for path, item in spec["paths"].items():
        if path.startswith(_OUT_OF_SCOPE_PREFIXES) or _RECIPIENT_ADDRESSED.match(path):
            continue
        params = _PARAM.findall(path)
        if not params or "workspace_id" in params:
            continue  # nothing to scope, or already swept by test_workspace_scope_sweep
        for method, operation in item.items():
            if method.lower() in _HTTP_METHODS:
                found.append((path, method.lower(), operation))
    # Deletes last: a door left open by mistake would remove the very row every later door is
    # aimed at, and those doors would then pass on *no such row* without being checked.
    return sorted(found, key=lambda r: r[1] == "delete")


async def _a_run(task_id) -> str:  # noqa: ANN001
    run_id = uuid4()
    async with get_sessionmaker()() as session:
        session.add(
            RunModel(
                id=run_id,
                task_id=task_id,
                adapter_type="echo",
                status=RunStatus.COMPLETED.value,
                created_at=utcnow(),
            )
        )
        await session.commit()
    return str(run_id)


async def _an_onboarding_session(ws_id: str) -> str:
    """Written straight in: opening one through the door needs the host agent online."""
    session_id = uuid4()
    async with get_sessionmaker()() as session:
        session.add(
            OnboardingSessionModel(
                id=session_id,
                workspace_id=UUID(ws_id),
                status="open",
                transcript=[],
                collected={},
                created_at=utcnow(),
            )
        )
        await session.commit()
    return str(session_id)


def _client() -> AsyncClient:
    # A door that lets an outsider through may then crash on what it was sent; that has to
    # show up as one more open door in the list, not end the sweep with a traceback.
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


def _fill(path: str, seeds: dict[str, str]) -> str:
    url = path
    for name, value in seeds.items():
        url = url.replace("{" + name + "}", value)
    return f"{url}?live=0"


async def test_no_door_reached_through_a_project_task_or_run_answers_an_outsider():
    async with _client() as c:
        ha, ws_a = await _register(c, "door-a@armarius.dev")
        seeds = await _seed(c, ha, ws_a)
        project_id = await a_project(ws_a)
        task_id = await a_task(project_id, assigned_to=seeds["marius_id"])
        seeds |= {
            "project_id": str(project_id),
            "task_id": str(task_id),
            "blocks_task_id": str(await a_task(project_id)),
            "run_id": await _a_run(task_id),
            "artifact_id": str(uuid4()),  # no artifact needed: the task gate comes first
            "seq": "1",
        }
        seeds["session_id"] = await _an_onboarding_session(ws_a)
        # A real automation of A's (spec 006), so its doors are aimed at a row that exists.
        place = await ready_workplace(ws_a)
        automation = await a_basic_automation(c, ha, ws_a, place)
        seeds["automation_id"] = automation["id"]
        # And a run of it holding a real file, so the run's doors reach the membership check.
        automation_run = await app.state.container.automation_runner.enqueue(
            UUID(automation["id"]), Trigger(source=RunSource.MANUAL)
        )
        [granted] = await take(place)
        published = await app.state.container.automation_files.publish(
            granted.run_id, name="seed.txt", data=b"seed"
        )
        seeds["automation_run_id"] = str(automation_run.id)
        seeds["file_id"] = str(published.file.id)
        # A webhook automation with one real delivery, so the delivery doors and the secret
        # doors are aimed at rows that exist.
        _hooked, path = await a_webhook_automation(c, ha, ws_a, place)
        landed = (await c.post(path, json={"seed": True})).json()
        seeds["delivery_id"] = landed["delivery_id"]
        seeds["kind"] = "webhook"
        hc, _ = await _register(c, "door-c@armarius.dev")

        spec = app.openapi()
        routes = _indirect_routes(spec)
        assert len(routes) >= 50, (
            f"only {len(routes)} indirect routes found — the interface document looks "
            "truncated, and a sweep over a truncated list is the bug this test exists for"
        )

        swept: list[str] = []
        open_doors: list[str] = []
        for path, method, operation in routes:
            url = _fill(path, seeds)
            if "{" in url:
                pytest.fail(
                    f"{method.upper()} {path} names a path parameter this sweep has no real "
                    "row for. Seed one: an unseeded id would pass on a not-found that never "
                    "reached the membership check."
                )
            r = await _call(c, method, url, hc, operation, spec)
            swept.append(f"{method.upper()} {path}")
            if r.status_code not in (401, 404):
                open_doors.append(f"  {method.upper()} {path} → {r.status_code}: {r.text[:160]}")

        # The list of doors swept is part of the evidence a PR carries (spec 005 T007).
        print(f"\n{len(swept)} cửa đã quét bằng phiên của người ngoài:\n  " + "\n  ".join(swept))
        assert not open_doors, (
            f"{len(open_doors)} of {len(routes)} doors did not turn an outsider away with "
            "401 or 404:\n" + "\n".join(open_doors)
        )


async def test_a_member_who_is_not_the_creator_reaches_the_same_doors():
    """The other half: the check must let a member through, not only keep strangers out —
    otherwise replacing *are you the owner* with *are you a member* changed nothing."""
    from armarius.domain.entities.membership import Membership, WorkspaceRole
    from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

    async with _client() as c:
        ha, ws_a = await _register(c, "door-owner@armarius.dev")
        project_id = await a_project(ws_a)
        task_id = await a_task(project_id)
        hb, _ = await _register(c, "door-member@armarius.dev")
        me = await c.get("/auth/me", headers=hb)
        assert me.status_code == 200, me.text
        async with SqlAlchemyUnitOfWork() as uow:
            await uow.memberships.add(
                Membership(
                    workspace_id=UUID(ws_a),
                    user_id=UUID(me.json()["id"]),
                    role=WorkspaceRole.MEMBER,
                    joined_at=utcnow(),
                )
            )
            await uow.commit()

        for url in (
            f"/v1/projects/{project_id}",
            f"/v1/projects/{project_id}/tasks",
            f"/v1/tasks/{task_id}",
            f"/v1/tasks/{task_id}/comments",
            f"/v1/projects/{project_id}/events?live=0",
            f"/v1/workspaces/{ws_a}/projects",
            f"/v1/workspaces/{ws_a}/events?live=0",
        ):
            r = await c.get(url, headers=hb)
            assert r.status_code == 200, f"GET {url} → {r.status_code}: {r.text[:200]}"
