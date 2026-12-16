"""The graph check (spec 006, FR-030 – FR-036, contract `workflow-blocks.md` *Luật kiểm*).

Every code has at least one graph it catches and a graph it lets through.
"""

from __future__ import annotations

from typing import Any

import pytest

from armarius.domain.services.workflow_graph import GraphInvalid, check, plan

PLACE = "11111111-1111-1111-1111-111111111111"


def blk(key: str, type_: str, **config: Any) -> dict[str, Any]:
    return {"key": key, "type": type_, "position": {"x": 0, "y": 0}, "config": config}


def wire(a: str, ap: str, b: str, bp: str) -> dict[str, Any]:
    return {"from": {"block": a, "port": ap}, "to": {"block": b, "port": bp}}


def agent(key: str, prompt: str = "Summarise: {{text}}", **more: Any) -> dict[str, Any]:
    return blk(key, "agent", place_id=PLACE, skill_ids=[], options={}, prompt=prompt, **more)


def graph(blocks: list[dict], edges: list[dict]) -> dict[str, Any]:
    return {"schema": 1, "blocks": blocks, "edges": edges}


def simple() -> dict[str, Any]:
    return graph(
        [blk("in", "input"), agent("a1"), blk("out", "output")],
        [wire("in", "text", "a1", "text"), wire("a1", "result", "out", "text")],
    )


def loop_graph() -> dict[str, Any]:
    """Input → Extract(split) → Loop(Agent) → Join → Output: the shape of Q15."""
    return graph(
        [
            blk("in", "input"),
            blk("lines", "extract", mode="split", separator="\\n"),
            blk("each", "loop"),
            agent("sum", "One line: {{line}}"),
            blk("all", "join"),
            blk("out", "output"),
        ],
        [
            wire("in", "text", "lines", "value"),
            wire("lines", "result", "each", "list"),
            wire("each", "item", "sum", "line"),
            wire("sum", "result", "each", "collect"),
            wire("each", "done", "all", "values"),
            wire("all", "text", "out", "text"),
        ],
    )


def codes(g: Any, **kw: Any) -> list[str]:
    return [e.code for e in check(g, **kw)]


def test_a_simple_graph_and_the_loop_graph_pass() -> None:
    assert check(simple()) == []
    assert check(loop_graph()) == []


def test_the_shape_is_read_first() -> None:
    assert codes({"schema": 2, "blocks": [], "edges": []}) == ["schema_invalid"]
    assert codes("not a graph") == ["schema_invalid"]
    g = simple()
    g["edges"].append({"from": "in"})
    assert "schema_invalid" in codes(g)


def test_input_and_output_are_counted() -> None:
    empty = graph([], [])
    assert codes(empty) == ["input_missing", "output_missing"]
    g = simple()
    g["blocks"].append(blk("in2", "input"))
    found = check(g)
    assert [(e.code, e.block) for e in found] == [("input_duplicated", "in2")]


def test_a_block_with_a_bad_key_type_or_setting_is_named() -> None:
    g = simple()
    g["blocks"].append(blk("Bad Key", "template", template=""))
    g["blocks"].append(blk("odd", "teleport"))
    g["blocks"].append(blk("cond", "condition", operator="sounds_like"))
    found = [(e.code, e.block, dict(e.params).get("field")) for e in check(g)]
    assert ("block_invalid", None, "key") in found
    assert ("block_invalid", "odd", "type") in found
    assert ("block_invalid", "cond", "operator") in found


def test_an_agent_block_needs_a_prompt_and_a_place() -> None:
    g = simple()
    g["blocks"][1]["config"]["place_id"] = ""
    g["blocks"][1]["config"]["prompt"] = "  "
    found = [(e.code, dict(e.params).get("field")) for e in check(g)]
    assert ("block_invalid", "place_id") in found
    assert ("block_invalid", "prompt") in found


def test_too_many_blocks_counts_past_forty_only() -> None:
    g = simple()
    g["blocks"] += [blk(f"d{i}", "datetime") for i in range(37)]  # 40 blocks
    assert "too_many_blocks" not in codes(g)
    g["blocks"].append(blk("d37", "datetime"))  # 41
    assert "too_many_blocks" in codes(g)


