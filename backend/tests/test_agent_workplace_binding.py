"""An agent is put somewhere when it is created, and it stays there (T039–T041, FR-007, FR-007f).

This is the join the whole feature hangs off. A run is handed to a machine because an agent
was assigned it, and the machine is found by asking where that agent works — so an agent with
nowhere to work is an agent no work can ever reach. The requirement closes that by refusing
to create one at all: the attachment is written in the same transaction as the agent, and the
create flow has no path that leaves it blank.

Two rules the tests below circle:

  * **Chosen once.** There is no route, use case or repository method that moves an agent
    afterwards (FR-007). Replacing the agent is a person's decision, not the system's.
  * **Shared, not owned.** One workplace holds as many agents as the patron wants (FR-007a) —
    a machine has one copy of each CLI, so the opposite rule would cap a machine at one agent
    per CLI kind.

Everything runs against the real app: real routes, real container, real error handlers.
"""

from __future__ import annotations

import inspect
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from armarius.domain.repositories.repositories import PlacementRepository
from armarius.infrastructure.daemon.liveness import DaemonLivenessProbe
from armarius.infrastructure.daemon.models import (
    AgentWorkplaceBindingModel,
    MachineWorkspaceModel,
    WorkplaceModel,
)
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.main import app
from tests.support.agents import (
    invite_agent,
    ready_workplace,
)

pytestmark = pytest.mark.anyio


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _patron(c: AsyncClient, email: str) -> tuple[dict, str]:
    """One signed-in person with their own workspace. Returns their headers and workspace."""
    registered = await c.post(
        "/auth/register",
        json={"email": email, "full_name": "Patron", "password": "password1234"},
    )
    assert registered.status_code == 201, registered.text
    headers = {"Authorization": f"Bearer {registered.json()['tokens']['access_token']}"}
    workspaces = await c.get("/v1/workspaces", headers=headers)
    return headers, workspaces.json()[0]["id"]


async def _invite_raw(
    c: AsyncClient, ws_id: str, h: dict, body: dict
) -> tuple[int, dict]:
    """Post an invite exactly as given — no helper filling anything in."""
    r = await c.post(f"/v1/workspaces/{ws_id}/mariuses", headers=h, json=body)
    return r.status_code, (r.json() if r.content else {})


async def _binding_of(marius_id: str) -> AgentWorkplaceBindingModel | None:
    async with get_sessionmaker()() as s:
        return await s.get(AgentWorkplaceBindingModel, UUID(marius_id))


# ── the attachment is written, once, with the agent ──────────────────────────


async def test_creating_an_agent_attaches_it_to_the_chosen_workplace() -> None:
    async with _client() as c:
        h, ws = await _patron(c, "bind-basic@armarius.dev")
        workplace = await ready_workplace(ws, cli_kind="claude_code")

        agent = await invite_agent(c, ws, h, name="Marin", workplace_id=workplace)

    row = await _binding_of(agent["id"])
    assert row is not None, "an agent was created with nowhere to work"
    assert str(row.workplace_id) == workplace
    assert str(row.workspace_id) == ws


async def test_an_invite_with_no_workplace_is_refused_and_creates_nothing() -> None:
    """The field has no default. Leaving it out is the state FR-007f abolishes."""
    async with _client() as c:
        h, ws = await _patron(c, "bind-blank@armarius.dev")
        await ready_workplace(ws)

        status, _ = await _invite_raw(
            c,
            ws,
            h,
            {
                "name": "Nowhere",
                "adapter_type": "echo",
            },
        )
        assert status == 422, "an agent with no workplace was accepted"

        directory = await c.get(f"/v1/workspaces/{ws}/mariuses", headers=h)
        # Asked as *did the refusal create anybody*, not as *is this workspace empty*: every
        # workspace now comes with its own host agent (FR-110), which nothing here invited.
        made = [m["name"] for m in directory.json() if m["role"] != "Workspace Agent"]
        assert made == [], "a refused invite still left an agent behind"


