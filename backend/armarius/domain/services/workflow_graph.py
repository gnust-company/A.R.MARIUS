"""Workflow graphs: the ten blocks, their ports, and the check a graph passes before it goes live.

Spec 006, FR-030 – FR-036, research R9, contract `workflow-blocks.md`.

A graph is plain JSON (`schema: 1`): blocks with a stable `key`, and edges from one block's output
port to another block's input port. This module reads it, says what is wrong with it — as codes
tied to a block or an edge, never sentences (Constitution VII) — and, for a graph that passes,
works out the order a run walks it in.

It stays pure on purpose: whether a place may be used or a skill belongs to the workspace is a
question for the database, so the caller asks it and hands the answers in as two small functions.
The same check then serves saving a draft, enabling it, and showing its errors.

The one loop a graph may have is the Langflow kind: a Loop block hands each item out of `item`,
the body blocks run on it, and the body's last value comes back into `collect`. Any other cycle is
refused, and so is a loop inside another loop's body (one `iteration` number per block result).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import regex

SCHEMA = 1
#: Most blocks one workflow may have (FR-034).
MAX_BLOCKS = 40
#: Most items one Loop block runs its body for; the rest are cut (FR-034).
MAX_LOOP_ITEMS = 50
#: Most text ports a Join block may have.
MAX_JOIN_INPUTS = 10

KEY_PATTERN = re.compile(r"^[a-z0-9_]{1,32}$")
#: `{{name}}` in a prompt or a template. A name only: no expressions, no filters (R9).
VARIABLE_PATTERN = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]{0,31})\s*\}\}")
#: `a.b[0].c` — the whole JSON path language, written here, no library (R9).
_PATH_PART = re.compile(r"(?:^|\.)([A-Za-z_][A-Za-z0-9_\-]*)|\[(\d+)\]")


class PortType(StrEnum):
    TEXT = "text"
    LIST = "list"
    JSON = "json"


class BlockType(StrEnum):
    INPUT = "input"
    AGENT = "agent"
    ROUTER = "router"
    TEMPLATE = "template"
    CONDITION = "condition"
    EXTRACT = "extract"
    LOOP = "loop"
    JOIN = "join"
    DATETIME = "datetime"
    OUTPUT = "output"


CONDITION_OPERATORS = frozenset({"equals", "contains", "starts_with", "matches_regex", "is_empty"})
EXTRACT_MODES = frozenset({"json_path", "regex", "split"})
DATETIME_FORMATS = frozenset({"iso", "date", "datetime", "weekday"})


class GraphCode:
    """What can be wrong with a graph. The table in `workflow-blocks.md`, plus the shape checks."""

    SCHEMA_INVALID = "schema_invalid"
    BLOCK_INVALID = "block_invalid"
    TOO_MANY_BLOCKS = "too_many_blocks"
    INPUT_MISSING = "input_missing"
    INPUT_DUPLICATED = "input_duplicated"
    OUTPUT_MISSING = "output_missing"
    UNKNOWN_PORT = "unknown_port"
    PORT_OVERBOUND = "port_overbound"
    PORT_UNBOUND = "port_unbound"
    EDGE_TYPE_MISMATCH = "edge_type_mismatch"
    UNBOUND_VARIABLE = "unbound_variable"
    CYCLE_OUTSIDE_LOOP = "cycle_outside_loop"
    LOOP_BODY_ESCAPES = "loop_body_escapes"
    LOOP_NESTED = "loop_nested"
    PLACE_UNUSABLE = "place_unusable"
    SKILL_NOT_IN_WORKSPACE = "skill_not_in_workspace"
    INVALID_REGEX = "invalid_regex"


@dataclass(frozen=True)
class GraphError:
    code: str
    block: str | None = None
    edge: int | None = None  # the edge's index in the graph's `edges`
    params: Mapping[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code}
        if self.block is not None:
            out["block"] = self.block
        if self.edge is not None:
            out["edge"] = self.edge
        if self.params:
            out["params"] = dict(self.params)
        return out


@dataclass(frozen=True)
class Block:
    key: str
    type: str
    config: Mapping[str, Any]


@dataclass(frozen=True)
class Edge:
    index: int
    from_block: str
    from_port: str
    to_block: str
    to_port: str


@dataclass
class Graph:
    blocks: dict[str, Block]  # in the order the graph lists them
    edges: list[Edge]

    def into(self, key: str) -> dict[str, list[Edge]]:
        found: dict[str, list[Edge]] = {}
        for e in self.edges:
            if e.to_block == key:
                found.setdefault(e.to_port, []).append(e)
        return found

    def out_of(self, key: str) -> list[Edge]:
        return [e for e in self.edges if e.from_block == key]


@dataclass(frozen=True)
class Plan:
    """The order a run walks a valid graph in.

    `steps` is the top level: a block key, or a Loop block's key standing for the loop and its
    whole body. `bodies` gives each Loop block's body, itself in walking order.
    """

    steps: list[str]
    bodies: dict[str, list[str]]

    def loop_of(self, key: str) -> str | None:
        for loop, body in self.bodies.items():
            if key in body:
                return loop
        return None


#: Asked about each Agent block whose place needs checking: a reason code, or None when usable.
PlaceCheck = Callable[[Block], str | None]
#: Asked about each skill id an Agent block names: does it belong to the workspace?
SkillCheck = Callable[[str], bool]


class GraphInvalid(ValueError):
    """A graph a run was asked to walk did not pass the check. Enabling refuses such a graph,
    so reaching this means the live graph was changed behind the check's back."""

    def __init__(self, errors: list[GraphError]) -> None:
        super().__init__(", ".join(e.code for e in errors))
        self.errors = errors


