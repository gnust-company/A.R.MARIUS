"""Helpers for automation tests (spec 006, T003).

- `a_basic_automation`: one Basic automation for one person, made through the real door so a
  test starts where a person would.
- `ScriptedAdapter`: a runtime that says exactly the messages it was given, then completes,
  fails, or says nothing at all — the three endings an automation run has to read (R3).
- `SettableClock`: the time the scheduler sees, set and moved by the test (R4).
- `github_payload`: the sample `pull_request` / `push` bodies under `support/github/`.
- `machine_of`, `take`, `report`: the machine behind a place asking for work, then saying what
  the agent said and how the run ended — the daemon's own doors, driven by the test.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from httpx import AsyncClient

from armarius.application.ports.adapter import (
    AdapterCapabilities,
    Diagnostics,
    ExecContext,
    ExecResult,
    MariusAdapter,
)
from armarius.domain.entities.run import RunStatus
from armarius.infrastructure.daemon.claim import GrantedRun, ReportedEvent
from armarius.infrastructure.daemon.enrollment import MachineIdentity
from armarius.shared.clock import utcnow

_GITHUB = Path(__file__).resolve().parent / "github"

SAID = "assistant.message"


async def a_basic_automation(
    client: AsyncClient,
    headers: dict[str, str],
    workspace_id: str | UUID,
    place_id: str | UUID,
    **overrides: Any,
) -> dict[str, Any]:
    """POST one Basic automation and return the body the door answered with."""
    body: dict[str, Any] = {
        "name": "Bản tin sáng",
        "kind": "basic",
        "place_id": str(place_id),
        "skill_ids": [],
        "options": {},
        "prompt": "Tóm tắt tin năng lượng mặt trời hôm nay.",
        "trigger_mode": "schedule",
        "cron": "0 8 * * 1-5",
        "timezone": "Asia/Ho_Chi_Minh",
    }
    body.update(overrides)
    r = await client.post(
        f"/v1/workspaces/{workspace_id}/automations", headers=headers, json=body
    )
    assert r.status_code == 201, r.text
    return r.json()


@dataclass
class Ending:
    """How one scripted turn ends: what the agent says, then how the run closes."""

    messages: list[str] = field(default_factory=list)
    status: RunStatus = RunStatus.COMPLETED


class ScriptedAdapter(MariusAdapter):
    """Says what it is told, in order, one `assistant.message` event per message.

    Each `execute` takes the next `Ending` off the script; with the script empty it completes
    having said nothing — the *silent* ending, which an automation must show as an empty result
    rather than invent one (Edge Cases).
    """

    type = "scripted"
    capabilities = AdapterCapabilities(resumable=False, streaming=True, transport="fake")

    def __init__(self, *endings: Ending) -> None:
        self.script: list[Ending] = list(endings)
        self.seen: list[ExecContext] = []

    @classmethod
    def saying(cls, *messages: str) -> ScriptedAdapter:
        return cls(Ending(list(messages)))

    @classmethod
    def failing(cls, *messages: str) -> ScriptedAdapter:
        return cls(Ending(list(messages), RunStatus.FAILED))

    async def execute(self, ctx: ExecContext) -> ExecResult:
        self.seen.append(ctx)
        ending = self.script.pop(0) if self.script else Ending()
        for text in ending.messages:
            if ctx.on_event is not None:
                await ctx.on_event(SAID, {"text": text})
        error = "scripted failure" if ending.status is RunStatus.FAILED else None
        return ExecResult(status=ending.status, error=error)

    async def test_environment(self, config: dict) -> Diagnostics:
        return Diagnostics(ok=True, detail="scripted")


class SettableClock:
    """A clock a test sets and moves. Called like `utcnow`."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or utcnow()

    def __call__(self) -> datetime:
        return self.now

    def set(self, moment: datetime) -> None:
        self.now = moment

    def advance(self, **delta: float) -> datetime:
        self.now = self.now + timedelta(**delta)
        return self.now


def github_payload(name: str) -> dict[str, Any]:
    """`pull_request_opened`, `pull_request_closed` or `push`."""
    return json.loads((_GITHUB / f"{name}.json").read_text(encoding="utf-8"))


