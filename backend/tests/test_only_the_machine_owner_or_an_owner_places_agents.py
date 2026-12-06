"""Máy thuộc người thêm nó (đặc tả 005 FR-025 → FR-028, R7; T039, T040, T041).

A là owner, K là coordinator, B là member và có máy riêng. Bài kiểm:

- đặt agent lên chỗ làm của máy B: B được, A (owner) được, K bị từ chối bằng đúng lỗi *chỗ đặt
  không dùng được* như hôm nay, và lời từ chối không nhắc tới B (FR-027);
- ô chọn runtime: K không thấy chỗ làm của máy B; A thấy kèm tên B và cờ *máy người khác*;
- trang Máy: B thấy agent A đặt lên máy mình (FR-026); ai đặt trần hay gỡ máy được (FR-028).
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.main import app
from tests.support.agents import ready_workplace
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _ws(p: dict[str, Session]) -> UUID:
    return p["A"].personal_workspace_id


async def _bs_machine(p: dict[str, Session]) -> str:
    return await ready_workplace(_ws(p), machine_name="may-cua-binh", owner_user_id=p["B"].user_id)


async def _make(c: AsyncClient, p: dict[str, Session], key: str, workplace: str, name: str):  # noqa: ANN202
    return await c.post(
        f"/v1/workspaces/{_ws(p)}/mariuses",
        headers=p[key].headers,
        json={"name": name, "instructions": "", "workplace_id": workplace},
    )


async def test_the_machine_owner_and_an_owner_place_agents_others_cannot():
    async with _client() as c:
        p = await team(c)
        place = await _bs_machine(p)
        by_b = await _make(c, p, "B", place, "CuaB")
        by_a = await _make(c, p, "A", place, "CuaA")
        by_k = await _make(c, p, "K", place, "CuaK")

    assert by_b.status_code == 201, by_b.text
    assert by_a.status_code == 201, by_a.text
    assert by_k.status_code == 400, by_k.text
    assert by_k.json()["code"] == "placement_not_ready"
    assert "Bình" not in by_k.text and str(p["B"].user_id) not in by_k.text


async def test_the_runtime_picker_offers_only_usable_places():
    async with _client() as c:
        p = await team(c)
        bs = await _bs_machine(p)
        as_k = await c.get(f"/v1/workspaces/{_ws(p)}/workplaces", headers=p["K"].headers)
        as_a = await c.get(f"/v1/workspaces/{_ws(p)}/workplaces", headers=p["A"].headers)
        as_b = await c.get(f"/v1/workspaces/{_ws(p)}/workplaces", headers=p["B"].headers)

    assert bs not in {w["id"] for w in as_k.json()}
    seen_by_a = next(w for w in as_a.json() if w["id"] == bs)
    assert seen_by_a["on_someone_elses_machine"] is True
    assert seen_by_a["machine_owner_name"] == p["B"].person.full_name
    seen_by_b = next(w for w in as_b.json() if w["id"] == bs)
    assert seen_by_b["on_someone_elses_machine"] is False
    assert seen_by_b["machine_owner_name"] == ""


async def test_the_machine_owner_sees_the_agent_an_owner_put_on_it():
    async with _client() as c:
        p = await team(c)
        place = await _bs_machine(p)
        made = await _make(c, p, "A", place, "DatHo")
        assert made.status_code == 201, made.text
        listed = await c.get(f"/v1/workspaces/{_ws(p)}/machines", headers=p["B"].headers)

    mine = next(m for m in listed.json() if m["owner_user_id"] == str(p["B"].user_id))
    assert mine["owner_name"] == p["B"].person.full_name
    residents = {a["name"] for w in mine["workplaces"] for a in w["agents"]}
    assert "DatHo" in residents


async def test_who_may_set_the_ceiling_and_take_a_machine_out():
    async with _client() as c:
        p = await team(c)
        await _bs_machine(p)
        listed = await c.get(f"/v1/workspaces/{_ws(p)}/machines", headers=p["A"].headers)
        machine = next(m for m in listed.json() if m["owner_user_id"] == str(p["B"].user_id))
        url = f"/v1/workspaces/{_ws(p)}/machines/{machine['id']}"
        k_sets = await c.patch(url, headers=p["K"].headers, json={"max_concurrent": 2})
        b_sets = await c.patch(url, headers=p["B"].headers, json={"max_concurrent": 2})
        k_removes = await c.delete(url, headers=p["K"].headers)
        a_removes = await c.delete(url, headers=p["A"].headers)
        c_removes = await c.delete(url, headers=p["C"].headers)

    # The ceiling counts across every workspace the machine serves, and removing it outright
    # reaches them all: its owner's alone (spec 004 FR-006f, revising FR-028 for A).
    assert k_sets.status_code == 403 and k_sets.json()["code"] == "machine_owner_required"
    assert b_sets.status_code == 200, b_sets.text
    assert k_removes.status_code == 403
    assert a_removes.status_code == 403 and a_removes.json()["code"] == "machine_owner_required"
    assert c_removes.status_code == 404
