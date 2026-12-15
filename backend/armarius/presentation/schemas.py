"""Pydantic request/response schemas for the HTTP API."""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from armarius.application.use_cases.plans import MajorChangeArea
from armarius.domain.services.project_key import PROJECT_KEY_RE
from armarius.domain.services.push_reason_rules import stall_text_en


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------- workspace
class CreateWorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class UpdateWorkspaceIn(BaseModel):
    """Rename a workspace (slug is re-derived from the name)."""

    name: str = Field(min_length=1, max_length=200)


class WorkspaceOut(_Out):
    id: UUID
    name: str
    slug: str
    # The designated host Marius (#32) — the FE derives each agent's "WA" badge from it.
    workspace_agent_id: UUID | None = None
    created_at: datetime | None = None
    # The caller's role here, read from the server rather than guessed from who is signed in
    # (spec 005 R11). Null only where a response is not about one caller.
    my_role: str | None = None
    owner_names: list[str] = Field(default_factory=list)


class CreateProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None


class ProjectOut(_Out):
    id: UUID
    workspace_id: UUID | None = None
    name: str
    slug: str
    key: str | None = None
    description: str | None = None
    # Lifecycle (setup → active → archived) + brief so the project list can render a real
    # status chip and objective line without opening the detail view.
    status: str = "setup"
    objective: str | None = None
    # Seat fill for the project card (filled / total) so the list shows the real roster
    # count without opening each project's detail. Stamped by the list endpoint; the
    # entity itself has no seats, so these default to 0.
    seats_total: int = 0
    seats_filled: int = 0
    # The person who answers for the project (spec 005 FR-030).
    patron_user_id: str | None = None
    created_at: datetime | None = None


class ProjectPatronIn(BaseModel):
    """`PATCH /v1/projects/{id}/patron` — who answers for the project from now on."""

    user_id: UUID


# ------------------------------------------------- projects + roster (contract §3)
class LeaderIn(BaseModel):
    # Mô tả vai trò Leader — BẮT BUỘC: vào prompt wake/leader-chat để đồng đội biết vai trò làm gì
    # (#93, strict #112). Thiếu/rỗng ⇒ 422 rõ ràng ngay ở tầng API.
    description: str = Field(min_length=1, max_length=2000)
    marius_id: UUID | None = None


class CreateProjectPlanIn(BaseModel):
    """A new project: its brief, who leads it, and which agents are on it (FR-007l).

    There is no roster in here. A project's roster is the leader seat and the bench, the same
    two for every project, and the system writes both — so the plan says *which agents*, and
    never what they are to be. It used to say both: the patron typed a role title and a
    description of the work, then chose somebody to sit under it, and that description then
    sat beside the instructions written on the agent itself, kept by hand, drifting.

    **Extra fields are refused rather than dropped.** A caller still sending `roles` would
    otherwise get a 201 and an empty team, and the patron would be staring at a project with
    nobody on it trying to work out which of their steps failed.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    # JIRA-style project KEY — the prefix of task identifiers "{key}-{seq}". Optional:
    # when omitted (or blank) the service suggests one from `name` and auto-uniquifies.
    key: str | None = Field(
        default=None, min_length=2, max_length=10, pattern=PROJECT_KEY_RE.pattern
    )
    mode: str = "manual"
    objective: str | None = None
    success_metrics: dict | None = None
    target_date: datetime | None = None
    github_url: str | None = None
    context: str | None = None
    # Leader is REQUIRED (no empty default): strict #112 means the Patron must describe the
    # leader role too, so the plan can never carry a description-less leader.
    leader: LeaderIn
    # The agents on this project besides its Leader. Optional and orderless: a project may
    # be created empty and staffed from the roster screen afterwards.
    members: list[UUID] = Field(default_factory=list)
    # How many workers this project is asking for (FR-007n). Separate from `members` on
    # purpose, and this is the whole point of it: a workspace with no agents yet — a new
    # account that skipped the machine step — can still say *this project needs three people*
    # and be shown three empty places, instead of being unable to create a project at all.
    # A floor, not a cap: seating a fourth agent is allowed and the count reads back as four.
    worker_count: int = Field(default=1, ge=1, le=50)
    settings: dict | None = None
    onboarding_session_id: UUID | None = None


class UpdateProjectIn(BaseModel):
    description: str | None = None
    objective: str | None = None
    success_metrics: dict | None = None
    target_date: datetime | None = None
    github_url: str | None = None
    context: str | None = None
    settings: dict | None = None
    # A project that turns out to need more people says so here rather than being created
    # again (FR-007n). Lowering it below the number already seated is not a refusal: the
    # roster reports the larger of the two, so nobody is ever un-seated by a number.
    worker_count: int | None = Field(default=None, ge=1, le=50)


class SeatOut(BaseModel):
    marius_id: UUID
    name: str
    role_key: str
    liveness: str
    is_primary: bool


class RosterRoleOut(BaseModel):
    key: str
    title: str
    seats: int
    is_leader: bool
    description: str
    skill_ids: list[str]
    filled: int
    seated: list[SeatOut]


class ProjectDetailOut(_Out):
    id: UUID
    workspace_id: UUID | None = None
    name: str
    slug: str
    key: str | None = None
    description: str | None = None
    status: str
    objective: str | None = None
    success_metrics: dict | None = None
    target_date: datetime | None = None
    github_url: str | None = None
    context: str | None = None
    settings: dict | None = None
    created_by_user_id: str | None = None
    patron_user_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    roster: list[RosterRoleOut] = Field(default_factory=list)


class SeatAgentIn(BaseModel):
    """Which agent to put on a project — the whole of what those two doors take.

    No role key: the two doors say where by *being* two doors (`/leader`, `/members`), and
    the caller cannot name a third place because there is not one.
    """

    marius_id: UUID


class SignApprovalIn(BaseModel):
    """One signature on a task's output (spec 001 FR-033, FR-040)."""

    approve: bool
    # Required when refusing: a rejection with no feedback leaves the worker nothing to
    # fix, and the next action written onto the task would be empty.
    reason: str | None = Field(default=None, max_length=2000)


class SprintSummaryIn(BaseModel):
    """The Leader's wrap-up when a batch of work closes (FR-043)."""

    summary: str = Field(min_length=1, max_length=20000)


class AutoApprovalIn(BaseModel):
    enabled: bool


class AutoApprovalOut(_Out):
    project_id: UUID | None = None
    user_id: str = ""
    enabled: bool = False
    updated_at: datetime | None = None