def test_an_edge_to_a_port_that_does_not_exist() -> None:
    g = simple()
    g["edges"].append(wire("in", "text", "a1", "nobody"))
    g["edges"].append(wire("ghost", "text", "out", "text"))
    found = [(e.code, e.edge) for e in check(g)]
    assert ("unknown_port", 2) in found
    assert ("unknown_port", 3) in found


def test_an_input_port_takes_exactly_one_wire() -> None:
    g = simple()
    g["edges"].append(wire("in", "time", "out", "text"))
    assert [(e.code, e.block, e.edge) for e in check(g)] == [("port_overbound", "out", 2)]


def test_a_port_left_unwired() -> None:
    g = graph(
        [blk("in", "input"), blk("c", "condition", operator="is_empty"), blk("out", "output")],
        [wire("c", "true", "out", "text")],
    )
    found = [(e.code, e.block, dict(e.params).get("port")) for e in check(g)]
    assert found == [("port_unbound", "c", "value")]


def test_a_variable_with_no_wire() -> None:
    g = simple()
    g["blocks"][1]["config"]["prompt"] = "Summarise {{text}} for {{audience}}"
    found = [(e.code, e.block, dict(e.params).get("variable")) for e in check(g)]
    assert found == [("unbound_variable", "a1", "audience")]


def test_types_that_cannot_change_into_each_other() -> None:
    # list → text is allowed by itself …
    ok = loop_graph()
    ok["edges"][4] = wire("each", "done", "all", "values")
    assert check(ok) == []
    # … text → list is not: that is what Extract (split) is for.
    g = graph(
        [blk("in", "input"), blk("each", "loop"), blk("out", "output")],
        [
            wire("in", "text", "each", "list"),
            wire("each", "item", "each", "collect"),
            wire("each", "done", "out", "text"),
        ],
    )
    found = [(e.code, e.edge) for e in check(g)]
    assert found == [("edge_type_mismatch", 0)]


def test_a_list_into_an_agents_text_is_fine_a_list_into_a_join_values_is_fine() -> None:
    g = loop_graph()
    g["edges"][2] = wire("lines", "result", "sum", "line")  # list → text of an Agent
    assert "edge_type_mismatch" not in codes(g)


def test_a_cycle_that_does_not_go_through_a_loop() -> None:
    g = graph(
        [
            blk("in", "input"),
            blk("t1", "template", template="{{a}} {{b}}"),
            blk("t2", "template", template="{{x}}"),
            blk("out", "output"),
        ],
        [
            wire("in", "text", "t1", "a"),
            wire("t2", "text", "t1", "b"),
            wire("t1", "text", "t2", "x"),
            wire("t1", "text", "out", "text"),
        ],
    )
    assert sorted(e.block for e in check(g) if e.code == "cycle_outside_loop") == ["t1", "t2"]
    assert "cycle_outside_loop" not in codes(loop_graph())


def test_a_body_block_that_wires_out_of_the_body() -> None:
    g = loop_graph()
    g["blocks"].append(blk("out2", "output"))
    g["edges"].append(wire("sum", "result", "out2", "text"))
    found = [(e.code, e.block, e.edge) for e in check(g)]
    assert found == [("loop_body_escapes", "out2", 6)]


def test_collect_fed_from_outside_the_body() -> None:
    g = loop_graph()
    g["blocks"].append(blk("now", "datetime"))
    g["edges"][3] = wire("now", "text", "each", "collect")
    assert ("loop_body_escapes", "each") in [(e.code, e.block) for e in check(g)]


def test_a_loop_inside_a_loop() -> None:
    g = graph(
        [
            blk("in", "input"),
            blk("lines", "extract", mode="split"),
            blk("outer", "loop"),
            blk("words", "extract", mode="split", separator=" "),
            blk("inner", "loop"),
            blk("j", "join"),
            blk("out", "output"),
        ],
        [
            wire("in", "text", "lines", "value"),
            wire("lines", "result", "outer", "list"),
            wire("outer", "item", "words", "value"),
            wire("words", "result", "inner", "list"),
            wire("inner", "item", "inner", "collect"),
            wire("inner", "done", "outer", "collect"),
            wire("outer", "done", "j", "values"),
            wire("j", "text", "out", "text"),
        ],
    )
    assert ("loop_nested", "inner") in [(e.code, e.block) for e in check(g)]


def test_a_block_after_the_loop_cannot_feed_its_body() -> None:
    g = loop_graph()
    g["blocks"][3]["config"]["prompt"] = "{{line}} {{before}}"
    g["edges"].append(wire("all", "text", "sum", "before"))
    assert "cycle_outside_loop" in codes(g)


