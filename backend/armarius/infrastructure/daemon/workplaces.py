"""What a machine offers, and the beat that says it is still there (FR-002, FR-004, FR-033).

A **workplace** is one agent CLI on one machine. The daemon sweeps its own machine and reports
the whole list every time; this module is what turns that report into rows. Two rules shape all
of it:

  * **Nothing is ever deleted.** An agent is bound to a workplace for life (FR-007), so a CLI
    that disappears from a machine turns its workplace *not ready* with a reason and keeps the
    row. Deleting it would break the binding of every agent that lived there, and the agent
    would go quiet with nothing to point at.
  * **A reason is a code, never a sentence.** The screen builds the sentence through i18n
    (Constitution VI + VII).

Infrastructure only, like everything else under `daemon/` (Constitution III). Nothing above the
adapter contract may learn that a machine, a workplace or a CLI exists; the layers above ask
one question — is this agent alive — and every not-ready branch here collapses into that same
single answer (FR-006a).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from armarius.domain.entities.placement import PlacementOption
from armarius.infrastructure.daemon.cleanup import forget_machine, leave_workspace
from armarius.infrastructure.daemon.enrollment import MachineIdentity
from armarius.infrastructure.daemon.models import (
    AgentWorkplaceBindingModel,
    MachineModel,
    MachineWorkspaceModel,
    RunClaimModel,
    WorkplaceModel,
)
from armarius.infrastructure.daemon.placement import options_of
from armarius.infrastructure.daemon.serving import serve_workspace
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import (
    MariusModel,
    UserModel,
    WorkspaceMemberModel,
)
from armarius.shared.clock import as_utc, utcnow
from armarius.shared.config import settings
from armarius.shared.errors import BadRequest

# Why a workplace is not ready. Codes, never sentences. They do not overlap: a CLI that is
# gone from the machine says so even if the machine also cannot link, because *this CLI is
# not here* is the thing its operator can act on.
REASON_CLI_REMOVED = "cli_removed"
REASON_LINK_UNSUPPORTED = "link_unsupported"
#: The daemon on that machine was stopped, and said so on its way out (FR-005). Distinct from
#: `cli_removed` although both arrive as the same thing — a workplace the machine stopped
#: reporting — because the two send the person reading the screen to do different work: one to
#: reinstall a CLI, the other to start the daemon again. Without this code a routine restart
#: told every operator their agent CLI had been uninstalled.
REASON_DAEMON_STOPPED = "daemon_stopped"
# The CLI is installed and runs, and nobody is signed in to it — or the sign-in lapsed. The
# workplace cannot do a turn until a person signs in on that machine, and saying so before
# the first run fails is the difference between a screen that reads *ready* over a dead
# login and one that tells the person what to do (measured 2026-11-11: it read *ready*).
REASON_CLI_SIGNED_OUT = "cli_signed_out"

# The range a machine's ceiling may be set to (FR-008).
#
# One at the bottom rather than zero: zero is *stop giving this machine work*, which is a
# different decision with a different word for it, and a ceiling of zero would look on the
# screen like a number somebody mistyped. The top is a guard rather than a measurement —
# nothing here knows how much a given laptop can stand — but an unbounded box invites a
# number that turns one person's own machine into the thing that broke, and every real
# answer is far below it.
MIN_CEILING = 1
MAX_CEILING = 64

# How many times a sync is retried when two of them collide on the unique index over
# (machine_id, workspace_id, cli_kind). One retry is enough by construction: after the loser
# rolls back, the row the winner inserted is there to be found, so the second pass updates
# instead of inserting.
_SYNC_ATTEMPTS = 2


@dataclass(frozen=True)
class ReportedWorkplace:
    """One CLI as the machine found it. Every field is what the daemon measured, not inferred."""

    cli_kind: str
    cli_version: str = ""
    protocol_family: str = ""
    capabilities: dict[str, object] = field(default_factory=dict)
    # Whether the CLI says somebody is signed in to it, when the machine could ask (FR-007r).
    # Three answers on purpose: True and False are what the CLI said, and None is a CLI
    # that has no way of being asked — which must never be read as either.
    signed_in: bool | None = None


@dataclass(frozen=True)
class SyncedWorkplace:
    """One workplace after the sync, as the machine is told about it."""

    id: UUID
    # Which workspace this one serves: a machine holds one workplace per workspace per CLI.
    workspace_id: UUID
    cli_kind: str
    ready: bool
    not_ready_reason: str | None
    # The machine's own readable name, carried here so a workplace can be told apart from the
    # same CLI on the person's other machine (FR-003).
    machine_name: str


@dataclass(frozen=True)
class OfferedWorkplace:
    """One workplace as the person choosing where to put an agent sees it."""

    id: UUID
    cli_kind: str
    machine_name: str
    # What may be set on an agent put here (FR-007k), read from what the CLI answered when
    # the daemon asked it — never from the kind of CLI it is (FR-017).
    options: tuple[PlacementOption, ...] = ()
    # Whose machine it is, when it is not the viewer's own (spec 005 FR-026): an owner putting
    # an agent there runs it on that person's machine and their CLI account, and is told so.
    machine_owner_name: str = ""
    on_someone_elses_machine: bool = False


@dataclass(frozen=True)
class AgentWorkplace:
    """Where one agent works, as a person reads it: the CLI, and the machine it is on."""

    cli_kind: str
    machine_name: str


@dataclass(frozen=True)
class Heartbeat:
    """The answer to one beat."""

    pending_work: bool
    cancel: tuple[UUID, ...]


@dataclass(frozen=True)
class ResidentAgent:
    """One agent living at a workplace. Name included because that is what a person reads."""

    id: UUID
    name: str


@dataclass(frozen=True)
class MachineWorkplace:
    """One agent CLI on one machine, as the person who linked that machine sees it."""

    id: UUID
    cli_kind: str
    cli_version: str
    ready: bool
    # A code, never a sentence: the same fact is read on screen in the patron's own
    # language and written into records in English (Constitution VI, Constitution VII).
    not_ready_reason: str | None
    agents: tuple[ResidentAgent, ...] = ()


@dataclass(frozen=True)
class OwnedMachine:
    """One of a person's own machines, as the list of *my machines* reads it."""

    id: UUID
    display_name: str
    platform: str
    linked_by: str
    reachable: bool