class ApprovalOut(_Out):
    """One recorded signature (spec 001 §8)."""

    id: UUID
    task_id: UUID | None = None
    # True once the work went back and this signature stopped speaking for what is in
    # review. Sent as the server recorded it, because the screen used to *derive* which
    # signatures were current from a `round` this schema defaulted to 1 for every row —
    # so after one rejection no signature ever matched the round the screen worked out,
    # and the patron's own buttons stayed disabled for good (found 2026-11-13).
    superseded: bool = False
    signer_kind: str
    signer_marius_id: UUID | None = None
    signer_user_id: str | None = None
    result: str
    reason: str | None = None
    is_auto: bool = False
    signed_at: datetime | None = None


class SeatGrantOut(_Out):
    """A live seat. There is no `status`: a vacated seat is a deleted row (T199)."""

    id: UUID
    project_id: UUID | None = None
    role_key: str
    marius_id: UUID | None = None
    # Who put this agent in the seat (FR-034) — what decides who signs for its output.
    granted_by_user_id: str | None = None
    granted_at: datetime | None = None
    created_at: datetime | None = None


# ------------------------------------------------------------------------ skill
class SkillOut(_Out):
    id: UUID
    workspace_id: UUID | None = None
    slug: str
    name: str
    description: str = ""
    source: str
    source_url: str = ""
    files: dict[str, str] = Field(default_factory=dict)
    created_at: datetime | None = None


class ManualSkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class ImportSkillIn(BaseModel):
    source_url: str = Field(min_length=1, max_length=2000)


class UpdateSkillIn(BaseModel):
    files: dict[str, str] = Field(default_factory=dict)


# ----------------------------------------------------------------------- marius
class RegisterMariusIn(BaseModel):
    """Everything it takes to make an agent (FR-007g).

    There is no gateway address and no key here any more. Those existed because Armarius
    used to reach an agent by calling somebody else's server; the daemon runs on the user's
    own machine and asks for work instead, so there is nothing left to address (FR-040a).
    """

    name: str = Field(min_length=1, max_length=200)
    # What the agent is told to be, sent down on every run (FR-007i).
    instructions: str = Field(default="", max_length=20000)
    # What the team calls it. Never sent to the agent (FR-007j).
    description: str = Field(default="", max_length=2000)
    skills: list[str] = Field(default_factory=list)
    skill_ids: list[str] = Field(default_factory=list)
    # What the person picked out of what the chosen workplace said its tool takes (FR-007k):
    # `{"model": "opus", "thinking_level": "high"}`. A key the workplace never offered, or a
    # value outside a set it stated in full, is refused — by the placement, not here, because
    # this side has no way of knowing what any workplace offers. Left out entirely, or left
    # empty, means the tool's own default applies.
    runtime_options: dict[str, str] = Field(default_factory=dict)
    # There is deliberately no runtime field here. Which tool carries an agent's turn follows
    # from the workplace it is put on — a thing the person can see and reason about — not from
    # a separate menu they have no way to answer well. A caller sending one is ignored rather
    # than obeyed: a value from the wire could name a runtime nothing can run.
    # Where this agent will work. Required, with no default (FR-007f): an agent is attached
    # to one workplace for life, so the choice cannot be postponed and there is no such
    # thing as leaving it blank. Missing it is refused here, before any agent exists.
    workplace_id: UUID
    # Seat this Marius as the workspace's host on creation (#32); a sitting host is
    # demoted to a plain agent (kept, not revoked).
    is_workspace_agent: bool = False


