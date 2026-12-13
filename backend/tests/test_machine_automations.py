"""A machine's owner sees which automations run on it (spec 006 T054, FR-011, R13)."""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.infrastructure.daemon.models import WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation
from tests.support.people import team


async def _machine_of(place_id: str) -> UUID:
    async with get_sessionmaker()() as s:
        place = await s.get(WorkplaceModel, UUID(place_id))
        assert place is not None
        return place.machine_id


async def test_the_owner_of_a_machine_sees_who_put_an_automation_on_it():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        # A, an owner, puts an automation of A's on B's machine; B makes one there too.
        hers = await a_basic_automation(c, p["A"].headers, ws, mb, name="Báo cáo của An")
        mine = await a_basic_automation(c, p["B"].headers, ws, mb, name="Bản tin của Bình")
        machine = await _machine_of(mb)

        r = await c.get(f"/v1/machines/{machine}/automations", headers=p["B"].headers)
        assert r.status_code == 200, r.text
        rows = {row["automation_id"]: row for row in r.json()}
        assert set(rows) == {hers["id"], mine["id"]}
        assert rows[hers["id"]]["name"] == "Báo cáo của An"
        assert rows[hers["id"]]["created_by_name"] == "An Chủ"
        # Name and creator only: nothing of the prompt rides along.
        assert set(rows[hers["id"]]) == {"automation_id", "name", "created_by_name", "workspace_id"}

        # Not B's machine for anybody else: the same answer as no such machine.
        for other in ("A", "K", "C"):
            r = await c.get(f"/v1/machines/{machine}/automations", headers=p[other].headers)
            assert r.status_code == 404, other
