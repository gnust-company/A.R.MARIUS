"""What the blocks that are not Agent blocks do (spec 006, contract `workflow-blocks.md`)."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

import pytest

from armarius.domain.services.workflow_blocks import (
    REGEX_INPUT_LIMIT,
    BlockFailed,
    arrive,
    json_path,
    run_block,
    to_text,
)
from armarius.domain.services.workflow_graph import Block, PortType

NOW = datetime(2026, 12, 14, 1, 30, tzinfo=UTC)  # 08:30 in Ho Chi Minh City, a Monday
TZ = "Asia/Ho_Chi_Minh"


def run(type_: str, given: dict[str, Any] | None = None, **config: Any) -> dict[str, Any]:
    return run_block(Block("b", type_, config), given or {}, now=NOW, timezone=TZ)


def test_values_change_type_on_a_wire_only_into_text() -> None:
    assert to_text(["a", "b"]) == "a\nb"
    assert to_text({"k": [1, "ư"]}) == '{"k":[1,"ư"]}'
    assert to_text("plain") == "plain"  # a JSON string stays the string
    assert to_text(None) == ""
    assert arrive(["a"], PortType.LIST, frozenset({PortType.LIST})) == ["a"]
    assert arrive(["a", "b"], PortType.LIST, frozenset({PortType.TEXT})) == "a\nb"


def test_input_block_hands_out_the_runs_text_payload_and_local_time() -> None:
    out = run_block(
        Block("in", "input", {}),
        {},
        now=NOW,
        timezone=TZ,
        run_text="hello",
        run_payload={"x": 1},
        run_at=NOW,
    )
    assert out == {"text": "hello", "payload": {"x": 1}, "time": "2026-12-14T08:30:00+07:00"}
    assert run("input") == {"text": "", "payload": None, "time": "2026-12-14T08:30:00+07:00"}


@pytest.mark.parametrize(
    ("template", "values", "expected"),
    [
        ("Hi {{name}}!", {"name": "An"}, "Hi An!"),
        ("{{ a }}+{{b}}", {"a": "1", "b": "2"}, "1+2"),
        ("no variables", {}, "no variables"),
        ("{{name|upper}} stays", {"name": "x"}, "{{name|upper}} stays"),  # no expressions
    ],
)
def test_template(template: str, values: dict, expected: str) -> None:
    assert run("template", values, template=template) == {"text": expected}


@pytest.mark.parametrize(
    ("operator", "operand", "value", "sensitive", "port"),
    [
        ("contains", "khẩn", "Việc KHẨN hôm nay", False, "true"),
        ("contains", "khẩn", "Việc KHẨN hôm nay", True, "false"),
        ("contains", "khẩn", "việc thường", False, "false"),
        ("equals", "ok", "OK", False, "true"),
        ("equals", "ok", "OK", True, "false"),
        ("starts_with", "[bug]", "[BUG] crash", False, "true"),
        ("matches_regex", r"#\d+", "fix #42", False, "true"),
        ("matches_regex", r"^done$", "DONE", True, "false"),
        ("is_empty", "", "   \n", False, "true"),
        ("is_empty", "", "x", False, "false"),
    ],
)
def test_condition_sends_the_value_out_of_one_port(
    operator: str, operand: str, value: str, sensitive: bool, port: str
) -> None:
    out = run(
        "condition", {"value": value}, operator=operator, operand=operand, case_sensitive=sensitive
    )
    assert out == {port: value}


@pytest.mark.parametrize(
    ("config", "value", "expected"),
    [
        ({"mode": "split"}, "a\n\n b \nc", ["a", "b", "c"]),
        ({"mode": "split", "separator": ","}, "x, y,,z", ["x", "y", "z"]),
        ({"mode": "split", "separator": "\\t"}, "x\ty", ["x", "y"]),
        ({"mode": "regex", "pattern": r"#(\d+)"}, "fix #42 and #7", "42"),
        ({"mode": "regex", "pattern": r"\d+"}, "abc 123", "123"),
        ({"mode": "regex", "pattern": r"zzz"}, "abc", ""),
        (
            {"mode": "json_path", "path": "pr.labels[1].name"},
            {"pr": {"labels": [{"name": "a"}, {"name": "b"}]}},
            "b",
        ),
        ({"mode": "json_path", "path": "a.b"}, '{"a": {"b": [1, 2]}}', [1, 2]),
        ({"mode": "json_path", "path": "missing.x"}, {"a": 1}, None),
        ({"mode": "json_path", "path": ""}, {"a": 1}, {"a": 1}),
    ],
)
def test_extract(config: dict, value: Any, expected: Any) -> None:
    assert run("extract", {"value": value}, **config) == {"result": expected}


def test_json_path_never_fails_on_what_it_cannot_find() -> None:
    assert json_path("not json", "a") is None
    assert json_path([1, 2], "[5]") is None
    assert json_path({"a": 1}, "a[0]") is None


def test_join_values_or_text_ports() -> None:
    assert run("join", {"values": ["a", "b"]}) == {"text": "a\n\nb"}
    assert run("join", {"values": ["a", "b"]}, separator=" | ") == {"text": "a | b"}
    out = run("join", {"t1": "x", "t2": ["y", "z"]}, inputs=2, separator="\\n")
    assert out == {"text": "x\ny\nz"}


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("iso", "2026-12-14T08:30:00+07:00"),
        ("date", "2026-12-14"),
        ("datetime", "2026-12-14 08:30"),
        ("weekday", "Monday"),
    ],
)
def test_datetime_in_the_automations_zone(fmt: str, expected: str) -> None:
    assert run("datetime", format=fmt) == {"text": expected}


def test_output_keeps_what_it_was_given() -> None:
    assert run("output", {"text": ["a", "b"]}) == {"text": "a\nb"}


def test_a_catastrophic_regex_fails_its_block_in_about_a_second() -> None:
    started = time.monotonic()
    with pytest.raises(BlockFailed) as caught:
        # `(a+)+$` is tamed by the regex library's own optimiser; `(a|aa)+$` is not.
        run("condition", {"value": "a" * 60 + "!"}, operator="matches_regex", operand="(a|aa)+$")
    took = time.monotonic() - started
    assert caught.value.code == "regex_timeout"
    assert 0.5 < took < 3.0


def test_a_regex_on_more_than_a_mebibyte_is_refused() -> None:
    with pytest.raises(BlockFailed) as caught:
        run("extract", {"value": "x" * (REGEX_INPUT_LIMIT + 1)}, mode="regex", pattern="x")
    assert caught.value.code == "input_too_large"


def test_structured_optional_and_lists():
    from armarius.domain.services.workflow_blocks import structured

    fields = [
        {"name": "items", "list": True, "type": "boolean"},
        {"name": "label", "type": "text", "required": False},
    ]
    assert structured(fields, '{"items":[true,false]}') == {"items": [True, False], "label": None}
    for answer in ['{"items":true}', '{"items":[false,0]}', '{"items":null}']:
        with pytest.raises(BlockFailed):
            structured(fields, answer)
