"""Đặt agent lên máy của người khác khi máy phục vụ nhiều workspace (đặc tả 004 FR-006c, T008).

Phép kiểm chủ máy có từ đặc tả 005 (FR-025) và xét theo **workspace của chỗ làm**, nên nó phải
đúng sẵn khi một máy phục vụ nhiều workspace. Bài này giữ điều ấy:

- máy của B (Thành viên của workspace A) phục vụ workspace A và workspace riêng của B;
- Chủ workspace A đặt được agent lên chỗ làm của máy ấy **ở A**;
- một Thành viên khác của A (K) nhận *chỗ đặt không dùng được*, không lộ tên B;
- Chủ workspace A **không** đặt được lên chỗ làm của cùng máy **ở workspace riêng của B**: đọc
  y như chỗ làm không tồn tại (404 `placement_not_found` qua cửa của A, 404 ở cửa của B).
"""

from __future__ import annotations

from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.daemon.models import MachineWorkspaceModel, WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _b_machine_in_two_workspaces(p: dict[str, Session]) -> tuple[str, str]:
    """Máy của B: một chỗ làm ở workspace A, một chỗ làm ở workspace riêng của B."""
    in_a = await ready_workplace(
        p["A"].personal_workspace_id, machine_name="may-cua-binh", owner_user_id=p["B"].user_id
    )
    in_b = uuid4()
    now = utcnow()
    async with get_sessionmaker()() as session:
        machine_id = (await session.get(WorkplaceModel, UUID(in_a))).machine_id
        session.add(
            MachineWorkspaceModel(
                machine_id=machine_id, workspace_id=p["B"].personal_workspace_id, created_at=now
            )
        )
        session.add(
            WorkplaceModel(
                id=in_b,
                workspace_id=p["B"].personal_workspace_id,
                machine_id=machine_id,
                cli_kind="claude_code",
                ready=True,
                created_at=now,
            )
        )
        await session.commit()
    return in_a, str(in_b)


async def _make(c: AsyncClient, ws: UUID, who: Session, workplace: str, name: str):  # noqa: ANN202
    return await c.post(
        f"/v1/workspaces/{ws}/mariuses",
        headers=who.headers,
        json={"name": name, "instructions": "", "workplace_id": workplace},
    )


async def test_an_owner_places_on_a_members_machine_only_in_their_own_workspace() -> None:
    async with _client() as c:
        p = await team(c)
        in_a, in_b = await _b_machine_in_two_workspaces(p)
        ws_a, ws_b = p["A"].personal_workspace_id, p["B"].personal_workspace_id

        by_owner = await _make(c, ws_a, p["A"], in_a, "CuaChu")
        by_k = await _make(c, ws_a, p["K"], in_a, "CuaKhoa")
        # A names the workplace of the same machine in B's own workspace, through A's door …
        through_a = await _make(c, ws_a, p["A"], in_b, "LenNhaB")
        # … and through B's workspace, where A is nobody.
        into_b = await _make(c, ws_b, p["A"], in_b, "VaoNhaB")
        # The machine's owner places it at home, as always.
        by_b = await _make(c, ws_b, p["B"], in_b, "NhaBinh")

    assert by_owner.status_code == 201, by_owner.text
    assert by_k.status_code == 400 and by_k.json()["code"] == "placement_not_ready", by_k.text
    assert "Bình" not in by_k.text and str(p["B"].user_id) not in by_k.text
    # A workplace of another workspace reads, through A's door, as one that does not exist.
    assert through_a.status_code == 404, through_a.text
    assert through_a.json()["code"] == "placement_not_found"
    assert into_b.status_code == 404, into_b.text
    assert by_b.status_code == 201, by_b.text
