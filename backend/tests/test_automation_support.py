"""Bài mẫu cho dụng cụ kiểm automation (đặc tả 006 T003).

Dựng một automation Basic qua cửa thật, rồi cho adapter giả theo kịch bản chạy một lượt cho
agent ảo của nó và nói đúng hai tin. Các bài của US1 dựng trên chính ba thứ này: automation, agent
ảo, adapter giả. Thêm đồng hồ đặt được và payload GitHub mẫu.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.ports.adapter import ExecContext
from armarius.domain.entities.run import RunStatus
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import (
    SAID,
    ScriptedAdapter,
    SettableClock,
    a_basic_automation,
    github_payload,
)
from tests.support.people import team


async def test_a_basic_automation_and_a_runtime_that_says_two_things():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made = await a_basic_automation(c, p["B"].headers, ws, mb)

    async with SqlAlchemyUnitOfWork() as uow:
        (agent,) = await uow.mariuses.for_automation(UUID(made["id"]))

    heard: list[tuple[str, dict]] = []

    async def on_event(kind: str, payload: dict) -> None:
        heard.append((kind, payload))

    adapter = ScriptedAdapter.saying("Đang đọc tin…", "Bản tin hôm nay: …")
    result = await adapter.execute(
        ExecContext(prompt=made["prompt"], adapter_config={}, marius_id=agent.id, on_event=on_event)
    )
    assert result.status is RunStatus.COMPLETED
    assert heard == [(SAID, {"text": "Đang đọc tin…"}), (SAID, {"text": "Bản tin hôm nay: …"})]
    assert adapter.seen[0].marius_id == agent.id

    # With the script spent, the next turn ends having said nothing — the silent ending.
    silent: list = []

    async def keep(kind: str, payload: dict) -> None:
        silent.append(kind)

    again = await adapter.execute(ExecContext(prompt="x", adapter_config={}, on_event=keep))
    assert again.status is RunStatus.COMPLETED and silent == []


async def test_a_failing_script_fails_after_what_it_said():
    adapter = ScriptedAdapter.failing("Bắt đầu…")
    heard: list[str] = []

    async def on_event(kind: str, payload: dict) -> None:
        heard.append(payload["text"])

    result = await adapter.execute(ExecContext(prompt="x", adapter_config={}, on_event=on_event))
    assert result.status is RunStatus.FAILED and heard == ["Bắt đầu…"]


def test_the_clock_moves_only_when_told():
    start = datetime(2026, 12, 14, 0, 59, tzinfo=UTC)
    clock = SettableClock(start)
    assert clock() == start
    assert clock.advance(minutes=2) == datetime(2026, 12, 14, 1, 1, tzinfo=UTC)
    clock.set(start)
    assert clock() == start


def test_the_github_samples_read_as_github_sends_them():
    opened = github_payload("pull_request_opened")
    assert opened["action"] == "opened" and opened["pull_request"]["number"] == 42
    assert github_payload("pull_request_closed")["action"] == "closed"
    assert github_payload("push")["ref"] == "refs/heads/main"
