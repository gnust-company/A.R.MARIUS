"""One step of a Workflow run: walk the graph from the start and see how far it can go (R9).

A walk is pure. It is handed the run's graph and every block result written so far, and it
answers with the rows to write and what to do next: wait for an Agent block, send one, or end the
run. The runner does the database work around it.

Walking from the start every time is what makes a restart safe. A block that finished is not run
again — its result is read back, outputs whole — so a server that stops in the middle of loop
iteration 2 picks up at iteration 2 the next time anything steps the run.

Values flow along the walk in a plain dict: block key → {port: value}. A port missing from a
block's dict carries nothing (a Condition's untaken branch, a block that was not reached); a
block whose input carries nothing is itself *not reached*, and so are the blocks after it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from armarius.domain.entities.automation import BlockResult, BlockStatus
from armarius.domain.services import workflow_blocks
from armarius.domain.services.workflow_blocks import BlockFailed, arrive, to_text
from armarius.domain.services.workflow_graph import (
    MAX_LOOP_ITEMS,
    Block,
    BlockType,
    Graph,
    Plan,
    in_ports,
    out_ports,
)

#: Longest value of one port kept in a block result's `input`, for the screen (data-model).
SHOWN_LIMIT = 64 * 1024


class StepCode:
    """Why a block or a run ended the way it did. Codes, never sentences (Constitution VII)."""

    BLOCK_FAILED = "block_failed"
    NO_OUTPUT_REACHED = "no_output_reached"
    LOOP_TRUNCATED = "loop_truncated"


@dataclass(frozen=True)
class Ask:
    """Send this Agent block's prompt to its place."""

    block: Block
    iteration: int
    prompt: str
    shown_input: dict[str, Any]


@dataclass(frozen=True)
class End:
    completed: bool
    output: str | None = None
    reason: str | None = None
    params: dict[str, Any] | None = None


@dataclass
class Outcome:
    writes: list[BlockResult] = field(default_factory=list)
    ask: Ask | None = None
    end: End | None = None  # neither ask nor end: an Agent block is still at work


@dataclass(frozen=True)
class RunFacts:
    automation_run_id: Any
    input_text: str | None
    payload: Any
    trigger_at: datetime
    timezone: str
    now: datetime


class _Stop(Exception):
    """The walk cannot go further this step."""


