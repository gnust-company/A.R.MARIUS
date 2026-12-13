"""Which event a webhook request is, and whether an automation's filters let it through (FR-055).

Ported from Multica (`server/internal/handler/autopilot_webhook.go`: `inferEvent`,
`splitWebhookEvent`, `webhookActionCandidates`, `webhookEventAllowedByTriggerScope`), so a payload
that triggers a Multica autopilot triggers an Armarius automation the same way.

The event is one dotted string — `github.pull_request.opened`, `gitlab.Push Hook`, `deploy.done`,
`webhook.received` — and a filter row names an event by its **name** (`pull_request`), with an
optional list of actions. The action may come from the event's last part or from the payload's
`action`, `state`, `conclusion` or `status` field.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from armarius.shared.errors import BadRequest

FALLBACK_EVENT = "webhook.received"
_KNOWN_PROVIDERS = frozenset({"github", "gitlab", "bitbucket", "gitea"})
_ACTION_FIELDS = ("action", "state", "conclusion", "status")


@dataclass(frozen=True)
class InboundEvent:
    """The event a request is, and the payload that goes with it."""

    event: str
    payload: Any

    @property
    def provider(self) -> str:
        return split_event(self.event)[0]

    @property
    def name(self) -> str:
        return split_event(self.event)[1]

    @property
    def action(self) -> str | None:
        """The action shown on a delivery: the event's own suffix, else the payload's `action`."""
        suffix = split_event(self.event)[2]
        if suffix:
            return suffix
        if isinstance(self.payload, dict):
            value = self.payload.get("action")
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None


def infer_event(headers: Mapping[str, str], body: Any) -> InboundEvent:
    """The event of a request. `headers` is keyed in lower case.

    A body that names its own `event` is taken at its word, with `eventPayload` as the payload
    when it has one. Otherwise the headers of the known senders, then the body's own fields.
    """
    if isinstance(body, dict):
        named = body.get("event")
        if isinstance(named, str) and named:
            return InboundEvent(named, body["eventPayload"] if "eventPayload" in body else body)
    return InboundEvent(_inferred(headers, body), body)


def _inferred(headers: Mapping[str, str], body: Any) -> str:
    github = headers.get("x-github-event", "")
    if github:
        if isinstance(body, dict):
            action = body.get("action")
            if isinstance(action, str) and action:
                return f"github.{github}.{action}"
        return f"github.{github}"
    gitlab = headers.get("x-gitlab-event", "")
    if gitlab:
        return f"gitlab.{gitlab}"
    declared = headers.get("x-event-type", "")
    if declared:
        return declared
    if isinstance(body, dict):
        for key in ("event", "type", "action"):
            value = body.get(key)
            if isinstance(value, str) and value:
                return value
    return FALLBACK_EVENT


def split_event(event: str) -> tuple[str, str, str]:
    """`github.workflow_run.completed` → (`github`, `workflow_run`, `completed`).

    An event without a known sender in front splits on its first dot: `deploy.done` →
    (``, `deploy`, `done`).
    """
    parts = event.split(".")
    if parts[0] in _KNOWN_PROVIDERS:
        if len(parts) >= 3:
            return parts[0], parts[1], ".".join(parts[2:])
        if len(parts) == 2:
            return parts[0], parts[1], ""
        return parts[0], "", ""
    if len(parts) >= 2:
        return "", parts[0], ".".join(parts[1:])
    return "", event, ""


def action_candidates(suffix: str, payload: Any) -> set[str]:
    found = {suffix.strip()} if suffix.strip() else set()
    if isinstance(payload, dict):
        for key in _ACTION_FIELDS:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                found.add(value.strip())
    return found


def allowed(filters: Sequence[Mapping[str, Any]], inbound: InboundEvent) -> bool:
    """No filter lets everything through; otherwise one matching row is enough.

    Every row is tried: two rows may name the same event with different actions, and stopping at
    the first name that matched would let one row shadow the other.
    """
    if not filters:
        return True
    _, name, suffix = split_event(inbound.event)
    actions = action_candidates(suffix, inbound.payload)
    for row in filters:
        if row.get("event") != name:
            continue
        wanted = [a for a in (row.get("actions") or []) if isinstance(a, str)]
        if not wanted or actions.intersection(wanted):
            return True
    return False


def clean_filters(raw: Any) -> list[dict[str, Any]]:
    """Filters as stored: each row an event name and its actions, blanks refused (Multica's
    `validateWebhookEventFilters`). Refused with `event_filters_invalid` naming the bad row."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise BadRequest("event_filters_invalid", detail="event_filters must be a list")
    rows: list[dict[str, Any]] = []
    for i, row in enumerate(raw):
        if not isinstance(row, dict):
            raise BadRequest(
                "event_filters_invalid", detail=f"event_filters[{i}] must be an object"
            )
        event = row.get("event")
        if not isinstance(event, str) or not event.strip():
            raise BadRequest(
                "event_filters_invalid", detail=f"event_filters[{i}].event must not be empty"
            )
        actions = row.get("actions") or []
        if not isinstance(actions, list) or any(
            not isinstance(a, str) or not a.strip() for a in actions
        ):
            raise BadRequest(
                "event_filters_invalid", detail=f"event_filters[{i}].actions must be words"
            )
        rows.append({"event": event.strip(), "actions": [a.strip() for a in actions]})
    return rows
