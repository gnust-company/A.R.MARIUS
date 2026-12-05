"""Chat-with-Leader use case (#82) — a project-level 1-1 conversation with the Leader.

This is the isolated project-scoped counterpart of the task-scoped :class:`WakeEngine`.
It deliberately does NOT touch the task wake path: instead it drives the *same* adapter
streaming primitive directly (``adapter.execute`` + ``ctx.on_event``) against a dedicated
Leader session ``armarius:project:{project_id}:leader`` and tees every event onto the
``leader-chat:{project_id}`` SSE channel. The Leader's reply is reconstructed from the
streamed ``assistant.delta`` events (exactly what the patron sees live) and appended to the
durable transcript — we never ask the agent to call an API to deliver its answer.

Turn-taking: at most one turn per conversation is in flight. While a turn runs the
conversation is ``thinking`` (the API rejects a new message with 409). If the Leader is
offline the chat is disabled entirely (no queue) — offline-ness is computed live from the
Leader's liveness, never persisted.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import UUID

from armarius.application.ports.adapter import (
    AdapterRegistry,
    ExecContext,
    MariusAdapter,
)
from armarius.application.ports.unit_of_work import UnitOfWork
from armarius.application.use_cases.access import speaker_of, turn_author
from armarius.application.use_cases.liveness import LivenessEngine
from armarius.application.use_cases.run_reply import SAID, said_in
from armarius.application.use_cases.seats import (
    leader_marius_id,
    leader_role_ids,
)
from armarius.application.use_cases.seats import (
    leader_role as leader_role_of,
)
from armarius.application.use_cases.types import UowFactory
from armarius.domain.entities.leader_chat import (
    ChatState,
    LeaderChatError,
    ProjectLeaderConversation,
)
from armarius.domain.entities.marius import Liveness, Marius
from armarius.domain.entities.run import ACTIVE_RUN_STATUSES, Run, RunStatus, WakeSource
from armarius.domain.entities.wakeup import WakeupRequest, WakeupStatus
from armarius.domain.services.leader_chat_prompt import (
    ChatDirectoryEntry,
    ChatTurn,
    LeaderChatContext,
    PlanScopeEntry,
    build_leader_chat_prompt,
)
from armarius.domain.services.wake_policy import WakeRole, may_wake
from armarius.domain.services.wake_prompt import ProjectBrief
from armarius.domain.services.wake_reason import WakeReason, reason
from armarius.infrastructure.events.topic_bus import TopicEventBus
from armarius.shared.background import settle
from armarius.shared.clock import utcnow
from armarius.shared.errors import NotFound
from armarius.shared.logging import get_logger

logger = get_logger(__name__)

# How a run this service opened is closed when it ends here rather than on a machine. Typed
# as the one call it makes rather than as the whole engine, for the reason the interview
# states where it declares the same alias: this service has no other business with runs.
RunCloser = Callable[..., Awaitable[None]]

# A Leader can take a turn unless it is offline/hung; otherwise the chat is disabled.
_AVAILABLE = {Liveness.ONLINE, Liveness.WORKING, Liveness.CHECKING}
_PROMPT_TURN_TAIL = 10  # recent turns included in the prompt for grounding


@dataclass
class LeaderChatView:
    """What the API surfaces: the conversation plus live, derived context."""

    conversation: ProjectLeaderConversation
    leader_online: bool
    leader_name: str | None


class LeaderChatService:
    def __init__(
        self,
        uow_factory: UowFactory,
        *,
        registry: AdapterRegistry,
        control_bus: TopicEventBus,
        liveness: LivenessEngine,
        base_url: str,
        run_timeout_seconds: int = 900,
        close_run: RunCloser | None = None,
    ) -> None:
        self._uow = uow_factory
        self._registry = registry
        self._bus = control_bus
        self._liveness = liveness
        self._base_url = base_url
        self._timeout = run_timeout_seconds
        self._close_run = close_run
        self._bg: set[asyncio.Task[None]] = set()
        self._active: set[UUID] = set()  # conversation ids with an in-flight turn
        # Conversations owed another turn as soon as the one in flight lets go (see
        # `_spawn_turn`).
        self._again: set[UUID] = set()
        # Runs handed to a machine, and the project whose chat is waiting on each. Held here
        # rather than looked up, because the door that reports a run's events reports
        # *every* run's events: a database read there would be one read per event across the
        # whole system to answer a question whose answer is almost always no. Losing it in a
        # restart costs this turn its live typing and nothing more — the reply itself is
        # rebuilt from what was written down (``run_ended``).
        self._watching: dict[UUID, UUID] = {}
        self._lock = asyncio.Lock()

    # ── queries ──────────────────────────────────────────────────────────────────
    async def get_or_open(self, project_id: UUID) -> LeaderChatView:
        """Get (or lazily create) the project's Leader conversation and its live context."""
        async with self._uow() as uow:
            project = await uow.projects.get(project_id)
            if project is None:
                raise NotFound("project_not_found")
            conversation = await uow.leader_chats.get_by_project(project_id)
            leader_id = await self._leader_of(uow, project_id)
            if conversation is None:
                now = utcnow()
                conversation = ProjectLeaderConversation(
                    project_id=project_id,
                    leader_marius_id=leader_id,
                    created_at=now,
                    updated_at=now,
                )
                await uow.leader_chats.add(conversation)
                await uow.commit()
            elif conversation.leader_marius_id != leader_id:
                # Re-resolve the current Leader (the seat may have changed hands).
                conversation.leader_marius_id = leader_id
                conversation.updated_at = utcnow()
                await uow.leader_chats.update(conversation)
                await uow.commit()
            return await self._view(uow, conversation, project)

    # ── who may talk (spec 005 FR-040, research R8) ──────────────────────────────

    async def may_talk(self, project_id: UUID, user_id: str | None) -> None:
        """The project's patron and the owner of its Leader talk to the Leader; to anybody
        else the conversation is not there (404), not merely closed — it is theirs."""
        async with self._uow() as uow:
            project = await uow.projects.get(project_id)
            if project is None:
                raise NotFound("project_not_found")
            leader_id = await self._leader_of(uow, project_id)
            leader = await uow.mariuses.get(leader_id) if leader_id else None
            said_by = await speaker_of(uow, user_id, project=project, agent=leader)
        if said_by is None or not said_by.label:
            raise NotFound("leader_chat_not_found")

    # ── send a message ───────────────────────────────────────────────────────────
    async def send(
        self, *, project_id: UUID, message: str, user_id: str | None = None
    ) -> LeaderChatView:
        """Append the patron's turn and wake the Leader on the shared project session.

        Raises :class:`LeaderChatError` (→409) if no Leader is seated, the Leader is
        offline (chat disabled), or a turn is already running (turn-taking).
        """
        async with self._uow() as uow:
            project = await uow.projects.get(project_id)
            if project is None:
                raise NotFound("project_not_found")
            conversation = await uow.leader_chats.get_by_project(project_id)
            leader_id = await self._leader_of(uow, project_id)
            leader = await uow.mariuses.get(leader_id) if leader_id else None
            if leader is None:
                raise LeaderChatError("no_leader_seated")
            if leader.liveness not in _AVAILABLE:
                raise LeaderChatError("leader_offline")

            now = utcnow()
            if conversation is None:
                conversation = ProjectLeaderConversation(
                    project_id=project_id,
                    leader_marius_id=leader_id,
                    created_at=now,
                    updated_at=now,
                )
                await uow.leader_chats.add(conversation)
            if conversation.state == ChatState.THINKING:
                # One person, one turn (spec 005 FR-041): the second is told whose it is.
                raise LeaderChatError(
                    "leader_still_replying", turn_held_by=_turn_held_by(conversation.transcript)
                )

            conversation.leader_marius_id = leader_id
            said_by = await speaker_of(uow, user_id, project=project, agent=leader)
            conversation.append(
                "patron",
                message,
                now,
                author_user_id=said_by.user_id if said_by else None,
                author_name=said_by.name if said_by else None,
                author_label=said_by.label if said_by else None,
            )
            conversation.state = ChatState.THINKING
            conversation.updated_at = now
            await uow.leader_chats.update(conversation)
            await uow.commit()
            view = await self._view(uow, conversation, project)

        await self._publish(project_id, "patron.message", {"text": message})
        await self._publish(
            project_id, "chat.state", {"state": str(ChatState.THINKING)}
        )
        self._spawn_turn(conversation.id)
        return view

    # ── system-initiated wake (spec 001) ─────────────────────────────────────────
    async def notify(
        self,
        *,
        project_id: UUID,
        source: WakeSource,
        reason: WakeReason,
        detail: str = "",
    ) -> bool:
        """Wake the Leader about the **project** — no task involved (FR-002, FR-013).

        Story-1 wakes are project-level: "the roster filled up, go clarify the context and
        plan", "the patron approved, go split the work". They ride the same shared project
        session the Chat-with-Leader tab uses, so the Leader keeps one continuous thread
        about its project instead of waking cold.

        Always records a durable `WakeupRequest` so the wake is auditable even when it
        cannot be delivered. Returns True if the Leader was actually woken; False when it
        is offline or already mid-turn — the phase change still stands, and the pending
        reason is on the record for the orchestration cadence to pick up.

        This is the second of the two doors a wake leaves by, and the cause list is checked
        at both (FR-048a). Everything arriving here is addressed to the Leader by
        construction, so the question is simply whether the Leader may be woken for this
        cause at all. The patron's own turn in the chat tab does not come through here: it
        goes straight to `send`, which is the one cause — the patron writing — that needs
        no test.

        Callers hand over a **cause**, never a sentence. What the Leader ends up reading is
        the four-part core of its own chat prompt (role, brief, why it is awake, who else is
        here — FR-044) plus `detail`, the extra this particular call type owes it (FR-044a).
        `detail` is the agent's copy and therefore English; the cause is stored as code and
        parameters so the patron, who watches the very same conversation, reads it in their
        own language (Constitution VII).
        """
        async with self._uow() as uow:
            project = await uow.projects.get(project_id)
            if project is None:
                raise NotFound("project_not_found")
            if not may_wake(source, roles={WakeRole.LEADER}):
                await self._record_refusal(uow, project_id, source, reason)
                return False
            conversation = await uow.leader_chats.get_by_project(project_id)
            leader_id = await self._leader_of(uow, project_id)
            leader = await uow.mariuses.get(leader_id) if leader_id else None

            now = utcnow()
            # The agent's copy of the packet body: the cause, then whatever this call type
            # owes on top of it.
            body = reason.render_en()
            if detail.strip():
                body = f"{body}\n\n{detail.strip()}" if body else detail.strip()
            deliverable = (
                leader is not None
                and leader.liveness in _AVAILABLE
                and (conversation is None or conversation.state != ChatState.THINKING)
            )
            await uow.wakeups.add(
                WakeupRequest(
                    project_id=project_id,
                    marius_id=leader_id,
                    task_id=None,
                    source=source,
                    causes=[reason],
                    reason=reason.render_en(),
                    prompt=body,
                    status=WakeupStatus.DISPATCHED if deliverable else WakeupStatus.QUEUED,
                    created_at=now,
                )
            )
            if not deliverable:
                await uow.commit()
                logger.info(
                    "project wake %s queued for project %s (leader unavailable)",
                    source,
                    project_id,
                )
                return False

            if conversation is None:
                conversation = ProjectLeaderConversation(
                    project_id=project_id,
                    leader_marius_id=leader_id,
                    created_at=now,
                    updated_at=now,
                )
                await uow.leader_chats.add(conversation)
            conversation.leader_marius_id = leader_id
            conversation.append_system(
                code=reason.code,
                params=dict(reason.params),
                text=reason.render_en(),
                detail=detail.strip(),
                ts=now,
            )
            conversation.state = ChatState.THINKING
            conversation.updated_at = now
            await uow.leader_chats.update(conversation)
            await uow.commit()

        await self._publish(
            project_id,
            "system.message",
            {"code": reason.code, "params": dict(reason.params), "text": body},
        )
        await self._publish(project_id, "chat.state", {"state": str(ChatState.THINKING)})
        self._spawn_turn(conversation.id)
        return True

    async def _record_refusal(
        self, uow: UnitOfWork, project_id: UUID, source: WakeSource, reason: WakeReason
    ) -> None:
        """Write down a wake the Leader's list does not allow, then drop it (FR-048a)."""
        logger.warning(
            "wake refused: %s may not wake the Leader of project %s", source, project_id
        )
        await uow.wakeups.add(
            WakeupRequest(
                project_id=project_id,
                marius_id=await self._leader_of(uow, project_id),
                task_id=None,
                source=source,
                causes=[reason],
                reason=reason.render_en(),
                status=WakeupStatus.REFUSED,
                created_at=utcnow(),
            )
        )
        await uow.commit()

    # ── the isolated project-scoped turn ─────────────────────────────────────────
    def _spawn_turn(self, conversation_id: UUID) -> None:
        if conversation_id in self._active:
            # A turn asked for from inside the one that is still unwinding — what was queued
            # is delivered as the last act of the turn before it (FR-050). Starting it here
            # would be refused as a duplicate and leave the conversation *thinking* with
            # nothing behind it, so it is noted and started the moment this one lets go.
            self._again.add(conversation_id)
            return
        self._active.add(conversation_id)
        bg = asyncio.create_task(self._run_turn(conversation_id))
        self._bg.add(bg)
        bg.add_done_callback(self._bg.discard)

    async def _run_turn(self, conversation_id: UUID) -> None:
        try:
            await self._do_run_turn(conversation_id)
        except Exception:  # pragma: no cover - defensive; must not strand THINKING
            logger.exception("leader-chat turn %s crashed", conversation_id)
            # Closing the turn is itself a write, and a write can be refused. Attempted once
            # and lost, the exception would leave this background task for nobody, and the
            # conversation would sit in *thinking* with nothing behind it — the API rejects
            # every new message with 409, so the patron is locked out of their own chat with
            # no error anywhere to explain it.
            await settle(
                f"close the stranded leader-chat turn {conversation_id}",
                lambda: self._finish(
                    conversation_id, text="", ok=False, session_params=None
                ),
            )
        finally:
            self._active.discard(conversation_id)
            if conversation_id in self._again:
                self._again.discard(conversation_id)
                self._spawn_turn(conversation_id)

    async def _do_run_turn(self, conversation_id: UUID) -> None:
        async with self._uow() as uow:
            conversation = await uow.leader_chats.get(conversation_id)
            if conversation is None or conversation.project_id is None:
                return
            project = await uow.projects.get(conversation.project_id)
            leader = (
                await uow.mariuses.get(conversation.leader_marius_id)
                if conversation.leader_marius_id
                else None
            )
            if project is None or leader is None:
                await self._finish(conversation_id, text="", ok=False, session_params=None)
                return
            workspace = await uow.workspaces.get(leader.workspace_id)
            directory = await self._team(uow, project.id, leader_id=leader.id)
            # Who this conversation is with (spec 005 FR-040), named for the Leader.
            responsible: list[str] = []
            for person in dict.fromkeys(
                p for p in (project.patron_user_id, leader.owner_user_id) if p
            ):
                said_by = await speaker_of(uow, person, project=project, agent=leader)
                if said_by is not None and said_by.name:
                    responsible.append(f"{said_by.name} ({said_by.label})")
            # The Leader's own project role, for the prompt header (its duties/description).
            leader_role = await leader_role_of(uow, project.id)
            project_id = project.id
            adapter_type = leader.adapter_type
            adapter_config = dict(leader.adapter_config)
            # What the patron already signed off (FR-027) — the Leader needs the item ids
            # to attach work to, otherwise everything it creates lands as a scope change.
            approved_plan = await uow.plans.get_approved(project.id)
            plan_items = [
                PlanScopeEntry(item_id=i.id, title=i.title)
                for i in (approved_plan.items if approved_plan else [])
            ]
            # FR-009: the brief in force, same as every worker's packet. Reading
            # `project.context`/`project.objective` instead — two raw columns that pass
            # through no gate — meant the patron could revise the brief and have it
            # approved, workers would read the new version, and the Leader would keep
            # arguing from the old one.
            approved_brief = await uow.project_contexts.get_approved(project.id)
            brief = (
                ProjectBrief(
                    objective=approved_brief.objective,
                    background=approved_brief.background,
                    constraints=approved_brief.constraints,
                    scope=approved_brief.scope,
                    principles=approved_brief.principles,
                )
                if approved_brief is not None
                else None
            )
            tail = list(conversation.transcript[-_PROMPT_TURN_TAIL:])
            # A wake that opened this turn is the packet's *why you were woken* (FR-044),
            # not one more line of chat history. It is lifted out of the tail so it is said
            # once, in the part built to say it — and so its extra (FR-044a) rides along
            # instead of being flattened into a quote of something nobody said.
            #
            # **Every** wake at the end of the tail, not only the last: causes that waited
            # out the previous turn are delivered together (FR-050), and a turn told only
            # the newest would read the others as old news it had already answered.
            opening_wakes: list[dict] = []
            while tail and tail[-1].get("role") == "system":
                opening_wakes.insert(0, tail.pop())
            opening_wake = opening_wakes[-1] if opening_wakes else None
            context = LeaderChatContext(
                leader_name=leader.name,
                project_id=project_id,
                project_name=project.name,
                workspace_name=workspace.name if workspace else "",
                project_brief=brief,
                commission=project.context or project.objective or "",
                directory=directory,
                responsible=responsible,
                recent_turns=[
                    ChatTurn(
                        role=str(t.get("role", "")),
                        text=str(t.get("text", "")),
                        author=turn_author(t),
                    )
                    for t in tail
                ],
                wake_reason="\n".join(
                    str(w.get("text", "")).strip()
                    for w in opening_wakes
                    if str(w.get("text", "")).strip()
                ),
                wake_detail="\n\n".join(
                    str(w.get("detail", "")).strip()
                    for w in opening_wakes
                    if str(w.get("detail", "")).strip()
                ),
                plan_items=plan_items,
                leader_role_description=(
                    leader_role.description if leader_role else ""
                ),
            )
            prompt = build_leader_chat_prompt(context)
            key = conversation.key_for(leader.id)
            session_params = dict(conversation.session_params)
            if not session_params.get("session_id"):
                session_params["session_id"] = f"armarius:project:{project_id}:leader"
                session_params["session_key"] = (
                    f"armarius:agent:{leader.id}:project:{project_id}"
                )

        adapter = self._registry.get(adapter_type)
        if not adapter.capabilities.turn_ends_in_the_call:
            # A turn the Leader takes somewhere else. Nothing below applies to it — not the
            # waiting, not the collecting, not the ending — because none of it has happened
            # yet. Asked off the adapter's own contract and never off its name: this layer
            # is not allowed to know which runtimes exist (Constitution III, FR-040e).
            await self._hand_over(
                conversation_id,
                adapter,
                leader=leader,
                project_id=project_id,
                # The Leader's session carries the thread on; the full form is for the turn
                # that finds no session to carry on (FR-040c).
                prompt=build_leader_chat_prompt(context, carrying_on=True),
                fresh_prompt=prompt,
                key=key,
                cause=_cause_of(opening_wake),
            )
            return

        reply_parts: list[str] = []

        async def on_event(event_type: str, payload: dict) -> None:
            if event_type == "assistant.delta":
                chunk = payload.get("text")
                if chunk:
                    reply_parts.append(str(chunk))
            await self._publish(project_id, event_type, payload)

        ctx = ExecContext(
            prompt=prompt,
            adapter_config=adapter_config,
            session_params=session_params,
            marius_id=leader.id,
            timeout_seconds=self._timeout,
            on_event=on_event,
        )
        # Mark the Leader WORKING for this turn — a turn counts as liveness, and the watchdog
        # measures silence-since-turn (so an active stream never false-HUNGs). record_signal
        # below clears it again when the turn resolves (#82 liveness loop).
        await self._liveness.begin_turn(leader.id)
        try:
            result = await adapter.execute(ctx)
        except Exception as exc:
            logger.exception("leader-chat adapter execute failed (%s)", conversation_id)
            await self._finish(
                conversation_id, text="", ok=False, session_params=None, error=str(exc)
            )
            return  # liveness left WORKING; the FSM watchdog + gateway probe handle recovery

        await self._finish(
            conversation_id,
            text="".join(reply_parts).strip(),
            ok=result.status == RunStatus.COMPLETED,
            session_params=result.session_params or None,
            error=result.error,
        )
        # A **completed** turn is contact: the Leader answered, so it is alive. A failed one
        # is not, and folding it in as one used to break FR-064 outright.
        #
        # The adapter reports an unreachable gateway by *returning* FAILED rather than
        # raising, so this line used to mark a Leader ONLINE precisely because the attempt
        # to talk to it had failed. On a running service that made the state unreachable:
        # anything that kept waking a dead Leader — a stall escalation, a cadence sweep —
        # kept resetting it to ONLINE, so it could never decay to OFFLINE, so the patron was
        # never told their project had lost its manager. Watched it happen.
        #
        # On failure liveness is left exactly as the exception path above leaves it: alone,
        # for the FSM watchdog and the gateway probe to decide. Those two ask the gateway
        # instead of asking our own outbound attempt, which is the only honest source.
        if result.status is not RunStatus.COMPLETED:
            return
        try:
            await self._liveness.record_signal(leader.id)
        except LookupError:  # pragma: no cover — leader vanished mid-turn
            pass

    # ── the turn taken somewhere else ────────────────────────────────────────────
    async def _hand_over(
        self,
        conversation_id: UUID,
        adapter: MariusAdapter,
        *,
        leader: Marius,
        project_id: UUID,
        prompt: str,
        fresh_prompt: str,
        key: str,
        cause: WakeReason,
    ) -> None:
        """Offer this turn to whoever will actually take it, and let go (FR-040b, FR-040e).

        The conversation stays **thinking** and the run stays **queued**, because neither is
        over and neither has begun: the work is on a shelf until a machine asks for it. What
        comes back from the offer says only whether it was taken.

        The message is written down with the run rather than composed later. A turn of this
        chat is one turn of a conversation, and what the Leader has to be told was settled
        the moment the patron wrote — there is no task to re-read for anything fresher, which
        is the same reason the interview writes its message down here (FR-040c, FR-011).

        The silence clock is deliberately not armed. On the road this process drives, marking
        the Leader *working* is what tells the watchdog to measure silence-since-turn; on this
        one the run's own hold and the hung-run sweep already answer that question, and a
        second clock on one question is two answers waiting to disagree (FR-040e).

        The conversation's stored session handle does not travel with the offer; the run names
        the conversation instead (`key`), and the place the Leader works keeps that
        conversation's session under the name, the way it keeps a task's under the task
        (FR-040c). `prompt` is the turn for a session that carries on; `fresh_prompt` is the
        same turn with the recent history written back in, for one that cannot.
        """
        now = utcnow()
        run = Run(
            project_id=project_id,
            marius_id=leader.id,
            adapter_type=leader.adapter_type,
            wake_source=WakeSource.LEADER_CHAT,
            trigger_causes=[cause],
            trigger_detail=cause.render_en(),
            status=RunStatus.QUEUED,
            conversation_key=key,
            created_at=now,
        )
        async with self._uow() as uow:
            conversation = await uow.leader_chats.get(conversation_id)
            if conversation is None:  # pragma: no cover - read moments ago
                return
            conversation.driving_run_id = run.id
            conversation.updated_at = now
            await uow.leader_chats.update(conversation)
            await uow.runs.add(run)
            await uow.wakeups.add(
                WakeupRequest(
                    project_id=project_id,
                    marius_id=leader.id,
                    source=run.wake_source,
                    causes=[cause],
                    reason=cause.render_en(),
                    prompt=prompt,
                    fresh_prompt=fresh_prompt,
                    status=WakeupStatus.DISPATCHED,
                    run_id=run.id,
                    created_at=now,
                )
            )
            await uow.commit()

        self._watching[run.id] = project_id
        ctx = ExecContext(
            prompt=prompt,
            adapter_config=dict(leader.adapter_config or {}),
            marius_id=leader.id,
            run_id=run.id,
            timeout_seconds=self._timeout,
        )
        # Outside the transaction above, and that is not a tidiness point: handing work over
        # writes to a store of its own, and holding ours open across it is a lock held for the
        # length of somebody else's write.
        try:
            result = await adapter.dispatch(ctx)
        except Exception as exc:
            logger.exception("leader-chat turn %s could not be handed over", conversation_id)
            await self._not_taken(conversation_id, run.id, RunStatus.FAILED, str(exc))
            return
        if result.status in ACTIVE_RUN_STATUSES:
            return
        # Refused at the door — no machine to put it on, most often. Nothing is coming for
        # this run, so it ends where it was offered rather than sitting queued for ever, and
        # the chat is released with it: a conversation left *thinking* behind a run nobody
        # will ever finish rejects the patron's every next message with a 409.
        logger.warning("leader-chat turn %s was not taken: %s", conversation_id, result.error)
        await self._not_taken(conversation_id, run.id, result.status, result.error)

    async def _not_taken(
        self,
        conversation_id: UUID,
        run_id: UUID,
        status: RunStatus,
        error: str | None,
    ) -> None:
        """Close a turn that never left the door, run and conversation together."""
        self._watching.pop(run_id, None)
        if self._close_run is not None:
            await self._close_run(run_id, status=status, error=error)
        await self._finish(
            conversation_id, text="", ok=False, session_params=None, error=error
        )

    async def run_event(self, run_id: UUID, event_type: str, payload: dict) -> None:
        """Something happened in a run — show it if a chat is waiting on that run (FR-046).

        Called for **every** run's every event, so the first thing it does is answer *not
        mine* for nearly all of them, from memory.

        What the machine reports as one whole message goes out as a delta, and that is the
        honest reading rather than a rename: on this channel a delta means *more of the reply
        has arrived*, and a message from a machine is exactly that. The screen grows the same
        bubble either way, and the reply is replaced by the recorded one when the turn ends.
        """
        project_id = self._watching.get(run_id)
        if project_id is None or event_type != SAID:
            return
        text = payload.get("text")
        if text:
            await self._publish(project_id, "assistant.delta", {"text": str(text)})

    async def run_ended(self, run_id: UUID) -> None:
        """A run is over — if it was carrying a turn of some chat, that turn is over too.

        Called for **every** run that ends, so it says nothing about runs that were driving
        no conversation.

        The reply is read back out of what was written down rather than out of anything held
        here. That is what makes the ending survive a restart, and it is also the only source
        that is true: this process did not watch the turn, and the events are the record of
        what the Leader actually said.
        """
        async with self._uow() as uow:
            conversation = await uow.leader_chats.get_by_run(run_id)
            if conversation is None:
                return
            run = await uow.runs.get(run_id)
            conversation_id = conversation.id
            leader_id = conversation.leader_marius_id
            ok = run is not None and run.status == RunStatus.COMPLETED
            text = await said_in(uow, run_id) if ok else ""
            error = run.error if run is not None else None
        self._watching.pop(run_id, None)
        await self._finish(
            conversation_id,
            text=text,
            ok=ok,
            session_params=None,
            error=None if ok else (error or None),
        )
        # A **completed** turn is contact: the Leader answered, so it is alive. A failed one
        # is not — see the note on the in-process road, where folding the two together used
        # to keep a dead Leader permanently online.
        if ok and leader_id is not None:
            try:
                await self._liveness.record_signal(leader_id)
            except LookupError:  # pragma: no cover - leader vanished mid-turn
                pass

    async def _finish(
        self,
        conversation_id: UUID,
        *,
        text: str,
        ok: bool,
        session_params: dict | None,
        error: str | None = None,
    ) -> None:
        """Append the Leader's reply to the durable transcript and release turn-taking."""
        project_id: UUID | None = None
        state = ChatState.IDLE if ok else ChatState.FAILED
        async with self._uow() as uow:
            conversation = await uow.leader_chats.get(conversation_id)
            if conversation is None:
                return
            project_id = conversation.project_id
            now = utcnow()
            if text:
                conversation.append("leader", text, now)
            if session_params:
                conversation.session_params = session_params
            conversation.state = state
            conversation.updated_at = now
            await uow.leader_chats.update(conversation)
            await uow.commit()

        if project_id is None:
            return
        if text:
            await self._publish(project_id, "leader.message", {"text": text})
        await self._publish(
            project_id,
            "chat.state",
            {"state": str(state), "error": error} if error else {"state": str(state)},
        )
        if ok:
            # FR-050: a cause that arrives during a turn waits, and the need to wake is looked
            # at again when the turn ends. This is that look. Only after a turn that worked —
            # a Leader that just failed a turn is not asked to take another on the spot, and
            # what is owed stays on the record for the next turn that does end well.
            await self._deliver_queued(project_id)

    async def _deliver_queued(self, project_id: UUID) -> None:
        """Hand the Leader what arrived while it could not be handed anything (FR-050).

        `notify` leaves a wake *queued* when the Leader is mid-turn, and until this existed
        nothing ever read that queue: a patron who signed two tasks a few seconds apart had
        the Leader told about the first and never about the second, nor that the batch was
        closed — so no wrap-up was written and the project could not be brought to an end
        (FR-043; measured 2026-11-12, two wakes still queued thirteen hours later).

        Everything waiting goes into **one** turn. Several causes are not several reasons to
        interrupt the Leader several times; they are one account of what changed while it was
        busy, and the turn that reads them is told all of them at once.
        """
        async with self._uow() as uow:
            owed = list(await uow.wakeups.list_queued_for_project(project_id))
            if not owed:
                return
            conversation = await uow.leader_chats.get_by_project(project_id)
            leader_id = await self._leader_of(uow, project_id)
            leader = await uow.mariuses.get(leader_id) if leader_id else None
            if (
                conversation is None
                or conversation.state == ChatState.THINKING
                or leader is None
                or leader.liveness not in _AVAILABLE
            ):
                # Still nobody to hand it to. It stays queued, and the next turn that ends
                # well asks again.
                return
            now = utcnow()
            announced: list[dict] = []
            for wake in owed:
                cause = wake.causes[0] if wake.causes else reason("leader_chat_message")
                said = wake.reason or cause.render_en()
                # `prompt` is the cause followed by what this call type owed on top of it
                # (see `notify`); the part after the cause is the agent-only extra. That
                # shape is `notify`'s and nobody else's, so it is checked rather than
                # assumed: a queued wake written any other way keeps its whole prompt as
                # the extra, instead of losing its first words to a blind cut.
                packet = wake.prompt or ""
                extra = (
                    packet[len(said) :].strip() if packet.startswith(said) else packet.strip()
                )
                conversation.append_system(
                    code=cause.code,
                    params=dict(cause.params),
                    text=said,
                    detail=extra,
                    ts=now,
                )
                announced.append(
                    {"code": cause.code, "params": dict(cause.params), "text": said}
                )
                wake.status = WakeupStatus.DISPATCHED
                wake.updated_at = now
                await uow.wakeups.update(wake)
            conversation.leader_marius_id = leader_id
            conversation.state = ChatState.THINKING
            conversation.updated_at = now
            await uow.leader_chats.update(conversation)
            await uow.commit()
            conversation_id = conversation.id

        for message in announced:
            await self._publish(project_id, "system.message", message)
        await self._publish(project_id, "chat.state", {"state": str(ChatState.THINKING)})
        self._spawn_turn(conversation_id)

    # ── helpers ──────────────────────────────────────────────────────────────────
    async def _publish(self, project_id: UUID, event_type: str, payload: dict) -> None:
        await self._bus.publish(f"leader-chat:{project_id}", event_type, payload)

    async def _view(
        self, uow, conversation: ProjectLeaderConversation, project  # noqa: ANN001
    ) -> LeaderChatView:
        leader = (
            await uow.mariuses.get(conversation.leader_marius_id)
            if conversation.leader_marius_id
            else None
        )
        return LeaderChatView(
            conversation=conversation,
            leader_online=bool(leader is not None and leader.liveness in _AVAILABLE),
            leader_name=leader.name if leader else None,
        )

    async def _leader_of(self, uow, project_id: UUID) -> UUID | None:  # noqa: ANN001
        return await leader_marius_id(uow, project_id)

    async def _team(
        self, uow, project_id: UUID, *, leader_id: UUID  # noqa: ANN001
    ) -> list[ChatDirectoryEntry]:
        grants = await uow.seat_grants.list_by_project(project_id)
        role_rows = await uow.roles.list_by_project(project_id)
        roles = {r.id: r for r in role_rows}
        leader_ids = leader_role_ids(role_rows)
        entries: list[ChatDirectoryEntry] = []
        seen: set[UUID] = set()
        for g in grants:
            if g.role_id in leader_ids or g.marius_id == leader_id or g.marius_id in seen:
                continue
            seen.add(g.marius_id)
            worker = await uow.mariuses.get(g.marius_id)
            if worker is not None:
                # Resolve the worker's PROJECT role (SeatGrant.role_id → Role), never the
                # empty workspace-level Marius.role. Fall back to the key if the role row is
                # somehow missing so the entry is never blank.
                role = roles.get(g.role_id)
                entries.append(
                    ChatDirectoryEntry(
                        marius_id=worker.id,
                        name=worker.name,
                        role=(role.title if role else str(g.role_id)),
                        role_description=(role.description if role else ""),
                        liveness=str(worker.liveness),
                    )
                )
        return entries


def _cause_of(opening_wake: dict | None) -> WakeReason:
    """Why this turn is happening, as a code the run can be read back by.

    A turn opened by a system wake already has its cause written into the conversation, and
    it is lifted back out rather than restated: the run and the chat turn are the same event
    seen from two sides, and giving them two different causes would make the agent screen
    disagree with the chat about why the Leader was woken.

    Everything else is the patron writing, which is the one cause the chat has of its own.
    """
    if opening_wake is None:
        return reason("leader_chat_message")
    params = opening_wake.get("params")
    return reason(
        str(opening_wake.get("code") or "leader_chat_message"),
        **(params if isinstance(params, dict) else {}),
    )


def _turn_held_by(transcript: list[dict]) -> str:
    """The name of the person whose message the Leader is answering right now."""
    for entry in reversed(transcript):
        if entry.get("role") == "patron":
            return str(entry.get("author_name") or "")
    return ""
