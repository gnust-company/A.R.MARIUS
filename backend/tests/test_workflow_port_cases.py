"""The port rules of each Workflow block, checked against the same cases the frontend reads.

The canvas refuses a wrong wire while it is dragged and the server refuses it when the draft is
turned on: two copies of one rule (`frontend/src/lib/workflowPorts.ts`, `workflow_graph.py`).
Both test suites read `frontend/src/lib/workflowPortCases.json`, so a rule changed on one side
only turns the other side's test red (review of PR #331).
"""

import json
from pathlib import Path

import pytest

from armarius.domain.services import workflow_graph as wg

CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "frontend/src/lib/workflowPortCases.json").read_text()
)


@pytest.mark.parametrize("case", CASES["ports"], ids=lambda c: c["block"]["type"])
def test_ports_match_the_shared_cases(case: dict) -> None:
    block = wg.Block(key="b", type=case["block"]["type"], config=case["block"]["config"])
    ins = {name: sorted(t.value for t in types) for name, types in wg.in_ports(block).items()}
    outs = {name: t.value for name, t in wg.out_ports(block).items()}
    assert ins == case["in"]
    assert outs == case["out"]


@pytest.mark.parametrize("case", CASES["flow"])
def test_changes_of_type_match_the_shared_cases(case: dict) -> None:
    accepts = frozenset(wg.PortType(t) for t in case["accepts"])
    assert wg.can_flow(wg.PortType(case["source"]), accepts) is case["ok"]
