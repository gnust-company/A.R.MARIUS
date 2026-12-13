"""An automation's three secrets, derived rather than stored (spec 006, R7).

The webhook token, the run-API key and the signing secret are each
`prefix + base64url(HMAC-SHA256(automation_secret, "<kind>:<automation id>:<nonce>"))`. Only the
nonces and the sha256 of the token and the key are kept: a copy of the database alone yields no
working URL, and a manager can still copy the value again at any time, because it is recomputed.
Rotating is a new nonce; the old value stops matching at once (SC-005).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from enum import StrEnum
from uuid import UUID

from armarius.shared.config import settings
from armarius.shared.credentials import (
    AUTOMATION_API_KEY_PREFIX,
    AUTOMATION_SIGNING_PREFIX,
    AUTOMATION_WEBHOOK_PREFIX,
)


class SecretKind(StrEnum):
    WEBHOOK = "webhook"
    API_KEY = "api_key"
    SIGNING = "signing"


_PREFIX: dict[SecretKind, str] = {
    SecretKind.WEBHOOK: AUTOMATION_WEBHOOK_PREFIX,
    SecretKind.API_KEY: AUTOMATION_API_KEY_PREFIX,
    SecretKind.SIGNING: AUTOMATION_SIGNING_PREFIX,
}


def new_nonce() -> str:
    return secrets.token_urlsafe(18)


def derive(kind: SecretKind, automation_id: UUID, nonce: str, *, key: str | None = None) -> str:
    """The secret of this kind for this automation and nonce. Same inputs, same value."""
    mac = hmac.new(
        (key if key is not None else settings.automation_secret).encode(),
        f"{kind.value}:{automation_id}:{nonce}".encode(),
        hashlib.sha256,
    ).digest()
    return _PREFIX[kind] + base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def lookup_hash(value: str) -> str:
    """What is stored to find an automation by its token or key, in one indexed lookup."""
    return hashlib.sha256(value.encode()).hexdigest()


def body_signature(signing_secret: str, body: bytes) -> str:
    """GitHub's `X-Hub-Signature-256` for this body: `sha256=<hex HMAC>`."""
    return "sha256=" + hmac.new(signing_secret.encode(), body, hashlib.sha256).hexdigest()


def signature_matches(signing_secret: str, body: bytes, header: str | None) -> bool:
    if not header:
        return False
    return hmac.compare_digest(body_signature(signing_secret, body), header.strip())
