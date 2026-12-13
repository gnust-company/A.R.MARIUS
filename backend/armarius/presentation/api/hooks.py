"""The door outside systems call to start an automation (spec 006, R10).

No JWT and no account: the token in the URL is the whole credential, so a wrong one answers 404
like any other path that is not there. Under `/v1` so the reverse proxy already passes it on.

The body is read as a stream and abandoned past 256 KiB: a sender cannot make this process hold a
large body just to be told it is too large.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from armarius.application.use_cases.automation_webhook import BODY_LIMIT
from armarius.presentation.deps import ContainerDep

router = APIRouter(prefix="/v1/hooks", tags=["hooks"])


@router.post("/automations/{token}")
async def automation_webhook(token: str, request: Request, container: ContainerDep) -> JSONResponse:
    body: bytes | None = bytearray()
    async for chunk in request.stream():
        assert body is not None
        body += chunk
        if len(body) > BODY_LIMIT:
            body = None
            break
    answer = await container.automation_webhooks.receive(
        token, bytes(body) if body is not None else None, dict(request.headers)
    )
    return JSONResponse(answer.body, status_code=answer.http_status, headers=answer.headers)
