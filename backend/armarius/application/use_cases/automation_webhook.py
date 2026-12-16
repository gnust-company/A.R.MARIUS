"""An outside system calling an automation's webhook (spec 006, R10, FR-050–FR-056).

The order is the contract, and it is Multica's:

1. find the automation by its token's hash — wrong, rotated, not in webhook mode, archived: 404;
2. 60 requests a minute per automation — over: 429 with `Retry-After`;
3. the body, at most 256 KiB — over: 413; not a JSON object or array: 400;
4. the signature, when a signing secret is set — missing or wrong: 401 *rejected*;
5. the event and the filters — no match: *ignored*;
6. paused: *ignored*;
7. the idempotency key, `X-GitHub-Delivery` first for GitHub — seen before: *duplicate*;
8. a run: *accepted*, or *skipped* with its reason.

From step 3 on, every request leaves a delivery row; 404 and 429 leave none, since a wrong
token names no automation and rate-limited traffic is exactly what must not fill the table.
Every business answer is 200, so a sender does not retry for ever.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from armarius.application.use_cases.automation_runner import AutomationRunner, Trigger
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.automation import (
    Automation,
    AutomationRunStatus,
    AutomationStatus,
    Delivery,
    RunSource,
    TriggerMode,
)
from armarius.domain.repositories.repositories import DuplicateDelivery
from armarius.domain.services.webhook_event import InboundEvent, allowed, infer_event
from armarius.infrastructure.security.automation_secrets import (
    SecretKind,
    derive,
    lookup_hash,
    signature_matches,
)
from armarius.infrastructure.security.rate_limit import Allowance, FixedWindow
from armarius.shared.clock import utcnow
from armarius.shared.errors import Conflict, NotFound

#: Largest body a webhook takes (FR-051).
BODY_LIMIT = 256 * 1024
#: Requests one automation's webhook takes per minute (R10).
PER_MINUTE = 60
#: The headers a delivery keeps: the ones events are read from, and nothing a sender might
#: consider a secret (R10).
KEPT_HEADERS = (
    "content-type",
    "user-agent",
    "x-github-event",
    "x-github-delivery",
    "x-gitlab-event",
    "x-event-type",
)


@dataclass(frozen=True)
class WebhookAnswer:
    """What the door says back: a status, a body, and a header or two."""

    http_status: int
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


DeliveryListener = Callable[[Delivery], Awaitable[None]]


class AutomationWebhookService:
    def __init__(
        self,
        uow_factory: UowFactory,
        runner: AutomationRunner,
        *,
        clock: Callable[[], datetime] = utcnow,
        per_minute: int = PER_MINUTE,
    ) -> None:
        self._uow = uow_factory
        self._runner = runner
        self._now = clock
        self._window = FixedWindow(
            Allowance(calls=per_minute, per=timedelta(minutes=1)), keys_kept=10_000, clock=clock
        )
        self._on_delivery: list[DeliveryListener] = []

    def when_a_delivery_lands(self, listener: DeliveryListener) -> None:
        self._on_delivery.append(listener)

    # ── the door ─────────────────────────────────────────────────────────────

    async def receive(
        self, token: str, body: bytes | None, headers: Mapping[str, str]
    ) -> WebhookAnswer:
        """One request. `body` is None when it was cut off past `BODY_LIMIT`."""
        lowered = {k.lower(): v for k, v in headers.items()}
        async with self._uow() as uow:
            a = await uow.automations.by_webhook_hash(lookup_hash(token))
        if (
            a is None
            or a.trigger_mode is not TriggerMode.WEBHOOK
            or a.status is AutomationStatus.ARCHIVED
        ):
            return WebhookAnswer(404, {"code": "not_found"})

        wait = self._window.charge(str(a.id))
        if wait > 0:
            return WebhookAnswer(
                429, {"code": "rate_limited"}, {"Retry-After": str(max(1, int(wait + 0.999)))}
            )

        kept = {k: lowered[k] for k in KEPT_HEADERS if k in lowered}
        delivery = Delivery(automation_id=a.id, received_at=self._now(), headers=kept)

        if body is None:
            return await self._refuse(delivery, 413, "payload_too_large")
        parsed = _json_of(body)
        if not isinstance(parsed, (dict, list)):
            return await self._refuse(delivery, 400, "payload_invalid")
        delivery.payload = parsed

        inbound = infer_event(lowered, parsed)
        delivery.event = inbound.event[:200]
        delivery.action = inbound.action[:200] if inbound.action else None

        if a.signing_nonce is not None:
            secret = derive(SecretKind.SIGNING, a.id, a.signing_nonce)
            if not signature_matches(secret, body, lowered.get("x-hub-signature-256")):
                delivery.signature = "invalid"
                delivery.response_status = "rejected"
                delivery.http_status = 401
                delivery.reason_code = "signature_invalid"
                await self._record(delivery)
                return WebhookAnswer(401, {"status": "rejected", "code": "signature_invalid"})
            delivery.signature = "valid"

        if not allowed(a.event_filters, inbound):
            return await self._ignore(delivery, "event_filtered")
        if a.status is not AutomationStatus.ACTIVE:
            return await self._ignore(delivery, "automation_paused")

        key = _idempotency_key(inbound, lowered)
        if key:
            delivery.idempotency_key = key[:200]
        delivery.response_status = "accepted"
        delivery.http_status = 200
        try:
            await self._record(delivery)
        except DuplicateDelivery:
            return await self._duplicate(delivery, a, key or "")
        return await self._run(a, delivery, inbound, source=RunSource.WEBHOOK)

    # ── replays (FR-056) ─────────────────────────────────────────────────────

    async def replay(self, original: Delivery, a: Automation) -> Delivery:
        """A new delivery and a new run from an old delivery's payload. Not deduplicated: its key
        is left empty, so neither the check nor the unique index sees it (R10)."""
        delivery = Delivery(
            automation_id=a.id,
            received_at=self._now(),
            event=original.event,
            action=original.action,
            signature=original.signature,
            payload=original.payload,
            headers=dict(original.headers),
            replay_of=original.id,
            response_status="accepted",
            http_status=200,
        )
        if a.status is not AutomationStatus.ACTIVE:
            delivery.response_status = "ignored"
            delivery.reason_code = "automation_paused"
            await self._record(delivery)
            return delivery
        await self._record(delivery)
        inbound = InboundEvent(original.event, original.payload)
        await self._run(a, delivery, inbound, source=RunSource.REPLAY)
        async with self._uow() as uow:
            return await uow.automation_deliveries.get(delivery.id) or delivery

    # ── steps ────────────────────────────────────────────────────────────────

    async def _run(
        self, a: Automation, delivery: Delivery, inbound: InboundEvent, *, source: RunSource
    ) -> WebhookAnswer:
        try:
            run = await self._runner.enqueue(
                a.id,
                Trigger(
                    source=source,
                    input_payload=inbound.payload,
                    event=inbound.event,
                    action=inbound.action,
                    delivery_id=delivery.id,
                ),
            )
        except (Conflict, NotFound) as exc:
            # The lifecycle can change between reserving the delivery key and taking
            # the enqueue lock. Resolve this row and release the unused key.
            if exc.code not in ("automation_paused", "automation_not_found"):
                raise
            delivery.idempotency_key = None
            if exc.code == "automation_not_found":
                delivery.response_status = "ignored"
                delivery.reason_code = "automation_archived"
                delivery.http_status = 404
                await self._resolve(delivery)
                if source is RunSource.WEBHOOK:
                    return WebhookAnswer(404, {"code": "not_found"})
                raise
            return await self._ignore(delivery, "automation_paused", recorded=True)
        delivery.automation_run_id = run.id
        if run.status is AutomationRunStatus.SKIPPED:
            delivery.response_status = "skipped"
            delivery.reason_code = run.reason_code
        await self._resolve(delivery)
        if delivery.response_status == "skipped":
            return WebhookAnswer(
                200,
                {
                    "status": "skipped",
                    "delivery_id": str(delivery.id),
                    "run_id": str(run.id),
                    "reason_code": run.reason_code,
                },
            )
        return WebhookAnswer(
            200,
            {
                "status": "accepted",
                "delivery_id": str(delivery.id),
                "run_id": str(run.id),
                "run_status": run.status.value,
            },
        )

    async def _resolve(self, delivery: Delivery) -> None:
        async with self._uow() as uow:
            await uow.automation_deliveries.update(delivery)
            await uow.commit()
        await self._landed(delivery)

    async def _duplicate(self, delivery: Delivery, a: Automation, key: str) -> WebhookAnswer:
        async with self._uow() as uow:
            first = await uow.automation_deliveries.by_key(a.id, key)
        delivery.idempotency_key = None
        delivery.response_status = "duplicate"
        delivery.duplicate_of = first.id if first else None
        await self._record(delivery)
        return WebhookAnswer(
            200,
            {
                "status": "duplicate",
                "delivery_id": str(delivery.id),
                "duplicate_of": str(first.id) if first else None,
            },
        )

    async def _ignore(
        self, delivery: Delivery, reason: str, *, recorded: bool = False
    ) -> WebhookAnswer:
        delivery.response_status = "ignored"
        delivery.http_status = 200
        delivery.reason_code = reason
        if recorded:
            await self._resolve(delivery)
        else:
            await self._record(delivery)
        return WebhookAnswer(
            200, {"status": "ignored", "delivery_id": str(delivery.id), "reason_code": reason}
        )

    async def _refuse(self, delivery: Delivery, status: int, code: str) -> WebhookAnswer:
        delivery.response_status = "invalid"
        delivery.http_status = status
        delivery.reason_code = code
        await self._record(delivery)
        return WebhookAnswer(status, {"code": code})

    async def _record(self, delivery: Delivery) -> None:
        async with self._uow() as uow:
            await uow.automation_deliveries.add(delivery)
            await uow.commit()
        if delivery.response_status != "accepted":
            await self._landed(delivery)

    async def _landed(self, delivery: Delivery) -> None:
        for listener in self._on_delivery:
            try:
                await listener(delivery)
            except Exception:  # pragma: no cover - a screen not told loses nothing
                pass


def _json_of(body: bytes) -> Any:
    raw = body[3:] if body.startswith(b"\xef\xbb\xbf") else body
    if not raw.strip():
        return None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None


def _idempotency_key(inbound: InboundEvent, headers: Mapping[str, str]) -> str | None:
    """Multica's `extractDedupeKey`: GitHub's delivery id for GitHub, else `Idempotency-Key`, else
    a GitHub delivery id that arrived without GitHub's event header."""
    github = headers.get("x-github-delivery", "").strip()
    if github and inbound.provider == "github":
        return github
    generic = headers.get("idempotency-key", "").strip()
    if generic:
        return generic
    return github or None

