"""Running a Workflow (spec 006 T035, R9, FR-033 – FR-037, quickstart Q15 – Q17).

The machine is driven through the daemon's own doors (`take`, `report`), so an Agent block's run
travels the same road a real one does: offered, claimed, reported, ended.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from armarius.application.use_cases.automation_runner import AutomationRunner
from armarius.infrastructure.daemon.models import MachineModel, WorkplaceModel
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.agents import ready_workplace
from tests.support.automations import (
    a_workflow,
    lines_graph,
    report,
    take,
    wf_agent,
    wf_block,
    wf_wire,
)
from tests.support.people import team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _live(graph_of, *, machines: tuple[str, ...] = ("MB",)) -> dict[str, Any]:  # noqa: ANN001
    """One Workflow made and enabled by B, with B's machines named in `machines`."""
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        places = {
            m: await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name=m)
            for m in machines
        }
        made = await a_workflow(c, p["B"].headers, ws)
        graph = graph_of(**places)
        b = p["B"].headers
        r = await c.put(f"/v1/automations/{made['id']}/graph", headers=b, json={"graph": graph})
        assert r.json()["draft_errors"] == [], r.json()["draft_errors"]
        r = await c.post(f"/v1/automations/{made['id']}/enable", headers=b)
        assert r.status_code == 200, r.text
    return {"id": made["id"], "b": b, "places": places}


async def _run(s: dict[str, Any], text: str) -> dict[str, Any]:
    async with _client() as c:
        r = await c.post(
            f"/v1/automations/{s['id']}/runs", headers=s["b"], json={"input_text": text}
        )
        assert r.status_code == 201, r.text
        return r.json()


async def _detail(s: dict[str, Any], run_id: str) -> dict[str, Any]:
    async with _client() as c:
        r = await c.get(f"/v1/automation-runs/{run_id}", headers=s["b"])
        assert r.status_code == 200, r.text
        return r.json()


def _blocks(detail: dict[str, Any]) -> dict[tuple[str, int], dict[str, Any]]:
    return {(b["block_key"], b["iteration"]): b for b in detail["blocks"]}


async def test_q15_three_lines_three_summaries_one_agent_run_at_a_time() -> None:
    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "giá điện giảm\n\nnắng nóng kéo dài\npin lưu trữ rẻ hơn")
    said = []
    for i in range(3):
        granted = await take(mb)
        assert len(granted) == 1, f"one block at a time, iteration {i}"
        assert "Summarise this line in one sentence:" in granted[0].prompt
        said.append(granted[0].prompt)
        await report(mb, granted[0], "Đang đọc…", f"Tóm tắt {i + 1}.")
    assert await take(mb) == []
    assert "giá điện giảm" in said[0] and "pin lưu trữ rẻ hơn" in said[2]
    # The frame is the English one, and an Agent block is not told it may hand back files.
    assert "automation publish" not in said[0]
    detail = await _detail(s, run["id"])
    assert detail["status"] == "completed"
    assert detail["output_text"] == "Tóm tắt 1.\n\nTóm tắt 2.\n\nTóm tắt 3."
    blocks = _blocks(detail)
    runs = [blocks[("sum", i)]["run_id"] for i in range(3)]
    assert all(runs) and len(set(runs)) == 3
    assert blocks[("each", 0)]["output"] == {"done": ["Tóm tắt 1.", "Tóm tắt 2.", "Tóm tắt 3."]}
    assert blocks[("sum", 1)]["input"] == {"line": "nắng nóng kéo dài"}
    assert set(detail["agent_run_ids"]) == set(runs)


def _branching(MB: str) -> dict[str, Any]:  # noqa: N803
    return {
        "schema": 1,
        "blocks": [
            wf_block("in", "input"),
            wf_block("urgent", "condition", operator="contains", operand="khẩn"),
            wf_block("hot", "template", template="KHẨN: {{v}}"),
            wf_block("calm", "template", template="Thường: {{v}}"),
            wf_block("out_hot", "output"),
            wf_block("out_calm", "output"),
        ],
        "edges": [
            wf_wire("in", "text", "urgent", "value"),
            wf_wire("urgent", "true", "hot", "v"),
            wf_wire("urgent", "false", "calm", "v"),
            wf_wire("hot", "text", "out_hot", "text"),
            wf_wire("calm", "text", "out_calm", "text"),
        ],
    }


