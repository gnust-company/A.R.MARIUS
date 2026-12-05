"""Lời mời vào workspace, qua đúng các cửa của contracts/server-api.md (đặc tả 005 T012, T013).

Nhận lời mời cần **cả** link lẫn tài khoản đúng email (FR-004, chốt 2026-12-05). Không có link
thì người đúng email chỉ biết là *có* lời mời, không biết của workspace nào.
"""

from __future__ import annotations

from datetime import timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import WorkspaceInvitationModel
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.people import B, C, Person, sign_up, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _token(link: str) -> str:
    return link.rsplit("/invite/", 1)[1]


async def _invite(c: AsyncClient, ws, headers, email: str, role: str = "member"):  # noqa: ANN001
    return await c.post(
        f"/v1/workspaces/{ws}/invitations", headers=headers, json={"email": email, "role": role}
    )


NEWCOMER = Person("N", "Ngọc Mới", "ngoc.newcomer@armarius.dev", "newcomer-pass-1234")


async def test_a_coordinator_invites_and_gets_a_link_once():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        r = await _invite(c, ws, people["K"].headers, "Ngoc.Newcomer@armarius.dev")
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["email"] == "ngoc.newcomer@armarius.dev"
        assert body["link"].startswith("http://test/invite/")

        listed = await c.get(f"/v1/workspaces/{ws}/invitations", headers=people["K"].headers)
        assert [i["email"] for i in listed.json()] == ["ngoc.newcomer@armarius.dev"]
        assert "link" not in listed.json()[0]


async def test_a_member_may_not_invite_and_an_outsider_does_not_learn_the_workspace_exists():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        r = await _invite(c, ws, people["B"].headers, NEWCOMER.email)
        assert r.status_code == 403 and r.json()["code"] == "role_required"
        r = await _invite(c, ws, people["C"].headers, NEWCOMER.email)
        assert r.status_code == 404 and r.json()["code"] == "workspace_not_found"


async def test_nobody_is_invited_as_an_owner():
    async with _client() as c:
        people = await team(c)
        r = await _invite(
            c, people["A"].personal_workspace_id, people["A"].headers, NEWCOMER.email, "owner"
        )
        assert r.status_code == 422


async def test_inviting_a_member_again_is_refused():
    async with _client() as c:
        people = await team(c)
        r = await _invite(c, people["A"].personal_workspace_id, people["A"].headers, B.email)
        assert r.status_code == 409 and r.json()["code"] == "already_member"


async def test_inviting_again_renews_the_one_invitation_and_kills_the_old_link():
    async with _client() as c:
        people = await team(c)
        ws, h = people["A"].personal_workspace_id, people["A"].headers
        first = _token((await _invite(c, ws, h, NEWCOMER.email)).json()["link"])
        second = _token((await _invite(c, ws, h, NEWCOMER.email, "coordinator")).json()["link"])
        listed = (await c.get(f"/v1/workspaces/{ws}/invitations", headers=h)).json()
        assert len(listed) == 1 and listed[0]["role"] == "coordinator"

        newcomer = await sign_up(c, NEWCOMER)
        old = await c.post(f"/v1/invitations/by-token/{first}/accept", headers=newcomer.headers)
        assert old.status_code == 410 and old.json()["code"] == "invitation_gone"
        ok = await c.post(f"/v1/invitations/by-token/{second}/accept", headers=newcomer.headers)
        assert ok.status_code == 200 and ok.json()["role"] == "coordinator"


async def test_the_invited_person_takes_it_up_with_the_link():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        token = _token((await _invite(c, ws, people["A"].headers, NEWCOMER.email)).json()["link"])
        newcomer = await sign_up(c, NEWCOMER)

        summary = await c.get("/v1/invitations", headers=newcomer.headers)
        assert summary.json()["pending_count"] == 1
        assert set(summary.json()) == {"pending_count", "earliest_expires_at"}

        preview = await c.get(f"/v1/invitations/by-token/{token}", headers=newcomer.headers)
        assert preview.status_code == 200, preview.text
        assert preview.json()["workspace_name"] == "Personal"
        assert preview.json()["invited_by_name"] == "An Chủ"

        r = await c.post(f"/v1/invitations/by-token/{token}/accept", headers=newcomer.headers)
        assert r.status_code == 200 and r.json() == {"workspace_id": str(ws), "role": "member"}

        listed = await c.get("/v1/workspaces", headers=newcomer.headers)
        assert {w["id"]: w["my_role"] for w in listed.json()}[str(ws)] == "member"
        assert (
            await c.get(f"/v1/workspaces/{ws}/projects", headers=newcomer.headers)
        ).status_code == 200
        assert (await c.get("/v1/invitations", headers=newcomer.headers)).json()[
            "pending_count"
        ] == 0

        again = await c.post(f"/v1/invitations/by-token/{token}/accept", headers=newcomer.headers)
        assert again.status_code == 410


