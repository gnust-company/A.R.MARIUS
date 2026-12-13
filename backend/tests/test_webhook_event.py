"""Which event a webhook request is, and the filters (spec 006 T026, FR-055)."""

from __future__ import annotations

import pytest

from armarius.domain.services.webhook_event import (
    FALLBACK_EVENT,
    allowed,
    clean_filters,
    infer_event,
    split_event,
)
from tests.support.automations import github_payload

# One row per step of the order, each with the step before it absent.
ORDER = [
    ({"x-github-event": "push"}, {"event": "deploy.done", "x": 1}, "deploy.done"),
    ({"x-github-event": "pull_request"}, {"action": "opened"}, "github.pull_request.opened"),
    ({"x-github-event": "push"}, {"ref": "main"}, "github.push"),
    ({"x-gitlab-event": "Push Hook"}, {"type": "x"}, "gitlab.Push Hook"),
    ({"x-event-type": "build.finished"}, {"type": "x"}, "build.finished"),
    ({}, {"type": "invoice.paid", "action": "x"}, "invoice.paid"),
    ({}, {"action": "deleted"}, "deleted"),
    ({}, {"nothing": "here"}, FALLBACK_EVENT),
    ({}, [1, 2, 3], FALLBACK_EVENT),
]


@pytest.mark.parametrize(("headers", "body", "event"), ORDER)
def test_the_event_follows_multicas_order(headers, body, event):  # noqa: ANN001
    assert infer_event(headers, body).event == event


def test_a_body_that_names_its_event_brings_its_own_payload():
    inbound = infer_event({}, {"event": "ci.done", "eventPayload": {"status": "success"}})
    assert inbound.event == "ci.done" and inbound.payload == {"status": "success"}


def test_the_three_github_samples():
    opened = infer_event({"x-github-event": "pull_request"}, github_payload("pull_request_opened"))
    closed = infer_event({"x-github-event": "pull_request"}, github_payload("pull_request_closed"))
    pushed = infer_event({"x-github-event": "push"}, github_payload("push"))
    assert (opened.event, opened.name, opened.action) == (
        "github.pull_request.opened",
        "pull_request",
        "opened",
    )
    assert closed.action == "closed"
    assert (pushed.event, pushed.name, pushed.action) == ("github.push", "push", None)

    only_opened = [{"event": "pull_request", "actions": ["opened", "synchronize"]}]
    assert allowed(only_opened, opened)
    assert not allowed(only_opened, closed)
    assert not allowed(only_opened, pushed)
    assert allowed([], pushed)
    assert allowed([{"event": "push", "actions": []}], pushed)


def test_two_rows_for_one_event_do_not_shadow_each_other():
    inbound = infer_event({"x-github-event": "workflow_run"}, {"action": "completed"})
    rows = [
        {"event": "workflow_run", "actions": ["requested"]},
        {"event": "workflow_run", "actions": ["completed"]},
    ]
    assert allowed(rows, inbound)


def test_an_action_may_come_from_the_payloads_state():
    inbound = infer_event({"x-event-type": "deploy"}, {"state": "success"})
    assert allowed([{"event": "deploy", "actions": ["success"]}], inbound)


def test_splitting_names():
    assert split_event("github.workflow_run.completed") == ("github", "workflow_run", "completed")
    assert split_event("gitlab.Push Hook") == ("gitlab", "Push Hook", "")
    assert split_event("deploy.done") == ("", "deploy", "done")
    assert split_event("webhook") == ("", "webhook", "")


def test_filters_are_cleaned_and_blanks_refused():
    assert clean_filters([{"event": " push ", "actions": [" a "]}]) == [
        {"event": "push", "actions": ["a"]}
    ]
    with pytest.raises(ValueError):
        clean_filters([{"event": ""}])
    with pytest.raises(ValueError):
        clean_filters([{"event": "push", "actions": [""]}])
