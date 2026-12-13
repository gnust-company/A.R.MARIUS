"""Marius (agent) entity — a named, skilled, autonomous worker seated in a project.

Owns one small state machine, pure here (the application layer adds I/O): liveness
(LLD §10) — recency+probe model: ONLINE→CHECKING→OFFLINE with backoff. The transition
logic lives in `domain.services.liveness_fsm`; this entity just holds the bookkeeping
fields it reads/writes.

**An agent holds no credential of its own** (FR-014a). It used to: a token minted when the
agent was created, good for the agent's whole life, which answered *which agent* and never
*which run*. The system has exactly two tokens now — the machine's and the run's — and the
second is minted when a machine takes a run and dies when that run closes. There is
therefore nothing here to admit an agent through a door, and no invite lifecycle either:
the invite was the moment that token was minted, so with the token gone the states it
moved between describe nothing (FR-014a, FR-014g).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from armarius.shared.errors import Conflict


class Liveness(StrEnum):
    """Observable liveness state of a Marius, owned by Armarius (not the runtime)."""

    OFFLINE = "offline"
    ONLINE = "online"  # online now (recent signal); also the "free between turns" state — after a
                       # run finalises the agent returns here (last_seen_at just bumped = a signal).
    CHECKING = "checking"  # probing after T1 of silence
    WORKING = "working"
    HUNG = "hung"


class AgentAccess(StrEnum):
    """Who may *run* an agent (spec 005 FR-021): give it work, seat it, mention it, chat to it.

    A role in the workspace opens nothing here, an owner's included (FR-022): an owner may see
    and edit every agent, but runs only the ones that are open to them.
    """

    PRIVATE = "private"  # its owner only — what a new agent starts as
    WORKSPACE = "workspace"  # every member of the workspace
    SELECTED = "selected"  # the people it was granted to


def may_run(
    agent: Marius, user_id: str | None, *, is_member: bool, granted: frozenset[str] | set[str]
) -> bool:
    """The R6 rule, with every fact it needs handed in.

    The owner, or a member when it is open to the workspace, or someone it was granted to when
    it is open to a few. A suspended agent runs for nobody — its owner has left, and until an
    owner takes it over there is nobody to answer for what it does (FR-016).
    A virtual agent runs for nobody either: it takes work from its automation only (spec 006,
    R1), never from a person.
    """
    if user_id is None or agent.suspended_at is not None or agent.automation_id is not None:
        return False
    if agent.owner_user_id is not None and _same_person(agent.owner_user_id, user_id):
        return is_member
    if agent.access is AgentAccess.WORKSPACE:
        return is_member
    if agent.access is AgentAccess.SELECTED:
        return is_member and any(_same_person(g, user_id) for g in granted)
    return False


def _same_person(a: str, b: str) -> bool:
    try:
        return UUID(str(a)) == UUID(str(b))
    except ValueError:
        return str(a) == str(b)


class NameTaken(Conflict):
    """Another agent in this workspace already answers to that name (FR-007h).

    Lives here rather than beside the use case because two layers have to raise the very
    same refusal: the use case, which looks before it writes so the common case reads well,
    and the mapper, which is where the database — the only thing that actually decides —
    says no. A refusal split across two classes is a refusal the caller has to handle twice.
    """


@dataclass
class Marius:
    """An agent identity bound to a runtime adapter.

    `adapter_config` carries whatever connection details that runtime needs, captured
    from the operator when the agent was created. What the agent calls back with is not
    here and never will be: it is the token of the run it is taking, handed to the process
    that runs it (FR-014c, FR-014g).
    """

    id: UUID = field(default_factory=uuid4)
    workspace_id: UUID | None = None
    name: str = ""
    # Unique within the workspace (FR-007h). Two agents answering to the same name in the
    # same place leaves nobody — patron or Leader — able to say which one they meant.
    role: str = ""
    # What this agent is told to be, sent to it on every single run (FR-007i). It is the
    # whole of how an agent behaves: there is no per-project role adding to it or
    # overriding it (Constitution V).
    instructions: str = ""
    # The half of the prompt the product writes and a person may not. Empty for every agent a
    # person made: they wrote the whole of their own instructions, and there is no second author.
    #
    # It exists for the one agent nobody made — the workspace host, which the product creates and
    # gives a job to (FR-115). That job has to keep working, and it has to be in English because
    # it is text a machine reads (Constitution VII); the owner still has things to say to their own
    # host. Both halves at once is the only shape where neither overwrites the other: this one is
    # read-only at every door, `instructions` stays entirely theirs, and the prompt carries both.
    system_instructions: str = ""
    # What the humans call this agent among themselves (FR-007j). It never reaches the
    # agent — a line meant for the team would otherwise quietly become an instruction.
    description: str = ""
    skills: list[str] = field(default_factory=list)
    # IDs of Skill Shop skills linked to this Marius (drives per-skill install steps
    # in the invitation prompt). Stored as strings to stay ORM/transport-friendly.
    skill_ids: list[str] = field(default_factory=list)
    # No default: which runtime an agent runs on is a decision the caller must make,
    # never one this entity quietly makes for it (FR-040a).
    adapter_type: str = ""
    adapter_config: dict = field(default_factory=dict)
    # What the person picked for this agent out of what the **place it works at** offers
    # (FR-007k): `{"model": "opus", "thinking_level": "high"}`.
    #
    # Named for the placement, not for the thing on the far side of it. This layer is not
    # allowed to know that where an agent works is a CLI on a machine (Điều III), so it is not
    # allowed to call these settings a *runtime's* either — `test_constitution_guards` catches
    # the word, and it was right to: the first draft of this field called them exactly that.
    #
    # **One place, not a column per setting.** Which settings exist is the tool's answer, not
    # ours — Claude Code takes a model and an effort level, Codex adds a service tier — so two
    # named columns would give the third nowhere to go and buy a second migration the day it
    # is asked for. An absent key is not the same as an empty one and both are legal: absent
    # means the person never chose, and the tool's own default applies (FR-007k).
    placement_options: dict = field(default_factory=dict)
    # The person who made it, and the only one who decides who else may run it (FR-020).
    owner_user_id: str | None = None
    access: AgentAccess = AgentAccess.PRIVATE
    # When its owner left the workspace (FR-016); nobody runs it until an owner takes it over.
    suspended_at: datetime | None = None
    # Spec 006 (R1): the automation this is the virtual agent of. Set means it belongs to that
    # automation alone: it is never listed, seated, mentioned, chatted to or given work by
    # anything but its automation.
    automation_id: UUID | None = None
    # The Workflow block it is the brain of; empty for a Basic automation's one agent.
    automation_block_key: str | None = None
    # Liveness bookkeeping (LLD §10) — driven by LivenessEngine via liveness_fsm.
    liveness: Liveness = Liveness.OFFLINE
    last_seen_at: datetime | None = None
    probe_attempts: int = 0  # within a CHECKING cycle (≤ max_probe_attempts)
    backoff_step: int = 0  # count of failed OFFLINE cycles; interval = R·factor**step
    next_probe_at: datetime | None = None
    offline_since: datetime | None = None
    turn_started_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def is_virtual(self) -> bool:
        """The agent of an automation rather than a member of any team (spec 006, R1)."""
        return self.automation_id is not None

    def has_skills(self, required: list[str]) -> bool:
        """True when this Marius covers every required skill."""
        owned = {s.lower() for s in self.skills}
        return all(req.lower() in owned for req in required)

