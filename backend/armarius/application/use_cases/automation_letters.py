"""The letter an automation's creator gets when one of its runs ends (spec 006 T020, FR-076, R12).

One letter per run that completed, failed or was skipped — never for one cancelled by hand: the
person who cancelled it already knows. Addressed to the creator alone, by name, not to a project's
group; it carries codes and values, never a sentence (Constitution VII), and the screen builds the
sentence in the reader's language. Opening it opens the automation at that run.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from armarius.application.use_cases.inbox import InboxService
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.automation import AutomationRun, AutomationRunStatus
from armarius.domain.entities.inbox_item import InboxItemKind


def letter_when_a_run_ends(
    uow_factory: UowFactory, inbox: InboxService
) -> Callable[[AutomationRun], Awaitable[None]]:
    async def letter(run: AutomationRun) -> None:
        if run.status is AutomationRunStatus.CANCELLED or run.automation_id is None:
            return
        async with uow_factory() as uow:
            automation = await uow.automations.get(run.automation_id)
            counted = await uow.automation_run_files.count_by_run([run.id])
        if (
            automation is None
            or automation.created_by_user_id is None
            or automation.workspace_id is None
        ):
            return
        await inbox.place_addressed(
            workspace_id=automation.workspace_id,
            kind=InboxItemKind.AUTOMATION_RUN_ENDED,
            recipient_user_ids=[str(automation.created_by_user_id)],
            title=automation.name,
            params={
                "automation_run": {
                    "source": run.source.value,
                    "status": run.status.value,
                    "reason_code": run.reason_code,
                    "reason_params": run.reason_params,
                    "file_count": counted.get(run.id, 0),
                }
            },
            automation_id=automation.id,
            automation_run_id=run.id,
        )

    return letter
