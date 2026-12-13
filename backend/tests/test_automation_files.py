"""Files a Basic automation's run hands back (spec 006 T021, FR-015, R6)."""

from __future__ import annotations

import base64
import hashlib
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.application.use_cases.automation_runner import Trigger
from armarius.domain.entities.automation import RunSource
from armarius.main import app
from tests.support.agents import make_agent, ready_workplace
from tests.support.automations import a_basic_automation, report, take
from tests.support.people import team
from tests.support.runs import open_run

_DOOR = "/agent/automation-run/files"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _running(c: AsyncClient):  # noqa: ANN202
    p = await team(c)
    ws = p["A"].personal_workspace_id
    mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
    made = await a_basic_automation(c, p["B"].headers, ws, mb)
    run = await app.state.container.automation_runner.enqueue(
        UUID(made["id"]), Trigger(source=RunSource.MANUAL)
    )
    [g] = await take(mb)
    return p, ws, mb, made, run, g


async def test_a_run_hands_back_a_file_once_and_its_viewers_download_it():
    async with _client() as c:
        p, _ws, mb, made, run, g = await _running(c)
        # The run is told how, now that the tool exists.
        assert "`automation publish`" in g.prompt
        assert g.tool_groups == ("automation",)

        report_md = "# Báo cáo\nGiá điện giảm 3%.\n"
        body = {
            "name": "bao-cao.md",
            "content": report_md,
            "content_sha256": hashlib.sha256(report_md.encode()).hexdigest(),
        }
        first = await c.post(_DOOR, headers=_bearer(g.run_token), json=body)
        assert first.status_code == 201, first.text
        assert first.json()["created"] is True and first.json()["byte_size"] == len(
            report_md.encode()
        )
        again = await c.post(_DOOR, headers=_bearer(g.run_token), json=body)
        assert again.status_code == 200 and again.json()["created"] is False
        assert again.json()["id"] == first.json()["id"]

        image = bytes(range(256))
        shot = await c.post(
            _DOOR,
            headers=_bearer(g.run_token),
            json={"name": "bieu-do.png", "content_b64": base64.b64encode(image).decode()},
        )
        assert shot.status_code == 201
        await report(mb, g, "Đã nộp hai tệp.")

        detail = (
            await c.get(f"/v1/automation-runs/{run.id}", headers=p["B"].headers)
        ).json()
        assert [f["name"] for f in detail["files"]] == ["bao-cao.md", "bieu-do.png"]
        file_id = detail["files"][1]["id"]
        url = f"/v1/automation-runs/{run.id}/files/{file_id}/content"
        got = await c.get(url, headers=p["B"].headers)
        assert got.status_code == 200 and got.content == image
        assert "attachment" in got.headers["content-disposition"]
        # Who may not see the run cannot fetch its files.
        assert (await c.get(url, headers=p["K"].headers)).status_code == 404
        assert (await c.get(url, headers=p["C"].headers)).status_code == 404

        # The letter says how many files came back.
        letters = (await c.get("/v1/inbox", headers=p["B"].headers)).json()
        [letter] = [x for x in letters if x.get("automation_run_id") == str(run.id)]
        assert letter["attempt_dossier"]["automation_run"]["file_count"] == 2


async def test_limits_name_and_checksum_are_refused():
    async with _client() as c:
        _p, _ws, _mb, _made, _run, g = await _running(c)
        h = _bearer(g.run_token)
        big = base64.b64encode(b"\0" * (26 * 1024 * 1024)).decode()
        r = await c.post(_DOOR, headers=h, json={"name": "lon.bin", "content_b64": big})
        assert r.status_code == 413 and r.json()["code"] == "file_too_large"
        r = await c.post(
            _DOOR, headers=h, json={"name": "a.txt", "content": "x", "content_sha256": "0" * 64}
        )
        assert r.status_code == 422 and r.json()["code"] == "checksum_mismatch"
        r = await c.post(_DOOR, headers=h, json={"name": "../a.txt", "content": "x"})
        assert r.json()["code"] == "file_name_invalid"
        for i in range(10):
            ok = await c.post(_DOOR, headers=h, json={"name": f"t{i}.txt", "content": str(i)})
            assert ok.status_code == 201
        r = await c.post(_DOOR, headers=h, json={"name": "t10.txt", "content": "10"})
        assert r.status_code == 409 and r.json()["code"] == "too_many_files"


async def test_only_an_automation_runs_token_opens_the_door():
    async with _client() as c:
        p, ws, mb, _made, _run, g = await _running(c)
        # The automation's token still opens no other `/agent/*` door.
        assert (await c.get("/agent/me", headers=_bearer(g.run_token))).status_code == 404
        # An agent's run token does not open this one.
        agent = await make_agent(
            app.state.container.uow_factory,
            workspace_id=UUID(str(ws)),
            name="Thư Ký",
            adapter_type="daemon",
        )
        held = await open_run(marius_id=agent.id)
        r = await c.post(_DOOR, headers=held.headers, json={"name": "a.txt", "content": "x"})
        assert r.status_code == 404 and r.json()["code"] == "run_not_found"
        r = await c.post(_DOOR, headers=_bearer("not-a-token"), json={"name": "a", "content": "x"})
        assert r.status_code == 404
        assert p and mb