# ── ports ────────────────────────────────────────────────────────────────────────────────


def variables_in(text: Any) -> list[str]:
    """The `{{names}}` a prompt or template uses, each once, in the order they first appear."""
    if not isinstance(text, str):
        return []
    return list(dict.fromkeys(VARIABLE_PATTERN.findall(text)))


def in_ports(block: Block) -> dict[str, frozenset[PortType]]:
    """Each input port and the types it takes before any change of type."""
    text = frozenset({PortType.TEXT})
    t = block.type
    if t == BlockType.AGENT:
        return {name: text for name in variables_in(block.config.get("prompt"))}
    if t == BlockType.TEMPLATE:
        return {name: text for name in variables_in(block.config.get("template"))}
    if t in (BlockType.CONDITION, BlockType.ROUTER):
        return {"value": text}
    if t == BlockType.EXTRACT:
        return {"value": frozenset(PortType)}
    if t == BlockType.LOOP:
        return {"list": frozenset({PortType.LIST}), "collect": text}
    if t == BlockType.JOIN:
        n = join_inputs(block)
        if n == 0:
            return {"values": frozenset({PortType.LIST})}
        return {f"t{i}": text for i in range(1, n + 1)}
    if t == BlockType.OUTPUT:
        return {"text": text}
    return {}


_RESERVED_ROUTES = frozenset({"else", "none"})


def out_ports(block: Block) -> dict[str, PortType]:
    t = block.type
    if t == BlockType.INPUT:
        return {"text": PortType.TEXT, "payload": PortType.JSON, "time": PortType.TEXT}
    if t == BlockType.AGENT:
        return {
            "result": PortType.JSON if block.config.get("output_mode") == "json" else PortType.TEXT
        }
    if t == BlockType.ROUTER:
        routes = block.config.get("routes")
        ports = (
            {
                r["name"]: PortType.TEXT
                for r in routes
                if isinstance(r, dict)
                and isinstance(r.get("name"), str)
                and r["name"]
                and r["name"] not in _RESERVED_ROUTES
            }
            if isinstance(routes, list)
            else {}
        )
        return {**ports, "else": PortType.TEXT}
    if t in (BlockType.TEMPLATE, BlockType.JOIN, BlockType.DATETIME):
        return {"text": PortType.TEXT}
    if t == BlockType.CONDITION:
        return {"true": PortType.TEXT, "false": PortType.TEXT}
    if t == BlockType.EXTRACT:
        mode = block.config.get("mode")
        kind = {"json_path": PortType.JSON, "split": PortType.LIST}.get(mode, PortType.TEXT)
        return {"result": kind}
    if t == BlockType.LOOP:
        return {"item": PortType.TEXT, "done": PortType.LIST}
    return {}


def join_inputs(block: Block) -> int:
    raw = block.config.get("inputs", 0)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else 0


