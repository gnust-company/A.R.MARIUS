"""Run & RunEvent entities — one bounded execution and its traced event stream (§8.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from armarius.domain.services.wake_reason import WakeReason


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    STOPPED = "stopped"


class WakeSource(StrEnum):
    """Why a run was started (§4.3 wake families)."""

    ASSIGNMENT = "assignment"
    MENTION = "mention"
    COMMENT = "comment"
    ON_DEMAND = "on_demand"
    CONTINUATION = "continuation"  # self/liveness-wake resuming a dropped run
    NUDGE = "nudge"
    LEADER_CHAT = "leader_chat"  # a Leader turn in the project-level Chat-with-Leader tab (#82)
    # Project-level wakes (spec 001). Neither is task-scoped: they are about the project
    # as a whole, so they ride the shared project session rather than a task session.
    PROJECT_READY = "project_ready"  # roster complete + everyone online → go plan (FR-002)
    PATRON_DECISION = "patron_decision"  # the patron decided something (FR-013, FR-004)
    TASK_DONE = "task_done"  # a task reached *done* → go pass the word (FR-031)
    WORKER_HANDBACK = "worker_handback"  # a worker handed work back or asked (FR-071)
    # Story 3 wakes: an output was sent back for rework (FR-040), and the brake that pulls
    # the Leader back to the brief after three rounds (FR-041).
    APPROVAL_REJECTED = "approval_rejected"
    BRIEF_REVIEW = "brief_review"
    # Story 4 wakes (FR-047, FR-048) — the two causes the closed list named but no code
    # could ever produce, which made both lists aspirational rather than exhaustive.
    TASK_IN_REVIEW = "task_in_review"  # a task reached *in review* → the Leader must judge it
    IDLE_REMINDER = "idle_reminder"  # the task went quiet past its threshold (FR-052)
    # The blocker it was waiting on finished (FR-031 → FR-048, SC-009). Freeing a task is
    # only half of handing it over: without this the freed task sits in *todo* until the
    # stall sweep happens past it, which is the safety net doing the job of the mechanism
    # it exists to back up.
    DEPENDENCY_CLEARED = "dependency_cleared"
    # The patron rewrote the brief or moved the deadline under someone already working
    # on it (FR-070a → FR-046). Without this the worker finishes the job it was first
    # handed and finds out at review that the job changed.
    REQUIREMENT_CHANGED = "requirement_changed"
    # A run of an automation (spec 006): no agent, no task, no project. It goes straight to the
    # place its automation chose, and `Run.automation_run_id` says which automation run it is.
    AUTOMATION = "automation"


# A run that is still holding the (agent, task) pair. FR-050 allows at most one at a time,
# enforced in the schema alongside the pending-wake index.
ACTIVE_RUN_STATUSES: frozenset[RunStatus] = frozenset(
    {RunStatus.QUEUED, RunStatus.RUNNING}
)


@dataclass
class Run:
    id: UUID = field(default_factory=uuid4)
    project_id: UUID | None = None
    marius_id: UUID | None = None
    task_id: UUID | None = None
    adapter_type: str = ""
    wake_source: WakeSource = WakeSource.ON_DEMAND
    # `trigger_detail` is the English rendering the wake packet carries; `trigger_causes`
    # is the same answer as data, so the agent screen can say it in the reader's language
    # (Constitution VII). Rows older than the second field have only the first.
    trigger_causes: list[WakeReason] = field(default_factory=list)
    trigger_detail: str | None = None
    status: RunStatus = RunStatus.QUEUED
    external_run_id: str | None = None
    session_id_before: str | None = None
    # Which conversation this run carries on, when it carries one on that is not a task's.
    # A task's runs share a conversation by being runs of the same task; the patron's direct
    # chat with an agent and a project's chat with its Leader have no task, so they name their
    # conversation here instead (FR-040c). Empty for a task's run and for a turn that is meant
    # to leave nothing behind — the team-building interview.
    conversation_key: str | None = None
    session_id_after: str | None = None
    usage_json: dict = field(default_factory=dict)
    error: str | None = None
    next_action: str | None = None
    continuation_attempt: int = 0
    # The automation run this run carries out (spec 006, R2). Set only on a run with no agent.
    automation_run_id: UUID | None = None
    # A runtime accepted this run. Says nothing about which one, and must not: the domain
    # layer has no concept of a machine (Constitution III).
    accepted_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    last_output_at: datetime | None = None
    created_at: datetime | None = None


@dataclass
class RunEvent:
    """A single traced event teed from the adapter stream."""

    id: UUID = field(default_factory=uuid4)
    run_id: UUID | None = None
    seq: int = 0
    type: str = ""  # run.started | assistant.delta | tool.started | ...
    payload: dict = field(default_factory=dict)
    # Why this event is short, and whether anything was taken out of it before it was written
    # down. Four facts about the *record*, not about the thing that happened, which is why they
    # sit beside the payload rather than inside it: a reader asking "show me where something is
    # missing" should not have to open every payload and guess at a shape that differs per type.
    #
    # None of them is inferable from here. A summary that was cut correctly looks exactly like a
    # short answer that never needed cutting, and text with a secret masked out of it looks
    # exactly like text that never had one — so whichever side did the cutting and the masking
    # has to say so, and this is where what it said is kept (FR-043b, FR-047, FR-048).
    truncated: bool = False
    original_byte_size: int | None = None
    omission_reason: str | None = None
    redacted: bool = False
    # When the line above only carries the opening of something long, this names the payload
    # key the rest belongs to, and how big the whole of it is (FR-049). Not an omission: the
    # rest is kept and can be asked for, which is exactly what tells it apart from the two
    # reasons above — one where the rest never left the machine, one where it never existed.
    full_field: str | None = None
    full_byte_size: int | None = None
    created_at: datetime | None = None
