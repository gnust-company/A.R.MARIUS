"""AgentConversation — the patron talking to one of their agents directly (FR-007p).

Not about a project and not about a task. The project chat (``ProjectLeaderConversation``) is
the Leader answering for a project; this is the patron and one agent, the way a person
messages a colleague before there is any work to hand them. At most one per agent.

Every turn is a run like any other, so it shows in the agent's activity and is taken where
the agent works — and it carries the agent's own session on from the last turn, the way a
task's runs do, under this conversation's `key` (FR-040c). The transcript is the durable
history, shown to the patron and written back into a turn whose session is gone; the live typing
streams on the ``agent-chat:{marius_id}`` channel; ``state`` does the turn-taking. Whether the
agent can be reached at all is read live off its liveness and never stored here — the same rule
the project chat follows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from armarius.domain.entities.leader_chat import ChatState
from armarius.shared.errors import CodedError


class AgentChatError(CodedError):
    """Raised on an illegal direct-chat operation (agent unreachable, or still replying)."""


@dataclass
class AgentConversation:
    id: UUID = field(default_factory=uuid4)
    marius_id: UUID | None = None
    transcript: list[dict] = field(default_factory=list)  # [{role: patron|agent, text, ts}]
    state: ChatState = ChatState.IDLE
    # The run taking the current turn. A turn taken somewhere else ends somewhere else, and
    # the run is the only thing tying that ending back to this conversation — see
    # ``ProjectLeaderConversation.driving_run_id``, which is the same idea for the same reason.
    driving_run_id: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def key(self) -> str:
        """The name the conversation's session is kept under where the agent works (FR-040c).

        One per agent, so the conversation alone names it: the agent cannot change under it.
        """
        return f"agent-chat-{self.id}"

    def append(
        self,
        role: str,
        text: str,
        ts: datetime,
        *,
        author_user_id: str | None = None,
        author_name: str | None = None,
        author_label: str | None = None,
    ) -> None:
        """One turn. A person's turn says who said it (spec 005 FR-040, FR-050): several
        people share one conversation, and the agent and the screen both need to know which
        of them is talking. `author_label` is the English role phrase the agent reads."""
        entry: dict = {"role": role, "text": text, "ts": ts.isoformat()}
        if author_user_id:
            entry["author_user_id"] = author_user_id
            entry["author_name"] = author_name or ""
            if author_label:
                entry["author_label"] = author_label
        self.transcript = [
            *self.transcript,
            entry,
        ]