def can_flow(source: PortType, accepted: frozenset[PortType]) -> bool:
    """The three changes of type a wire makes by itself: none, `list → text`, `json → text`.
    There is no `text → list` or `text → json`: that is what the Extract block is for."""
    return source in accepted or (
        PortType.TEXT in accepted and source in (PortType.LIST, PortType.JSON)
    )


def parse_path(path: str) -> list[str | int] | None:
    """`a.b[0].c` as its steps, or None when it cannot be read. An empty path is the value."""
    path = path.strip()
    steps: list[str | int] = []
    at = 0
    while at < len(path):
        m = _PATH_PART.match(path, at)
        if m is None or m.end() == at:
            return None
        if m.group(1) is not None:
            if at != 0 and path[at] != ".":
                return None
            steps.append(m.group(1))
        else:
            steps.append(int(m.group(2)))
        at = m.end()
    return steps


# ── reading ──────────────────────────────────────────────────────────────────────────────


def read(raw: Any) -> tuple[Graph, list[GraphError]]:
    """The graph, read as far as it can be, and what in its shape could not be read."""
    errors: list[GraphError] = []
    graph = Graph(blocks={}, edges=[])
    if not isinstance(raw, Mapping) or raw.get("schema") != SCHEMA:
        return graph, [GraphError(GraphCode.SCHEMA_INVALID)]
    blocks = raw.get("blocks", [])
    edges = raw.get("edges", [])
    if not isinstance(blocks, list) or not isinstance(edges, list):
        return graph, [GraphError(GraphCode.SCHEMA_INVALID)]
    for item in blocks:
        if not isinstance(item, Mapping):
            errors.append(GraphError(GraphCode.SCHEMA_INVALID))
            continue
        key = item.get("key")
        if not isinstance(key, str) or not KEY_PATTERN.match(key):
            errors.append(GraphError(GraphCode.BLOCK_INVALID, params={"field": "key"}))
            continue
        if key in graph.blocks:
            errors.append(GraphError(GraphCode.BLOCK_INVALID, key, params={"field": "key"}))
            continue
        config = item.get("config") or {}
        if not isinstance(config, Mapping):
            config = {}
            errors.append(GraphError(GraphCode.BLOCK_INVALID, key, params={"field": "config"}))
        graph.blocks[key] = Block(key=key, type=str(item.get("type")), config=dict(config))
    for index, item in enumerate(edges):
        ends = _ends(item)
        if ends is None:
            errors.append(GraphError(GraphCode.SCHEMA_INVALID, edge=index))
            continue
        graph.edges.append(Edge(index, *ends))
    return graph, errors


def _ends(item: Any) -> tuple[str, str, str, str] | None:
    if not isinstance(item, Mapping):
        return None
    a, b = item.get("from"), item.get("to")
    if not isinstance(a, Mapping) or not isinstance(b, Mapping):
        return None
    parts = (a.get("block"), a.get("port"), b.get("block"), b.get("port"))
    if not all(isinstance(p, str) and p for p in parts):
        return None
    return parts  # type: ignore[return-value]


# ── the check ────────────────────────────────────────────────────────────────────────────


def check(
    raw: Any,
    *,
    place_check: PlaceCheck | None = None,
    skill_check: SkillCheck | None = None,
) -> list[GraphError]:
    """Everything wrong with a graph, each tied to a block or an edge (FR-036). Empty = valid."""
    graph, errors = read(raw)
    if errors and not graph.blocks:
        return errors
    errors += _check_blocks(graph, place_check, skill_check)
    errors += _check_edges(graph)
    errors += _check_structure(graph)
    return errors


def plan(raw: Any) -> Plan:
    """The walking order of a valid graph. Raises `GraphInvalid` for one that is not."""
    errors = check(raw)
    if errors:
        raise GraphInvalid(errors)
    graph, _ = read(raw)
    return _plan(graph, _bodies(graph))


