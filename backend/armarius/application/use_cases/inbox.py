"""Patron inbox use cases (spec 001 §11).

Every way in and out publishes on the patron's own event channel. That is not a nicety:
without the push, the Inbox page has to poll to notice a new item, which Constitution IV
forbids outright. If you add another entry point here, publish from it too.

Routing is by recipient group, never by broadcast (spec 005 FR-031): a letter goes to the
project's patron, the owner of the agent concerned and the workspace's owners — worked out by
`recipients_for`, the one place that answers *who gets this* — and a person sees the letters
they are in the group of and nothing else. A letter addressed to others reads as *not found*,
not *forbidden*, so its existence does not leak (Constitution I).

One letter, many recipients: the first answer closes it for all of them, by a single
`UPDATE … WHERE status = 'pending'`. A second answer arriving in the same second finds nothing
to close and is told so (`already_answered`), and nothing the answer triggers runs twice.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.access import (
    group_of_item,
    recipients_for,
    related_agent_for,
)
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.inbox_item import (
    AUTOMATION_KINDS,
    InboxItem,
    InboxItemKind,
    InboxItemStatus,
)
from armarius.domain.services.reminders import due_reminder_tier
from armarius.infrastructure.events.topic_bus import TopicEventBus, patron_topic
from armarius.shared.clock import as_utc, utcnow
from armarius.shared.errors import Conflict, NotFound
from armarius.shared.logging import get_logger

if TYPE_CHECKING:  # pragma: no cover — typing only, keeps the import graph acyclic
    from armarius.application.use_cases.projects import ProjectService

logger = get_logger(__name__)

EVENT_ITEM_PLACED = "inbox.item_added"
EVENT_ITEM_RESOLVED = "inbox.item_resolved"
EVENT_ITEM_REMINDED = "inbox.reminded"

# The system floor, used when an item has no project or the project is gone.
_DEFAULT_REMINDER_HOURS: tuple[int, ...] = (8, 24, 72)


class InboxService:
    def __init__(
        self,
        uow_factory: UowFactory,
        control_bus: TopicEventBus,
        *,
        projects: ProjectService | None = None,
    ) -> None:
        self._uow = uow_factory
        self._bus = control_bus
        # Only the reminder ladder needs this, and only to read per-project tiers.
        self._projects = projects

    async def place(
        self,
        *,
        workspace_id: UUID,
        kind: InboxItemKind,
        title: str,
        body: str | None = None,
        project_id: UUID | None = None,
        task_id: UUID | None = None,
        attempt_dossier: dict[str, object] | None = None,
    ) -> InboxItem:
        """Park a decision on its recipient group and tell each of their browsers."""
        async with self._uow() as uow:
            item = await self.place_within(
                uow,
                workspace_id=workspace_id,
                kind=kind,
                title=title,
                body=body,
                project_id=project_id,
                task_id=task_id,
                attempt_dossier=attempt_dossier,
            )
            await uow.commit()

        await self._publish(EVENT_ITEM_PLACED, item)
        return item

    async def place_addressed(
        self,
        *,
        workspace_id: UUID,
        kind: InboxItemKind,
        recipient_user_ids: Sequence[str],
        title: str,
        params: dict[str, object] | None = None,
        automation_id: UUID | None = None,
        automation_run_id: UUID | None = None,
    ) -> InboxItem:
        """A letter addressed to named people, not to a project's group (spec 006, R12).

        `params` is what the screen builds its sentence from (Constitution VII): codes and
        values, never a sentence. It rides in the letter's dossier.
        """
        item = InboxItem(
            workspace_id=workspace_id,
            recipient_user_ids=list(dict.fromkeys(recipient_user_ids)),
            kind=kind,
            status=InboxItemStatus.PENDING,
            title=title,
            attempt_dossier=dict(params or {}),
            created_at=utcnow(),
            automation_id=automation_id,
            automation_run_id=automation_run_id,
        )
        async with self._uow() as uow:
            await uow.inbox.add(item)
            await uow.commit()
        await self._publish(EVENT_ITEM_PLACED, item)
        return item

    async def place_within(
        self,
        uow: UnitOfWork,
        *,
        workspace_id: UUID | None,
        kind: InboxItemKind,
        title: str,
        body: str | None = None,
        project_id: UUID | None = None,
        task_id: UUID | None = None,
        attempt_dossier: dict[str, object] | None = None,
        now: datetime | None = None,
    ) -> InboxItem:
        """The write half of `place`. **The caller owns the transaction and the push.**"""
        project = await uow.projects.get(project_id) if project_id is not None else None
        related = await related_agent_for(
            uow, project_id=project_id, task_id=task_id, kind=kind
        )
        item = InboxItem(
            workspace_id=workspace_id,
            recipient_user_ids=await recipients_for(
                uow, project, related, workspace_id=workspace_id
            ),
            project_id=project_id,
            task_id=task_id,
            kind=kind,
            status=InboxItemStatus.PENDING,
            title=title,
            body=body,
            attempt_dossier=dict(attempt_dossier or {}),
            created_at=now or utcnow(),
        )
        return await uow.inbox.add(item)

    async def list_for(
        self,
        recipient_user_id: str,
        *,
        status: InboxItemStatus | None = InboxItemStatus.PENDING,
        project_id: UUID | None = None,
    ) -> Sequence[InboxItem]:
        async with self._uow() as uow:
            return await uow.inbox.list_for_recipient(
                recipient_user_id, status=status, project_id=project_id
            )

    async def pending_for_project(self, project_id: UUID) -> Sequence[InboxItem]:
        """What this project is still asking, whoever it was asked of.

        The duplicate check and the *deciding closes what was waiting* sweeps read this:
        whether a question is open is a fact about the project, not about one recipient
        (spec 005 R4).
        """
        async with self._uow() as uow:
            return await uow.inbox.list_pending_for_project(project_id)

    async def explain(
        self, items: Sequence[InboxItem]
    ) -> dict[UUID, tuple[dict[str, list[str]], str | None]]:
        """Per letter: why each recipient is in its group, and who answered it by name.

        Worked out from today's project and agents, once per project for a whole page. A
        name is read for the answerer only — the screen names recipients from the member
        list, where somebody who has left reads as *former member* (spec 005 R10).
        """
        out: dict[UUID, tuple[dict[str, list[str]], str | None]] = {}
        groups: dict[tuple[UUID | None, UUID | None, InboxItemKind], dict[str, list[str]]] = {}
        names: dict[str, str | None] = {}
        async with self._uow() as uow:
            for item in items:
                if item.kind in AUTOMATION_KINDS:
                    # Addressed by name to the automation's creator: no group to explain.
                    out[item.id] = ({u: ["creator"] for u in item.recipient_user_ids}, None)
                    continue
                key = (item.project_id, item.task_id if item.task_id else None, item.kind)
                if key not in groups:
                    groups[key] = (await group_of_item(uow, item)).marks
                marks = {u: list(groups[key].get(u, [])) for u in item.recipient_user_ids}
                who = item.answered_by_user_id
                if who and who not in names:
                    try:
                        user = await uow.users.get(UUID(who))
                    except ValueError:
                        user = None
                    names[who] = (user.full_name or user.email) if user else None
                out[item.id] = (marks, names.get(who) if who else None)
        return out

    async def get(self, item_id: UUID) -> InboxItem | None:
        """One item, unscoped. For callers that already know who is asking.

        Deliberately does no recipient check: the freeze guard needs to know which project
        an item belongs to *before* the route runs, and the route itself is what hides
        another patron's item behind a 404.
        """
        async with self._uow() as uow:
            return await uow.inbox.get(item_id)

    async def resolve(self, item_id: UUID, *, answered_by: str | None = None) -> InboxItem:
        """Mark an item handled.

        ``answered_by`` is the caller's identity when a person resolves it through the API;
        leave it out for system-initiated resolution (the approve action closing its own
        waiting item). Somebody outside the letter's group gets the same answer as a missing
        item, so nobody can probe for other people's letters.
        """
        async with self._uow() as uow:
            item, changed = await self.resolve_within(uow, item_id, answered_by=answered_by)
            if not changed:
                return item
            await uow.commit()

        await self._publish(EVENT_ITEM_RESOLVED, item)
        return item

    async def resolve_as(self, item_id: UUID, decided_by: str | None) -> InboxItem | None:
        """Close a letter the decision itself answered, recording who decided.

        For the doors where the answer is an action somewhere else — approving the plan,
        moving the phase, opening a batch. The door already checked the person may decide,
        so no group check here, and a letter already closed is simply left alone.
        """
        async with self._uow() as uow:
            item = await uow.inbox.get(item_id)
            if item is None or item.status is not InboxItemStatus.PENDING:
                return item
            now = utcnow()
            if not await uow.inbox.close(
                item_id,
                status=InboxItemStatus.RESOLVED,
                resolved_at=now,
                answered_by_user_id=decided_by,
            ):
                return item
            await uow.commit()
        item.status = InboxItemStatus.RESOLVED
        item.resolved_at = now
        item.answered_by_user_id = decided_by
        await self._publish(EVENT_ITEM_RESOLVED, item)
        return item

    async def resolve_within(
        self, uow: UnitOfWork, item_id: UUID, *, answered_by: str | None = None
    ) -> tuple[InboxItem, bool]:
        """The write half of `resolve`. **The caller owns the transaction.**

        Returns the item and whether this call is what closed it. A caller that has to
        change something else in the same breath — the patron answering an escalation
        both acts on the task and closes the letter — needs both writes behind one commit,
        and needs to know whether the answer had already been recorded so a retry does not
        act twice. `False` means somebody got here first.

        The close is one conditional statement, so of two people answering in the same
        second exactly one gets `True`, even on two connections (spec 005 R4).
        """
        item = await uow.inbox.get(item_id)
        if item is None:
            raise NotFound("inbox_item_not_found")
        if answered_by is not None and not item.addressed_to(answered_by):
            raise NotFound("inbox_item_not_found")
        if item.status is not InboxItemStatus.PENDING:
            # Already off the waiting list, whichever way it left. Asked rather than
            # "is it RESOLVED" so that a voided letter cannot be turned into a resolved
            # one — that would record an answer the patron never gave.
            return item, False
        now = utcnow()
        if not await uow.inbox.close(
            item_id,
            status=InboxItemStatus.RESOLVED,
            resolved_at=now,
            answered_by_user_id=answered_by,
        ):
            fresh = await uow.inbox.get(item_id)
            return (fresh or item), False
        item.status = InboxItemStatus.RESOLVED
        item.resolved_at = now
        item.answered_by_user_id = answered_by
        return item, True

    @staticmethod
    def refuse_late_answer(item: InboxItem, answered_by: str | None) -> None:
        """A person answering a letter somebody else already answered is told so (FR-031).

        The same person pressing twice is not refused — their answer stands and a repeat
        changes nothing — and neither is anyone pressing a letter nobody answered: one the
        system closed, or one retired with its project (FR-005), which simply stays as it is.
        """
        if answered_by is None or item.status is not InboxItemStatus.RESOLVED:
            return
        if item.answered_by_user_id in (None, answered_by):
            return
        raise Conflict("already_answered")

    async def publish_resolved(self, item: InboxItem) -> None:
        """Announce a resolution whose write landed under somebody else's transaction."""
        await self._publish(EVENT_ITEM_RESOLVED, item)

    async def publish_placed(self, item: InboxItem) -> None:
        """Announce a letter written under somebody else's transaction."""
        await self._publish(EVENT_ITEM_PLACED, item)

    async def regroup_project(self, project_id: UUID) -> int:
        """Work out again who each letter still waiting on this project goes to (FR-033).

        Called when the project's patron changes. Returns how many letters changed hands.
        Everybody who was in or is now in a changed group is told, so a letter leaves one
        inbox and lands in another without a reload.
        """
        changed: list[tuple[InboxItem, list[str]]] = []
        async with self._uow() as uow:
            for item in await uow.inbox.list_pending_for_project(project_id):
                group = await group_of_item(uow, item)
                if not group.user_ids or set(group.user_ids) == set(item.recipient_user_ids):
                    continue
                before = list(item.recipient_user_ids)
                await uow.inbox.set_recipients(item.id, group.user_ids)
                item.recipient_user_ids = list(group.user_ids)
                changed.append((item, before))
            if changed:
                await uow.commit()
        for item, before in changed:
            # Those it was taken from hear it leave — unless they have left the workspace
            # themselves: a departed person's channel carries nothing of the workspace's.
            still_here = await self._still_members(item.workspace_id, before)
            await self._publish(EVENT_ITEM_PLACED, item, also=still_here)
        return len(changed)

    async def _still_members(self, workspace_id: UUID | None, user_ids: Sequence[str]) -> list[str]:
        if workspace_id is None:
            return []
        kept: list[str] = []
        async with self._uow() as uow:
            for raw in user_ids:
                try:
                    who = UUID(raw)
                except ValueError:
                    continue
                if await uow.memberships.get(workspace_id, who) is not None:
                    kept.append(raw)
        return kept

    async def void_for_project(self, project_id: UUID) -> int:
        """Retire every letter still waiting on this project. Returns how many.

        Called when the project closes (FR-005). A closed project answers nothing and is
        answered by nobody, so a question about it is a question that will never be
        answered — and one that would otherwise sit in the patron's waiting list and be
        chased by the reminder ladder for ever.

        Voided, not resolved: the patron never answered these, and the record should not
        say they did. The letters stay where they are and stay readable, which is the
        whole point of keeping a closed project.
        """
        now = utcnow()
        retired: list[InboxItem] = []
        async with self._uow() as uow:
            for item in await uow.inbox.list_pending_for_project(project_id):
                if await uow.inbox.close(
                    item.id, status=InboxItemStatus.VOID, resolved_at=now
                ):
                    item.status = InboxItemStatus.VOID
                    item.resolved_at = now
                    retired.append(item)
            if retired:
                await uow.commit()
        waiting = retired

        for item in waiting:
            await self._publish(EVENT_ITEM_RESOLVED, item)
        return len(waiting)

    # ── the three-tier reminder ladder (FR-065) ──────────────────────────────
    async def send_due_reminders(self, now: datetime | None = None) -> int:
        """Nudge every item whose wait has crossed a tier. Returns how many were nudged.

        Three tiers, thinning out (8h, 24h, 72h by default). The thinning is the design:
        a reminder every hour teaches the reader that the inbox is noise, and once they
        believe that, the *first* reminder stops working too.

        Two rules this must never break, both from FR-065. The project **parks** on the
        decision — no reminder resolves anything, and nothing here marks work done or
        failed on the patron's behalf. And a tier fires **once**: the stored tier is what
        makes that true across restarts, so a service that comes back up after two days
        does not deliver all three at once.
        """
        now = now or utcnow()
        async with self._uow() as uow:
            pending = list(await uow.inbox.list_pending())

        # One threshold lookup per *project*, not per item. Each lookup opens its own
        # transaction, and this loop runs every sweep, forever — with two hundred items
        # waiting that was two hundred transactions a minute, and it showed: on a real
        # service the stall sweep this ladder rides slowed from about a minute to about
        # three, so a dropped task took three times as long to be noticed. The cost now
        # scales with projects, which is bounded by something a person created, rather
        # than with items, which is bounded by how far behind the patron has fallen —
        # exactly the moment it must not get slower.
        by_project: dict[UUID | None, tuple[int, ...]] = {}

        nudged = 0
        for item in pending:
            if item.kind in AUTOMATION_KINDS:
                # News, not a decision anyone is waiting on: never reminded about (R12).
                continue
            if item.project_id not in by_project:
                by_project[item.project_id] = await self._thresholds_for(item)
            thresholds = by_project[item.project_id]
            tier = due_reminder_tier(
                created_at=as_utc(item.created_at),
                sent_tier=item.reminder_tier,
                now=now,
                tier_hours=thresholds,
            )
            if tier is None:
                continue
            async with self._uow() as uow:
                fresh = await uow.inbox.get(item.id)
                # Re-read: the patron may have answered between the scan and here, and
                # nudging someone about something they just handled is how an inbox loses
                # its credibility.
                if fresh is None or fresh.status is not InboxItemStatus.PENDING:
                    continue
                fresh.reminder_tier = tier
                fresh.last_reminded_at = now
                await uow.inbox.update(fresh)
                await uow.commit()
            try:
                await self._publish(EVENT_ITEM_REMINDED, fresh)
            except Exception:  # pragma: no cover - a dead channel must not stop the rest
                # The tier is already committed, so a failed push costs this item its
                # real-time nudge and nothing more — it stays pending and still shows on
                # the next page load. Letting the exception out would be the worse trade:
                # every item queued behind this one would lose its nudge too.
                logger.exception("could not push the reminder for inbox item %s", fresh.id)
            nudged += 1
        return nudged

    async def _thresholds_for(self, item: InboxItem) -> tuple[int, ...]:
        """The reminder tiers for this item's project, falling back to the system floor.

        A project that runs on a different clock than the rest of the workspace should be
        chased on its own clock too — nagging a two-week research project on the same
        rhythm as a same-day fix is how the ladder becomes noise.
        """
        if self._projects is None or item.project_id is None:
            return _DEFAULT_REMINDER_HOURS
        try:
            return (await self._projects.get_thresholds(item.project_id)).patron_reminder_hours
        except LookupError:  # pragma: no cover - project deleted under a live item
            return _DEFAULT_REMINDER_HOURS

    async def resolve_pending_for_task(
        self, task_id: UUID, *, kind: InboxItemKind | None = None
    ) -> int:
        """Close items still waiting on a task. Returns how many were closed.

        Used when the thing the patron was asked about stops being a question — the task
        was cancelled, or someone else answered it first.

        ``kind`` narrows it to one sort of question. Pass it whenever the caller only knows
        that *its own* question is answered: a task can be holding a stalled-escalation and
        a waiting-for-acceptance item at the same time, and closing both because one of them
        was settled tells the patron a decision was made that nobody made.
        """
        async with self._uow() as uow:
            pending = [
                item
                for item in await uow.inbox.list_pending_for_task(task_id)
                if kind is None or item.kind is kind
            ]
        closed = 0
        for item in pending:
            async with self._uow() as uow:
                item, ours = await self.resolve_within(uow, item.id)
                if not ours:
                    continue
                await uow.commit()
            await self._publish(EVENT_ITEM_RESOLVED, item)
            closed += 1
        return closed

    async def _publish(
        self, event: str, item: InboxItem, *, also: Sequence[str] = ()
    ) -> None:
        """Push to the channel of every person the letter is addressed to (Constitution IV),
        and to `also` — people it was just taken away from. Identifiers and labels only,
        never the body (contracts/push-events.md §4: events carry no sensitive content)."""
        payload = {
            "item_id": str(item.id),
            "kind": str(item.kind),
            "status": str(item.status),
            "workspace_id": str(item.workspace_id) if item.workspace_id else None,
            "project_id": str(item.project_id) if item.project_id else None,
            "task_id": str(item.task_id) if item.task_id else None,
            "automation_id": str(item.automation_id) if item.automation_id else None,
            "reminder_tier": item.reminder_tier,
        }
        for user_id in dict.fromkeys([*item.recipient_user_ids, *also]):
            await self._bus.publish(patron_topic(user_id), event, payload)
