"""Webhook deliveries: the history, the detail, replays (spec 006 T029, FR-056, R10)."""

from __future__ import annotations

from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_webhook_automation, github_payload
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _runs(automation_id: str) -> int:
    async with app.state.container.uow_factory() as uow:
        return len(await uow.automation_runs.list_by_automation(UUID(automation_id)))


async def test_replaying_a_keyed_delivery_twice_makes_two_new_runs_but_the_key_stays_spent():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, p["B"].headers, ws, mb)
        key = {"Idempotency-Key": "pr-42", "X-GitHub-Event": "pull_request"}
        first = (await c.post(path, json=github_payload("pull_request_opened"), headers=key)).json()
        assert first["status"] == "accepted"

        r1 = await c.post(
            f"/v1/automation-deliveries/{first['delivery_id']}/replay", headers=p["B"].headers
        )
        r2 = await c.post(
            f"/v1/automation-deliveries/{first['delivery_id']}/replay", headers=p["B"].headers
        )
        assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
        for r in (r1, r2):
            body = r.json()
            assert body["replay_of"] == first["delivery_id"]
            assert body["idempotency_key"] is None
            assert body["response_status"] == "accepted" and body["automation_run_id"]
            assert body["event"] == "github.pull_request.opened"
        assert r1.json()["automation_run_id"] != r2.json()["automation_run_id"]
        assert await _runs(made["id"]) == 3

        # The same key from outside is still a duplicate.
        again = (await c.post(path, json=github_payload("pull_request_opened"), headers=key)).json()
        assert again["status"] == "duplicate" and again["duplicate_of"] == first["delivery_id"]
        assert await _runs(made["id"]) == 3

        listed = await c.get(f"/v1/automations/{made['id']}/deliveries", headers=p["B"].headers)
        rows = listed.json()
        assert len(rows) == 4
        assert {r["response_status"] for r in rows} == {"accepted", "duplicate"}
        assert all(r["payload"] is None for r in rows)

        detail = await c.get(
            f"/v1/automation-deliveries/{first['delivery_id']}", headers=p["B"].headers
        )
        body = detail.json()
        assert body["payload"]["number"] == 42
        assert body["headers"]["x-github-event"] == "pull_request"
        assert "idempotency-key" not in body["headers"]
        assert body["can_replay"] is True


async def test_a_delivery_with_a_bad_signature_cannot_be_replayed():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, p["B"].headers, ws, mb)
        await c.put(
            f"/v1/automations/{made['id']}/signing", headers=p["B"].headers, json={"enabled": True}
        )
        await c.post(path, json={"n": 1})
        [rejected] = (
            await c.get(f"/v1/automations/{made['id']}/deliveries", headers=p["B"].headers)
        ).json()
        assert rejected["signature"] == "invalid" and rejected["http_status"] == 401
        r = await c.post(
            f"/v1/automation-deliveries/{rejected['id']}/replay", headers=p["B"].headers
        )
        assert r.status_code == 409 and r.json()["code"] == "delivery_not_replayable"


async def test_only_managers_replay_and_outsiders_learn_nothing():
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, p["B"].headers, ws, mb, visibility="workspace")
        first = (await c.post(path, json={"n": 1})).json()
        url = f"/v1/automation-deliveries/{first['delivery_id']}"
        seen = await c.get(url, headers=p["K"].headers)
        assert seen.status_code == 200 and seen.json()["can_replay"] is False
        assert (await c.post(f"{url}/replay", headers=p["K"].headers)).status_code == 403
        assert (await c.get(url, headers=p["C"].headers)).status_code == 404


@pytest.mark.parametrize("replay", [False, True])
@pytest.mark.parametrize("action", ["pause", "archive"])
async def test_state_changes_between_delivery_and_enqueue(monkeypatch, replay, action):
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        headers = p["B"].headers
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        made, path = await a_webhook_automation(c, headers, ws, mb)
        base = f"/v1/automations/{made['id']}"
        key = {"Idempotency-Key": "retry-after-pause"}
        if replay:
            first = (await c.post(path, json={"n": 1})).json()
            replay_url = f"/v1/automation-deliveries/{first['delivery_id']}/replay"
        runner = app.state.container.automation_runner
        enqueue = runner.enqueue

        async def change_status_first(*args, **kwargs):
            assert (await c.post(base + "/" + action, headers=headers)).is_success
            return await enqueue(*args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(runner, "enqueue", change_status_first)
            if replay:
                response = await c.post(replay_url, headers=headers)
            else:
                response = await c.post(path, json={"n": 1}, headers=key)
        assert await _runs(made["id"]) == int(replay)
        if action == "archive":
            assert response.status_code == 404
            if not replay:
                assert response.json() == {"code": "not_found"}
            rows = (await c.get(base + "/deliveries", headers=headers)).json()
            ignored = [r for r in rows if r["response_status"] == "ignored"]
            assert len(ignored) == 1 and ignored[0]["reason_code"] == "automation_archived"
            return
        assert response.status_code == 200
        body = response.json()
        assert body["response_status" if replay else "status"] == "ignored"
        delivery_id = body["id" if replay else "delivery_id"]
        detail = await c.get(f"/v1/automation-deliveries/{delivery_id}", headers=headers)
        row = detail.json()
        assert row["reason_code"] == "automation_paused"
        assert row["response_status"] == "ignored"
        assert row["automation_run_id"] is None and row["idempotency_key"] is None
        if not replay:
            assert (await c.post(base + "/enable", headers=headers)).is_success
            assert (await c.post(path, json={"n": 1}, headers=key)).json()["status"] == "accepted"