async def test_q16_only_the_branch_taken_runs() -> None:
    s = await _live(_branching)
    hot = await _detail(s, (await _run(s, "Việc KHẨN: mất điện"))["id"])
    assert hot["status"] == "completed" and hot["output_text"] == "KHẨN: Việc KHẨN: mất điện"
    b = _blocks(hot)
    assert b[("hot", 0)]["status"] == "completed"
    assert b[("calm", 0)]["status"] == "not_reached"
    assert b[("out_calm", 0)]["status"] == "not_reached"
    calm = await _detail(s, (await _run(s, "báo cáo tuần"))["id"])
    assert calm["output_text"] == "Thường: báo cáo tuần"
    assert _blocks(calm)[("hot", 0)]["status"] == "not_reached"


def _two_machines(MA: str, MB: str) -> dict[str, Any]:  # noqa: N803
    return {
        "schema": 1,
        "blocks": [
            wf_block("in", "input"),
            wf_agent("first", MA, "Draft: {{t}}"),
            wf_agent("second", MB, "Review: {{t}}"),
            wf_block("out", "output"),
        ],
        "edges": [
            wf_wire("in", "text", "first", "t"),
            wf_wire("first", "result", "second", "t"),
            wf_wire("second", "result", "out", "text"),
        ],
    }


async def test_q17_a_machine_gone_quiet_skips_the_whole_run_naming_its_block() -> None:
    s = await _live(_two_machines, machines=("MA", "MB"))
    async with get_sessionmaker()() as session:
        place = await session.get(WorkplaceModel, UUID(s["places"]["MB"]))
        await session.execute(
            update(MachineModel)
            .where(MachineModel.id == place.machine_id)
            .values(last_heartbeat_at=utcnow() - timedelta(minutes=10))
        )
        await session.commit()
    run = await _run(s, "x")
    assert run["status"] == "skipped"
    assert run["reason_code"] == "runtime_offline"
    assert run["reason_params"] == {"block": "second"}
    assert (await _detail(s, run["id"]))["blocks"] == []
    assert await take(s["places"]["MA"]) == []


async def test_a_block_that_fails_fails_the_run_with_its_code() -> None:
    def graph(MB: str) -> dict[str, Any]:  # noqa: N803
        return {
            "schema": 1,
            "blocks": [
                wf_block("in", "input"),
                wf_block("slow", "condition", operator="matches_regex", operand="(a|aa)+$"),
                wf_block("out", "output"),
            ],
            "edges": [
                wf_wire("in", "text", "slow", "value"),
                wf_wire("slow", "true", "out", "text"),
            ],
        }

    s = await _live(graph)
    detail = await _detail(s, (await _run(s, "a" * 60 + "!"))["id"])
    assert detail["status"] == "failed"
    assert detail["reason_code"] == "block_failed"
    assert detail["reason_params"] == {"block": "slow", "code": "regex_timeout"}
    assert _blocks(detail)[("slow", 0)]["status"] == "failed"


async def test_no_output_reached_fails_the_run() -> None:
    def graph(MB: str) -> dict[str, Any]:  # noqa: N803
        return {
            "schema": 1,
            "blocks": [
                wf_block("in", "input"),
                wf_block("empty", "condition", operator="is_empty"),
                wf_block("out", "output"),
            ],
            "edges": [
                wf_wire("in", "text", "empty", "value"),
                wf_wire("empty", "true", "out", "text"),
            ],
        }

    s = await _live(graph)
    detail = await _detail(s, (await _run(s, "not empty"))["id"])
    assert detail["status"] == "failed" and detail["reason_code"] == "no_output_reached"


async def test_a_failed_agent_block_fails_the_run_and_stops_the_walk() -> None:
    from armarius.domain.entities.run import RunStatus

    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "một\nhai")
    [g] = await take(mb)
    await report(mb, g, "…", status=RunStatus.FAILED, error="quota exceeded")
    assert await take(mb) == []  # iteration 2 never starts
    detail = await _detail(s, run["id"])
    assert detail["status"] == "failed"
    assert detail["reason_params"]["block"] == "sum"
    assert detail["reason_params"]["code"] == "agent_run_failed"
    # The Loop around it fails with the run and says which block brought it down (T037).
    loop = _blocks(detail)[("each", 0)]
    assert loop["status"] == "failed" and loop["reason_code"] == "block_failed"
    assert loop["reason_params"]["block"] == "sum"
    assert loop["reason_params"]["code"] == "agent_run_failed"


