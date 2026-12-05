"""Bốn người thử của đặc tả 005 (T001): ai đăng ký cũng chỉ thấy workspace của riêng mình."""

from __future__ import annotations

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.people import everyone


async def test_four_strangers_each_see_only_their_own_workspace():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        people = await everyone(c)
        for session in people.values():
            r = await c.get("/v1/workspaces", headers=session.headers)
            assert r.status_code == 200, r.text
            seen = [w["id"] for w in r.json()]
            assert seen == [str(session.personal_workspace_id)]
            assert r.json()[0]["my_role"] == "owner"
