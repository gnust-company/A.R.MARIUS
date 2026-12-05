"""Người đã mất workspace không còn nghe luồng sự kiện của nó (đặc tả 005 T009, FR-015, R9).

Luồng chỉ kiểm thành viên lúc mở. Không có tin `membership.revoked` thì người bị gỡ vẫn nghe
được tới khi tự tải lại trang.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

from armarius.infrastructure.events.topic_bus import TopicEventBus
from armarius.infrastructure.events.workspace_trace import (
    EVENT_MEMBERSHIP_REVOKED,
    announce_membership_revoked,
)
from armarius.presentation.api.events import _stream


class _Request:
    query_params: dict[str, str] = {}
    headers: dict[str, str] = {}

    async def is_disconnected(self) -> bool:
        return False


class _Container:
    def __init__(self, bus: TopicEventBus) -> None:
        self.control_bus = bus


async def _open(bus: TopicEventBus, user: UUID, workspace: UUID):  # noqa: ANN202
    response = await _stream(
        _Container(bus), _Request(), f"ws:{workspace}", member=(user, workspace)
    )
    return response.body_iterator


async def test_the_stream_closes_within_a_second_of_the_revocation():
    bus, user, ws = TopicEventBus(), uuid4(), uuid4()
    stream = await _open(bus, user, ws)
    pending = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.05)
    await announce_membership_revoked(bus, ws, [user])
    try:
        await asyncio.wait_for(pending, timeout=2.0)
        closed = False
    except StopAsyncIteration:
        closed = True
    assert closed, "the stream kept serving after the person lost the workspace"


async def test_losing_another_workspace_does_not_close_this_one():
    bus, user, ws = TopicEventBus(), uuid4(), uuid4()
    stream = await _open(bus, user, ws)
    pending = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.05)
    await announce_membership_revoked(bus, uuid4(), [user])
    await bus.publish(f"ws:{ws}", "task.updated", {"x": 1})
    frame = await asyncio.wait_for(pending, timeout=2.5)
    assert frame["event"] == "task.updated"
    await stream.aclose()


async def test_the_revocation_travels_on_the_persons_own_channel():
    bus, user, ws = TopicEventBus(), uuid4(), uuid4()
    queue, stop = bus.register(f"patron:{user}")
    await announce_membership_revoked(bus, ws, [user])
    event = queue.get_nowait()
    stop()
    assert event.type == EVENT_MEMBERSHIP_REVOKED
    assert event.data == {"workspace_id": str(ws)}
