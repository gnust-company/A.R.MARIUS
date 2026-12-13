"""Helpers for automation tests (spec 006, T003).

- `a_basic_automation`: one Basic automation for one person, made through the real door so a
  test starts where a person would.
- `ScriptedAdapter`: a runtime that says exactly the messages it was given, then completes,
  fails, or says nothing at all — the three endings an automation run has to read (R3).
- `SettableClock`: the time the scheduler sees, set and moved by the test (R4).
- `github_payload`: the sample `pull_request` / `push` bodies under `support/github/`.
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