@dataclass(frozen=True)
class LinkedMachine:
    """One machine, everything it can run, and everyone who lives on it."""

    id: UUID
    display_name: str
    platform: str
    daemon_version: str
    last_heartbeat_at: datetime | None
    reachable: bool
    workplaces: list[MachineWorkplace]
    # How many runs this machine is allowed to hold at once (FR-008). Read here rather than
    # only enforced in the claim, because a number a person cannot see is a number they
    # cannot be expected to have chosen — and FR-008 says they choose it.
    max_concurrent: int = 1
    # Why its daemon is not keeping itself current, as a code (FR-008n, revised 2026-10-28).
    update_problem: str | None = None
    # Who linked it, and so whose machine and CLI accounts its agents run on (spec 005 FR-025).
    owner_user_id: UUID | None = None
    owner_name: str = ""
    # How it was linked: `manual` or `desktop` (spec 004 FR-008).
    linked_by: str = "manual"


class DaemonWorkplaceService:
    """Owns `workplaces`, and the two columns of `machines` a live daemon keeps moving."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession] | None = None,
        *,
        clock: Callable[[], datetime] = utcnow,
        on_resync: Callable[[UUID], Awaitable[None]] | None = None,
    ) -> None:
        self._sessionmaker = sessionmaker
        self._clock = clock
        # Tells one machine to report its CLIs again, because the set of workspaces it
        # serves just changed (spec 004 `workplaces.resync`). Optional so a test about rows
        # need not stand up a bus; `None` tells nobody.
        self._on_resync = on_resync

    async def _resync(self, machine_id: UUID) -> None:
        if self._on_resync is None:
            return
        try:
            await self._on_resync(machine_id)
        except Exception:  # pragma: no cover - the rows are already right; the daemon's
            # next start or sync catches up with them.
            logging.getLogger(__name__).exception("could not tell machine %s to resync", machine_id)

    def _sessions(self) -> async_sessionmaker[AsyncSession]:
        # Resolved on use rather than in __init__, for the reason given in enrollment.py: the
        # container is built before the engine is necessarily pointed at its database.
        return self._sessionmaker or get_sessionmaker()

    async def sync(
        self,
        machine: MachineIdentity,
        *,
        reported: Sequence[ReportedWorkplace],
        symlink_capable: bool,
        stopping: bool = False,
    ) -> list[SyncedWorkplace]:
        """Make the stored workplaces of one machine match what it just reported (FR-002).

        The daemon sends its whole list every time rather than a difference, so this is the one
        place that knows which CLIs left. A missing CLI is not a missing row.

        ``stopping`` is the daemon saying this is the last thing it will send before it exits
        (FR-005). It changes no rows that the ordinary path would not change; it changes only
        the *reason* written on them, and that reason is the sentence an operator acts on.
        """
        for attempt in range(_SYNC_ATTEMPTS):
            try:
                return await self._sync_once(
                    machine,
                    reported=reported,
                    symlink_capable=symlink_capable,
                    stopping=stopping,
                )
            except IntegrityError:
                # Two syncs from the same machine raced and both tried to insert the same
                # cli_kind. The unique index refused one of them, which is exactly its job;
                # the loser starts again and finds the row this time.
                if attempt == _SYNC_ATTEMPTS - 1:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    async def _sync_once(
        self,
        machine: MachineIdentity,
        *,
        reported: Sequence[ReportedWorkplace],
        symlink_capable: bool,
        stopping: bool = False,
    ) -> list[SyncedWorkplace]:
        now = self._clock()
        async with self._sessions()() as session:
            try:
                # One workplace per (workspace, CLI): the machine's list is fanned out to
                # every workspace it serves (spec 004 FR-006a), so the same CLI is offered
                # in each of them and claims there independently.
                found = await session.execute(
                    select(WorkplaceModel).where(
                        WorkplaceModel.machine_id == machine.machine_id,
                        WorkplaceModel.workspace_id.in_(list(machine.workspace_ids)),
                    )
                )
                stored = {(row.workspace_id, row.cli_kind): row for row in found.scalars()}

                machine_row = await session.get(MachineModel, machine.machine_id)
                if machine_row is not None:
                    machine_row.symlink_capable = symlink_capable
                    machine_row.updated_at = now
                    # A machine that is talking to us is a machine that is there. Reachability
                    # is not the property of one route — it is what any authenticated call
                    # from that machine demonstrates, and reading it off the beat alone would
                    # leave a daemon that is mid-sweep, or whose beat loop has not started
                    # yet, looking dead while it is plainly in the middle of a sentence.
                    #
                    # This is still not a liveness signal for any *agent* on the machine, and
                    # that line is the one FR-055b draws. Reaching the machine says nothing
                    # about whether a CLI on it can run — which is exactly the question the
                    # rest of this call answers, separately, from what the machine reported.
                    machine_row.last_heartbeat_at = now
                machine_name = machine_row.display_name if machine_row else ""

                # A machine that cannot link the pieces of a CLI's home that have to be linked
                # offers no usable workplace at all — session state would be silently lost
                # instead of kept (research.md §5). It is a property of the machine, so it
                # lands on every workplace on it.
                blocked = None if symlink_capable else REASON_LINK_UNSUPPORTED

                for workspace_id, one in (
                    (ws, one) for ws in sorted(machine.workspace_ids) for one in reported
                ):
                    row = stored.pop((workspace_id, one.cli_kind), None)
                    if row is None:
                        row = WorkplaceModel(
                            id=uuid4(),
                            workspace_id=workspace_id,
                            machine_id=machine.machine_id,
                            cli_kind=one.cli_kind,
                            created_at=now,
                        )
                        session.add(row)
                    row.cli_version = one.cli_version
                    row.protocol_family = one.protocol_family
                    row.capabilities = one.capabilities
                    # Signed out is the CLI's own answer, asked without running a turn
                    # (FR-007r). Only a plain *no* closes the workplace: a CLI that could
                    # not be asked is offered exactly as it was before anyone could ask.
                    why = blocked or (
                        REASON_CLI_SIGNED_OUT if one.signed_in is False else None
                    )
                    row.ready = why is None
                    row.not_ready_reason = why
                    row.updated_at = now

                # Whatever is left in `stored` was registered before and is not on the machine
                # any more. It stops being offered work and says why; it does not stop
                # existing (FR-033).
                #
                # Why it stopped being reported is the machine's to say, and it says it by
                # calling this door one last time as it exits (FR-005). Guessing `cli_removed`
                # for a daemon that was simply stopped is not a small inaccuracy: it is the
                # difference between "start the daemon again" and "go and reinstall gemini",
                # and only one of those makes the workplace come back.
                closed = REASON_DAEMON_STOPPED if stopping else REASON_CLI_REMOVED
                for gone in stored.values():
                    gone.ready = False
                    gone.not_ready_reason = closed
                    gone.updated_at = now

                await session.commit()
            except Exception:
                await session.rollback()
                raise

            synced = [
                SyncedWorkplace(
                    id=row.id,
                    workspace_id=row.workspace_id,
                    cli_kind=row.cli_kind,
                    ready=row.ready,
                    not_ready_reason=row.not_ready_reason,
                    machine_name=machine_name,
                )
                for row in await self._workplaces_of(session, machine)
            ]
        return synced

    async def heartbeat(
        self,
        machine: MachineIdentity,
        *,
        free_slots: int,
        running: Sequence[UUID],
        update_problem: str | None = None,
        daemon_version: str | None = None,
    ) -> Heartbeat:
        """Record that this machine is still there, and answer what it should do next (FR-004).

        What is written here is the *machine's* liveness and nothing else. A beat proves the
        daemon can be reached; it says nothing about whether an agent CLI on that machine can
        run, and treating it as if it did would leave a machine whose CLI was uninstalled
        looking alive forever (FR-055b).
        """
        now = self._clock()
        async with self._sessions()() as session:
            try:
                await session.execute(
                    update(MachineModel)
                    .where(MachineModel.id == machine.machine_id)
                    # Written on every beat, absent included: a daemon that stopped sending a
                    # problem is a daemon that no longer has one (FR-008n, revised 2026-10-28).
                    .values(
                        last_heartbeat_at=now,
                        update_problem=update_problem or None,
                        **({"daemon_version": daemon_version} if daemon_version else {}),
                    )
                )

                mine = {row.id for row in await self._workplaces_of(session, machine)}
                pending = False
                if free_slots > 0 and mine:
                    # Telling a full machine that work is waiting is noise: it cannot take it,
                    # and the ask it prompts comes back empty. The number it just reported is
                    # the freshest reading there is, and it is used here rather than stored —
                    # a stored copy would be wrong from the next beat onwards.
                    waiting = await session.execute(
                        select(RunClaimModel.run_id)
                        .where(
                            RunClaimModel.workspace_id.in_(list(machine.workspace_ids)),
                            RunClaimModel.workplace_id.in_(mine),
                            RunClaimModel.machine_id.is_(None),
                        )
                        .limit(1)
                    )
                    pending = waiting.first() is not None

                cancel: tuple[UUID, ...] = ()
                if running:
                    held = await session.execute(
                        select(RunClaimModel.run_id).where(
                            RunClaimModel.workspace_id.in_(list(machine.workspace_ids)),
                            RunClaimModel.machine_id == machine.machine_id,
                            RunClaimModel.run_id.in_(list(running)),
                        )
                    )
                    still_ours = set(held.scalars())
                    # Order preserved from what the machine reported, so the same situation
                    # produces the same answer twice.
                    cancel = tuple(
                        run_id for run_id in running if run_id not in still_ours
                    )

                await session.commit()
            except Exception:
                await session.rollback()
                raise
        return Heartbeat(pending_work=pending, cancel=cancel)

    async def list_ready(
        self, workspace_id: UUID, *, for_user_id: UUID | str | None = None
    ) -> list[OfferedWorkplace]:
        """Every workplace in one workspace that can take an agent right now (FR-007f).

        Only the ready ones. Offering a workplace whose CLI has been uninstalled would let
        somebody create an agent that is offline from its first second — and because the
        attachment can never be changed (FR-007), the only way out of that would be to
        delete the agent and start again.

        With `for_user_id`, only the ones that person may use (spec 005 FR-025, FR-027): the
        workplaces on their own machines, and — for an owner of the workspace — everyone's,
        each marked with whose machine it is.

        The machine's name rides along because a person picking between `claude_code` on
        two of their own machines has nothing else to tell them apart (FR-003).
        """
        who: UUID | None = None
        if for_user_id is not None:
            try:
                who = for_user_id if isinstance(for_user_id, UUID) else UUID(str(for_user_id))
            except ValueError:
                return []
        async with self._sessions()() as session:
            found = await session.execute(
                select(WorkplaceModel, MachineModel.display_name, MachineModel.owner_user_id)
                .join(MachineModel, MachineModel.id == WorkplaceModel.machine_id)
                .where(
                    WorkplaceModel.workspace_id == workspace_id,
                    WorkplaceModel.ready.is_(True),
                )
                .order_by(MachineModel.display_name, WorkplaceModel.cli_kind)
            )
            rows = found.all()
            is_owner = False
            names: dict[UUID, str] = {}
            if who is not None:
                member = await session.get(WorkspaceMemberModel, (workspace_id, who))
                is_owner = member is not None and member.role == "owner"
                others = {o for _, _, o in rows if o is not None and o != who}
                if others:
                    for user in (
                        await session.execute(select(UserModel).where(UserModel.id.in_(others)))
                    ).scalars():
                        names[user.id] = user.full_name or user.email
            offered: list[OfferedWorkplace] = []
            for row, machine_name, owner in rows:
                elsewhere = who is not None and owner != who
                if elsewhere and not is_owner:
                    continue
                offered.append(
                    OfferedWorkplace(
                        id=row.id,
                        cli_kind=row.cli_kind,
                        machine_name=machine_name or "",
                        options=options_of(row),
                        machine_owner_name=names.get(owner, "") if elsewhere and owner else "",
                        on_someone_elses_machine=elsewhere,
                    )
                )
            return offered

    async def where_agents_work(
        self, marius_ids: Sequence[UUID]
    ) -> dict[UUID, AgentWorkplace]:
        """Which CLI, on which machine, each of these agents works at (FR-003, FR-007o).

        An agent attached nowhere — never placed, or its machine taken out of the workspace —
        is simply absent. A person asking *what is this agent running on* is asking a
        question the layers above are not allowed to phrase (Constitution III), so the
        answer is read here and handed straight to the screen.
        """
        wanted = list(marius_ids)
        if not wanted:
            return {}
        async with self._sessions()() as session:
            found = await session.execute(
                select(
                    AgentWorkplaceBindingModel.marius_id,
                    WorkplaceModel.cli_kind,
                    MachineModel.display_name,
                )
                .join(WorkplaceModel, WorkplaceModel.id == AgentWorkplaceBindingModel.workplace_id)
                .join(MachineModel, MachineModel.id == WorkplaceModel.machine_id)
                .where(AgentWorkplaceBindingModel.marius_id.in_(wanted))
            )
            return {
                marius_id: AgentWorkplace(cli_kind=cli_kind, machine_name=machine_name or "")
                for marius_id, cli_kind, machine_name in found.all()
            }

    async def list_machines(self, workspace_id: UUID) -> list[LinkedMachine]:
        """Every machine here, what it can run, and who lives on it (FR-003, FR-007a, FR-033).

        **The same reachability rule the liveness verdict uses**, not a second one written
        for the screen. Two rules would eventually disagree, and the shape of the
        disagreement is the worst one available: the machines screen saying a machine is off
        while the agent on it still counts as online, or the reverse. A person reading two
        contradictory answers trusts neither, which is worse than one answer being wrong.

        A CLI that was uninstalled keeps its row and turns *not ready* rather than
        disappearing — that is what makes it visible at all, and it is the whole of FR-033.
        The agents attached to it stay attached, because that attachment is for life
        (FR-007): the screen has to be able to show *who is stranded here*, which is the
        question the person is actually asking when a workplace goes red.
        """
        async with self._sessions()() as session:
            machines = list(
                (
                    await session.execute(
                        select(MachineModel)
                        .join(
                            MachineWorkspaceModel,
                            MachineWorkspaceModel.machine_id == MachineModel.id,
                        )
                        .where(MachineWorkspaceModel.workspace_id == workspace_id)
                        .order_by(MachineModel.display_name, MachineModel.id)
                    )
                ).scalars()
            )
            if not machines:
                return []

            places = list(
                (
                    await session.execute(
                        select(WorkplaceModel)
                        .where(WorkplaceModel.workspace_id == workspace_id)
                        .order_by(WorkplaceModel.cli_kind)
                    )
                ).scalars()
            )
            # Every agent on every workplace in one read. Asked per workplace this would be
            # one query per CLI per machine, and the answer is a single small join.
            residents = (
                await session.execute(
                    select(
                        AgentWorkplaceBindingModel.workplace_id,
                        MariusModel.id,
                        MariusModel.name,
                    )
                    .join(
                        MariusModel,
                        MariusModel.id == AgentWorkplaceBindingModel.marius_id,
                    )
                    .where(AgentWorkplaceBindingModel.workspace_id == workspace_id)
                    .order_by(MariusModel.name)
                )
            ).all()

        living: dict[UUID, list[ResidentAgent]] = {}
        for workplace_id, marius_id, name in residents:
            living.setdefault(workplace_id, []).append(
                ResidentAgent(id=marius_id, name=name or "")
            )

        cutoff = self._clock() - timedelta(
            seconds=settings.machine_unreachable_after_seconds
        )
        by_machine: dict[UUID, list[WorkplaceModel]] = {}
        for place in places:
            by_machine.setdefault(place.machine_id, []).append(place)
        owners = {m.owner_user_id for m in machines if m.owner_user_id is not None}
        names: dict[UUID, str] = {}
        if owners:
            async with self._sessions()() as session:
                for user in (
                    await session.execute(select(UserModel).where(UserModel.id.in_(owners)))
                ).scalars():
                    names[user.id] = user.full_name or user.email

        return [
            LinkedMachine(
                id=machine.id,
                display_name=machine.display_name or "",
                owner_user_id=machine.owner_user_id,
                owner_name=names.get(machine.owner_user_id, "") if machine.owner_user_id else "",
                platform=machine.platform or "",
                daemon_version=machine.daemon_version or "",
                # Through `as_utc` for the same reason the hold deadline is: a timestamp
                # column comes back tz-aware from one engine and naive from another, and a
                # naive one serialises without an offset. A browser reads an offset-less
                # ISO string as **local time**, so the same beat would be shown hours out
                # on any machine that is not on UTC — wrong, and wrong quietly.
                last_heartbeat_at=as_utc(machine.last_heartbeat_at),
                max_concurrent=machine.max_concurrent,
                update_problem=machine.update_problem,
                linked_by=machine.linked_by or "manual",
                reachable=(
                    machine.last_heartbeat_at is not None
                    and as_utc(machine.last_heartbeat_at) > cutoff
                ),
                workplaces=[
                    MachineWorkplace(
                        id=place.id,
                        cli_kind=place.cli_kind,
                        cli_version=place.cli_version or "",
                        ready=bool(place.ready),
                        not_ready_reason=place.not_ready_reason,
                        agents=tuple(living.get(place.id, ())),
                    )
                    for place in by_machine.get(machine.id, [])
                ],
            )
            for machine in machines
        ]

    async def set_ceiling(
        self, workspace_id: UUID, machine_id: UUID, ceiling: int
    ) -> LinkedMachine | None:
        """Set how many runs one machine may hold at once (FR-008). None if it is not here.

        The number is the **server's**, which is the whole of FR-008d: a daemon reports the
        slots it believes are free and the claim takes the smaller of the two, so this column
        is the half that cannot be talked up by a machine reporting optimistically. Until it
        could be written it was a constant 1 in a migration's default, and a constant is not
        the adjustable ceiling FR-008 asks for — it is a ceiling nobody can reach.

        Scoped by workspace as well as by id, so a machine in somebody else's workspace
        answers exactly like one that does not exist (Constitution I).

        Takes effect on the **next** ask for work. Runs already out are not recalled: the
        claim is what reads this number, and a run past that point is being executed on a
        machine that was told to have it.
        """
        if not MIN_CEILING <= ceiling <= MAX_CEILING:
            raise BadRequest(
                "machine_ceiling_out_of_range",
                least=str(MIN_CEILING),
                most=str(MAX_CEILING),
            )
        async with self._sessions()() as session:
            row = await _serving(session, workspace_id, machine_id)
            if row is None:
                return None
            row.max_concurrent = ceiling
            await session.commit()
        # Read back through the one place that assembles this shape, rather than patching a
        # copy here: the screen that made the change redraws from this answer, and a second
        # assembly is a second chance for the two to disagree.
        for machine in await self.list_machines(workspace_id):
            if machine.id == machine_id:
                return machine
        return None  # pragma: no cover - unlinked between the write and the read

    async def rename(
        self, workspace_id: UUID, machine_id: UUID, name: str
    ) -> tuple[LinkedMachine, list[UUID]] | None:
        """Give a machine the name its owner chose (spec 005 FR-028, T062). None if not here.

        One name for the machine, in every workspace it serves (decided 2026-12-12): the caller
        has already been checked to be its owner. From now on the name the machine reports about
        itself when it is linked again no longer replaces this one. Answers the machine as this
        workspace sees it, and every workspace it serves, so each can be told to look again.
        """
        given = name.strip()
        if not given:
            raise BadRequest("machine_name_empty")
        async with self._sessions()() as session:
            row = await _serving(session, workspace_id, machine_id)
            if row is None:
                return None
            row.display_name = given[:200]
            row.name_given = True
            row.updated_at = utcnow()
            served = list(
                (
                    await session.execute(
                        select(MachineWorkspaceModel.workspace_id).where(
                            MachineWorkspaceModel.machine_id == machine_id
                        )
                    )
                ).scalars()
            )
            await session.commit()
        for machine in await self.list_machines(workspace_id):
            if machine.id == machine_id:
                return machine, sorted(served)
        return None  # pragma: no cover - unlinked between the write and the read

    async def owner_of(self, workspace_id: UUID, machine_id: UUID) -> UUID | None | bool:
        """Who linked this machine; `False` when it is not in this workspace at all."""
        async with self._sessions()() as session:
            machine = await _serving(session, workspace_id, machine_id)
        if machine is None:
            return False
        return machine.owner_user_id

    async def withdraw(self, workspace_id: UUID, user_id: UUID) -> list[UUID]:
        """Take every machine of `user_id` out of this workspace (spec 005 FR-016).

        Out of **this workspace only** (spec 004 FR-006b, SC-008): the machine is its owner's
        and keeps serving their other workspaces with the same token. Removing it outright
        here would let leaving one workspace kill the machine everywhere else. Returns the
        agents left with nowhere to work."""
        async with self._sessions()() as session:
            mine = list(
                (
                    await session.execute(
                        select(MachineModel.id)
                        .join(
                            MachineWorkspaceModel,
                            MachineWorkspaceModel.machine_id == MachineModel.id,
                        )
                        .where(
                            MachineWorkspaceModel.workspace_id == workspace_id,
                            MachineModel.owner_user_id == user_id,
                        )
                    )
                ).scalars()
            )
        homeless: list[UUID] = []
        for machine_id in mine:
            homeless.extend(await self.leave_workspace(workspace_id, machine_id) or [])
        return homeless

    async def mine(self, user_id: UUID) -> list[OwnedMachine]:
        """Every machine this person owns, wherever it serves (spec 004 `GET /v1/me/machines`).

        Nothing here says which workspaces a machine serves: the screen compares with the list
        of the workspace it is showing (FR-006d).
        """
        cutoff = self._clock() - timedelta(seconds=settings.machine_unreachable_after_seconds)
        async with self._sessions()() as session:
            rows = (
                await session.execute(
                    select(MachineModel)
                    .where(MachineModel.owner_user_id == user_id)
                    .order_by(MachineModel.display_name, MachineModel.id)
                )
            ).scalars()
            return [
                OwnedMachine(
                    id=row.id,
                    display_name=row.display_name or "",
                    platform=row.platform or "",
                    linked_by=row.linked_by,
                    reachable=(
                        row.last_heartbeat_at is not None
                        and as_utc(row.last_heartbeat_at) > cutoff
                    ),
                )
                for row in rows
            ]

    async def join_workspace(self, workspace_id: UUID, machine_id: UUID, owner_id: UUID) -> bool:
        """Its owner brings a machine into a workspace they belong to (spec 004 FR-006b).

        False when the machine is not theirs — which the door reads as *not there*. Bringing it
        in twice is the same as once. The machine is told to report again, and the workspace
        hears that a machine arrived.
        """
        async with self._sessions()() as session:
            machine = await session.get(MachineModel, machine_id)
            if machine is None or machine.owner_user_id != owner_id:
                return False
            added = await serve_workspace(session, machine_id, workspace_id, self._clock())
            await session.commit()
        if added:
            await self._resync(machine_id)
        return True

    async def leave_workspace(self, workspace_id: UUID, machine_id: UUID) -> list[UUID] | None:
        """Take a machine out of one workspace and leave it serving the rest (FR-006e).

        Answers with the agents placed on it here, now unplaced — or `None` when the machine
        does not serve this workspace, which reads exactly like a machine that does not exist
        (Constitution I). The machine is then told to report its CLIs again, so its own list
        stops naming the workplaces that are gone.
        """
        async with self._sessions()() as session:
            if await _serving(session, workspace_id, machine_id) is None:
                return None
            unplaced = list(
                (
                    await session.execute(
                        select(AgentWorkplaceBindingModel.marius_id)
                        .join(
                            WorkplaceModel,
                            WorkplaceModel.id == AgentWorkplaceBindingModel.workplace_id,
                        )
                        .where(
                            WorkplaceModel.machine_id == machine_id,
                            WorkplaceModel.workspace_id == workspace_id,
                        )
                    )
                ).scalars()
            )
            await leave_workspace(session, machine_id, workspace_id)
            await session.commit()
        await self._resync(machine_id)
        return unplaced

    async def remove(self, workspace_id: UUID, machine_id: UUID) -> list[UUID] | None:
        """Take a machine out of its workspace (FR-001d).

        Answers with the agents that lived here and are now unplaced, so the caller can have
        them measured at once (FR-006e) — or `None` if the machine is not here at all. An
        empty list is a machine nobody was put on, which is a successful removal.

        **This is a credential withdrawal first and a tidy-up second.** Every linked machine
        holds a live token, and until this door existed there was no way to take one back:
        a machine retired, sold or lost kept its papers for as long as the row stood. FR-001
        gave an in and no out.

        What goes with it is written down in ``cleanup.forget_machine``, beside the tables it
        is a list of. The short version: the agents that lived here become **unplaced**, not
        deleted — offline with a reason, and working again the moment they are put somewhere
        else — and runs this machine held lose their claim, which is what *the machine is
        gone* honestly means.

        No refusal for a machine that is busy. A machine one wants revoked is exactly the one
        likely to be holding work, and a door that declines while it is in use is a door that
        is closed when it is needed.

        Scoped by workspace as well as by id, so a machine in somebody else's workspace
        answers exactly like one that does not exist (Constitution I).
        """
        async with self._sessions()() as session:
            row = await _serving(session, workspace_id, machine_id)
            if row is None:
                return None
            # Read before the bindings go: afterwards nothing records who lived here.
            unplaced = list(
                (
                    await session.execute(
                        select(AgentWorkplaceBindingModel.marius_id)
                        .join(
                            WorkplaceModel,
                            WorkplaceModel.id == AgentWorkplaceBindingModel.workplace_id,
                        )
                        .where(WorkplaceModel.machine_id == machine_id)
                    )
                ).scalars()
            )
            await forget_machine(session, machine_id)
            await session.commit()
        return unplaced

    async def _workplaces_of(
        self, session: AsyncSession, machine: MachineIdentity
    ) -> list[WorkplaceModel]:
        """Every workplace of one machine, in a stable order.

        Ordered by `cli_kind` so two syncs that found the same CLIs answer identically. A list
        whose order moves looks, to whatever reads it next, like a machine whose CLIs keep
        changing.
        """
        rows = await session.execute(
            select(WorkplaceModel)
            .where(
                WorkplaceModel.machine_id == machine.machine_id,
                WorkplaceModel.workspace_id.in_(list(machine.workspace_ids)),
            )
            .order_by(WorkplaceModel.cli_kind, WorkplaceModel.workspace_id)
        )
        return list(rows.scalars())


async def _serving(
    session: AsyncSession, workspace_id: UUID, machine_id: UUID
) -> MachineModel | None:
    """The machine, if it serves this workspace; `None` otherwise.

    The one way a workspace-scoped door finds a machine, so a machine serving somebody
    else's workspace answers exactly like one that does not exist (Constitution I).
    """
    return (
        await session.execute(
            select(MachineModel)
            .join(MachineWorkspaceModel, MachineWorkspaceModel.machine_id == MachineModel.id)
            .where(
                MachineModel.id == machine_id,
                MachineWorkspaceModel.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
