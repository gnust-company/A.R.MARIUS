"""A machine starting to serve one more workspace (spec 004 FR-006, FR-006b).

Two doors bring a machine into a workspace after it was linked: its owner creating a
workspace (every machine of theirs joins it, in the same transaction), and its owner
bringing one machine into a workspace they belong to. Both do the same thing, so it lives
here once, beside nothing that would make it a cycle.

**The workplaces are made from what the machine last reported**, and made *closed*. The
CLI list is the machine's to say, and it says it on `PUT /daemon/workplaces`; what this
module has is a copy of yesterday's answer from another workspace. Opening a workplace on
that copy would offer work to a CLI the machine may have lost since. So each one waits,
`awaiting_report`, until the daemon — told to by `workplaces.resync` — reports again and
the ordinary sync opens it.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from armarius.infrastructure.daemon.models import (
    MachineModel,
    MachineWorkspaceModel,
    WorkplaceModel,
)

#: Why a workplace just made in a new workspace is not ready yet. A code, never a sentence.
REASON_AWAITING_REPORT = "awaiting_report"


async def serve_workspace(
    session: AsyncSession, machine_id: UUID, workspace_id: UUID, now: datetime
) -> bool:
    """Have one machine serve one more workspace. False when it already did (nothing written).

    The caller commits; this only adds rows to the session it is given.
    """
    if await session.get(MachineWorkspaceModel, (machine_id, workspace_id)) is not None:
        return False
    session.add(
        MachineWorkspaceModel(machine_id=machine_id, workspace_id=workspace_id, created_at=now)
    )
    last = (
        await session.execute(
            select(WorkplaceModel)
            .where(WorkplaceModel.machine_id == machine_id)
            .order_by(WorkplaceModel.updated_at.desc().nulls_last(), WorkplaceModel.id)
        )
    ).scalars()
    seen: set[str] = set()
    for row in last:
        if row.cli_kind in seen or row.workspace_id == workspace_id:
            continue
        seen.add(row.cli_kind)
        session.add(
            WorkplaceModel(
                id=uuid4(),
                workspace_id=workspace_id,
                machine_id=machine_id,
                cli_kind=row.cli_kind,
                cli_version=row.cli_version,
                protocol_family=row.protocol_family,
                capabilities=dict(row.capabilities or {}),
                ready=False,
                not_ready_reason=REASON_AWAITING_REPORT,
                created_at=now,
                updated_at=now,
            )
        )
    return True


async def machines_of(session: AsyncSession, owner_user_id: UUID) -> list[UUID]:
    """Every machine this person owns, in a stable order."""
    return list(
        (
            await session.execute(
                select(MachineModel.id)
                .where(MachineModel.owner_user_id == owner_user_id)
                .order_by(MachineModel.created_at, MachineModel.id)
            )
        ).scalars()
    )
