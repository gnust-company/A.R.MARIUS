"""Workflow API (spec 006 R11). Subscribe before enqueue so fast completions are observed."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, Header, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel

from armarius.application.use_cases.automation_runner import Trigger
from armarius.application.use_cases.automations import AutomationInvalid
from armarius.domain.entities.automation import AutomationRun, AutomationRunStatus, RunSource
from armarius.infrastructure.events.topic_bus import automation_topic
from armarius.infrastructure.security.automation_secrets import lookup_hash
from armarius.presentation.container import EVENT_AUTOMATION_RUN_CHANGED
from armarius.presentation.deps import ContainerDep
from armarius.shared.config import settings
from armarius.shared.errors import NotFound

router = APIRouter(prefix="/v1/flows", tags=["flows"])


class FlowInput(BaseModel):
    input_value: str


def _response(run: AutomationRun, request: Request) -> Response:
    if run.status.is_open:
        code, text = 202, str(run.id)
    elif run.status is AutomationRunStatus.COMPLETED:
        code, text = 200, run.output_text or ""
    else:
        code, text = 502, f"{run.status.value}:{run.reason_code}"
    headers = {"Cache-Control": "no-store"}
    if request.headers.get("accept", "").split(";")[0].strip().lower() == "text/plain":
        return PlainTextResponse(text, status_code=code, headers=headers)
    return JSONResponse(
        {
            "run_id": str(run.id),
            "status": run.status.value,
            "output_text": run.output_text,
            "reason_code": run.reason_code,
            "reason_params": run.reason_params,
        },
        status_code=code,
        headers=headers,
    )


@router.get("/{automation_id}/runs/{run_id}")
async def flow_result(
    automation_id: UUID,
    run_id: UUID,
    request: Request,
    container: ContainerDep,
    x_api_key: str = Header(""),
) -> Response:
    await container.automations.check_api(automation_id, x_api_key)
    run = await container.automation_runner.get(run_id)
    if run is None or run.automation_id != automation_id:
        raise NotFound("automation_run_not_found")
    return _response(run, request)


@router.post("/{automation_id}/run")
async def flow_run(
    automation_id: UUID,
    body: FlowInput,
    request: Request,
    container: ContainerDep,
    x_api_key: str = Header(""),
) -> Response:
    await container.automations.check_api(automation_id, x_api_key)
    if len(body.input_value.encode()) > 65536:
        raise AutomationInvalid("input_text_too_long", max=65536)
    queue, stop = container.control_bus.register(automation_topic(automation_id))
    try:
        run = await container.automation_runner.enqueue(
            automation_id,
            Trigger(source=RunSource.API, input_text=body.input_value),
            api_digest=lookup_hash(x_api_key),
        )
        if run.status.is_open:
            try:
                async with asyncio.timeout(min(settings.flow_wait_seconds, 300)):
                    while True:
                        event = await queue.get()
                        if (
                            event.type == EVENT_AUTOMATION_RUN_CHANGED
                            and event.data.get("automation_run_id") == str(run.id)
                            and not AutomationRunStatus(event.data["status"]).is_open
                        ):
                            break
            except TimeoutError:
                pass
            await container.automations.check_api(automation_id, x_api_key, charge=False)
            final = await container.automation_runner.get(run.id)
            if final is None:
                raise NotFound("automation_run_not_found")
            return _response(final, request)
        return _response(run, request)
    finally:
        stop()
