"""AutoApproval — the project's "stop asking us" switch (spec 001 FR-036 → FR-039).

One per project (spec 005 R5). Once a letter goes to a group — the patron, the agent's
owner, the owners — a switch per person would mean one recipient silently signing for the
others. So the switch belongs to the project, and only its patron flips it; `user_id`
records who flipped it last, which is the part a per-person key used to keep.

Three things the switch must not do:

  - start on (FR-038): silently signing for a patron who never asked is the failure the
    two-signature rule exists to prevent;
  - be reachable by the Leader (FR-038): an agent that can waive its own second signature
    has reduced two signatures to one;
  - reach the three project-level decisions (FR-037) — approving the plan, approving a
    major change, moving the project between phases. Those always need a real hand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4


@dataclass
class AutoApproval:
    id: UUID = field(default_factory=uuid4)
    project_id: UUID | None = None
    # Who flipped it last — the project's patron at the time.
    user_id: str = ""
    enabled: bool = False
    updated_at: datetime | None = None
    created_at: datetime | None = None
