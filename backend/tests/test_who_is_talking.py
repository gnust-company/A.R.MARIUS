"""Chat có tên người nói (đặc tả 005 FR-040, FR-041, R8; T045, T046, T047, M15).

Dự án nằm trong workspace của A; K là người duyệt; Trưởng dự án là agent của B. Chỉ K và B
chat được với Trưởng dự án; A là owner mà vẫn không thấy cuộc chat (404). K và B nói trong
cùng một khung, mỗi tin ghi người nói; agent đọc *From <tên> (<vai>):*. Người thứ hai nói khi
agent đang trả lời người thứ nhất thì được báo tên người thứ nhất.
"""

from __future__ import annotations

import asyncio
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.leader_chat import ChatState
from armarius.domain.services.agent_chat_prompt import AgentChatContext, build_agent_chat_prompt
from armarius.domain.services.leader_chat_prompt import ChatTurn, speaker
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from tests.support.agents import invite_agent
from tests.support.people import Session, team


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _setup(c: AsyncClient) -> tuple[dict[str, Session], str, str]:
    p = await team(c)
    ws = str(p["A"].personal_workspace_id)
    leader = await invite_agent(c, ws, p["B"].headers, name="Truong")
    opened = await c.patch(
        f"/v1/workspaces/{ws}/mariuses/{leader['id']}/access",
        headers=p["B"].headers,
        json={"access": "workspace"},
    )
    assert opened.status_code == 200, opened.text
    made = await c.post(
        f"/v1/workspaces/{ws}/projects",
        headers=p["A"].headers,
        json={"name": "Apollo", "leader": {"description": "Điều phối.", "marius_id": leader["id"]}},
    )
    assert made.status_code == 201, made.text
    project = made.json()["id"]
    handed = await c.patch(
        f"/v1/projects/{project}/patron",
        headers=p["A"].headers,
        json={"user_id": str(p["K"].user_id)},
    )
    assert handed.status_code == 200, handed.text
    return p, project, leader["id"]


async def _idle(c: AsyncClient, project: str, headers: dict) -> dict:
    for _ in range(100):
        got = (await c.get(f"/v1/projects/{project}/leader-chat", headers=headers)).json()
        if got["state"] == "idle":
            return got
        await asyncio.sleep(0.05)
    raise AssertionError("the Leader never finished its turn")


async def test_only_the_patron_and_the_leaders_owner_have_the_chat():
    async with _client() as c:
        p, project, _ = await _setup(c)
        seen = {
            k: (await c.get(f"/v1/projects/{project}/leader-chat", headers=p[k].headers))
            for k in "AKBC"
        }
        sent_by_a = await c.post(
            f"/v1/projects/{project}/leader-chat/messages",
            headers=p["A"].headers,
            json={"message": "Tôi là owner"},
        )
    assert seen["K"].status_code == 200 and seen["B"].status_code == 200
    # The workspace owner is not the patron here, and has no chat to see (FR-040).
    assert seen["A"].status_code == 404 and seen["A"].json()["code"] == "leader_chat_not_found"
    assert seen["C"].status_code == 404
    assert sent_by_a.status_code == 404


async def test_two_people_one_conversation_each_line_named():
    async with _client() as c:
        p, project, _ = await _setup(c)
        k_says = await c.post(
            f"/v1/projects/{project}/leader-chat/messages",
            headers=p["K"].headers,
            json={"message": "Tình hình thế nào?"},
        )
        assert k_says.status_code == 200, k_says.text
        await _idle(c, project, p["K"].headers)
        b_says = await c.post(
            f"/v1/projects/{project}/leader-chat/messages",
            headers=p["B"].headers,
            json={"message": "Tôi là chủ agent này."},
        )
        assert b_says.status_code == 200, b_says.text
        final = await _idle(c, project, p["B"].headers)

    people = [t for t in final["transcript"] if t["role"] == "patron"]
    assert [(t["author_user_id"], t["author_name"], t.get("author_label")) for t in people] == [
        (str(p["K"].user_id), "Khoa Quản", "project patron"),
        (str(p["B"].user_id), "Bình Viên", "owner of this agent"),
    ]


async def test_the_second_speaker_is_told_whose_turn_it_is():
    async with _client() as c:
        p, project, _ = await _setup(c)
        first = await c.post(
            f"/v1/projects/{project}/leader-chat/messages",
            headers=p["K"].headers,
            json={"message": "Câu hỏi của K"},
        )
        assert first.status_code == 200, first.text
        await _idle(c, project, p["K"].headers)
        # Hold the turn as if the Leader were still answering K.
        async with SqlAlchemyUnitOfWork() as uow:
            conversation = await uow.leader_chats.get_by_project(UUID(project))
            assert conversation is not None
            conversation.state = ChatState.THINKING
            await uow.leader_chats.update(conversation)
            await uow.commit()
        second = await c.post(
            f"/v1/projects/{project}/leader-chat/messages",
            headers=p["B"].headers,
            json={"message": "B chen vào"},
        )
    assert second.status_code == 409, second.text
    assert second.json()["code"] == "leader_still_replying"
    assert second.json()["params"]["turn_held_by"] == "Khoa Quản"


async def test_two_people_chat_with_one_agent_in_one_conversation():
    async with _client() as c:
        p = await team(c)
        ws = str(p["A"].personal_workspace_id)
        agent = await invite_agent(c, ws, p["B"].headers, name="Chung")
        await c.patch(
            f"/v1/workspaces/{ws}/mariuses/{agent['id']}/access",
            headers=p["B"].headers,
            json={"access": "workspace"},
        )
        url = f"/v1/workspaces/{ws}/mariuses/{agent['id']}/chat"
        for key in "AK":
            r = await c.post(
                f"{url}/messages", headers=p[key].headers, json={"message": f"Chào từ {key}"}
            )
            assert r.status_code == 200, r.text
            for _ in range(100):
                if (await c.get(url, headers=p[key].headers)).json()["state"] == "idle":
                    break
                await asyncio.sleep(0.05)
        final = (await c.get(url, headers=p["B"].headers)).json()
    people = [t for t in final["transcript"] if t["role"] == "patron"]
    assert [t["author_name"] for t in people] == ["An Chủ", "Khoa Quản"]


def test_the_agent_reads_who_said_each_line():
    ctx = AgentChatContext(
        agent_name="Chung",
        workspace_name="WS",
        message="Còn bạn?",
        author="Khoa Quản",
        history=[
            ChatTurn(role="patron", text="Chào", author="An Chủ"),
            ChatTurn(role="agent", text="Xin chào"),
        ],
    )
    prompt = build_agent_chat_prompt(ctx)
    assert "- From An Chủ: Chào" in prompt
    assert "- You: Xin chào" in prompt
    assert "From Khoa Quản:\nCòn bạn?" in prompt
    # A line written before people were named still reads as it used to.
    assert speaker(ChatTurn(role="patron", text="x")) == "Patron"