async def test_a_restart_in_loop_iteration_two_does_not_run_iteration_one_again() -> None:
    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "một\nhai\nba")
    [g1] = await take(mb)
    await report(mb, g1, "Một.")
    [g2] = await take(mb)  # iteration 2 is out on the machine
    # The server comes back: a fresh runner steps every open Workflow run.
    container = app.state.container
    fresh = AutomationRunner(container.uow_factory, container.registry)
    assert UUID(run["id"]) in await fresh.resume()
    assert await take(mb) == []  # nothing sent again: iteration 1 done, iteration 2 waiting
    async with container.uow_factory() as uow:
        assert len(await uow.runs.list_by_automation_run(UUID(run["id"]))) == 2
    await report(mb, g2, "Hai.")
    [g3] = await take(mb)
    await report(mb, g3, "Ba.")
    detail = await _detail(s, run["id"])
    assert detail["output_text"] == "Một.\n\nHai.\n\nBa."
    assert _blocks(detail)[("sum", 0)]["run_id"] == str(g1.run_id)


async def test_an_agent_run_that_ended_while_the_server_was_away_is_read_on_resume() -> None:
    """The walk reads an ended Agent run from the database, not only from its end event."""
    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "chỉ một dòng")
    [g] = await take(mb)
    # Report it through the claims with the runner's end event switched off for a moment.
    runner = app.state.container.automation_runner
    original = runner.run_ended

    async def deaf(_run_id: UUID) -> None:
        return None

    runner.run_ended = deaf  # type: ignore[method-assign]
    try:
        await report(mb, g, "Một câu.")
    finally:
        runner.run_ended = original  # type: ignore[method-assign]
    assert (await _detail(s, run["id"]))["status"] == "running"
    await runner.resume()
    detail = await _detail(s, run["id"])
    assert detail["status"] == "completed" and detail["output_text"] == "Một câu."


async def test_cancelling_a_workflow_run_stops_its_block_and_marks_it() -> None:
    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "một\nhai")
    await take(mb)
    async with _client() as c:
        r = await c.post(f"/v1/automation-runs/{run['id']}/cancel", headers=s["b"])
        assert r.status_code == 200, r.text
    detail = await _detail(s, run["id"])
    assert detail["status"] == "cancelled"
    assert _blocks(detail)[("sum", 0)]["status"] == "failed"
    assert _blocks(detail)[("each", 0)]["status"] == "failed"


async def test_a_run_keeps_walking_the_graph_it_started_with() -> None:
    """Enabling again mid-run does not change a run already under way (R9); and an Agent block
    removed later still has its old results readable."""
    s = await _live(lambda MB: lines_graph(MB))
    mb = s["places"]["MB"]
    run = await _run(s, "một")
    [g] = await take(mb)
    simpler = {
        "schema": 1,
        "blocks": [wf_block("in", "input"), wf_block("out", "output")],
        "edges": [wf_wire("in", "text", "out", "text")],
    }
    async with _client() as c:
        await c.put(f"/v1/automations/{s['id']}/graph", headers=s["b"], json={"graph": simpler})
        r = await c.post(f"/v1/automations/{s['id']}/enable", headers=s["b"])
        assert r.json()["graph_version"] == 2
    await report(mb, g, "Một.")
    detail = await _detail(s, run["id"])
    assert detail["status"] == "completed" and detail["output_text"] == "Một."
    assert _blocks(detail)[("sum", 0)]["run_id"] == str(g.run_id)
    # The canvas draws a run on the graph it walked, not on the one turned on since (T037).
    assert {blk["key"] for blk in detail["graph"]["blocks"]} >= {"sum", "each"}
    after = await _detail(s, (await _run(s, "trực tiếp"))["id"])
    assert after["output_text"] == "trực tiếp"
    assert {b["block_key"] for b in after["blocks"]} == {"in", "out"}
    assert {blk["key"] for blk in after["graph"]["blocks"]} == {"in", "out"}


