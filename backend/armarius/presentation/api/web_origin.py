"""The origin a person should open in a browser to reach the interface.

Shared by the two places that hand a person a link: a machine waiting to be approved
(`/link?code=…`, spec 002 FR-001c) and an invitation into a workspace (`/invite/<token>`,
spec 005 R3). Both read it off a request that just reached this server, because that is the
one address known to work, and both let a configured `web_base_url` win for the deployment
whose interface lives on another origin.
"""

from __future__ import annotations

from fastapi import Request

from armarius.shared.config import settings


def web_origin(request: Request) -> str:
    configured = settings.web_base_url.strip().rstrip("/")
    if configured:
        return configured
    host = request.headers.get("host") or request.url.netloc
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    # One value, one scheme: a proxy chain writes `https, http` into this header, and the
    # first hop is the one the person's browser spoke.
    scheme = scheme.split(",")[0].strip() or "http"
    return f"{scheme}://{host}"