class PlaceHostIn(BaseModel):
    """Where the workspace's host should work, chosen by its owner (spec 003 FR-125, FR-128).

    `workplace_id` is one of `GET …/workplaces`. `instructions` rides along so the last first
    step saves the owner's words and the placement together (FR-126); absent leaves the
    instructions as they are, and an empty string is a real value — *no instructions of my own*.
    """

    workplace_id: UUID
    instructions: str | None = Field(default=None, max_length=20000)
    # The host's name, as its owner left it in the box (spec 003 FR-122, revised 2026-10-26).
    # Saved in the same write as the placement; absent keeps the name it has.
    name: str | None = Field(default=None, max_length=200)

    @field_validator("name")
    @classmethod
    def _name_is_something(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("name must not be blank")
        return trimmed


class AgentAccessIn(BaseModel):
    """`PATCH /v1/workspaces/{ws}/mariuses/{id}/access` — who may run this agent."""

    access: str
    user_ids: list[UUID] = Field(default_factory=list)


class UpdateMariusIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    # `role` is gone from here, and its absence is the point (T172, FR-007l). Vai theo dự án
    # đã bỏ: cách một agent cư xử đến từ `instructions`, và vai nó giữ trong một dự án đến từ
    # ghế nó ngồi — `wake_engine` nói thẳng rằng nó đọc ghế ấy, "never the empty workspace-level
    # `Marius.role`". Trường ấy còn đúng một việc: đánh dấu ghế chủ nhà, do `designate` viết.
    # Cửa này từng nhận nó, nên người chủ gõ được một chữ vào một trường không gì đọc, rồi thấy
    # nó hiện lên trên màn agent như thể có nghĩa. Không giao diện nào từng gửi nó.
    # How this agent behaves. Since roles by project were removed this is the only thing that
    # says it (FR-007l), and until now it could be written exactly once — at creation. So the
    # way to change an agent's behaviour was to delete it and make another, throwing away its
    # run history, its linked skills and its seats (FR-007m). Empty string is a real value: it
    # means *this agent has no instructions of its own*, which is different from "unchanged".
    instructions: str | None = Field(default=None, max_length=20000)
    # What the team calls it. Never sent to the agent (FR-007j).
    description: str | None = Field(default=None, max_length=2000)
    # `system_instructions` is absent, and its absence is the rule: the product writes that
    # half for the one agent it made itself, and no door a person reaches may change it. A
    # test holds this, because "just add the field" is a one-line change that would let an
    # owner delete their host's job by editing the box next to it.
    skills: list[str] | None = None
    skill_ids: list[str] | None = None
    adapter_type: str | None = None
    adapter_config: dict | None = None
    # What the person changed about how this agent runs (FR-007k). Only the settings named
    # here are touched; the rest are left as they were, and an empty value means the tool's
    # own default. A key the place never offered, or a value outside a set it stated in
    # full, is refused — by the place, which is the only thing that knows.
    #
    # Without this, the only way to change a model or a thinking level was to delete the
    # agent and make a new one, which throws away everything else it was (found in review
    # on PR #239).
    runtime_options: dict[str, str] | None = None


class InstallSkillsIn(BaseModel):
    """Link additional skills to an already-invited agent and push an install prompt (issue #74).

    The skill_ids are merged into the agent's existing links (duplicates de-duped, order
    preserved). A one-time skill-install prompt is then pushed to the agent over its
    gateway so it fetches and installs the newly linked skills.
    """

    skill_ids: list[str] = Field(default_factory=list)


class InstallSkillsOut(_Out):
    """Result of linking skills to an agent (issue #74, FR-011c).

    Nothing is pushed any more. Skills travel down with the work, inside the claim packet
    (FR-011b), so linking one here is the whole of the act — the agent picks it up on its
    next run and confirms it out of band.
    """

    marius_id: UUID
    skill_ids: list[str] = Field(default_factory=list)
    installed: list[str] = Field(default_factory=list)  # slugs linked this call (now "pending")


class AgentRuntimeOut(BaseModel):
    """The CLI an agent runs as and the machine it runs on (FR-003, FR-007o)."""

    cli_kind: str
    machine_name: str


class MariusOut(_Out):
    # Readable by the entity's name for this field *and* by its own. One route builds this
    # twice — once off the entity, then once more off the first one's `model_dump()` to widen
    # it — and with only the entity's name accepted, the second pass silently dropped what
    # was picked: an agent created with a model came back saying it had none, and the screen
    # believed it until the next reload.
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: UUID
    workspace_id: UUID | None = None
    name: str
    role: str
    instructions: str = ""
    # The product's half, sent out so the screen can show it and mark it read-only. Empty for
    # every agent a person made — one author, one box (FR-007m).
    system_instructions: str = ""
    description: str = ""
    # What was picked for this agent out of what its workplace offers (FR-007k). An absent
    # key means nothing was picked and the tool's own default applies. Read off the entity's
    # `placement_options`: this side may say *runtime*, the business layer may not (Điều III).
    runtime_options: dict[str, str] = Field(
        default_factory=dict, validation_alias="placement_options"
    )
    skills: list[str]
    skill_ids: list[str] = Field(default_factory=list)
    adapter_type: str
    liveness: str
    # Who it belongs to and who may run it (spec 005 FR-020 → FR-023). `can_run` is about the
    # person asking: every picker shows only agents where it is true, while the directory
    # still lists them all for the owners to manage.
    owner_user_id: str | None = None
    access: str = "private"
    granted_user_ids: list[str] = Field(default_factory=list)
    can_run: bool = False
    suspended: bool = False
    # Why this agent has nowhere to work, when it has nowhere to work (FR-006c). A code,
    # never a sentence — two audiences read this in two languages and only the screen knows
    # which one it is talking to (Constitution VI + VII).
    #
    # `null` is not the same as "online". Liveness is decided on a clock and this is decided
    # on the state of a place, so an agent can be online with a reason attached — the place
    # shut a second ago and the clock has not caught up. The screen shows the reason beside
    # whatever the status says rather than instead of it; anything that tried to derive one
    # of the two from the other would be inventing an agreement neither field promises.
    offline_reason: str | None = None
    # Where this agent works, as a person reads it: which agent CLI, on which of their
    # machines. `null` when it works nowhere — never placed, or its machine was taken out of
    # the workspace. Filled here in presentation, because the layers below are not allowed to
    # know that a place is a CLI on a machine (Constitution III).
    runtime: AgentRuntimeOut | None = None
    # Whether this agent is carrying out a run right now (FR-080b). Beside `liveness`, not
    # folded into it: one says the agent can be reached, the other that it is at work, and a
    # run on a person's machine changes only the second.
    running: bool = False
    # `adapter_config` is deliberately omitted — it holds secrets, never serialized out.
    last_seen_at: datetime | None = None
    created_at: datetime | None = None


class ResidentAgentOut(_Out):
    """One agent living at a workplace, as the machines screen shows it."""

    id: UUID
    name: str


class MachineWorkplaceOut(_Out):
    """One agent CLI on one machine — what it is, whether it can work, and who is on it."""

    id: UUID
    cli_kind: str
    cli_version: str = ""
    ready: bool
    # A code, never a sentence: the screen renders the patron's language from it, and the
    # same fact goes to an agent in English (Constitution VI, Constitution VII).
    not_ready_reason: str | None = None
    # Everyone attached here, including when this workplace has gone not-ready — that is
    # the question a person actually asks when it turns red: who is stranded (FR-007a).
    agents: list[ResidentAgentOut] = Field(default_factory=list)


class MachineOut(_Out):
    """One machine the patron has linked (FR-003, FR-033)."""

    id: UUID
    display_name: str
    platform: str = ""
    daemon_version: str = ""
    last_heartbeat_at: datetime | None = None
    # Whether it is answering right now, decided by the same rule that decides whether an
    # agent on it is online — one rule, so the two screens can never contradict each other.
    reachable: bool
    # `manual` or `desktop`: whether the desktop app linked it (spec 004 FR-008). Nothing on
    # this shape says which other workspaces the machine serves (FR-006d).
    linked_by: str = "manual"
    # The ceiling FR-008 says the patron sets. On the read model as well as behind the door
    # that changes it, because the screen has to show what it is before offering to change it.
    max_concurrent: int = 1
    # Why its daemon is not keeping itself current, as a code the screen words (FR-008n,
    # revised 2026-10-28). Null when nothing is wrong.
    update_problem: str | None = None
    # Who linked it — whose machine and CLI accounts its agents run on (spec 005 FR-025).
    owner_user_id: str | None = None
    owner_name: str = ""
    workplaces: list[MachineWorkplaceOut] = Field(default_factory=list)


class UpdateMachineIn(BaseModel):
    """What the machine's owner may change about it: its ceiling (FR-008) and its name
    (spec 005 FR-028, T062). Either or both; with neither, nothing changes.

    The name is **the machine's**, the same in every workspace it serves (decided 2026-12-12).
    Once given, the hostname the machine reports when it is linked again no longer replaces it.
    The platform and the version stay the machine's own account of itself.
    """

    max_concurrent: int | None = None
    name: str | None = Field(default=None, max_length=200)


class PlacementOptionOut(_Out):
    """One setting a person may pick for an agent put at a workplace (FR-007k).

    `source` is here because the screen has to render two different things: a complete set
    is a closed list of choices, while examples are suggestions beside a box the person may
    type into. Showing the second as the first would refuse a legitimate value on a screen,
    which is worse than not offering the list at all.
    """

    key: str
    values: list[str] = Field(default_factory=list)
    source: str
    # A readable name for a value, as the tool gave it (FR-007k, revised 2026-10-26).
    labels: dict[str, str] = Field(default_factory=dict)
    # Picking a value narrows another setting, by that setting's key, to these values.
    narrows: dict[str, dict[str, list[str]]] = Field(default_factory=dict)


class WorkplaceChoiceOut(_Out):
    """One workplace the person may put an agent on (FR-007f).

    Only ready ones are ever listed, so there is no `ready` flag to render: a workplace that
    cannot take work has no business being on a list whose only purpose is choosing one.
    """

    id: UUID
    cli_kind: str
    # The machine's own readable name — the only thing separating the same CLI on two of
    # the person's machines (FR-003).
    machine_name: str
    # What may be set on an agent put here, and what this workplace's tool takes for each
    # (FR-007k). Empty is ordinary: a workplace that offered nothing simply shows no
    # settings, and its agents run on whatever the tool defaults to.
    options: list[PlacementOptionOut] = Field(default_factory=list)
    # Whose machine it is when it is not the viewer's (spec 005 FR-026). Only an owner of the
    # workspace is ever offered one: the agent will run on that person's machine and CLI account.
    machine_owner_name: str = ""
    on_someone_elses_machine: bool = False


class MariusCreatedOut(MariusOut):
    """The agent that was just created. Identical to MariusOut — there is no send to report
    on any more, because nothing is sent (FR-007g)."""


class MetaOut(BaseModel):
    # Says this server is Armarius at all: the desktop app asks before saving an address, so
    # a typo landing on some other service is told apart from an Armarius it cannot reach
    # (spec 004 research R4).
    service: str = "armarius"
    version: str
    public_base_url: str
    adapters: list[str]


# ------------------------------------------------------------------------- task
class EditTaskIn(BaseModel):
    """The patron rewriting a task after it exists (FR-070a).

    Every field is optional, and *omitted* is not the same as *sent empty*: sending
    ``due_date: null`` wipes a deadline typed in by mistake, while leaving `due_date` out
    keeps whatever is there. The route reads `model_fields_set` to tell the two apart, so
    do not give these fields defaults that hide the difference.
    """

    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    priority: str | None = None
    due_date: datetime | None = None
    definition_of_done: str | None = None


class CreateTaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    # status lets the board's per-column "+" land the task in the right column (#82); omitted →
    # backlog (the service default). Leader Chat-with-Leader proposals still pass status=DRAFT
    # through the service call directly, not via this schema.
    status: str | None = None
    # A task is more than a title — capture the full definition the patron has in mind (#82).
    # priority is one of TaskPriority (critical/high/medium/low); anything else falls back to
    # medium in the service layer. assigned_marius_id seats the task on a project agent.
    priority: str | None = None
    due_date: datetime | None = None
    definition_of_done: str | None = None
    assigned_marius_id: UUID | None = None
    # The approved plan item this task belongs to (FR-027). Omitted → out of scope.
    plan_item_id: UUID | None = None
    # No `created_by_user_id`: who made it is the signed-in person (spec 005 FR-050). A body
    # that still sends one is ignored, not refused.


class AssignIn(BaseModel):
    marius_id: UUID
    # A task has exactly one owner (FR-028). Putting a different worker on a task that
    # already has one is a **transfer**, and a transfer says why.
    transfer_reason: str | None = Field(default=None, max_length=2000)


class TransitionIn(BaseModel):
    status: str
    reason: str | None = None


class NextActionIn(BaseModel):
    next_action: str | None = None


class AnswerEscalationIn(BaseModel):
    """The patron's answer to a Mức 3 letter (FR-061a).

    `text` carries whichever words the chosen answer needs — the transfer reason, the new
    next action, or why the task is being dropped. One field rather than three because
    exactly one of them applies per answer, and three would invite sending two.
    """

    answer: Literal["reassign", "next_action", "cancel", "handled"]
    marius_id: UUID | None = None
    text: str | None = Field(default=None, max_length=2000)


class SignatureOut(_Out):
    """One signature standing on the deliverable now in review (FR-033a).

    The short form a task carries with it. Who exactly signed and every retired signature
    are behind `GET /v1/tasks/{id}/approvals`; this answers the question a board, a room
    and a Leader all ask of a task — *has each side signed what is in front of them*.
    """

    signer_kind: str
    result: str
    is_auto: bool = False
    reason: str | None = None
    signed_at: datetime | None = None


class TaskOut(_Out):
    id: UUID
    project_id: UUID | None = None
    # Human-readable code "{project.key}-{seq}", e.g. "CALC-7" (minted at create).
    identifier: str | None = None
    title: str
    description: str | None = None
    status: str
    status_reason: str | None = None
    priority: str = "medium"
    due_date: datetime | None = None
    definition_of_done: str | None = None
    # spec 001 §6 — the four fields the board draws from (T069): what makes this task in
    # scope, what is moving it, whether the system dropped it, and who has signed off.
    plan_item_id: UUID | None = None
    drive: str | None = None
    # Which shape of that drive this is, when the kind covers more than one. `blocked_by_task`
    # is two different waits — behind another task, or behind a queue with no free machine —
    # and the screen has to tell them apart (FR-008a, FR-008b).
    drive_code: str | None = None
    stalled: bool = False
    # The stall verdict has the same two readers a refusal has: `stalled_reason` is the
    # server's English rendering, for an agent or anyone reading the raw response;
    # `stalled_reason_code` is what the screen builds the patron's own sentence from.
    stalled_reason: str | None = None
    stalled_reason_code: str | None = None
    # Who has signed the deliverable now in review (FR-033a). Filled by the one funnel a
    # task leaves through (`task_view.tasks_out`), never by a route on its own; an empty
    # list means nobody has signed this deliverable, and never means "not looked up".
    signatures: list[SignatureOut] = Field(default_factory=list)
    assigned_marius_id: UUID | None = None
    next_action: str | None = None
    # The two lifecycle marks (FR-015). The completion mark is what FR-031 requires a
    # finished task to carry — and it was being written to the database and then dropped
    # on the way out, so nothing outside the database could tell it had happened.
    in_progress_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @model_validator(mode="after")
    def _split_the_stall_verdict(self) -> TaskOut:
        """The task stores one code; the wire carries both readings of it.

        Done here rather than at each of the eleven places that build a `TaskOut`, because
        a rendering one of them forgot is a screen showing `stall_run_active` to a patron.
        """
        if self.stalled_reason_code is None and self.stalled_reason is not None:
            self.stalled_reason_code = self.stalled_reason
            self.stalled_reason = stall_text_en(self.stalled_reason)
        return self


# ------------------------------------------------------------------ dependency
class AddDependencyIn(BaseModel):
    # This task is blocked_by `blocks_task_id` (it waits on that task to be done).
    blocks_task_id: UUID


class BlockerOut(_Out):
    """A task that blocks another (rendered in the blocked-by list)."""

    id: UUID
    identifier: str | None = None
    title: str
    status: str


class TaskDependencyEdgeOut(_Out):
    """A raw `blocked_by` edge (project board reads these to flag blocked cards)."""

    task_id: UUID
    blocks_task_id: UUID


class TaskCardCountsOut(_Out):
    """The tallies a board card draws that are not fields on the task row (T177).

    Its own route rather than four fields on ``TaskOut``: this is what a *board* needs,
    and ``TaskOut`` is also what a single-task read and the whole agent API return. Putting
    three grouped counts behind every one of those reads is a cost paid by callers that
    never draw a card.

    Only tasks with something to report appear. A task missing from the list has none of
    anything, which is the same thing the row would have said at the price of a row.
    """

    task_id: UUID
    comments: int = 0
    artifacts: int = 0
    criteria_total: int = 0
    criteria_passed: int = 0


# ---------------------------------------------------------------------- comment
class PostCommentIn(BaseModel):
    """A person's comment. Who wrote it is the signed-in person, and a person's door writes a
    person's comment (spec 005 FR-050): no field here says otherwise, and a body that still
    sends `author_kind` or `author_user_id` has them ignored."""

    body: str = Field(min_length=1)
    extra_mentions: list[UUID] = Field(default_factory=list)


class CommentOut(_Out):
    id: UUID
    task_id: UUID | None = None
    author_kind: str
    author_marius_id: UUID | None = None
    author_user_id: str | None = None
    body: str
    mentions: list[UUID]
    created_at: datetime | None = None


# --------------------------------------------------------------------- artifact
def decode_artifact_content(
    *,
    content_b64: str | None,
    content: str | None,
    content_sha256: str | None = None,
) -> bytes | None:
    """Resolve uploaded bytes for a `file` artifact (API_CONTRACT §7).

    Prefers base64 `content_b64` (decoded + optionally sha256-verified); falls back to raw
    text `content` for back-compat. Returns None when neither is present (e.g. a `link`).
    """
    if content_b64 is not None:
        try:
            raw = base64.b64decode(content_b64, validate=True)
        except (ValueError, base64.binascii.Error) as e:
            raise ValueError("content_b64 is not valid base64") from e
        if content_sha256 and hashlib.sha256(raw).hexdigest() != content_sha256:
            raise ValueError("content_sha256 does not match the uploaded bytes")
        return raw
    if content is not None:
        return content.encode("utf-8")
    return None


class PublishArtifactIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    kind: str = "file"
    content_b64: str | None = None  # REQUIRED for kind="file" (decoded + sha256-verified)
    content: str | None = None  # legacy: raw text content (utf-8)
    content_sha256: str | None = None
    size_bytes: int | None = None
    uri: str | None = None  # REQUIRED for kind="link"


class ArtifactOut(_Out):
    id: UUID
    project_id: UUID | None = None
    task_id: UUID | None = None
    marius_id: UUID | None = None
    name: str
    kind: str
    uri: str
    stored: bool = False
    content_sha256: str | None = None
    size_bytes: int | None = None
    created_at: datetime | None = None

    @model_validator(mode="after")
    def _derive_stored(self) -> ArtifactOut:
        # file ⇒ bytes live in the bucket; link ⇒ external uri (not stored). (§7)
        self.stored = self.kind == "file"
        return self


class AgentArtifactOut(ArtifactOut):
    """The publish call's answer (contracts/agent-callback.md): the artifact, plus the
    two things the artifact alone cannot say — whether this call created it or merely
    found it already there (FR-020c), and which version of its name it is."""

    created: bool = True
    version: int = 1


# -------------------------------------------------------------------------- run
class WakeIn(BaseModel):
    marius_id: UUID
    reason: str | None = None


class WakeCauseOut(_Out):
    """One cause, as data. The interface holds the phrase table for both languages."""

    code: str
    params: dict[str, str] = Field(default_factory=dict)


class RunOut(_Out):
    id: UUID
    task_id: UUID | None = None
    marius_id: UUID | None = None
    adapter_type: str
    wake_source: str
    # Why this run was woken, twice over. `trigger_causes` is the record — a code and its
    # parameters, which the interface words in the reader's own language. `trigger_detail`
    # is the English rendering the agent's packet carried, kept as the fallback for runs
    # recorded before the codes existed (Constitution VII).
    trigger_causes: list[WakeCauseOut] = Field(default_factory=list)
    trigger_detail: str | None = None
    status: str
    external_run_id: str | None = None
    error: str | None = None
    next_action: str | None = None
    continuation_attempt: int = 0
    usage_json: dict = Field(default_factory=dict)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None


class RunEventOut(_Out):
    seq: int
    type: str
    payload: dict
    # Why this row is short, and whether a secret was taken out of it (FR-043b, FR-047, FR-048).
    # Read back out because the screen has to say *something is missing here, and here is why*
    # rather than draw a gap — a gap reads as an agent that called no tools.
    truncated: bool = False
    original_byte_size: int | None = None
    omission_reason: str | None = None
    redacted: bool = False
    # The rest of a long field, kept apart and fetched on demand (FR-049). A *fourth* state
    # beside the three above and deliberately not one of them: nothing is missing here, it is
    # simply not in this response. Null means the payload is whole.
    full_field: str | None = None
    full_byte_size: int | None = None
    created_at: datetime | None = None


class RunEventFullOut(_Out):
    """The whole of one long field, asked for by the one screen that wants it (FR-049)."""

    seq: int
    field: str
    byte_size: int
    content: str


class RunStartedOut(BaseModel):
    run_id: UUID


# ------------------------------------------------------------------ agent-facing
class AgentCommentIn(BaseModel):
    body: str = Field(min_length=1)


class AgentArtifactIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    kind: str = "file"
    content_b64: str | None = None
    content: str | None = None
    content_sha256: str | None = None
    uri: str | None = None


# ------------------------------------------------------------ Chat with Leader (#82)
class LeaderChatSendIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class AgentChatSendIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)