def _check_blocks(
    graph: Graph, place_check: PlaceCheck | None, skill_check: SkillCheck | None
) -> list[GraphError]:
    errors: list[GraphError] = []
    if len(graph.blocks) > MAX_BLOCKS:
        errors.append(GraphError(GraphCode.TOO_MANY_BLOCKS, params={"most": str(MAX_BLOCKS)}))
    kinds = [b.type for b in graph.blocks.values()]
    if kinds.count(BlockType.INPUT) == 0:
        errors.append(GraphError(GraphCode.INPUT_MISSING))
    for b in [b for b in graph.blocks.values() if b.type == BlockType.INPUT][1:]:
        errors.append(GraphError(GraphCode.INPUT_DUPLICATED, b.key))
    if kinds.count(BlockType.OUTPUT) == 0:
        errors.append(GraphError(GraphCode.OUTPUT_MISSING))
    for b in graph.blocks.values():
        errors += _check_config(b, place_check, skill_check)
    return errors


def _valid_entries(entries: Any, *, routes: bool) -> bool:
    low, high = (2, 8) if routes else (1, 20)
    if not isinstance(entries, list) or not low <= len(entries) <= high:
        return False
    seen = set(_RESERVED_ROUTES) if routes else set()
    for entry in entries:
        if not isinstance(entry, dict):
            return False
        name = entry.get("name")
        if (
            not isinstance(name, str)
            or not re.fullmatch("[a-z][a-z0-9_]{0,31}", name)
            or name in seen
        ):
            return False
        seen.add(name)
        desc = entry.get("description", "")
        if not isinstance(desc, str) or len(desc) > 500:
            return False
        if not routes:
            if entry.get("type") not in ("text", "boolean", "number"):
                return False
            if any(not isinstance(entry.get(k, False), bool) for k in ("list", "required")):
                return False
    return True


def _check_config(
    b: Block, place_check: PlaceCheck | None, skill_check: SkillCheck | None
) -> list[GraphError]:
    def bad(name: str) -> GraphError:
        return GraphError(GraphCode.BLOCK_INVALID, b.key, params={"field": name})

    c = b.config
    if b.type not in BlockType.__members__.values():
        return [bad("type")]
    if b.type in (BlockType.AGENT, BlockType.ROUTER):
        found: list[GraphError] = []
        if b.type == BlockType.ROUTER:
            if not _valid_entries(c.get("routes"), routes=True):
                found.append(bad("routes"))
            instructions = c.get("instructions", "")
            if not isinstance(instructions, str) or len(instructions) > 2000:
                found.append(bad("instructions"))
            if "skill_ids" in c:
                found.append(bad("skill_ids"))
        else:
            if not isinstance(c.get("prompt"), str) or not c["prompt"].strip():
                found.append(bad("prompt"))
            mode = c.get("output_mode", "text")
            if mode not in ("text", "json"):
                found.append(bad("output_mode"))
            if mode == "json" and not _valid_entries(c.get("fields"), routes=False):
                found.append(bad("fields"))
        if not isinstance(c.get("place_id"), str) or not c["place_id"]:
            found.append(bad("place_id"))
        elif place_check is not None and (reason := place_check(b)) is not None:
            found.append(GraphError(GraphCode.PLACE_UNUSABLE, b.key, params={"reason": reason}))
        skills = c.get("skill_ids", []) if b.type == BlockType.AGENT else []
        if not isinstance(skills, list) or not all(isinstance(s, str) for s in skills):
            found.append(bad("skill_ids"))
        elif skill_check is not None:
            found += [
                GraphError(GraphCode.SKILL_NOT_IN_WORKSPACE, b.key, params={"skill": s})
                for s in skills
                if not skill_check(s)
            ]
        if not isinstance(c.get("options", {}), Mapping):
            found.append(bad("options"))
        return found
    if b.type == BlockType.TEMPLATE and not isinstance(c.get("template", ""), str):
        return [bad("template")]
    if b.type == BlockType.CONDITION:
        operator = c.get("operator")
        if operator not in CONDITION_OPERATORS:
            return [bad("operator")]
        if operator != "is_empty" and not isinstance(c.get("operand", ""), str):
            return [bad("operand")]
        if operator == "matches_regex":
            return _regex_error(b, c.get("operand", ""))
        return []
    if b.type == BlockType.EXTRACT:
        mode = c.get("mode")
        if mode not in EXTRACT_MODES:
            return [bad("mode")]
        if mode == "regex":
            return _regex_error(b, c.get("pattern"))
        if mode == "json_path":
            path = c.get("path", "")
            return [] if isinstance(path, str) and parse_path(path) is not None else [bad("path")]
        separator = c.get("separator", "\\n")
        return [] if isinstance(separator, str) and separator else [bad("separator")]
    if b.type == BlockType.JOIN:
        n = c.get("inputs", 0)
        if n != join_inputs(b) or not 0 <= n <= MAX_JOIN_INPUTS or n == 1:
            return [bad("inputs")]
        return [] if isinstance(c.get("separator", ""), str) else [bad("separator")]
    if b.type == BlockType.DATETIME and c.get("format", "iso") not in DATETIME_FORMATS:
        return [bad("format")]
    return []


