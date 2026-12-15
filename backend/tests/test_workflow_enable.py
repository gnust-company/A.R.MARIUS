"""Saving and enabling a Workflow (spec 006 T034, FR-005, FR-030 – FR-036, R13)."""

from __future__ import annotations

from typing import Any

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_workflow, lines_graph, wf_block, wf_wire
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _setup(c: AsyncClient) -> dict[str, Any]:
    p = await team(c)
    ws = p["A"].personal_workspace_id
    mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
    ma = await ready_workplace(ws, owner_user_id=p["A"].user_id, machine_name="MA")
    made = await a_workflow(c, p["B"].headers, ws)
    return {"p": p, "ws": ws, "mb": mb, "ma": ma, "id": made["id"], "made": made}


async def test_a_new_workflow_is_paused_until_its_first_enable() -> None:
    async with _client() as c:
        s = await _setup(c)
        b = s["p"]["B"].headers
        assert s["made"]["status"] == "paused"
        assert s["made"]["status_reason_code"] == "not_enabled_yet"
        assert s["made"]["next_run_at"] is None  # the schedule does not fire it
        r = await c.post(f"/v1/automations/{s['id']}/runs", headers=b, json={})
        assert r.status_code == 409 and r.json()["code"] == "automation_paused"


async def test_a_webhook_to_a_workflow_never_enabled_is_ignored() -> None:
    async with _client() as c:
        s = await _setup(c)
        b = s["p"]["B"].headers
        r = await c.patch(f"/v1/automations/{s['id']}", headers=b, json={"trigger_mode": "webhook"})
        assert r.status_code == 200, r.text
        url = (await c.get(f"/v1/automations/{s['id']}/secrets/webhook", headers=b)).json()
        hit = await c.post(url["url_path"], json={"hello": 1})
        assert hit.status_code == 200
        assert hit.json()["status"] == "ignored"
        assert hit.json()["reason_code"] == "automation_paused"


async def test_a_draft_is_kept_whatever_is_wrong_and_enable_refuses_it() -> None:
    async with _client() as c:
        s = await _setup(c)
        b = s["p"]["B"].headers
        broken = lines_graph(s["mb"])
        broken["blocks"] = [x for x in broken["blocks"] if x["key"] != "out"]
        broken["edges"] = broken["edges"][:5]
        # A list wired into an Agent's text is fine; a text into the Loop's list is not.
        broken["edges"][1] = wf_wire("in", "text", "each", "list")
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=b, json={"graph": broken})
        assert r.status_code == 200, r.text
        saved = r.json()
        assert saved["draft_graph"] == broken
        assert saved["live_graph"] is None
        found = {(e["code"], e.get("block"), e.get("edge")) for e in saved["draft_errors"]}
        assert ("output_missing", None, None) in found
        assert ("edge_type_mismatch", "each", 1) in found

        r = await c.post(f"/v1/automations/{s['id']}/enable", headers=b)
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "workflow_invalid"
        assert {e["code"] for e in body["errors"]} >= {"output_missing", "edge_type_mismatch"}
        again = (await c.get(f"/v1/automations/{s['id']}", headers=b)).json()
        assert again["status"] == "paused" and again["graph_version"] == 0


async def test_a_valid_draft_goes_live_and_the_workflow_becomes_active() -> None:
    async with _client() as c:
        s = await _setup(c)
        b = s["p"]["B"].headers
        graph = lines_graph(s["mb"])
        await c.put(f"/v1/automations/{s['id']}/graph", headers=b, json={"graph": graph})
        r = await c.post(f"/v1/automations/{s['id']}/enable", headers=b)
        assert r.status_code == 200, r.text
        live = r.json()
        assert live["status"] == "active" and live["status_reason_code"] is None
        assert live["live_graph"] == graph and live["graph_version"] == 1
        assert live["draft_errors"] == []
        assert live["next_run_at"] is not None
        # A later draft does not touch what runs until it is enabled too.
        changed = lines_graph(s["mb"])
        changed["blocks"][3]["config"]["prompt"] = "Translate: {{line}}"
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=b, json={"graph": changed})
        assert r.json()["live_graph"] == graph
        r = await c.post(f"/v1/automations/{s['id']}/enable", headers=b)
        assert r.json()["live_graph"] == changed and r.json()["graph_version"] == 2


async def test_an_agent_block_on_somebody_elses_machine_is_refused() -> None:
    async with _client() as c:
        s = await _setup(c)
        b = s["p"]["B"].headers
        graph = lines_graph(s["ma"])  # MA is A's machine; B may not choose it (FR-011)
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=b, json={"graph": graph})
        [err] = r.json()["draft_errors"]
        assert err["code"] == "place_unusable" and err["block"] == "sum"
        r = await c.post(f"/v1/automations/{s['id']}/enable", headers=b)
        assert r.status_code == 422


async def test_a_place_an_owner_chose_is_not_held_against_the_creator() -> None:
    """R13: the place is checked as the person changing it, and only when it changes."""
    async with _client() as c:
        s = await _setup(c)
        a, b = s["p"]["A"].headers, s["p"]["B"].headers
        graph = lines_graph(s["ma"])
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=a, json={"graph": graph})
        assert r.json()["draft_errors"] == []
        assert (await c.post(f"/v1/automations/{s['id']}/enable", headers=a)).status_code == 200
        graph["blocks"][3]["config"]["prompt"] = "In Vietnamese: {{line}}"
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=b, json={"graph": graph})
        assert r.json()["draft_errors"] == []
        assert (await c.post(f"/v1/automations/{s['id']}/enable", headers=b)).status_code == 200


async def test_only_managers_save_or_enable_and_a_basic_has_no_graph() -> None:
    async with _client() as c:
        s = await _setup(c)
        b, k = s["p"]["B"].headers, s["p"]["K"].headers
        await c.patch(f"/v1/automations/{s['id']}", headers=b, json={"visibility": "workspace"})
        graph = {"schema": 1, "blocks": [wf_block("in", "input")], "edges": []}
        r = await c.put(f"/v1/automations/{s['id']}/graph", headers=k, json={"graph": graph})
        assert r.status_code == 403
        assert (await c.post(f"/v1/automations/{s['id']}/enable", headers=k)).status_code == 403
        seen = (await c.get(f"/v1/automations/{s['id']}", headers=k)).json()
        assert seen["draft_errors"] == []  # the draft's problems are its managers' business
        from tests.support.automations import a_basic_automation

        basic = await a_basic_automation(c, b, s["ws"], s["mb"])
        r = await c.put(f"/v1/automations/{basic['id']}/graph", headers=b, json={"graph": graph})
        assert r.status_code == 422 and r.json()["code"] == "automation_workflow_only"


async def test_router_requires_usable_place() -> None:
    async with _client() as c:
        s = await _setup(c)
        graph = {
            "schema": 1,
            "blocks": [
                wf_block("i", "input"),
                wf_block(
                    "r", "router", place_id=str(s["ma"]), routes=[{"name": "a"}, {"name": "b"}]
                ),
                wf_block("o", "output"),
            ],
            "edges": [wf_wire("i", "text", "r", "value"), wf_wire("r", "a", "o", "text")],
        }
        r = await c.put(
            f"/v1/automations/{s['id']}/graph", headers=s["p"]["B"].headers, json={"graph": graph}
        )
        assert any(
            e["code"] == "place_unusable" and e["block"] == "r" for e in r.json()["draft_errors"]
        )
