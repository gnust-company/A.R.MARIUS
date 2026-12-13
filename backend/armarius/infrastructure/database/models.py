"""SQLAlchemy ORM models. Kept separate from domain entities (mapped in persistence)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class WorkspaceModel(Base):
    __tablename__ = "workspaces"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    owner_user_id: Mapped[str | None] = mapped_column(String(200), index=True)
    # The designated host Marius (#32). Plain UUID, no FK — a workspaces→mariuses FK
    # would be circular (mariuses.workspace_id already points back here).
    workspace_agent_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkspaceMemberModel(Base):
    """One person in one workspace, with a role (spec 005 FR-001, research R1).

    Replaces `workspaces.owner_user_id` as the thing doors check. A UUID with a foreign key,
    unlike the older free-text user columns, so removing a person can never leave a member
    row pointing at nobody.
    """

    __tablename__ = "workspace_members"
    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'coordinator', 'member')", name="ck_workspace_members_role"
        ),
    )

    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    invited_by: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkspaceInvitationModel(Base):
    """An address asked into a workspace (spec 005 FR-003…FR-005, research R3).

    Expiry is not a stored status: a pending row past `expires_at` is expired. At most one
    pending row per address per workspace — inviting again renews it.
    """

    __tablename__ = "workspace_invitations"
    __table_args__ = (
        CheckConstraint(
            "role IN ('coordinator', 'member')", name="ck_workspace_invitations_role"
        ),
        CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked')",
            name="ck_workspace_invitations_status",
        ),
        UniqueConstraint("token_hash", name="uq_workspace_invitations_token_hash"),
        Index(
            "uq_workspace_invitations_one_pending",
            "workspace_id",
            "email",
            unique=True,
            sqlite_where=text("status = 'pending'"),
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id"), index=True
    )
    email: Mapped[str] = mapped_column(String(320), index=True)
    role: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64))
    invited_by: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProjectModel(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("workspace_id", "key", name="uq_project_ws_key"),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    # Short uppercase code unique per workspace — the KEY in task identifiers "{key}-{n}".
    key: Mapped[str | None] = mapped_column(String(10), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    # Lifecycle (LLD §3.1): setup → active → archived. Activation is one-way.
    status: Mapped[str] = mapped_column(String(20), default="setup", index=True)
    # Monotonic per-project task counter (atomically incremented via allocate_task_number).
    next_task_seq: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Commission/brief context (Patron-supplied, all optional).
    objective: Mapped[str | None] = mapped_column(Text)
    success_metrics: Mapped[dict | None] = mapped_column(JSON)
    target_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    github_url: Mapped[str | None] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict | None] = mapped_column(JSON, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(String(200))
    # The person who answers for this project (spec 005 FR-030, research R5). Empty only for
    # a project nobody made; its letters then go to the workspace's owners (FR-034).
    patron_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", name="fk_projects_patron_user_id"), nullable=True
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RoleModel(Base):
    """A roster seat definition inside a project (LLD §2.3)."""

    __tablename__ = "roles"
    # The key is how everything else addresses a role — the roster API, the onboarding
    # plan, the wake packet. Two rows sharing one key inside a project turn every such
    # lookup into "whichever row came back first", so the database refuses it outright
    # rather than leaving it to whichever use case remembers to check.
    __table_args__ = (UniqueConstraint("project_id", "key", name="uq_roles_project_key"),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    key: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(200), default="")
    seats: Mapped[int] = mapped_column(Integer, default=1)
    is_leader: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str] = mapped_column(Text, default="")
    skill_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SeatGrantModel(Base):
    """A system-only seat assignment of a Marius to a role (LLD §2.4, §3.3).

    Live seats only — a revoke deletes the row. Both sides of the seat are foreign keys, so
    a deleted agent or a dropped role cannot leave a seat pointing at nothing, and the
    unique constraint is what makes "one agent, one seat in a role" true in the database
    rather than only in the use case that happens to check.
    """

    __tablename__ = "seat_grants"
    __table_args__ = (
        UniqueConstraint("project_id", "role_id", "marius_id", name="uq_seat_grants_seat"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    role_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("roles.id"), index=True)
    marius_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("mariuses.id"), index=True)
    # Who put this agent in the seat (FR-034) — the patron who must sign for its output.
    granted_by_user_id: Mapped[str | None] = mapped_column(String(200), index=True)
    granted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MariusModel(Base):
    __tablename__ = "mariuses"
    __table_args__ = (
        # One name, one agent, inside a workspace (FR-007h). Enforced here rather than only
        # in the use case: a check the application does is a check that holds for whoever
        # remembered to run it.
        UniqueConstraint("workspace_id", "name", name="uq_mariuses_workspace_name"),
        # Spec 006 (R1): a Basic automation has exactly one virtual agent, a Workflow one per
        # Agent block. Two partial indexes because NULL never equals NULL: the Basic agent's
        # block key is empty, and a plain unique pair would let a second one in.
        Index(
            "uq_mariuses_automation_basic",
            "automation_id",
            unique=True,
            sqlite_where=text("automation_id IS NOT NULL AND automation_block_key IS NULL"),
            postgresql_where=text("automation_id IS NOT NULL AND automation_block_key IS NULL"),
        ),
        Index(
            "uq_mariuses_automation_block",
            "automation_id",
            "automation_block_key",
            unique=True,
            sqlite_where=text("automation_block_key IS NOT NULL"),
            postgresql_where=text("automation_block_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(120), default="")
    # Sent to the agent on every run (FR-007i).
    instructions: Mapped[str] = mapped_column(Text, default="")
    # The product's half of the prompt, for the one agent the product made (FR-007m). No door
    # writes it; `server_default` is here because the column arrives on tables that already
    # have rows.
    system_instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Shown to the team, never sent to the agent (FR-007j).
    description: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list] = mapped_column(JSON, default=list)
    adapter_type: Mapped[str] = mapped_column(String(80))
    adapter_config: Mapped[dict] = mapped_column(JSON, default=dict)
    # What the person picked out of what this agent's workplace said its tool takes (FR-007k).
    # One column rather than one per setting: the set of settings belongs to the tool, and
    # Codex already has a third that Claude Code does not.
    runtime_options: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    skill_ids: Mapped[list] = mapped_column(JSON, default=list)
    # Per-skill install state (post-invite loop #74): slug → pending|installed|failed.
    owner_user_id: Mapped[str | None] = mapped_column(String(200))
    # Who may run it (spec 005 FR-021): private / workspace / selected.
    access: Mapped[str] = mapped_column(String(16), default="private", server_default="workspace")
    # Its owner left (FR-016); nobody runs it until an owner takes it over.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Spec 006 (R1): set means this is the virtual agent of an automation. Such an agent is
    # never listed anywhere an agent is listed and takes work from its automation only.
    automation_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("automations.id"), nullable=True, index=True
    )
    # The Workflow block this agent is the brain of; empty for a Basic automation.
    automation_block_key: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Liveness bookkeeping (LLD §10) — driven by LivenessEngine via liveness_fsm.
    liveness: Mapped[str] = mapped_column(String(20), default="offline")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    probe_attempts: Mapped[int] = mapped_column(Integer, default=0)
    backoff_step: Mapped[int] = mapped_column(Integer, default=0)
    next_probe_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    offline_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    turn_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MariusAccessGrantModel(Base):
    """One person a `selected` agent is open to (spec 005 FR-021)."""

    __tablename__ = "marius_access_grants"

    marius_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("mariuses.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), primary_key=True, index=True
    )


class TaskModel(Base):
    __tablename__ = "tasks"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    identifier: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="backlog", index=True)
    status_reason: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(20), default="medium")
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    definition_of_done: Mapped[str | None] = mapped_column(Text)
    # spec 001 §6 — what makes this task "in scope", what is moving it, and whether the
    # system has dropped it. No FK on `plan_item_id`: a plan item can be superseded by a
    # new plan version while the task it spawned lives on, and losing the task with the
    # item would be worse than a dangling pointer we already treat as "out of scope".
    plan_item_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    drive: Mapped[str | None] = mapped_column(String(20), index=True)
    # When the drive stops being believable (FR-057). Kept on the task rather than beside
    # the ladder state so the stall sweep is one indexed scan of *this* table and nothing
    # else: it runs forever, over every open task, and a join there would be a join on the
    # hot path. NULL means the drive has no clock — a patron wait or a blocked-by wait,
    # both of which are already chased by something else (see `push_reason_rules`).
    drive_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Which shape of the drive this is, when its kind covers more than one (FR-008b). Not
    # indexed: the sweep reads `drive` and `drive_expires_at`, never this — it exists for
    # whoever is *reading* the task, not for whoever is watching it.
    drive_code: Mapped[str | None] = mapped_column(String(30))
    stalled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    stalled_reason: Mapped[str | None] = mapped_column(Text)
    assigned_marius_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(200))
    created_by_marius_id: Mapped[UUID | None] = mapped_column(Uuid)
    next_action: Mapped[str | None] = mapped_column(Text)
    in_progress_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChecklistItemModel(Base):
    """One acceptance criterion on a task (spec 001 §7, FR-019).

    `done` is the legacy tick the old checklist UI writes; `result` is the real score and
    `done` is kept in step with it by the entity. Evidence points at the artifact that
    proves the criterion — no FK, because an artifact can be superseded while the score
    it justified stays part of the record."""

    __tablename__ = "checklist_items"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    # `order` is reserved in SQL — the column carries the suffix, the entity does not.
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[str] = mapped_column(String(20), default="unrated")
    evidence_artifact_id: Mapped[UUID | None] = mapped_column(Uuid)


class TaskApprovalModel(Base):
    """One signature on one task (spec 001 §8, FR-033).

    Append-only: a rejection is never overwritten by a later approval. `superseded` marks
    a signature whose deliverable has since gone back for rework, so a signature given for
    a rejected draft cannot close the one that replaced it. The hot read is "every
    signature on this task, in order", hence the composite index rather than a bare task
    index."""

    __tablename__ = "task_approvals"
    __table_args__ = (
        Index("ix_task_approvals_task_signed", "task_id", "signed_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    superseded: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0"
    )
    signer_kind: Mapped[str] = mapped_column(String(20), default="leader")
    signer_marius_id: Mapped[UUID | None] = mapped_column(Uuid)
    signer_user_id: Mapped[str | None] = mapped_column(String(200))
    result: Mapped[str] = mapped_column(String(20), default="approve")
    reason: Mapped[str | None] = mapped_column(Text)
    # True when the auto-approval switch supplied the patron's signature (FR-039 still
    # demands the row — the switch saves keystrokes, not record-keeping).
    is_auto: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectAutoApprovalModel(Base):
    """One patron's auto-approval switch on one project (spec 001 §5, FR-036).

    Keyed by the *(project, patron)* pair even though a project has exactly one patron
    today — a project-level flag would lose whose switch it was, and that is not
    recoverable once the rows exist."""

    __tablename__ = "project_auto_approvals"
    __table_args__ = (
        # One switch per project (spec 005 R5); `user_id` records who last flipped it.
        UniqueConstraint("project_id", name="uq_auto_approval_project"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    user_id: Mapped[str] = mapped_column(String(200), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskDependencyModel(Base):
    """A `blocked_by` edge: `task_id` waits on `blocks_task_id` (unique per pair)."""

    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint("task_id", "blocks_task_id", name="uq_task_dependency_pair"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    blocks_task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)


class CommentModel(Base):
    __tablename__ = "comments"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    author_kind: Mapped[str] = mapped_column(String(20), default="system")
    author_marius_id: Mapped[UUID | None] = mapped_column(Uuid)
    author_user_id: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    mentions: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class ProjectLeaderConversationModel(Base):
    """Project-level Chat-with-Leader conversation (#82). At most one per project
    (``project_id`` is unique). Plain UUID refs (no FK) — consistent with the other
    runtime chat tables (onboarding sessions)."""

    __tablename__ = "project_leader_conversations"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid, unique=True, index=True)
    leader_marius_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    session_params: Mapped[dict] = mapped_column(JSON, default=dict)
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    state: Mapped[str] = mapped_column(String(20), default="idle", index=True)
    # The run taking this chat's current turn — see ``ProjectLeaderConversation``. Indexed
    # because it is read the other way round: a run ends and asks which chat, if any, it
    # was driving.
    driving_run_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentConversationModel(Base):
    """The patron's direct conversation with one agent (FR-007p). At most one per agent
    (``marius_id`` is unique). Plain UUID ref, no FK — the same choice as the other chat
    tables, and cleared explicitly wherever an agent or a workspace is removed."""

    __tablename__ = "agent_conversations"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    marius_id: Mapped[UUID] = mapped_column(Uuid, unique=True, index=True)
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    state: Mapped[str] = mapped_column(String(20), default="idle")
    # Read the other way round, like the project chat's: a run ends and asks which
    # conversation, if any, it was carrying.
    driving_run_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OnboardingSessionModel(Base):
    """Agent-assisted project-setup chat (LLD §2.10, Sprint 7 / Phase G). Plain UUID
    ref to the workspace (no FK) — consistent with the other runtime chat tables."""

    __tablename__ = "onboarding_sessions"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    collected: Mapped[dict] = mapped_column(JSON, default=dict)
    created_project_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The run taking this chat's current turn — see ``OnboardingSession.driving_run_id``.
    # Indexed because it is read the other way round: a run ends and asks which chat, if
    # any, it was driving.
    driving_run_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionModel(Base):
    __tablename__ = "agent_task_sessions"
    __table_args__ = (
        UniqueConstraint(
            "marius_id", "adapter_type", "task_id", name="uq_session_marius_adapter_task"
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    marius_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    adapter_type: Mapped[str] = mapped_column(String(80))
    task_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    session_params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    session_display_id: Mapped[str | None] = mapped_column(String(200))
    last_run_id: Mapped[UUID | None] = mapped_column(Uuid)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunModel(Base):
    __tablename__ = "runs"
    __table_args__ = (
        # FR-050: at most ONE live run per (agent, task). Partial, so the pair frees up the
        # moment the run reaches a terminal status — otherwise an agent could be woken for
        # a given task exactly once in its life. Rows with a NULL task_id (project-level
        # runs) are exempt: NULL never equals NULL, so they never collide here.
        Index(
            "uq_run_active_per_agent_task",
            "marius_id",
            "task_id",
            unique=True,
            sqlite_where=text("status IN ('queued','running')"),
            postgresql_where=text("status IN ('queued','running')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    marius_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    task_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    adapter_type: Mapped[str] = mapped_column(String(80), default="")
    wake_source: Mapped[str] = mapped_column(String(40), default="on_demand")
    trigger_causes: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    trigger_detail: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    external_run_id: Mapped[str | None] = mapped_column(String(200))
    session_id_before: Mapped[str | None] = mapped_column(Text)
    # See `Run.conversation_key`.
    conversation_key: Mapped[str | None] = mapped_column(String(120))
    session_id_after: Mapped[str | None] = mapped_column(Text)
    usage_json: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    next_action: Mapped[str | None] = mapped_column(Text)
    continuation_attempt: Mapped[int] = mapped_column(Integer, default=0)
    # Feature 002 / Constitution III: a runtime took this run. Deliberately says nothing
    # about *which* machine — that lives in `run_claims`, below the adapter contract.
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_output_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # Spec 006 (R2): the automation run this agent run is part of, when there is one.
    automation_run_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("automation_runs.id"), nullable=True, index=True
    )


class RunEventModel(Base):
    __tablename__ = "run_events"
    __table_args__ = (
        # Feature 002: reading a run's log filtered by event kind is a supported query, so
        # it gets an index. Declared here rather than only in the migration — `create_all`
        # builds from this metadata, and an index the metadata does not know about is
        # missing from every test database and proposed for deletion by autogenerate.
        Index("ix_run_events_run_id_type", "run_id", "type"),
        # Feature 002: a run's events are numbered on the machine that produced them and sent
        # up in batches, which is what lets that machine keep working without a round trip per
        # event. This index is what makes a re-sent batch harmless — the numbers it carries are
        # numbers already held, so nothing is written twice (FR-045). The message the agent was
        # given is written here first and takes the next free number, and the machine is told in
        # the work packet where to start — above it. A run handed out twice has two such
        # messages, which is why neither number is fixed.
        Index("uq_run_events_run_seq", "run_id", "seq", unique=True),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    # Feature 002 — the trace of what was left out, so the UI can say *why* rather than
    # showing a gap. `omission_reason` separates the two causes that look alike on screen
    # but are not: "truncated_by_policy" (over the size threshold) and "not_exposed_by_cli"
    # (the CLI never revealed the data). `redacted` means the daemon masked a secret before
    # sending — masking happens on the user's machine, never here.
    truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    original_byte_size: Mapped[int | None] = mapped_column(Integer)
    omission_reason: Mapped[str | None] = mapped_column(String(40))
    redacted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ArtifactModel(Base):
    __tablename__ = "artifacts"
    __table_args__ = (
        # Feature 002: publishing is retried freely — a push that dies mid-upload is
        # simply called again, possibly in a later run. Same task, same logical name,
        # same bytes is the *same* artifact. Same name with different bytes is a new
        # version, so the hash has to be part of the key.
        UniqueConstraint(
            "task_id", "logical_name", "content_hash", name="uq_artifact_task_name_hash"
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    marius_id: Mapped[UUID | None] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(40), default="file")
    uri: Mapped[str] = mapped_column(Text)
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    # The name the agent chose, and the hash the dedup key is built on.
    logical_name: Mapped[str] = mapped_column(String(300), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WakeupModel(Base):
    __tablename__ = "wakeup_requests"
    __table_args__ = (
        # The other half of FR-050: at most ONE wake still owed per (agent, task). This is
        # the invariant that used to live in a dictionary inside one process — which meant
        # it was not an invariant at all, just a habit that a restart or a second worker
        # forgot. Coalesced/done/failed rows stay out of the index so the audit trail of
        # every individual cause can still be written.
        Index(
            "uq_wakeup_pending_per_agent_task",
            "marius_id",
            "task_id",
            unique=True,
            sqlite_where=text("status IN ('queued','dispatched')"),
            postgresql_where=text("status IN ('queued','dispatched')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    marius_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    task_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    source: Mapped[str] = mapped_column(String(40), default="on_demand")
    # The causes as data — [{"code": ..., "params": {...}}] — so either reader can word
    # them itself (Constitution VII). `reason` keeps the English rendering.
    causes: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    reason: Mapped[str | None] = mapped_column(Text)
    prompt: Mapped[str | None] = mapped_column(Text)
    # See `WakeupRequest.fresh_prompt`.
    fresh_prompt: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SkillModel(Base):
    """An installable skill in a workspace's Skill Shop."""

    __tablename__ = "skills"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_skill_workspace_slug"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id"), index=True
    )
    slug: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(20), default="builtin")
    source_url: Mapped[str] = mapped_column(Text, default="")
    files: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserModel(Base):
    """Human users of Armarius (Patrons)."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("username", name="uq_users_username"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    username: Mapped[str] = mapped_column(String(80))
    full_name: Mapped[str] = mapped_column(String(200))
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="patron")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The four first steps (FR-100, FR-104). `onboarded_at` set means finished.
    onboarding_step: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TaskLogModel(Base):
    """Append-only history of one task (spec 001 §10). Never updated, never deleted.

    ``seq`` is per-task, so the unique constraint doubles as the allocator's guard: two
    concurrent appends for the same task cannot both claim the same number.
    """

    __tablename__ = "task_logs"
    __table_args__ = (UniqueConstraint("task_id", "seq", name="uq_task_log_task_seq"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("tasks.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    actor_kind: Mapped[str] = mapped_column(String(20), default="system")
    actor_marius_id: Mapped[UUID | None] = mapped_column(Uuid)
    actor_user_id: Mapped[str | None] = mapped_column(String(200))
    # Named *_value to stay clear of SQL's BEFORE/AFTER trigger keywords.
    before_value: Mapped[str | None] = mapped_column(Text)
    after_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    detail: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InboxItemModel(Base):
    """One decision waiting on one patron (spec 001 §11).

    The hot read is "everything still pending for me", so recipient+status carry a
    composite index; project-scoped reads add the project filter on top of it.
    """

    __tablename__ = "inbox_items"
    __table_args__ = (
        Index("ix_inbox_items_recipient_status", "recipient_user_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id"), index=True
    )
    # Retired by spec 005 (R4): who a letter is for lives in `inbox_recipients` now. Kept,
    # unwritten, for one release so an older server can still read during an upgrade.
    recipient_user_id: Mapped[str | None] = mapped_column(String(200), index=True, nullable=True)
    project_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    task_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    title: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str | None] = mapped_column(Text)
    reminder_tier: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    attempt_dossier: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Who closed it, from the session (spec 005 R4). Empty when the system closed it.
    answered_by_user_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    # Spec 006 (R12): a letter about an automation opens that automation, at that run.
    automation_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    automation_run_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)


class InboxRecipientModel(Base):
    """One person a letter is addressed to (spec 005 R4): one letter, many recipients."""

    __tablename__ = "inbox_recipients"

    item_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("inbox_items.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id"), primary_key=True, index=True
    )


class ProjectContextModel(Base):
    """One version of a project's five-part brief (spec 001 §2)."""

    __tablename__ = "project_contexts"
    __table_args__ = (
        UniqueConstraint("project_id", "version", name="uq_project_context_version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    objective: Mapped[str] = mapped_column(Text, default="")
    background: Mapped[str] = mapped_column(Text, default="")
    constraints: Mapped[str] = mapped_column(Text, default="")
    scope: Mapped[str] = mapped_column(Text, default="")
    principles: Mapped[str] = mapped_column(Text, default="")
    approval_status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_user_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanModel(Base):
    """One version of a project's plan (spec 001 §3)."""

    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("project_id", "version", name="uq_plan_version"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    summary: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[str] = mapped_column(Text, default="")
    milestones: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    patron_note: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_user_id: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PlanItemModel(Base):
    """A plan item — the thing a task points at to prove it is in scope (FR-027)."""

    __tablename__ = "plan_items"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("plans.id"), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    # `order` is reserved in SQL — the column carries the suffix, the entity does not.
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    depends_on: Mapped[list[str]] = mapped_column(JSON, default=list)
    definition_of_done: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrchestrationSweepModel(Base):
    """One pass of the orchestration cadence over one project (spec 001 FR-052 → FR-055).

    Append-only. The hot read is "this project's most recent sweeps, newest first" — for
    the board, for the quiet streak that sets the rhythm, and for counting wakes inside the
    last hour — so project+time carry a composite index.
    """

    __tablename__ = "orchestration_sweeps"
    __table_args__ = (
        Index("ix_sweep_project_time", "project_id", "swept_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("projects.id"), index=True)
    swept_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The snags as found, whole. A count alone would make the board unable to say *what*
    # the last look saw without redoing the look.
    snags: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    snag_count: Mapped[int] = mapped_column(Integer, default=0)
    woke_leader: Mapped[bool] = mapped_column(Boolean, default=False)
    skipped_reason: Mapped[str | None] = mapped_column(Text)
    next_interval_seconds: Mapped[int] = mapped_column(Integer, default=0)
    reported_marks: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)


class TaskPushReasonModel(Base):
    """The recovery ladder standing on one task (spec 001 §9, FR-059 → FR-061).

    One row per task, at most — the unique key says so rather than a comment hoping so.

    Deliberately *not* the drive's kind: that lives on `tasks.drive`, with its deadline
    beside it, so the stall sweep never has to leave the task table. What is here is the
    part the sweep does not read on every pass — which rung the task is on, how much of the
    Level-1 budget is spent on the current cause, and when the next attempt is due. Splitting
    it this way keeps the field that matters most (is the drive still live?) on the index the
    hot query already uses, and keeps seven rarely-read columns off the widest table in the
    schema.
    """

    __tablename__ = "task_push_reasons"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("tasks.id"), unique=True, index=True
    )
    # What the drive points at, when it points at something: the blocking tasks, the inbox
    # item, the run. Text rather than a foreign key because the six kinds reference four
    # different tables, and an FK to "one of four things" is a worse lie than a label.
    ref: Mapped[str | None] = mapped_column(Text)
    # 0 = nothing wrong · 1 = the system retries · 2 = the Leader decides · 3 = the patron.
    level: Mapped[int] = mapped_column(Integer, default=0, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    # Failed Level-2 handovers. Kept apart from `attempts` because that number is what
    # the patron's dossier reports as Level-1 tries; merging them would inflate a count
    # the patron reads as work already done.
    handover_attempts: Mapped[int] = mapped_column(Integer, default=0)
    # What the ladder is climbing about. The Level-1 budget is counted per cause (FR-060),
    # so a task that got unstuck and later broke differently starts from a full budget.
    cause: Mapped[str | None] = mapped_column(Text)
    # When the Leader was first actually *reached* about this cause. Distinct from
    # having been asked: the dossier the patron reads turns on exactly that difference.
    leader_reached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ── Spec 006: automations ────────────────────────────────────────────────────────────────


class AutomationModel(Base):
    """A small job of a workspace that runs on a schedule or a webhook, outside any project.

    Secrets are never stored in the clear (R7): the webhook token and the API key are derived
    from `automation_secret` and a nonce kept here, and only their sha256 is kept for lookup.
    """

    __tablename__ = "automations"
    __table_args__ = (
        CheckConstraint("kind IN ('basic', 'workflow')", name="ck_automations_kind"),
        CheckConstraint(
            "status IN ('active', 'paused', 'archived')", name="ck_automations_status"
        ),
        CheckConstraint(
            "visibility IN ('private', 'workspace')", name="ck_automations_visibility"
        ),
        CheckConstraint(
            "trigger_mode IN ('schedule', 'webhook')", name="ck_automations_trigger_mode"
        ),
        CheckConstraint(
            "trigger_mode <> 'schedule' OR cron IS NOT NULL", name="ck_automations_cron"
        ),
        CheckConstraint(
            "kind <> 'basic' OR (draft_graph IS NULL AND live_graph IS NULL "
            "AND api_enabled = false)",
            name="ck_automations_basic_shape",
        ),
        CheckConstraint(
            "kind <> 'workflow' OR prompt IS NULL", name="ck_automations_workflow_shape"
        ),
        Index("ix_automations_due", "status", "trigger_mode", "next_run_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("workspaces.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(120))
    created_by_user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    status_reason_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    visibility: Mapped[str] = mapped_column(String(16), default="private")
    trigger_mode: Mapped[str] = mapped_column(String(16))
    cron: Mapped[str | None] = mapped_column(String(120), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Ho_Chi_Minh")
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_graph: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    live_graph: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    graph_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    webhook_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True)
    webhook_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    signing_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_filters: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    config_warnings: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    api_enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    api_nonce: Mapped[str | None] = mapped_column(String(64), nullable=True)
    api_key_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AutomationRunModel(Base):
    """One time an automation ran, or was skipped, or was cancelled (FR-070)."""

    __tablename__ = "automation_runs"
    __table_args__ = (
        CheckConstraint(
            "source IN ('schedule', 'webhook', 'manual', 'replay', 'api')",
            name="ck_automation_runs_source",
        ),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed', 'skipped', 'cancelled')",
            name="ck_automation_runs_status",
        ),
        Index("ix_automation_runs_automation_created", "automation_id", "created_at"),
        # What `advance` reads on every turn (R5): the runs of an automation still open.
        Index(
            "ix_automation_runs_open",
            "automation_id",
            sqlite_where=text("status IN ('queued','running')"),
            postgresql_where=text("status IN ('queued','running')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    automation_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("automations.id"))
    workspace_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    source: Mapped[str] = mapped_column(String(16))
    started_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id"), nullable=True
    )
    delivery_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("automation_deliveries.id"), nullable=True
    )
    trigger_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    input_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_payload: Mapped[object | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    graph_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reason_params: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    output_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    missed_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AutomationBlockResultModel(Base):
    """What one Workflow block did in one run, once per loop iteration (FR-071)."""

    __tablename__ = "automation_block_results"
    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'not_reached')",
            name="ck_automation_block_results_status",
        ),
    )

    automation_run_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("automation_runs.id"), primary_key=True
    )
    block_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    iteration: Mapped[int] = mapped_column(Integer, primary_key=True, default=0)
    status: Mapped[str] = mapped_column(String(16))
    input: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    output: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"), nullable=True)
    reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reason_params: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AutomationDeliveryModel(Base):
    """One request an outside system sent to an automation's webhook (FR-056)."""

    __tablename__ = "automation_deliveries"
    __table_args__ = (
        CheckConstraint(
            "signature IN ('none', 'valid', 'invalid')", name="ck_automation_deliveries_sig"
        ),
        CheckConstraint(
            "response_status IN ('accepted', 'skipped', 'ignored', 'duplicate', "
            "'rejected', 'invalid')",
            name="ck_automation_deliveries_response",
        ),
        Index("ix_automation_deliveries_received", "automation_id", "received_at"),
        # Partial so that a replay, which always leaves the key empty, never trips it (R10).
        Index(
            "uq_automation_deliveries_idempotency",
            "automation_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    automation_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("automations.id"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    event: Mapped[str] = mapped_column(String(200), default="webhook.received")
    action: Mapped[str | None] = mapped_column(String(200), nullable=True)
    signature: Mapped[str] = mapped_column(String(16), default="none")
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    response_status: Mapped[str] = mapped_column(String(16))
    http_status: Mapped[int] = mapped_column(Integer)
    reason_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    reason_params: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    automation_run_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    duplicate_of: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    replay_of: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    payload: Mapped[object | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    headers: Mapped[dict] = mapped_column(JSON, default=dict)


class AutomationRunFileModel(Base):
    """A file the agent of a Basic automation handed in during a run (FR-015, R6)."""

    __tablename__ = "automation_run_files"
    __table_args__ = (
        UniqueConstraint(
            "automation_run_id",
            "name",
            "content_hash",
            name="uq_automation_run_files_run_name_hash",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    automation_run_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("automation_runs.id"), index=True
    )
    workspace_id: Mapped[UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(200))
    content_hash: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    storage_key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

# Feature 002: the daemon runtime's tables share this metadata, so `create_all` and
# Alembic autogenerate both see them. Bottom import — `daemon.models` needs `Base` above.
from armarius.infrastructure.daemon import models as daemon_models  # noqa: E402,F401

# Feature 002: nothing written down about a run may carry one of this system's own
# credentials, by any road (FR-048c). Wired from here rather than from any of the writers:
# this is where all three tables are known at once, and a rule attached to the table is one
# a new writer cannot be unaware of. The guard module takes the models as arguments so that
# it does not have to import this one back.
from armarius.infrastructure.database.no_credentials import (  # noqa: E402
    refuse_credentials_in,
)

refuse_credentials_in(RunEventModel, "payload")
refuse_credentials_in(daemon_models.RunEventBlobModel, "content")
# The copy of the message that went out, filled in on the road that writes no `run_events`
# row for it at all — the same text, under a different column name.
refuse_credentials_in(WakeupModel, "prompt")
# Its twin for a turn that cannot carry its conversation on — the same text with the recent
# turns written back in, and so the same rule.
refuse_credentials_in(WakeupModel, "fresh_prompt")