class AgentChatOut(BaseModel):
    """The patron's direct conversation with one agent (FR-007p). ``agent_online`` is read
    live, never stored: an agent that cannot be reached cannot be written to."""

    marius_id: UUID
    agent_online: bool = False
    state: str = "idle"
    transcript: list[dict] = Field(default_factory=list)


class LeaderChatOut(BaseModel):
    """Project-level Leader conversation + live, derived context (built from a
    ``LeaderChatView``, not an ORM row — leader_online/name are computed on read)."""

    project_id: UUID | None = None
    leader_marius_id: UUID | None = None
    leader_name: str | None = None
    leader_online: bool = False
    state: str = "idle"
    transcript: list[dict] = Field(default_factory=list)
    updated_at: datetime | None = None


class AgentCreateTaskIn(BaseModel):
    """The Leader's create-task tool payload (Chat-with-Leader, #82).

    `plan_item_id` is what decides whether the task goes live or waits for the patron
    (FR-027) — the Leader gets the list of approved items in its prompt."""

    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    assignee_marius_id: UUID | None = None
    plan_item_id: UUID | None = None


class AgentMajorChangeIn(BaseModel):
    """A change that widens what the patron agreed to (FR-075).

    ``area`` is a closed list on purpose. An open text field here would let the Leader
    describe an internal reshuffle as a "major change" and park work it was perfectly
    entitled to do — or the reverse, which is worse.
    """

    area: MajorChangeArea
    summary: str = Field(min_length=1, max_length=500)
    detail: str | None = None