async def test_another_workspaces_workplace_reads_as_not_there() -> None:
    """404 and not 403: confirming the id exists is itself the leak (Constitution I)."""
    async with _client() as c:
        stranger_h, stranger_ws = await _patron(c, "bind-stranger@armarius.dev")
        theirs = await ready_workplace(stranger_ws)

        h, ws = await _patron(c, "bind-mine@armarius.dev")
        status, body = await _invite_raw(
            c,
            ws,
            h,
            {
                "name": "Trespasser",
                "adapter_type": "echo",
                "workplace_id": theirs,
            },
        )

        assert status == 404, body
        assert body.get("code") == "placement_not_found"
        # The same answer an id that never existed gets — that is the point.
        missing = await _invite_raw(
            c,
            ws,
            h,
            {
                "name": "Ghost",
                "adapter_type": "echo",
                "workplace_id": str(uuid4()),
            },
        )
        assert missing == (404, body)

        directory = await c.get(f"/v1/workspaces/{ws}/mariuses", headers=h)
        assert [m["name"] for m in directory.json() if m["role"] != "Workspace Agent"] == []


async def test_a_workplace_that_cannot_work_is_refused_with_its_reason() -> None:
    """Different from *not found*: this one is the patron's, and they can go and fix it."""
    async with _client() as c:
        h, ws = await _patron(c, "bind-notready@armarius.dev")
        workplace = await ready_workplace(ws)
        async with get_sessionmaker()() as s:
            row = await s.get(WorkplaceModel, UUID(workplace))
            assert row is not None
            row.ready = False
            row.not_ready_reason = "cli_removed"
            await s.commit()

        status, body = await _invite_raw(
            c,
            ws,
            h,
            {
                "name": "Stillborn",
                "adapter_type": "echo",
                "workplace_id": workplace,
            },
        )

        assert status == 400, body
        assert body.get("code") == "placement_not_ready"
        # The reason travels as a code the screen can word, never as a finished sentence.
        assert body.get("params", {}).get("reason") == "cli_removed"

        directory = await c.get(f"/v1/workspaces/{ws}/mariuses", headers=h)
        assert [m["name"] for m in directory.json() if m["role"] != "Workspace Agent"] == []


async def test_many_agents_share_one_workplace() -> None:
    """FR-007a. A machine holds one copy of each CLI; one agent per CLI would be the cap."""
    async with _client() as c:
        h, ws = await _patron(c, "bind-shared@armarius.dev")
        workplace = await ready_workplace(ws)

        first = await invite_agent(c, ws, h, name="Alice", workplace_id=workplace)
        second = await invite_agent(c, ws, h, name="Bob", workplace_id=workplace)

    for agent in (first, second):
        row = await _binding_of(agent["id"])
        assert row is not None and str(row.workplace_id) == workplace


# ── the attachment cannot be changed ─────────────────────────────────────────


def test_nothing_in_the_port_can_move_an_agent() -> None:
    """FR-007 says the attachment is fixed, so the port offers no way to change it.

    A shape check rather than a behaviour one, because the behaviour being asserted is the
    absence of a behaviour: the day someone adds `move`, this is what says no.
    """
    offered = {
        name
        for name, _ in inspect.getmembers(PlacementRepository, inspect.isfunction)
        if not name.startswith("_")
    }
    # `placed_at` is on the list on purpose and it reads only: it answers where an agent
    # already is, which is the question liveness asks every tick. Nothing in it writes, so
    # it cannot become the move FR-007 forbids.
    # `let_go_of_runs` stops holding runs for a suspended agent (spec 005 FR-016); it touches
    # no binding, so it moves nobody.
    # `open_for_new_workspace` adds places to a workspace its owner just made (spec 004
    # FR-006); new places have nobody on them, so it moves nobody either.
    # `reattach_virtual` is the one deliberate exception (spec 006 FR-011): it moves only the
    # virtual agent of an automation — nobody seated it, nobody mentions it, and where it runs is
    # a setting of its automation — and refuses every other agent. The test below holds that.
    assert offered == {
        "get",
        "attach",
        "placed_at",
        "let_go_of_runs",
        "open_for_new_workspace",
        "reattach_virtual",
    }, (
        "PlacementRepository grew a method. If it moves an agent between workplaces it "
        "breaks FR-007; if it does not, add it here on purpose."
    )


async def test_a_second_attachment_for_the_same_agent_is_refused() -> None:
    async with _client() as c:
        h, ws = await _patron(c, "bind-twice@armarius.dev")
        elsewhere = await ready_workplace(ws, cli_kind="gemini", machine_name="other-box")
        agent = await invite_agent(c, ws, h, name="Marin")

    from armarius.shared.errors import Conflict

    async with app.state.container.uow_factory() as uow:
        with pytest.raises(Conflict):
            await uow.placements.attach(UUID(agent["id"]), UUID(ws), UUID(elsewhere))