async def machine_of(place_id: str | UUID) -> MachineIdentity:
    """The machine a place sits on, as the claim door knows it."""
    from uuid import uuid4

    from armarius.infrastructure.daemon.models import WorkplaceModel
    from armarius.infrastructure.database.engine import get_sessionmaker

    async with get_sessionmaker()() as session:
        place = await session.get(WorkplaceModel, UUID(str(place_id)))
        assert place is not None, "no such place"
        return MachineIdentity(
            machine_id=place.machine_id,
            owner_user_id=uuid4(),
            workspace_ids=frozenset({place.workspace_id}),
            token_expires_at=None,
        )


async def take(place_id: str | UUID, *, slots: int = 4) -> list[GrantedRun]:
    """The machine behind `place_id` asks for work at that place."""
    from armarius.main import app

    machine = await machine_of(place_id)
    return await app.state.container.daemon_claims.claim(
        machine, workplace_ids=[UUID(str(place_id))], free_slots=slots
    )


async def report(
    place_id: str | UUID,
    granted: GrantedRun,
    *messages: str,
    status: RunStatus = RunStatus.COMPLETED,
    error: str = "",
) -> None:
    """The machine starts the run, writes one `assistant.message` per message, and ends it."""
    from armarius.main import app

    claims = app.state.container.daemon_claims
    machine = await machine_of(place_id)
    await claims.start(machine, granted.run_id)
    events = [
        ReportedEvent(seq=granted.first_seq + i, type=SAID, payload={"text": text})
        for i, text in enumerate(messages)
    ]
    if events:
        await claims.record(machine, granted.run_id, events)
    await claims.finish(machine, granted.run_id, status=status, error=error)


async def a_webhook_automation(
    client: AsyncClient,
    headers: dict[str, str],
    workspace_id: str | UUID,
    place_id: str | UUID,
    **overrides: Any,
) -> tuple[dict[str, Any], str]:
    """A Basic automation in webhook mode, and the path its webhook answers on."""
    made = await a_basic_automation(
        client, headers, workspace_id, place_id, trigger_mode="webhook", cron=None, **overrides
    )
    r = await client.get(f"/v1/automations/{made['id']}/secrets/webhook", headers=headers)
    assert r.status_code == 200, r.text
    return made, r.json()["url_path"]


async def a_workflow(
    client: AsyncClient,
    headers: dict[str, str],
    workspace_id: str | UUID,
    **overrides: Any,
) -> dict[str, Any]:
    """POST one empty Workflow (paused, `not_enabled_yet`) and return the door's answer."""
    body: dict[str, Any] = {
        "name": "Tóm tắt từng dòng",
        "kind": "workflow",
        "trigger_mode": "schedule",
        "cron": "0 8 * * 1-5",
        "timezone": "Asia/Ho_Chi_Minh",
    }
    body.update(overrides)
    r = await client.post(
        f"/v1/workspaces/{workspace_id}/automations", headers=headers, json=body
    )
    assert r.status_code == 201, r.text
    return r.json()


def wf_block(key: str, type_: str, **config: Any) -> dict[str, Any]:
    return {"key": key, "type": type_, "position": {"x": 0, "y": 0}, "config": config}


def wf_wire(a: str, ap: str, b: str, bp: str) -> dict[str, Any]:
    return {"from": {"block": a, "port": ap}, "to": {"block": b, "port": bp}}


def wf_agent(key: str, place_id: str | UUID, prompt: str, **more: Any) -> dict[str, Any]:
    return wf_block(
        key, "agent", place_id=str(place_id), skill_ids=[], options={}, prompt=prompt, **more
    )


def lines_graph(place_id: str | UUID) -> dict[str, Any]:
    """Input → Extract (split by line) → Loop(Agent) → Join → Output: the shape of Q14/Q15."""
    return {
        "schema": 1,
        "blocks": [
            wf_block("in", "input"),
            wf_block("lines", "extract", mode="split", separator="\\n"),
            wf_block("each", "loop"),
            wf_agent("sum", place_id, "Summarise this line in one sentence: {{line}}"),
            wf_block("all", "join"),
            wf_block("out", "output"),
        ],
        "edges": [
            wf_wire("in", "text", "lines", "value"),
            wf_wire("lines", "result", "each", "list"),
            wf_wire("each", "item", "sum", "line"),
            wf_wire("sum", "result", "each", "collect"),
            wf_wire("each", "done", "all", "values"),
            wf_wire("all", "text", "out", "text"),
        ],
    }
