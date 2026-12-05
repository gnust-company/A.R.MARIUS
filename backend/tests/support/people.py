"""The four people of spec 005's checks (quickstart, T001).

- **A**: owner of the workspace under test;
- **K**: coordinator;
- **B**: member, with a machine of their own;
- **C**: in no workspace but their own — the outsider.

Their addresses and passwords live here and nowhere else, so the backend tests and the
Playwright runs on the real stack read the same accounts. They are test values for a local
instance, not anybody's credentials.

Everyone starts as a stranger to everyone else: registering gives each a *Personal*
workspace of their own and nothing more. `join` puts someone into A's workspace with a role,
straight into the member table, for checks that are about what a role may do rather than
about how one gets in (that path has its own tests).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from httpx import AsyncClient

from armarius.domain.entities.membership import Membership, WorkspaceRole
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.shared.clock import utcnow


@dataclass(frozen=True)
class Person:
    key: str
    full_name: str
    email: str
    password: str


A = Person("A", "An Chủ", "an.owner@armarius.dev", "owner-pass-1234")
K = Person("K", "Khoa Quản", "khoa.coordinator@armarius.dev", "coordinator-pass-1234")
B = Person("B", "Bình Viên", "binh.member@armarius.dev", "member-pass-1234")
C = Person("C", "Chi Ngoài", "chi.outsider@armarius.dev", "outsider-pass-1234")

EVERYONE = (A, K, B, C)


@dataclass(frozen=True)
class Session:
    """One person signed in: who they are, their headers, and their own Personal workspace."""

    person: Person
    user_id: UUID
    headers: dict[str, str]
    personal_workspace_id: UUID


async def sign_up(client: AsyncClient, person: Person) -> Session:
    r = await client.post(
        "/auth/register",
        json={"email": person.email, "full_name": person.full_name, "password": person.password},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    headers = {"Authorization": f"Bearer {body['tokens']['access_token']}"}
    workspaces = await client.get("/v1/workspaces", headers=headers)
    assert workspaces.status_code == 200, workspaces.text
    return Session(
        person=person,
        user_id=UUID(body["user"]["id"]),
        headers=headers,
        personal_workspace_id=UUID(workspaces.json()[0]["id"]),
    )


async def everyone(client: AsyncClient) -> dict[str, Session]:
    """All four signed up, keyed by letter."""
    return {p.key: await sign_up(client, p) for p in EVERYONE}


async def join(workspace_id: UUID, session: Session, role: WorkspaceRole) -> None:
    async with SqlAlchemyUnitOfWork() as uow:
        await uow.memberships.add(
            Membership(
                workspace_id=workspace_id,
                user_id=session.user_id,
                role=role,
                joined_at=utcnow(),
            )
        )
        await uow.commit()


async def team(client: AsyncClient) -> dict[str, Session]:
    """A owns a workspace with K as coordinator and B as member; C stays outside."""
    people = await everyone(client)
    ws = people["A"].personal_workspace_id
    await join(ws, people["K"], WorkspaceRole.COORDINATOR)
    await join(ws, people["B"], WorkspaceRole.MEMBER)
    return people


async def a_member(
    uow_factory, workspace_id: UUID, role: WorkspaceRole = WorkspaceRole.OWNER
) -> str:  # noqa: ANN001
    """A real person in `workspace_id`, for service-level tests that need a caller who is
    somebody (spec 005: rights are read off the members of a workspace)."""
    from uuid import uuid4

    from armarius.domain.entities.user import User

    tag = uuid4().hex[:8]
    person = User.create(
        email=f"member-{tag}@armarius.dev",
        username=f"member{tag}",
        full_name="Thành viên",
        password="x",
    )
    async with uow_factory() as uow:
        await uow.users.add(person)
        await uow.memberships.add(
            Membership(workspace_id=workspace_id, user_id=person.id, role=role, joined_at=utcnow())
        )
        await uow.commit()
    return str(person.id)