async def test_only_a_virtual_agent_can_be_moved_and_an_ordinary_one_never() -> None:
    """The exception above is as narrow as it says (spec 006 FR-011): an agent a person made
    keeps its place for life (FR-007), whatever calls the port."""
    async with _client() as c:
        h, ws = await _patron(c, "bind-move@armarius.dev")
        elsewhere = await ready_workplace(ws, cli_kind="gemini", machine_name="other-box")
        agent = await invite_agent(c, ws, h, name="Marin")

    from armarius.shared.errors import Conflict

    async with app.state.container.uow_factory() as uow:
        with pytest.raises(Conflict):
            await uow.placements.reattach_virtual(UUID(agent["id"]), UUID(ws), UUID(elsewhere))
    kept = await _binding_of(agent["id"])
    assert kept is not None and str(kept.workplace_id) != elsewhere


async def test_the_attachment_survives_the_cli_being_uninstalled() -> None:
    """The workplace turns not-ready and keeps its id, so the attachment still points home.

    This is why a vanished CLI is never a deleted row (FR-033): deleting it would leave every
    agent that lived there attached to nothing, and nothing can never be repaired.
    """
    async with _client() as c:
        h, ws = await _patron(c, "bind-uninstall@armarius.dev")
        workplace = await ready_workplace(ws, cli_kind="claude_code")
        agent = await invite_agent(c, ws, h, name="Marin", workplace_id=workplace)

    async with get_sessionmaker()() as s:
        row = await s.get(WorkplaceModel, UUID(workplace))
        assert row is not None
        row.ready = False
        row.not_ready_reason = "cli_removed"
        await s.commit()

    kept = await _binding_of(agent["id"])
    assert kept is not None and str(kept.workplace_id) == workplace


# ── the list a person picks from ─────────────────────────────────────────────


async def test_the_picker_lists_only_ready_workplaces_with_their_machine() -> None:
    async with _client() as c:
        h, ws = await _patron(c, "list-ready@armarius.dev")
        usable = await ready_workplace(ws, cli_kind="claude_code", machine_name="thinkpad")
        broken = await ready_workplace(ws, cli_kind="gemini", machine_name="desktop")
        async with get_sessionmaker()() as s:
            row = await s.get(WorkplaceModel, UUID(broken))
            assert row is not None
            row.ready = False
            row.not_ready_reason = "link_unsupported"
            await s.commit()

        listed = await c.get(f"/v1/workspaces/{ws}/workplaces", headers=h)

        assert listed.status_code == 200, listed.text
        assert listed.json() == [
            {
                "id": usable,
                "cli_kind": "claude_code",
                "machine_name": "thinkpad",
                # Nothing to pick: cái máy này khai khả năng mà không khai lựa chọn nào
                # (T039g, FR-007k). Rỗng là chuyện thường — agent ở đó chạy bằng mặc định
                # của chính tool — nên nó phải có mặt trong hình dạng, không phải vắng.
                "options": [],
                # The caller's own machine (spec 005 FR-026): nobody else's to warn about.
                "machine_owner_name": "",
                "on_someone_elses_machine": False,
            }
        ]


async def test_the_picker_is_empty_rather_than_angry_when_no_machine_is_linked() -> None:
    """Nothing is wrong — there is simply nowhere to put an agent yet. The screen says so."""
    async with _client() as c:
        h, ws = await _patron(c, "list-empty@armarius.dev")

        listed = await c.get(f"/v1/workspaces/{ws}/workplaces", headers=h)

        assert listed.status_code == 200
        assert listed.json() == []


async def test_the_picker_never_shows_another_persons_machines() -> None:
    async with _client() as c:
        _stranger_h, stranger_ws = await _patron(c, "list-theirs@armarius.dev")
        await ready_workplace(stranger_ws, machine_name="not-yours")

        h, _ws = await _patron(c, "list-ours@armarius.dev")
        peeked = await c.get(f"/v1/workspaces/{stranger_ws}/workplaces", headers=h)

        assert peeked.status_code == 404, peeked.text


# ── what a delete takes with it ──────────────────────────────────────────────