class Walk:
    def __init__(
        self,
        graph: Graph,
        plan: Plan,
        results: dict[tuple[str, int], BlockResult],
        facts: RunFacts,
        answers: dict[tuple[str, int], str] | None = None,
    ) -> None:
        self._g = graph
        self._plan = plan
        self._results = results
        self._facts = facts
        self._answers = answers or {}
        self._out = Outcome()
        self._ran: list[str] = []  # Output blocks, in the order they completed

    def go(self) -> Outcome:
        values: dict[str, dict[str, Any]] = {}
        try:
            for key in self._plan.steps:
                if key in self._plan.bodies:
                    self._loop(key, values)
                else:
                    self._block(key, 0, values)
        except _Stop:
            return self._out
        last = next((k for k in reversed(self._ran)), None)
        if last is None:
            self._out.end = End(False, reason=StepCode.NO_OUTPUT_REACHED)
        else:
            self._out.end = End(True, output=to_text(values[last].get("text")))
        return self._out

    # ── one block ────────────────────────────────────────────────────────────────────────

    def _block(self, key: str, iteration: int, values: dict[str, dict[str, Any]]) -> None:
        block = self._g.blocks[key]
        row = self._results.get((key, iteration))
        if row is not None:
            if (key, iteration) in self._answers:
                answer = self._answers[key, iteration]
                try:
                    if block.type == BlockType.ROUTER:
                        # Re-read the wire because the displayed input may be truncated.
                        given = self._inputs(block, values)
                        assert given is not None
                        row.output = {workflow_blocks.route(block.config, answer): given["value"]}
                    elif block.config.get("output_mode") == "json":
                        row.output = {
                            "result": workflow_blocks.structured(block.config["fields"], answer)
                        }
                    else:
                        row.output = {"result": answer}
                    row.status = BlockStatus.COMPLETED
                except BlockFailed as exc:
                    row.status = BlockStatus.FAILED
                    row.reason_code = exc.code
                    row.reason_params = exc.params
            if row.status is BlockStatus.COMPLETED:
                values[key] = dict(row.output or {})
                if block.type == BlockType.OUTPUT:
                    self._ran.append(key)
                return
            if row.status is BlockStatus.NOT_REACHED:
                values[key] = {}
                return
            if row.status is BlockStatus.RUNNING:
                raise _Stop  # an Agent block, still at work
            self._fail(key, row.reason_code, row.reason_params)
        given = self._inputs(block, values)
        if given is None:
            values[key] = {}
            self._write(key, iteration, BlockStatus.NOT_REACHED)
            return
        shown = _shown(given)
        if block.type in (BlockType.AGENT, BlockType.ROUTER):
            prompt = workflow_blocks.llm_prompt(block, given)
            self._out.ask = Ask(block, iteration, prompt, shown)
            raise _Stop
        try:
            out = workflow_blocks.run_block(
                block,
                given,
                now=self._facts.now,
                timezone=self._facts.timezone,
                run_text=self._facts.input_text,
                run_payload=self._facts.payload,
                run_at=self._facts.trigger_at,
            )
        except BlockFailed as exc:
            self._write(
                key, iteration, BlockStatus.FAILED, input=shown, reason=exc.code, params=exc.params
            )
            self._fail(key, exc.code, exc.params)
        values[key] = out
        self._write(key, iteration, BlockStatus.COMPLETED, input=shown, output=out)
        if block.type == BlockType.OUTPUT:
            self._ran.append(key)

    def _inputs(self, block: Block, values: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
        """What arrives at each input port, or None when any of them carries nothing."""
        wired = self._g.into(block.key)
        given: dict[str, Any] = {}
        for port, accepted in in_ports(block).items():
            if block.type == BlockType.LOOP and port == "collect":
                continue
            edge = wired[port][0]
            source = values.get(edge.from_block, {})
            if edge.from_port not in source:
                return None
            made = out_ports(self._g.blocks[edge.from_block])[edge.from_port]
            given[port] = arrive(source[edge.from_port], made, accepted)
        return given

    # ── a loop ───────────────────────────────────────────────────────────────────────────

    def _loop(self, key: str, values: dict[str, dict[str, Any]]) -> None:
        body = self._plan.bodies[key]
        row = self._results.get((key, 0))
        if row is not None and row.status is BlockStatus.COMPLETED:
            values[key] = dict(row.output or {})
            return
        if row is not None and row.status is BlockStatus.NOT_REACHED:
            values[key] = {}
            return
        if row is not None and row.status is BlockStatus.FAILED:
            self._fail(key, row.reason_code, row.reason_params)
        given = self._inputs(self._g.blocks[key], values)
        if given is None:
            values[key] = {}
            self._write(key, 0, BlockStatus.NOT_REACHED)
            for b in body:
                if (b, 0) not in self._results:
                    self._write(b, 0, BlockStatus.NOT_REACHED)
            return
        items = [to_text(v) for v in given["list"]]
        kept = items[:MAX_LOOP_ITEMS]
        if row is None:
            self._write(key, 0, BlockStatus.RUNNING, input=_shown(given))
        collect = self._g.into(key)["collect"][0]
        done: list[str] = []
        for i, item in enumerate(kept):
            inner = dict(values)
            inner[key] = {"item": item}
            for b in body:
                self._block(b, i, inner)
            back = inner.get(collect.from_block, {})
            if collect.from_port in back:
                done.append(to_text(back[collect.from_port]))
        if not kept:
            for b in body:
                if (b, 0) not in self._results:
                    self._write(b, 0, BlockStatus.NOT_REACHED)
        out = {"done": done}
        values[key] = out
        cut = len(items) > len(kept)
        self._write(
            key,
            0,
            BlockStatus.COMPLETED,
            input=_shown(given),
            output=out,
            reason=StepCode.LOOP_TRUNCATED if cut else None,
            params={"total": str(len(items)), "kept": str(len(kept))} if cut else None,
            keep_start=row,
        )

    # ── bookkeeping ──────────────────────────────────────────────────────────────────────

    def _write(
        self,
        key: str,
        iteration: int,
        status: BlockStatus,
        *,
        input: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        reason: str | None = None,
        params: dict[str, Any] | None = None,
        keep_start: BlockResult | None = None,
    ) -> None:
        now = self._facts.now
        result = BlockResult(
            automation_run_id=self._facts.automation_run_id,
            block_key=key,
            iteration=iteration,
            status=status,
            input=input,
            output=output,
            reason_code=reason,
            reason_params=params,
            started_at=keep_start.started_at if keep_start and keep_start.started_at else now,
            finished_at=None if status is BlockStatus.RUNNING else now,
        )
        self._results[(key, iteration)] = result
        self._out.writes.append(result)

    def _fail(self, key: str, code: str | None, params: Any) -> None:
        self._out.end = End(
            False,
            reason=StepCode.BLOCK_FAILED,
            params={"block": key, "code": code or "unknown", **dict(params or {})},
        )
        raise _Stop


def _shown(given: dict[str, Any]) -> dict[str, Any]:
    """The inputs as the screen shows them: each text cut at 64 KiB, with a flag when cut."""
    shown: dict[str, Any] = {}
    cut: list[str] = []
    for port, value in given.items():
        if isinstance(value, str) and len(value) > SHOWN_LIMIT:
            shown[port] = value[:SHOWN_LIMIT]
            cut.append(port)
        else:
            shown[port] = value
    if cut:
        shown["_truncated"] = cut
    return shown