def test_the_place_and_the_skills_are_asked_of_the_caller() -> None:
    g = simple()
    g["blocks"][1]["config"]["skill_ids"] = ["s-ok", "s-gone"]
    found = check(
        g,
        place_check=lambda b: "placement_not_ready",
        skill_check=lambda s: s == "s-ok",
    )
    assert [(e.code, e.block, dict(e.params)) for e in found] == [
        ("place_unusable", "a1", {"reason": "placement_not_ready"}),
        ("skill_not_in_workspace", "a1", {"skill": "s-gone"}),
    ]
    assert check(g, place_check=lambda b: None, skill_check=lambda s: True) == []


def test_a_regex_that_cannot_be_compiled() -> None:
    g = simple()
    g["blocks"].append(blk("c", "condition", operator="matches_regex", operand="(unclosed"))
    g["blocks"].append(blk("x", "extract", mode="regex", pattern="[a-"))
    g["edges"] += [wire("in", "text", "c", "value"), wire("in", "text", "x", "value")]
    assert sorted(e.block for e in check(g) if e.code == "invalid_regex") == ["c", "x"]
    g["blocks"][-2]["config"]["operand"] = "khẩn|urgent"
    g["blocks"][-1]["config"]["pattern"] = r"#(\d+)"
    assert "invalid_regex" not in codes(g)


def test_the_plan_walks_the_loop_as_one_step_and_its_body_in_order() -> None:
    p = plan(loop_graph())
    assert p.steps == ["in", "lines", "each", "all", "out"]
    assert p.bodies == {"each": ["sum"]}
    assert p.loop_of("sum") == "each"


def test_a_block_outside_the_loop_feeding_the_body_runs_before_the_loop() -> None:
    g = loop_graph()
    g["blocks"].insert(0, blk("now", "datetime"))  # listed first, but placed last to be safe
    g["blocks"].append(g["blocks"].pop(0))
    g["blocks"][3]["config"]["prompt"] = "{{line}} at {{when}}"
    g["edges"].append(wire("now", "text", "sum", "when"))
    p = plan(g)
    assert p.steps.index("now") < p.steps.index("each")


def test_plan_refuses_an_invalid_graph() -> None:
    with pytest.raises(GraphInvalid) as caught:
        plan(graph([], []))
    assert [e.code for e in caught.value.errors] == ["input_missing", "output_missing"]


@pytest.mark.parametrize("name", ["else", "none", "bad-name", "A", "a", "x" * 33, "0", None])
def test_bad_route(name):
    b = blk("r", "router", routes=[{"name": "a"}, {"name": name}], place_id=PLACE)
    assert any(e.params == {"field": "routes"} for e in check(graph([b], [])))


@pytest.mark.parametrize(
    "field", [{}, {"type": "int"}, {"list": 1}, {"required": None}, {"description": "x" * 501}]
)
def test_bad_structured_field(field):
    b = agent("a", output_mode="json", fields=[{"name": "x", **field}])
    assert any(e.params == {"field": "fields"} for e in check(graph([b], [])))


@pytest.mark.parametrize(
    ("patch", "field"),
    [
        ({"routes": [{"name": "a"}]}, "routes"),
        ({"routes": [{"name": "a" + str(i)} for i in range(9)]}, "routes"),
        ({"routes": [{"name": "a", "description": "x" * 501}, {"name": "b"}]}, "routes"),
        ({"instructions": "x" * 2001}, "instructions"),
        ({"skill_ids": []}, "skill_ids"),
        ({"options": 1}, "options"),
    ],
)
def test_bad_router_config(patch, field):
    cfg = {"place_id": PLACE, "routes": [{"name": "a"}, {"name": "b"}], **patch}
    errors = check(graph([blk("r", "router", **cfg)], []))
    assert any(e.params == {"field": field} for e in errors)


@pytest.mark.parametrize(
    "fields",
    [
        [],
        [{"name": "a", "type": "text"}] * 2,
        [{"name": "a" + str(i), "type": "text"} for i in range(21)],
    ],
)
def test_bad_fields_count_or_duplicate(fields):
    errors = check(graph([agent("a", output_mode="json", fields=fields)], []))
    assert any(e.params == {"field": "fields"} for e in errors)
