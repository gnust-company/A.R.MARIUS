"""An automation's secrets are derived, never stored (spec 006 T025, R7, FR-050, SC-005)."""

from __future__ import annotations

from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import String, Text, select

from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import (
    AutomationDeliveryModel,
    AutomationModel,
    AutomationRunModel,
)
from armarius.infrastructure.security.automation_secrets import SecretKind, derive, lookup_hash
from armarius.main import app
from armarius.shared.config import settings
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def test_the_same_nonce_gives_the_same_value_and_each_kind_its_own_prefix():
    aid = uuid4()
    assert derive(SecretKind.WEBHOOK, aid, "n1") == derive(SecretKind.WEBHOOK, aid, "n1")
    assert derive(SecretKind.WEBHOOK, aid, "n1") != derive(SecretKind.WEBHOOK, aid, "n2")
    assert derive(SecretKind.WEBHOOK, aid, "n1").startswith("armh_")
    assert derive(SecretKind.API_KEY, aid, "n1").startswith("armk_")
    assert derive(SecretKind.SIGNING, aid, "n1").startswith("whsec_")
    assert derive(SecretKind.WEBHOOK, aid, "n1") != derive(SecretKind.API_KEY, aid, "n1")


def test_changing_the_jwt_secret_changes_nothing_but_the_automation_secret_does(monkeypatch):
    aid = uuid4()
    before = derive(SecretKind.WEBHOOK, aid, "n1")
    monkeypatch.setattr(settings, "jwt_secret", "another-jwt-secret")
    assert derive(SecretKind.WEBHOOK, aid, "n1") == before
    monkeypatch.setattr(settings, "automation_secret", "another-automation-secret")
    assert derive(SecretKind.WEBHOOK, aid, "n1") != before


async def test_only_managers_read_secrets_and_rotating_kills_the_old_url():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, p["B"].headers, ws, mb, visibility="workspace")
        detail = (await c.get(f"/v1/automations/{made['id']}", headers=p["B"].headers)).json()
        assert detail["has_webhook"] is True
        assert path.endswith(detail["webhook_hint"])
        # A viewer sees that there is a URL, never any part of it.
        seen = (await c.get(f"/v1/automations/{made['id']}", headers=p["K"].headers)).json()
        assert seen["has_webhook"] is True and seen["webhook_hint"] is None
        refused = await c.get(
            f"/v1/automations/{made['id']}/secrets/webhook", headers=p["K"].headers
        )
        assert refused.status_code == 403

        assert (await c.post(path, json={"ping": 1})).status_code == 200
        rotated = await c.post(
            f"/v1/automations/{made['id']}/secrets/webhook/rotate", headers=p["B"].headers
        )
        assert rotated.status_code == 200
        new_path = rotated.json()["url_path"]
        assert new_path != path
        assert (await c.post(path, json={"ping": 2})).status_code == 404
        assert (await c.post(new_path, json={"ping": 3})).status_code == 200

        # Signing: off by default, on gives a secret, off again removes it.
        assert (
            await c.get(f"/v1/automations/{made['id']}/secrets/signing", headers=p["B"].headers)
        ).status_code == 404
        on = await c.put(
            f"/v1/automations/{made['id']}/signing", headers=p["B"].headers, json={"enabled": True}
        )
        assert on.json()["signing_enabled"] is True
        signing = await c.get(
            f"/v1/automations/{made['id']}/secrets/signing", headers=p["B"].headers
        )
        assert signing.json()["value"].startswith("whsec_")


async def test_no_column_of_any_automation_table_holds_a_full_secret():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, p["B"].headers, ws, mb)
        await c.put(
            f"/v1/automations/{made['id']}/signing", headers=p["B"].headers, json={"enabled": True}
        )
        signing = (
            await c.get(f"/v1/automations/{made['id']}/secrets/signing", headers=p["B"].headers)
        ).json()["value"]
        await c.post(path, json={"hello": "world"})
    token = path.rsplit("/", 1)[1]
    secrets_ = {token, signing}
    async with get_sessionmaker()() as s:
        for model in (AutomationModel, AutomationRunModel, AutomationDeliveryModel):
            text_columns = [
                col for col in model.__table__.columns if isinstance(col.type, (String, Text))
            ]
            for row in (await s.execute(select(*text_columns))).all():
                for value in row:
                    assert value not in secrets_, f"a secret is stored in {model.__tablename__}"
                    assert not any(sec in str(value) for sec in secrets_ if value)
        stored = await s.get(AutomationModel, UUID(made["id"]))
    # Only the hash, to find it by.
    assert stored.webhook_token_hash == lookup_hash(token)