class AgentRecoveryIn(BaseModel):
    """The recovery action the Leader decided at Level 2 (FR-059)."""

    action: str = Field(min_length=1, max_length=500)
    next_action: str | None = None


class AgentGiveUpIn(BaseModel):
    """The Leader saying a stalled task is beyond it (FR-059).

    Costs a reason, like every other piece of bad news in this system: the patron is about
    to be asked, and *why the Leader could not* is half of what they need to answer.
    """

    reason: str = Field(min_length=1, max_length=2000)


class ReopenTaskIn(BaseModel):
    """Bringing a closed task back always costs a reason (FR-022)."""

    reason: str = Field(min_length=1, max_length=2000)


class CriterionIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class SetCriteriaIn(BaseModel):
    """The whole yardstick, replaced in one move (FR-019)."""

    items: list[CriterionIn] = Field(default_factory=list)


class RateCriterionIn(BaseModel):
    """One criterion, scored against the output in review (Story 3 scenario 1).

    Only *passed* / *failed*: putting a criterion back to *unrated* is not a step in any
    scenario, and every extra state a caller can ask for is another path through the gate
    that has to be right.
    """

    result: Literal["passed", "failed"]
    # Required for a pass, refused for anything outside this task — enforced in the
    # domain and the use case respectively, not here, because both are rules about the
    # task rather than about the shape of the request.
    evidence_artifact_id: UUID | None = None


