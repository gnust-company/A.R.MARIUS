"""Spec 006, T049. Tenant isolation for test fixtures in the in-memory ASGI app."""

from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.automations import a_workflow
from tests.support.people import team


async def test_flow_keys_belong_to_one_workflow_and_never_appear_in_views() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        people = await team(client)
        ids = []
        for who in ("A", "C"):
            person = people[who]
            made = await a_workflow(client, person.headers, person.personal_workspace_id)
            ids.append(made["id"])
            url = f"/v1/automations/{made['id']}"
            enabled = await client.put(url + "/api", headers=person.headers, json={"enabled": True})
            assert enabled.status_code == 200
            assert "api_key" not in enabled.json()
        secret = await client.get(
            f"/v1/automations/{ids[0]}/secrets/api_key", headers=people["A"].headers
        )
        assert secret.headers["cache-control"] == "no-store"
        for target in (ids[1], uuid4()):
            path = f"/v1/flows/{target}"
            headers = {"x-api-key": secret.json()["value"]}
            r = await client.post(path + "/run", headers=headers, json={"input_value": "sample"})
            assert r.status_code == 404
            assert (await client.get(f"{path}/runs/{uuid4()}", headers=headers)).status_code == 404


async def test_webhook_closed_after_rotation() -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        people = await team(client)
        creator = people["A"]
        made = await a_workflow(
            client,
            creator.headers,
            creator.personal_workspace_id,
            trigger_mode="webhook",
            cron=None,
        )
        url = f"/v1/automations/{made['id']}/secrets/webhook"
        assert (await client.get(url, headers=people["C"].headers)).status_code == 404
        original = (await client.get(url, headers=creator.headers)).json()["url_path"]
        assert (await client.post(url + "/rotate", headers=creator.headers)).is_success
        assert (await client.post(original, json={})).status_code == 404
