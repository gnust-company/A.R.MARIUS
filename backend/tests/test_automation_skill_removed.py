"""A removed skill leaves neither live nor draft references (spec 006, T055)."""

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.automations import a_basic_automation, a_workflow, lines_graph, report, take
from tests.support.people import team


async def test_skill_removed():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        b = p["B"].headers
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        skills = app.state.container.skills
        skill = await skills.create_manual(workspace_id=ws, name="Example")
        other = await skills.create_manual(workspace_id=ws, name="keep")
        selected = [str(other.id), str(skill.id)]
        basic = await a_basic_automation(c, b, ws, mb, skill_ids=selected)
        workflow = await a_workflow(c, b, ws)
        base = f"/v1/automations/{workflow['id']}"
        graph = lines_graph(mb)
        graph["blocks"][3]["config"]["skill_ids"] = selected
        await c.put(base + "/graph", headers=b, json={"graph": graph})
        assert (await c.post(base + "/enable", headers=b)).status_code == 200
        await skills.delete_skill(skill.id)
        a = (await c.get(f"/v1/automations/{basic['id']}", headers=b)).json()
        assert a["skill_ids"] == [str(other.id)]
        assert a["config_warnings"] == [{"code": "skill_removed", "params": {"name": "Example"}}]
        w = (await c.get(base, headers=b)).json()
        assert w["config_warnings"][0]["params"] == {"block": "sum", "name": "Example"}
        for key in ("draft_graph", "live_graph"):
            assert w[key]["blocks"][3]["config"]["skill_ids"] == [str(other.id)]
        assert (await c.post(base + "/enable", headers=b)).status_code == 200
        basic_base = f"/v1/automations/{basic['id']}"
        await c.post(basic_base + "/runs", headers=b, json={})
        (basic_job,) = await take(mb)
        assert [item.name for item in basic_job.skills] == ["keep"]
        await report(mb, basic_job, "done")
        r = await c.post(base + "/runs", headers=b, json={"input_text": "hello"})
        (job,) = await take(mb)
        assert [item.name for item in job.skills] == ["keep"]
        await report(mb, job, "done")
        assert (await c.get("/v1/automation-runs/" + r.json()["id"], headers=b)).json()[
            "status"
        ] == "completed"
        saved = await c.put(base + "/graph", headers=b, json={"graph": w["draft_graph"]})
        assert not saved.json()["config_warnings"]
