"""Where the business layer's *placement* turns back into a workplace on a machine.

This module is the whole translation, and it is one file deep on purpose. Above it, a
placement is somewhere an agent works, open or closed; below it, a placement is one agent
CLI on one enrolled machine, and the attachment lives in `agent_workplace_bindings`
(data-model.md). Nothing between the two has to know both halves — which is what lets a
second kind of place arrive later without reopening a single use case (Constitution III).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from armarius.domain.entities.placement import (
    OptionSource,
    Placement,
    PlacementOption,
)
from armarius.domain.repositories.repositories import PlacementRepository
from armarius.infrastructure.daemon.cleanup import forget_claims_of_runs
from armarius.infrastructure.daemon.models import (
    AgentWorkplaceBindingModel,
    MachineModel,
    WorkplaceModel,
)
from armarius.infrastructure.daemon.serving import machines_of, serve_workspace
from armarius.infrastructure.database.models import WorkspaceMemberModel
from armarius.shared.clock import utcnow
from armarius.shared.config import settings
from armarius.shared.errors import Conflict

#: Why a workplace is not offered to someone: it is on another person's machine and they are
#: not an owner of the workspace (spec 005 FR-025). Says nothing about whose machine it is.
REASON_NOT_YOURS = "not_on_your_machine"

# Why the place an agent was put cannot take work. Codes, never sentences — the screen
# builds the sentence (Constitution VI + VII). This one is the module's own; the rest
# arrive already written on the workplace row (`cli_removed`, `link_unsupported`), and
# the two that need no knowledge of machines at all live in the domain beside `Placement`.
REASON_MACHINE_UNREACHABLE = "machine_unreachable"

# Who carries the work of an agent put at a workplace. This module is the one place in the
# system entitled to answer that, because it is the one place that knows a placement *is* a
# CLI on an enrolled machine — and work on an enrolled machine is carried by the daemon that
# asks for it. Spelled here rather than imported from the adapter: the adapter reaches down
# into this package, and the two meeting in the middle would be a cycle.
CARRIED_BY_DAEMON = "daemon"


class SqlPlacementRepository(PlacementRepository):
    """`workplaces` read as placements, `agent_workplace_bindings` written once."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._s = session
        self._clock = clock

    async def get(
        self,
        workspace_id: UUID,
        placement_id: UUID,
        *,
        for_user_id: UUID | str | None = None,
        reachable_now: bool = False,
    ) -> Placement | None:
        row = (
            await self._s.execute(
                select(WorkplaceModel).where(
                    WorkplaceModel.id == placement_id,
                    # Both halves of the key, always. Matching on the id alone would answer
                    # for someone else's workplace, and answering at all is the leak — the
                    # caller learns the id is real (Constitution I).
                    WorkplaceModel.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        ready, reason = row.ready, row.not_ready_reason
        if for_user_id is not None and not await self._usable_by(row, for_user_id):
            # Somebody else's machine, and the caller is not an owner of the workspace
            # (spec 005 FR-025). Told it is not usable, the same way a shut place is — never
            # whose it is (FR-027).
            ready, reason = False, REASON_NOT_YOURS
        if ready and reachable_now:
            machine = await self._s.get(MachineModel, row.machine_id)
            cutoff = self._clock() - timedelta(seconds=settings.machine_unreachable_after_seconds)
            beat = machine.last_heartbeat_at if machine is not None else None
            if beat is None or _at_least(beat) <= cutoff:
                ready, reason = False, REASON_MACHINE_UNREACHABLE
        return Placement(
            id=row.id,
            workspace_id=row.workspace_id,
            ready=ready,
            not_ready_reason=reason,
            options=options_of(row),
            carried_by=CARRIED_BY_DAEMON,
        )

    async def _usable_by(self, row: WorkplaceModel, user_id: UUID | str) -> bool:
        """The R7 rule: a workplace is usable by the person whose machine it is on, and by
        an owner of the workspace."""
        try:
            who = user_id if isinstance(user_id, UUID) else UUID(str(user_id))
        except ValueError:
            return False
        machine = await self._s.get(MachineModel, row.machine_id)
        if machine is not None and machine.owner_user_id == who:
            return True
        member = await self._s.get(WorkspaceMemberModel, (row.workspace_id, who))
        return member is not None and member.role == "owner"

    async def open_for_new_workspace(
        self, owner_user_id: UUID, workspace_id: UUID
    ) -> Sequence[UUID]:
        # A provider here is a machine: every machine its owner has joins the workspace
        # they created (spec 004 FR-006), and each is told afterwards to report again.
        now = self._clock()
        brought: list[UUID] = []
        for machine_id in await machines_of(self._s, owner_user_id):
            if await serve_workspace(self._s, machine_id, workspace_id, now):
                brought.append(machine_id)
        return brought

    async def let_go_of_runs(self, run_ids: Sequence[UUID]) -> None:
        # A claim gone is what the next heartbeat reads as *stop this run* (`cancel`).
        await forget_claims_of_runs(self._s, run_ids)

    async def attach(
        self, marius_id: UUID, workspace_id: UUID, placement_id: UUID
    ) -> None:
        # Read-then-write. The check is not the guarantee — the primary key on `marius_id` is.
        # What the check buys is the plain case: an agent that already has its place is told
        # so before anything is written. Two callers can both get past it, and do: since spec
        # 003 this is reached not only by `AgentService.create`, for an agent made moments ago
        # in the same transaction, but by `WorkspaceAgentService.place_host`, for a host that
        # has existed since its workspace did and that two windows may be placing at once. The
        # loser of that race is caught at the flush below and given the same refusal.
        existing = await self._s.get(AgentWorkplaceBindingModel, marius_id)
        if existing is not None:
            raise Conflict("agent_already_placed")
        self._s.add(
            AgentWorkplaceBindingModel(
                marius_id=marius_id,
                workspace_id=workspace_id,
                workplace_id=placement_id,
                created_at=utcnow(),
            )
        )
        try:
            await self._s.flush()
        except IntegrityError as lost:
            # Two callers both saw no binding and both inserted one; the key on `marius_id`
            # let one of them through. The one refused is told what it would have been told a
            # moment later — the agent already has its place — rather than a 500 about a key.
            # The session is spoiled by the failed flush; the unit of work it belongs to rolls
            # it back on the way out.
            raise Conflict("agent_already_placed") from lost

    async def placed_at(self, marius_ids: Sequence[UUID]) -> Mapping[UUID, Placement]:
        """One query for the whole roster: where each agent sits, and whether it can work.

        Three things have to be true at once for an agent to have somewhere to work, and
        they fail independently: it was put somewhere at all, that CLI is still installed
        there, and the machine holding it is still beating. Every one of those failures
        comes back as the same verdict — *not ready* — because that is all the layer above
        is allowed to care about (FR-006, FR-006a). The reason rides along beside the
        verdict for the screen alone (FR-006c).

        The join is an outer one on `machines` on purpose. An inner join would silently
        drop an agent whose machine row went missing, and a dropped row reads to the caller
        as *never placed* — the one wrong answer that looks like a right one.
        """
        wanted = list(dict.fromkeys(marius_ids))
        if not wanted:
            return {}

        rows = (
            await self._s.execute(
                select(
                    AgentWorkplaceBindingModel.marius_id,
                    AgentWorkplaceBindingModel.workspace_id,
                    WorkplaceModel.id,
                    WorkplaceModel.ready,
                    WorkplaceModel.not_ready_reason,
                    MachineModel.last_heartbeat_at,
                )
                .join(
                    WorkplaceModel,
                    WorkplaceModel.id == AgentWorkplaceBindingModel.workplace_id,
                )
                .outerjoin(MachineModel, MachineModel.id == WorkplaceModel.machine_id)
                .where(AgentWorkplaceBindingModel.marius_id.in_(wanted))
            )
        ).all()

        cutoff = self._clock() - timedelta(
            seconds=settings.machine_unreachable_after_seconds
        )
        placed: dict[UUID, Placement] = {}
        for marius_id, workspace_id, placement_id, ready, reason, beat in rows:
            # A recorded reason wins over a quiet machine, and that order is deliberate.
            # `cli_removed` was written by a sweep that actually ran on that machine while
            # it was up, so it is a measured fact; the machine being quiet now is the
            # newer event but the vaguer one. Whoever reads this has to reinstall the CLI
            # either way, and telling them only that the machine is off would send them to
            # boot it and find nothing changed.
            if not ready:
                placed[marius_id] = Placement(
                    id=placement_id,
                    workspace_id=workspace_id,
                    ready=False,
                    not_ready_reason=reason,
                    carried_by=CARRIED_BY_DAEMON,
                )
                continue
            alive = beat is not None and _at_least(beat) > cutoff
            placed[marius_id] = Placement(
                id=placement_id,
                workspace_id=workspace_id,
                ready=alive,
                not_ready_reason=None if alive else REASON_MACHINE_UNREACHABLE,
                # Said whether the place is open or shut: who would do the work does not
                # change because the machine holding it went quiet.
                carried_by=CARRIED_BY_DAEMON,
            )
        return placed


def _at_least(moment: datetime) -> datetime:
    """Timestamps read back from SQLite come home without a timezone; Postgres keeps one.

    Comparing the two raises rather than answering wrong, which is the good failure mode,
    but it fails in the watchdog rather than in a test — so the naive one is read as UTC
    here, which is the only thing it has ever meant on the way in.
    """
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment


def options_of(row: WorkplaceModel) -> tuple[PlacementOption, ...]:
    """What a person may choose for an agent put at this workplace (FR-007k, FR-017).

    Read straight out of what the daemon reported the CLI answered. **Nothing here is keyed
    on the CLI's name** — this function would return the same thing for a kind of tool that
    did not exist when it was written, which is the whole of FR-017's ban on deciding a
    tool's abilities from its name.

    Anything malformed is dropped rather than repaired. The column is written by a program on
    somebody else's machine, so it is data from outside; a half-understood entry offered to a
    person as a choice is worse than one that never appears, because they would pick it.
    """
    declared = row.capabilities or {}
    if not isinstance(declared, dict):
        return ()
    offered = declared.get("choices")
    if not isinstance(offered, list):
        return ()

    entries = [
        one
        for one in offered
        if isinstance(one, dict) and isinstance(one.get("key"), str) and one.get("key")
    ]
    # Read first, so a narrowing can be checked against settings that really are offered.
    keys = {one["key"] for one in entries}

    options: list[PlacementOption] = []
    for one in entries:
        key = one["key"]
        raw = one.get("values")
        values = tuple(v for v in raw if isinstance(v, str) and v) if isinstance(raw, list) else ()
        try:
            source = OptionSource(one.get("source"))
        except ValueError:
            # A source this build does not know is treated as the careful reading: values
            # are suggestions, and nothing is refused for being outside them. Guessing the
            # other way would refuse a legitimate value on the strength of a word we could
            # not read.
            source = OptionSource.EXAMPLES
        if not values:
            # A setting with nothing to pick from is not a setting anybody can pick.
            continue
        options.append(
            PlacementOption(
                key=key,
                values=values,
                source=source,
                labels=_labels_of(one.get("labels"), values),
                narrows=_narrows_of(one.get("narrows"), values, keys - {key}),
            )
        )
    return tuple(options)


def _labels_of(raw: object, values: tuple[str, ...]) -> dict[str, str]:
    """Readable names for values this setting actually lists; anything else is dropped."""
    if not isinstance(raw, dict):
        return {}
    return {
        value: label.strip()
        for value, label in raw.items()
        if value in values and isinstance(label, str) and label.strip()
    }


def _narrows_of(
    raw: object, values: tuple[str, ...], other_keys: set[str]
) -> dict[str, dict[str, tuple[str, ...]]]:
    """Which values of other settings each listed value leaves open (FR-007k, revised
    2026-10-26). Kept only where every part is real: a value this setting lists, a setting the
    place offers, and a list of strings. A half-read rule is worse than none — it would refuse
    a choice for a reason nobody stated."""
    if not isinstance(raw, dict):
        return {}
    narrows: dict[str, dict[str, tuple[str, ...]]] = {}
    for value, rule in raw.items():
        if value not in values or not isinstance(rule, dict):
            continue
        kept = {
            other: tuple(v for v in allowed if isinstance(v, str) and v)
            for other, allowed in rule.items()
            if other in other_keys
            and isinstance(allowed, list)
            and all(isinstance(v, str) for v in allowed)
        }
        if kept:
            narrows[value] = kept
    return narrows


async def automations_on_machine(
    session: AsyncSession, machine_id: UUID, *, owner_user_id: UUID
) -> list[tuple[UUID, str, str, UUID]] | None:
    """What automations are set to run on this machine — for its owner only (spec 006 FR-011).

    `None` when the machine is not the caller's: the answer is the same as for a machine that
    does not exist (Constitution I). Otherwise one row per automation not archived whose place is
    one of this machine's workplaces, as (automation id, name, creator's name, workspace id):
    nothing of its prompt or its results, which belong to whoever may see the automation.
    """
    from armarius.infrastructure.database.models import AutomationModel, UserModel

    machine = await session.get(MachineModel, machine_id)
    if machine is None or machine.owner_user_id != owner_user_id:
        return None
    rows = await session.execute(
        select(AutomationModel, UserModel)
        .join(WorkplaceModel, WorkplaceModel.id == AutomationModel.place_id)
        .outerjoin(UserModel, UserModel.id == AutomationModel.created_by_user_id)
        .where(
            WorkplaceModel.machine_id == machine_id,
            AutomationModel.status != "archived",
        )
        .order_by(AutomationModel.name)
    )
    return [
        (a.id, a.name, (u.full_name or u.email) if u is not None else "", a.workspace_id)
        for a, u in rows.all()
    ]