def _regex_error(b: Block, pattern: Any) -> list[GraphError]:
    if not isinstance(pattern, str) or not pattern:
        return [GraphError(GraphCode.INVALID_REGEX, b.key)]
    try:
        regex.compile(pattern)
    except (regex.error, ValueError, OverflowError):
        return [GraphError(GraphCode.INVALID_REGEX, b.key)]
    return []


def _check_edges(graph: Graph) -> list[GraphError]:
    errors: list[GraphError] = []
    for e in graph.edges:
        src, dst = graph.blocks.get(e.from_block), graph.blocks.get(e.to_block)
        if src is None or dst is None:
            errors.append(GraphError(GraphCode.UNKNOWN_PORT, edge=e.index))
            continue
        made = out_ports(src).get(e.from_port)
        takes = in_ports(dst).get(e.to_port)
        if made is None or takes is None:
            errors.append(GraphError(GraphCode.UNKNOWN_PORT, dst.key, e.index))
        elif not can_flow(made, takes):
            errors.append(
                GraphError(
                    GraphCode.EDGE_TYPE_MISMATCH,
                    dst.key,
                    e.index,
                    {"from": str(made), "to": "|".join(sorted(takes))},
                )
            )
    for b in graph.blocks.values():
        wired = graph.into(b.key)
        for edges in wired.values():
            for extra in edges[1:]:
                errors.append(GraphError(GraphCode.PORT_OVERBOUND, b.key, extra.index))
        for port in in_ports(b):
            if port in wired:
                continue
            if b.type in (BlockType.AGENT, BlockType.TEMPLATE):
                errors.append(
                    GraphError(GraphCode.UNBOUND_VARIABLE, b.key, params={"variable": port})
                )
            else:
                errors.append(GraphError(GraphCode.PORT_UNBOUND, b.key, params={"port": port}))
    return errors


def _usable_edges(graph: Graph) -> list[Edge]:
    """Edges between known ports — the ones the structure is read from."""
    return [
        e
        for e in graph.edges
        if e.from_block in graph.blocks
        and e.to_block in graph.blocks
        and e.from_port in out_ports(graph.blocks[e.from_block])
        and e.to_port in in_ports(graph.blocks[e.to_block])
    ]


def _is_collect(graph: Graph, e: Edge) -> bool:
    return e.to_port == "collect" and graph.blocks[e.to_block].type == BlockType.LOOP


def _check_structure(graph: Graph) -> list[GraphError]:
    errors: list[GraphError] = []
    edges = _usable_edges(graph)
    # Every cycle must close through a Loop's `collect`; with those edges set aside, none is left.
    forward = [e for e in edges if not _is_collect(graph, e)]
    in_cycle = _on_cycles(list(graph.blocks), forward)
    errors += [GraphError(GraphCode.CYCLE_OUTSIDE_LOOP, k) for k in in_cycle]
    if in_cycle:
        return errors
    bodies = _bodies(graph)
    for loop, body in bodies.items():
        for e in edges:
            starts_inside = e.from_block in body or (e.from_block == loop and e.from_port == "item")
            if starts_inside and not (
                e.to_block in body or (e.to_block == loop and e.to_port == "collect")
            ):
                errors.append(GraphError(GraphCode.LOOP_BODY_ESCAPES, e.to_block, e.index))
            if e.to_block == loop and e.to_port == "collect" and not starts_inside:
                errors.append(GraphError(GraphCode.LOOP_BODY_ESCAPES, loop, e.index))
        for key in body:
            if graph.blocks[key].type == BlockType.LOOP:
                errors.append(GraphError(GraphCode.LOOP_NESTED, key))
    if errors:
        return errors
    # A block outside a loop that waits on the loop's `done` cannot also feed its body.
    groups = _groups(graph, bodies)
    grouped = [
        (groups[e.from_block], groups[e.to_block])
        for e in forward
        if groups[e.from_block] != groups[e.to_block]
    ]
    looped = _on_cycles(list(dict.fromkeys(groups.values())), grouped)
    errors += [GraphError(GraphCode.CYCLE_OUTSIDE_LOOP, k) for k in looped]
    return errors