async def test_the_right_address_without_the_link_learns_nothing_but_that_one_waits():
    """FR-004: email is not verified here, so an account at the address is not proof enough."""
    async with _client() as c:
        people = await team(c)
        await _invite(c, people["A"].personal_workspace_id, people["A"].headers, NEWCOMER.email)
        squatter = await sign_up(c, NEWCOMER)
        body = (await c.get("/v1/invitations", headers=squatter.headers)).json()
        assert body["pending_count"] == 1
        assert "Personal" not in str(body) and "An Chủ" not in str(body)
        # There is no door that takes an invitation up by its id.
        paths = {p for p in app.openapi()["paths"] if p.startswith("/v1/invitations")}
        assert paths == {
            "/v1/invitations",
            "/v1/invitations/by-token/{token}",
            "/v1/invitations/by-token/{token}/accept",
        }


async def test_the_link_in_the_wrong_hands_says_so_without_naming_the_address():
    async with _client() as c:
        people = await team(c)
        ws = people["A"].personal_workspace_id
        token = _token((await _invite(c, ws, people["A"].headers, NEWCOMER.email)).json()["link"])
        outsider = people["C"]
        for r in (
            await c.get(f"/v1/invitations/by-token/{token}", headers=outsider.headers),
            await c.post(f"/v1/invitations/by-token/{token}/accept", headers=outsider.headers),
        ):
            assert r.status_code == 403 and r.json()["code"] == "invitation_for_other_email"
            assert NEWCOMER.email not in r.text and "ngoc" not in r.text.lower()
        listed = await c.get("/v1/workspaces", headers=outsider.headers)
        assert str(ws) not in {w["id"] for w in listed.json()}


async def test_a_withdrawn_or_lapsed_link_leads_nowhere():
    async with _client() as c:
        people = await team(c)
        ws, h = people["A"].personal_workspace_id, people["A"].headers
        newcomer = await sign_up(c, NEWCOMER)

        withdrawn = (await _invite(c, ws, h, NEWCOMER.email)).json()
        r = await c.delete(f"/v1/workspaces/{ws}/invitations/{withdrawn['id']}", headers=h)
        assert r.status_code == 204
        r = await c.get(
            f"/v1/invitations/by-token/{_token(withdrawn['link'])}", headers=newcomer.headers
        )
        assert r.status_code == 410 and r.json()["code"] == "invitation_gone"

        lapsed = (await _invite(c, ws, h, NEWCOMER.email)).json()
        async with get_sessionmaker()() as session:
            await session.execute(
                update(WorkspaceInvitationModel)
                .where(WorkspaceInvitationModel.email == NEWCOMER.email)
                .values(expires_at=utcnow() - timedelta(minutes=1))
            )
            await session.commit()
        r = await c.post(
            f"/v1/invitations/by-token/{_token(lapsed['link'])}/accept", headers=newcomer.headers
        )
        assert r.status_code == 410


async def test_one_inviter_cannot_send_more_than_ten_in_ten_minutes():
    async with _client() as c:
        people = await team(c)
        ws, h = people["A"].personal_workspace_id, people["A"].headers
        for i in range(10):
            assert (await _invite(c, ws, h, f"guest{i}@armarius.dev")).status_code == 201
        r = await _invite(c, ws, h, "guest10@armarius.dev")
        assert r.status_code == 429 and r.json()["code"] == "too_many_invitations"
        assert "retry-after" in {k.lower() for k in r.headers}


async def test_someone_already_signed_up_hears_about_it_at_once():
    async with _client() as c:
        people = await team(c)
        bus = app.state.container.control_bus
        queue, stop = bus.register(f"patron:{people['C'].user_id}")
        await _invite(c, people["A"].personal_workspace_id, people["A"].headers, C.email)
        event = queue.get_nowait()
        stop()
        assert event.type == "invitation.received" and event.data == {}