class CriterionOut(_Out):
    id: UUID
    task_id: UUID | None = None
    text: str
    order: int = 0
    result: str = "unrated"
    evidence_artifact_id: UUID | None = None


class AgentAssignmentRequestIn(BaseModel):
    """A worker asking to be put on a task — a request, never a claim (FR-072)."""

    note: str | None = Field(default=None, max_length=2000)


class AgentHandbackIn(BaseModel):
    """A worker handing work back or asking a clarifying question."""

    reason: str = Field(min_length=1, max_length=2000)


# ------------------------------------------------------------------ onboarding
# Agent-assisted project setup (Sprint 7 / Phase G). The Workspace Agent interviews the
# Patron; `finalize` materialises the accumulated plan into a Project.
class OnboardingAnswerIn(BaseModel):
    """The Patron's answer to the pending question. ``answer`` is the picked option label(s)
    (multi-select joined with ', '); ``other_text`` carries a free-text ("Other") reply."""

    answer: str = Field(min_length=1, max_length=4000)
    other_text: str | None = Field(default=None, max_length=4000)


class OnboardingQuestionOptionIn(BaseModel):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class AgentOnboardingQuestionIn(BaseModel):
    """A live Workspace-Agent runtime posting its next question (agent-driven mode)."""

    question: str = Field(min_length=1, max_length=2000)
    options: list[OnboardingQuestionOptionIn] = Field(min_length=1)
    multi: bool = False


class OnboardingProjectDraftIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=4000)
    success_metrics: dict | None = None
    target_date: str | None = None
    context: str | None = Field(default=None, max_length=4000)
    # How many workers the project is asking for (FR-007n). Deliberately loose on the way in:
    # a model answering "how many" hands back `3`, `"3"`, or `"three"`, and one interview is
    # not worth abandoning over which. It is read into a number by `_worker_count`, and a
    # missing or unreadable answer means one — the same number every project got before the
    # question existed. Still not a role: it says how large, never who or what each one does.
    worker_count: int | str | None = None


class AgentOnboardingCompleteIn(BaseModel):
    """A live WA posting its final project draft for the Patron to confirm.

    The project, and nothing about the team. The agent used to draft worker roles here — a
    model inventing titles and descriptions of work, which then stood in the project beside
    the instructions actually written on each agent (FR-007l). Who is on a project is chosen
    by the patron, from the agents they already have, once the project exists.

    A count is the one thing about the team that does arrive here, and it is not that: *how
    many* is the size of the project, while *who* and *what each does* remain the patron's and
    the agent's own instructions' (FR-007n).
    """

    project: OnboardingProjectDraftIn


class OnboardingOut(_Out):
    id: UUID
    workspace_id: UUID | None = None
    status: str
    transcript: list[dict] = Field(default_factory=list)
    collected: dict = Field(default_factory=dict)
    created_project_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None



# ------------------------------------------------- task log / inbox / thresholds
class TaskLogEntryOut(_Out):
    """One line of a task's history (spec 001 §10)."""

    id: UUID
    task_id: UUID | None = None
    seq: int
    kind: str
    actor_kind: str
    actor_marius_id: UUID | None = None
    actor_user_id: str | None = None
    before: str | None = None
    after: str | None = None
    reason: str | None = None
    detail: dict[str, object] = Field(default_factory=dict)
    created_at: datetime | None = None