async def test_deleting_an_agent_releases_its_workplace_and_leaves_it_standing() -> None:
    """The workplace belongs to the machine and is shared (FR-007a); one agent leaving is
    not a reason to take it away from the others."""
    async with _client() as c:
        h, ws = await _patron(c, "del-agent@armarius.dev")
        workplace = await ready_workplace(ws)
        leaving = await invite_agent(c, ws, h, name="Leaver", workplace_id=workplace)
        staying = await invite_agent(c, ws, h, name="Stayer", workplace_id=workplace)

        removed = await c.delete(
            f"/v1/workspaces/{ws}/mariuses/{leaving['id']}", headers=h
        )
        assert removed.status_code in (200, 204), removed.text

    assert await _binding_of(leaving["id"]) is None
    assert await _binding_of(staying["id"]) is not None
    async with get_sessionmaker()() as s:
        assert await s.get(WorkplaceModel, UUID(workplace)) is not None


async def test_deleting_a_workspace_takes_its_side_of_its_machines_with_it() -> None:
    """Its workplaces, bindings and the rows saying a machine serves it go; the machine is
    its owner's and stays (spec 004 data-model §1)."""
    async with _client() as c:
        h, _first = await _patron(c, "del-ws@armarius.dev")
        # A person's last workspace cannot be deleted, so this one is a second.
        made = await c.post("/v1/workspaces", headers=h, json={"name": "Scratch"})
        ws = made.json()["id"]
        workplace = await ready_workplace(ws)
        await invite_agent(c, ws, h, name="Marin", workplace_id=workplace)

        deleted = await c.delete(f"/v1/workspaces/{ws}", headers=h)
        assert deleted.status_code == 204, deleted.text

    async with get_sessionmaker()() as s:
        left_over = {
            "workplaces": (
                await s.execute(
                    select(WorkplaceModel).where(
                        WorkplaceModel.workspace_id == UUID(ws)
                    )
                )
            ).scalars().all(),
            # The machines stay (spec 004: a machine is its owner's, serving other
            # workspaces too); what goes is the record of them serving this one.
            "machines serving it": (
                await s.execute(
                    select(MachineWorkspaceModel).where(
                        MachineWorkspaceModel.workspace_id == UUID(ws)
                    )
                )
            ).scalars().all(),
            "bindings": (
                await s.execute(
                    select(AgentWorkplaceBindingModel).where(
                        AgentWorkplaceBindingModel.workspace_id == UUID(ws)
                    )
                )
            ).scalars().all(),
        }
    assert all(not rows for rows in left_over.values()), left_over


# ── an agent with nowhere to work is offline, not an error ───────────────────


async def test_an_agent_with_no_workplace_is_offline_rather_than_a_silent_nothing() -> None:
    """The other half of T077, which needed `DaemonLivenessProbe` (T042) to be checkable.

    The create path cannot produce this state any more — that is what the tests above are
    for. What can produce it is everything else: a row that predates the rule, a restore
    from a partial backup, a hand-edited database. FR-007f says the answer in that case is
    already decided, and it is not an exception: the agent is offline, with a reason a
    person can read.
    """
    async with _client() as c:
        h, ws = await _patron(c, "bind-orphan@armarius.dev")
        workplace = await ready_workplace(ws)
        agent = await invite_agent(c, ws, h, name="Marin", workplace_id=workplace)

        async with app.state.container.uow_factory() as uow:
            marius = await uow.mariuses.get(UUID(agent["id"]))
        assert marius is not None
        assert await DaemonLivenessProbe(app.state.container.uow_factory).probe(marius)

        # Take the attachment away underneath it.
        async with get_sessionmaker()() as s:
            row = await s.get(AgentWorkplaceBindingModel, UUID(agent["id"]))
            assert row is not None
            await s.delete(row)
            await s.commit()

        assert not await DaemonLivenessProbe(app.state.container.uow_factory).probe(marius)

        shown = (await c.get(f"/v1/workspaces/{ws}/mariuses", headers=h)).json()[0]
        assert shown["offline_reason"] == "not_placed"


async def test_a_placed_agent_carries_no_reason_at_all() -> None:
    """There is no code for *fine*. A caller that had to tell a well code from an ill one
    would be doing the branching FR-006c exists to keep out of the layers above."""
    async with _client() as c:
        h, ws = await _patron(c, "bind-noreason@armarius.dev")
        workplace = await ready_workplace(ws)
        await invite_agent(c, ws, h, name="Marin", workplace_id=workplace)

        rows = (await c.get(f"/v1/workspaces/{ws}/mariuses", headers=h)).json()
        shown = next(m for m in rows if m["name"] == "Marin")
        assert shown["offline_reason"] is None