def _bodies(graph: Graph) -> dict[str, list[str]]:
    """Each Loop block's body: the blocks on a path from its `item` back to its `collect`."""
    edges = _usable_edges(graph)
    out: dict[str, list[str]] = {}
    for loop in [k for k, b in graph.blocks.items() if b.type == BlockType.LOOP]:
        ahead: set[str] = set()
        todo = [e.to_block for e in edges if e.from_block == loop and e.from_port == "item"]
        while todo:
            k = todo.pop()
            if k == loop or k in ahead:
                continue
            ahead.add(k)
            todo += [e.to_block for e in edges if e.from_block == k]
        behind: set[str] = set()
        todo = [e.from_block for e in edges if e.to_block == loop and e.to_port == "collect"]
        while todo:
            k = todo.pop()
            if k == loop or k in behind:
                continue
            behind.add(k)
            todo += [e.from_block for e in edges if e.to_block == k]
        body = ahead & behind
        out[loop] = [k for k in graph.blocks if k in body]
    return out


def _groups(graph: Graph, bodies: Mapping[str, list[str]]) -> dict[str, str]:
    """Each block's top-level step: itself, or the Loop block whose body it is in."""
    groups = {k: k for k in graph.blocks}
    for loop, body in bodies.items():
        for k in body:
            groups[k] = loop
    return groups


def _on_cycles(nodes: list[str], edges: list[Edge] | list[tuple[str, str]]) -> list[str]:
    """The nodes that sit on a cycle, in the order given."""
    pairs = [(e.from_block, e.to_block) if isinstance(e, Edge) else e for e in edges]
    nxt: dict[str, set[str]] = {n: set() for n in nodes}
    for a, b in pairs:
        nxt.setdefault(a, set()).add(b)

    def reaches_itself(start: str) -> bool:
        seen: set[str] = set()
        todo = list(nxt.get(start, ()))
        while todo:
            k = todo.pop()
            if k == start:
                return True
            if k in seen:
                continue
            seen.add(k)
            todo += nxt.get(k, ())
        return False

    return [n for n in nodes if reaches_itself(n)]


def _topological(nodes: list[str], pairs: list[tuple[str, str]]) -> list[str]:
    """Kahn's order, ties broken by the order the nodes were given (stable for the screen)."""
    rank = {n: i for i, n in enumerate(nodes)}
    waiting = {n: 0 for n in nodes}
    nxt: dict[str, list[str]] = {n: [] for n in nodes}
    for a, b in set(pairs):
        if a in waiting and b in waiting and a != b:
            waiting[b] += 1
            nxt[a].append(b)
    ready = sorted((n for n, c in waiting.items() if c == 0), key=rank.__getitem__)
    order: list[str] = []
    while ready:
        n = ready.pop(0)
        order.append(n)
        for m in nxt[n]:
            waiting[m] -= 1
            if waiting[m] == 0:
                ready.append(m)
        ready.sort(key=rank.__getitem__)
    return order


def _plan(graph: Graph, bodies: dict[str, list[str]]) -> Plan:
    groups = _groups(graph, bodies)
    forward = [e for e in _usable_edges(graph) if not _is_collect(graph, e)]
    tops = [k for k in graph.blocks if groups[k] == k]
    steps = _topological(
        tops,
        [
            (groups[e.from_block], groups[e.to_block])
            for e in forward
            if groups[e.from_block] != groups[e.to_block]
        ],
    )
    ordered: dict[str, list[str]] = {}
    for loop, body in bodies.items():
        inside = set(body)
        ordered[loop] = _topological(
            body,
            [(e.from_block, e.to_block) for e in forward if {e.from_block, e.to_block} <= inside],
        )
    return Plan(steps=steps, bodies=ordered)