class InboxItemOut(_Out):
    """A decision waiting on the calling patron (spec 001 §11)."""

    id: UUID
    workspace_id: UUID | None = None
    project_id: UUID | None = None
    task_id: UUID | None = None
    kind: str
    status: str
    title: str
    body: str | None = None
    reminder_tier: int = 0
    attempt_dossier: dict[str, object] = Field(default_factory=dict)
    created_at: datetime | None = None
    last_reminded_at: datetime | None = None
    resolved_at: datetime | None = None
    # Who it went to and why (spec 005 FR-031): user id → `patron` / `agent_owner` / `owner`,
    # in the order the group was worked out. The screen puts names on them.
    recipient_user_ids: list[str] = Field(default_factory=list)
    recipient_marks: dict[str, list[str]] = Field(default_factory=dict)
    answered_by_user_id: str | None = None
    answered_by_name: str | None = None
    # Spec 006 (R12): a letter about an automation opens it, at this run.
    automation_id: UUID | None = None
    automation_run_id: UUID | None = None


class ThresholdsOut(_Out):
    """A project's effective timing thresholds — system floor plus its overrides."""

    hang_suspect_seconds: int
    hang_grace_seconds: int
    orchestration_cadence_seconds: int
    due_soon_hours: list[int]
    patron_reminder_hours: list[int]
    level1_recovery_attempts: int
    rejection_round_cap: int
    orchestration_wakes_per_hour: int
    orchestration_max_stretch: int
    orchestration_max_interval_seconds: int
    orchestration_min_interval_seconds: int
    level2_handover_attempts: int


class ThresholdsIn(BaseModel):
    """Per-project overrides. Every field optional — omit one to keep the system floor,
    and send an empty body to reset the project back to it entirely."""

    hang_suspect_seconds: int | None = Field(default=None, gt=0)
    hang_grace_seconds: int | None = Field(default=None, gt=0)
    orchestration_cadence_seconds: int | None = Field(default=None, gt=0)
    due_soon_hours: list[int] | None = None
    patron_reminder_hours: list[int] | None = None
    level1_recovery_attempts: int | None = Field(default=None, gt=0)
    rejection_round_cap: int | None = Field(default=None, gt=0)
    orchestration_wakes_per_hour: int | None = Field(default=None, gt=0)
    orchestration_max_stretch: int | None = Field(default=None, gt=0)
    orchestration_max_interval_seconds: int | None = Field(default=None, gt=0)
    orchestration_min_interval_seconds: int | None = Field(default=None, gt=0)
    level2_handover_attempts: int | None = Field(default=None, gt=0)


class SnagOut(_Out):
    """One thing the last sweep found on the board (spec 001 FR-052).

    The parts, not a finished sentence: the same snag is read by the Leader in its wake
    packet and by the patron on the board, and those two do not read the same language
    (Constitution VII). `detail` is the agent's English copy, kept for the audit record of
    what actually went out; the screen builds its own line from `kind` plus the fields
    beside it and never shows `detail`.
    """

    kind: str
    task_id: UUID
    identifier: str
    title: str = ""
    mark_hours: int | None = None
    detail: str


class OrchestrationOut(BaseModel):
    """The Leader's last look at this project's board (spec 001 FR-052 → FR-055).

    Deliberately reports the *sweep*, not a freshly computed list: what the board should
    show is what the orchestrator actually saw and acted on. A recomputed list would look
    right while the loop was dead — the exact confusion the sweep record exists to remove.
    """

    last_swept_at: datetime | None = None
    next_sweep_at: datetime | None = None
    interval_seconds: int = 0
    woke_leader: bool = False
    skipped_reason: str | None = None
    snags: list[SnagOut] = Field(default_factory=list)


# --------------------------------------------- project context / plan (spec 001)
class ProjectContextIn(BaseModel):
    """The five parts of the brief. All optional — an empty part reads as "không có"."""

    objective: str = ""
    background: str = ""
    constraints: str = ""
    scope: str = ""
    principles: str = ""


class ProjectContextOut(_Out):
    id: UUID
    project_id: UUID | None = None
    version: int
    objective: str = ""
    background: str = ""
    constraints: str = ""
    scope: str = ""
    principles: str = ""
    approval_status: str
    approved_at: datetime | None = None
    approved_by_user_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ProjectContextViewOut(BaseModel):
    """What the patron sees: the version in force, plus one awaiting them if any."""

    approved: ProjectContextOut | None = None
    pending: ProjectContextOut | None = None


class ContextDecisionIn(BaseModel):
    approve: bool
    note: str | None = None


class PlanItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = ""
    order: int = 0
    definition_of_done: str = ""
    depends_on: list[UUID] = Field(default_factory=list)


class PlanItemOut(_Out):
    id: UUID
    title: str
    description: str = ""
    order: int = 0
    definition_of_done: str = ""
    depends_on: list[UUID] = Field(default_factory=list)


class PlanIn(BaseModel):
    summary: str = ""
    risks: str = ""
    milestones: str = ""
    items: list[PlanItemIn] = Field(default_factory=list)


class PlanOut(_Out):
    id: UUID
    project_id: UUID | None = None
    version: int
    summary: str = ""
    risks: str = ""
    milestones: str = ""
    status: str
    patron_note: str | None = None
    submitted_at: datetime | None = None
    decided_at: datetime | None = None
    decided_by_user_id: str | None = None
    items: list[PlanItemOut] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PlanDecisionIn(BaseModel):
    """The patron's three choices (FR-013). `note` is required for the last two."""

    decision: str
    note: str | None = None


class PhaseChangeIn(BaseModel):
    target_phase: str
    reason: str | None = None


class NextBatchIn(BaseModel):
    """The patron's answer *open another batch* to a finished one (FR-043a).

    `note` is what they want in it, in their own words and their own language — it is
    handed to the Leader as written (FR-012 keeps a person's text as the person typed it).
    """

    note: str | None = Field(default=None, max_length=4000)


class NextBatchOut(BaseModel):
    # False when no wrap-up letter was waiting: the answer had already been given, and
    # giving it again called nobody.
    answered: bool


# ── spec 005: members and invitations ─────────────────────────────────────────────────────


class MemberOut(BaseModel):
    user_id: UUID
    name: str
    email: str
    role: str
    joined_at: datetime | None = None


class InviteIn(BaseModel):
    email: EmailStr
    role: Literal["coordinator", "member"]