async def test_block_results_are_announced_for_the_canvas() -> None:
    seen: list[tuple[str, int, str]] = []
    runner = app.state.container.automation_runner

    async def note(run, result) -> None:  # noqa: ANN001
        seen.append((result.block_key, result.iteration, result.status.value))

    runner.when_a_block_changes(note)
    try:
        s = await _live(_branching)
        await _run(s, "khẩn")
    finally:
        runner._on_block.remove(note)
    assert ("urgent", 0, "completed") in seen
    assert ("calm", 0, "not_reached") in seen


async def test_an_agent_block_hands_its_own_skills_to_the_machine() -> None:
    """The packet of an Agent block carries that block's skills, not the automation's (R9)."""
    async with _client() as c:
        p = await team(c)
        ws = p["A"].personal_workspace_id
        mb = await ready_workplace(ws, owner_user_id=p["B"].user_id, machine_name="MB")
        skill = await c.post(
            f"/v1/workspaces/{ws}/skills/manual",
            headers=p["A"].headers,
            json={"name": "Đọc tin", "description": "Cách đọc nguồn tin"},
        )
        assert skill.status_code == 201, skill.text
        graph = lines_graph(mb)
        graph["blocks"][3]["config"]["skill_ids"] = [skill.json()["id"]]
        made = await a_workflow(c, p["B"].headers, ws)
        b = p["B"].headers
        await c.put(f"/v1/automations/{made['id']}/graph", headers=b, json={"graph": graph})
        assert (await c.post(f"/v1/automations/{made['id']}/enable", headers=b)).status_code == 200
        r = await c.post(f"/v1/automations/{made['id']}/runs", headers=b, json={"input_text": "x"})
        assert r.status_code == 201
    [granted] = await take(mb)
    assert len(granted.skills) == 1
    assert granted.runtime_options == ()


async def test_llm_routes():
    names = ["bug", "feature", "docs"]
    ports = [*names, "else"]
    s = await _live(
        lambda MB: {
            "schema": 1,
            "blocks": [
                wf_block("i", "input"),
                wf_block("r", "router", place_id=str(MB), routes=[{"name": n} for n in names]),
                *[wf_block(n, "output") for n in ports],
            ],
            "edges": [
                wf_wire("i", "text", "r", "value"),
                *[wf_wire("r", n, n, "text") for n in ports],
            ],
        }
    )
    mb = s["places"]["MB"]
    for answer, port in zip(
        ["Bug.", '"feature"', "thought\ndocs", "NONE", "other"], ports + ["else"], strict=True
    ):
        run = await _run(s, "hello")
        (job,) = await take(mb)
        assert "Routes:\n- bug\n- feature\n- docs" in job.prompt
        await report(mb, job, answer)
        rows = _blocks(await _detail(s, run["id"]))
        assert rows["r", 0]["output"] == {port: "hello"}
        assert all(rows[n, 0]["status"] == "not_reached" for n in ports if n != port)


async def test_llm_fields():
    s = await _live(
        lambda MB: {
            "schema": 1,
            "blocks": [
                wf_block("i", "input"),
                wf_agent(
                    "a",
                    MB,
                    "{{x}}",
                    output_mode="json",
                    fields=[{"name": "score", "type": "number"}],
                ),
                wf_block("o", "output"),
            ],
            "edges": [wf_wire("i", "text", "a", "x"), wf_wire("a", "result", "o", "text")],
        }
    )
    mb = s["places"]["MB"]
    for answer, detail in [
        ('rename {"score":1,"extra":"drop"}', None),
        ('```json\n{"score":1}\n```', None),
        ("{}", "missing"),
        ('{"score":true}', "wrong_type"),
        ('{"score":"one"}', "wrong_type"),
        ("[]", "not_json"),
    ]:
        run = await _run(s, "hello")
        (job,) = await take(mb)
        assert "score (number, required)" in job.prompt
        await report(mb, job, answer)
        row = _blocks(await _detail(s, run["id"]))["a", 0]
        if detail:
            assert row["reason_code"] == "structured_output_invalid"
            assert row["reason_params"]["detail"] == detail
        else:
            assert row["output"] == {"result": {"score": 1}}