class InvitationOut(BaseModel):
    """A pending invitation as the Members page lists it. Never carries the link: the
    server does not keep the token, only its hash."""

    id: UUID
    email: str
    role: str
    expires_at: datetime


class InvitationCreatedOut(InvitationOut):
    """Returned once, when an invitation is made or renewed: the only time the link exists."""

    link: str


class PendingInvitationsOut(BaseModel):
    """What a signed-in person learns without the link (FR-004): a count, and when the
    soonest one runs out. No workspace, no inviter."""

    pending_count: int
    earliest_expires_at: datetime | None = None


class InvitationPreviewOut(BaseModel):
    workspace_id: UUID
    workspace_name: str
    role: str
    invited_by_name: str
    expires_at: datetime


class InvitationAcceptedOut(BaseModel):
    workspace_id: UUID
    role: str


class MemberRoleIn(BaseModel):
    role: Literal["owner", "coordinator", "member"]


# ── Spec 006: automations ────────────────────────────────────────────────────────────────


class AutomationCreateIn(BaseModel):
    """Make an automation. Basic needs a place and a prompt; a Workflow starts empty."""

    name: str = Field(min_length=1, max_length=120)
    kind: Literal["basic", "workflow"]
    place_id: UUID | None = None
    skill_ids: list[str] = Field(default_factory=list)
    options: dict[str, str] = Field(default_factory=dict)
    prompt: str | None = None
    trigger_mode: Literal["schedule", "webhook"] = "schedule"
    cron: str | None = None
    timezone: str = "Asia/Ho_Chi_Minh"
    visibility: Literal["private", "workspace"] = "private"
    event_filters: list[dict] | None = None


class AutomationPatchIn(BaseModel):
    """Change an automation. A field left out is left as it is."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    place_id: UUID | None = None
    skill_ids: list[str] | None = None
    options: dict[str, str] | None = None
    prompt: str | None = None
    trigger_mode: Literal["schedule", "webhook"] | None = None
    cron: str | None = None
    timezone: str | None = None
    visibility: Literal["private", "workspace"] | None = None
    # Webhook mode (FR-055); an empty list clears every filter.
    event_filters: list[dict] | None = None


class SchedulePreviewIn(BaseModel):
    cron: str
    timezone: str = "Asia/Ho_Chi_Minh"


class SchedulePreviewOut(BaseModel):
    next: list[datetime]


class AutomationLastRunOut(BaseModel):
    id: UUID
    status: str
    source: str
    reason_code: str | None = None
    reason_params: dict | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None
    excerpt: str | None = None


class AutomationRunOut(BaseModel):
    """One run of an automation (FR-070, FR-071). The list leaves `output_text` out and gives
    its opening as `excerpt`; the detail gives the whole of it."""

    id: UUID
    automation_id: UUID
    source: str
    status: str
    reason_code: str | None = None
    reason_params: dict | None = None
    started_by_user_id: UUID | None = None
    trigger_at: datetime | None = None
    input_text: str | None = None
    input_payload: Any = None
    output_text: str | None = None
    excerpt: str | None = None
    missed_count: int | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    # Detail only.
    agent_run_ids: list[UUID] = Field(default_factory=list)
    files: list[AutomationRunFileOut] = Field(default_factory=list)
    blocks: list[dict] = Field(default_factory=list)
    # Workflow: the graph this run walks, as it was when the run began (the canvas draws it).
    graph: dict | None = None
    can_manage: bool = False


class WorkflowGraphIn(BaseModel):
    """A draft graph (`schema: 1`), kept as sent; checked, not refused, on save (FR-036)."""

    graph: dict


class AutomationRunFileOut(BaseModel):
    """A file a run handed back (FR-015). Read through the run's own view rights."""

    id: UUID
    name: str
    byte_size: int
    media_type: str
    content_hash: str
    created_at: datetime | None = None


class AutomationFileIn(BaseModel):
    """What `automation publish` sends (spec 006, R6) — the shape of `task publish`."""

    name: str = Field(min_length=1, max_length=200)
    content: str | None = None
    content_b64: str | None = None
    content_sha256: str | None = None


class AutomationFileReceiptOut(AutomationRunFileOut):
    created: bool = True


class AutomationSecretOut(BaseModel):
    """A secret's full value, for a manager to copy (R7). The webhook's comes with its path."""

    kind: str
    value: str
    url_path: str | None = None


class SigningIn(BaseModel):
    enabled: bool


class DeliveryOut(BaseModel):
    """One request an outside system sent (FR-056). `payload` and `headers` in the detail only."""

    id: UUID
    automation_id: UUID
    received_at: datetime | None = None
    event: str
    action: str | None = None
    signature: str
    idempotency_key: str | None = None
    response_status: str
    http_status: int
    reason_code: str | None = None
    automation_run_id: UUID | None = None
    duplicate_of: UUID | None = None
    replay_of: UUID | None = None
    payload: Any = None
    headers: dict[str, str] = Field(default_factory=dict)
    can_replay: bool = False


class AutomationRunIn(BaseModel):
    input_text: str | None = None


class PromptPreviewOut(BaseModel):
    prompt: str


class AutomationListItemOut(BaseModel):
    """One row of the list. Never a secret: no URL, no key, no signing secret (FR-050)."""

    id: UUID
    workspace_id: UUID
    name: str
    kind: str
    trigger_mode: str
    cron: str | None = None
    timezone: str
    status: str
    status_reason_code: str | None = None
    visibility: str
    created_by: UUID
    can_manage: bool
    next_run_at: datetime | None = None
    last_run: AutomationLastRunOut | None = None


class AutomationOut(AutomationListItemOut):
    """One automation in full, as its viewer may see it (FR-060a)."""

    can_set_visibility: bool
    prompt: str | None = None
    place_id: UUID | None = None
    skill_ids: list[str] = Field(default_factory=list)
    options: dict[str, str] = Field(default_factory=dict)
    draft_graph: dict | None = None
    live_graph: dict | None = None
    graph_version: int = 0
    # Workflow, managers only: what is wrong with the draft as it stands (FR-036).
    draft_errors: list[dict] = Field(default_factory=list)
    event_filters: list[dict] = Field(default_factory=list)
    config_warnings: list[dict] = Field(default_factory=list)
    api_enabled: bool = False
    # Never a secret here (FR-050): whether there is a URL, its last four characters for a
    # manager to recognise it by, and whether signing is on.
    has_webhook: bool = False
    webhook_hint: str | None = None
    signing_enabled: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None
