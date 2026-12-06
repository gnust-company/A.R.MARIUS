"""Agent tạm ngừng coi như ngoại tuyến (đặc tả 005 FR-016, R9; T050).

Agent vẫn còn chỗ làm trên một máy đang sống, chỉ là chủ của nó đã rời. Thì:

- đầu việc nó giữ đi đúng đường như agent ngoại tuyến (bị chặn, chờ thang leo);
- tín hiệu từ nó không kéo nó trực tuyến lại;
- lượt chạy đang chạy bị dừng có lý do, và nhịp tim kế tiếp của máy được bảo dừng lượt ấy;
- cổng nhận việc không giao lượt mới của nó cho máy.
"""

from __future__ import annotations

from uuid import UUID

from httpx import ASGITransport, AsyncClient

from armarius.domain.entities.marius import Liveness
from armarius.domain.entities.run import RunStatus
from armarius.domain.entities.task import TaskStatus
from armarius.infrastructure.daemon.claim import DaemonClaimService
from armarius.infrastructure.daemon.enrollment import MachineIdentity
from armarius.infrastructure.database.engine import get_sessionmaker
from armarius.infrastructure.database.models import RunModel
from armarius.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork
from armarius.main import app
from armarius.shared.clock import utcnow
from tests.support.machines import auth, link_machine_to
from tests.support.people import team
from tests.support.runs import open_run
from tests.support.work import a_project, a_task, shelve


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _suspended_agent_with_work(c: AsyncClient):  # noqa: ANN202
    p = await team(c)
    ws = str(p["A"].personal_workspace_id)
    machine = await link_machine_to(c, p["A"].headers, ws, hostname="may-an")
    made = await c.post(
        f"/v1/workspaces/{ws}/mariuses",
        headers=p["A"].headers,
        json={"name": "Treo", "instructions": "", "workplace_id": machine.workplace_id},
    )
    assert made.status_code == 201, made.text
    agent = made.json()["id"]
    project = await a_project(ws)
    task = await a_task(project, assigned_to=agent)
    async with SqlAlchemyUnitOfWork() as uow:
        t = await uow.tasks.get(task)
        assert t is not None
        t.status = TaskStatus.IN_PROGRESS
        await uow.tasks.update(t)
        m = await uow.mariuses.get(UUID(agent))
        assert m is not None
        m.liveness = Liveness.ONLINE
        await uow.mariuses.update(m)
        await uow.commit()
    run = await open_run(marius_id=agent, task_id=task, project_id=project)

    # Its owner left: what DepartureService does to an agent.
    container = app.state.container
    async with SqlAlchemyUnitOfWork() as uow:
        m = await uow.mariuses.get(UUID(agent))
        assert m is not None
        m.suspended_at = utcnow()
        await uow.mariuses.update(m)
        await uow.commit()
    await container.wake_engine.stop_runs_of(UUID(agent), cause="owner_left_workspace")
    await container.liveness.suspend([UUID(agent)])
    return p, ws, machine, agent, project, task, run


async def test_its_task_goes_the_offline_way_and_a_signal_does_not_revive_it():
    async with _client() as c:
        _, _, _, agent, _, task, _ = await _suspended_agent_with_work(c)
        await app.state.container.liveness.record_signal(UUID(agent))
    async with SqlAlchemyUnitOfWork() as uow:
        t = await uow.tasks.get(task)
        m = await uow.mariuses.get(UUID(agent))
    assert t is not None and t.status is TaskStatus.BLOCKED
    assert m is not None and m.liveness is Liveness.OFFLINE


async def test_its_running_run_is_stopped_and_the_machine_is_told():
    async with _client() as c:
        _, _, machine, _, _, _, run = await _suspended_agent_with_work(c)
        beat = await c.post(
            "/daemon/heartbeat",
            headers=auth(machine.token),
            json={"free_slots": 1, "running": [str(run.run_id)]},
        )
    assert beat.status_code == 200, beat.text
    assert beat.json()["cancel"] == [str(run.run_id)]
    async with get_sessionmaker()() as session:
        stopped = await session.get(RunModel, run.run_id)
    assert stopped is not None and stopped.status == RunStatus.FAILED.value
    assert stopped.error == "owner_left_workspace"


async def test_it_is_not_handed_new_work():
    async with _client() as c:
        p, ws, machine, agent, _, task, _ = await _suspended_agent_with_work(c)
    queued = await shelve(marius_id=agent, task_id=task)
    granted = await DaemonClaimService().claim(
        MachineIdentity(
            machine_id=machine.machine_id,
            owner_user_id=p["A"].user_id,
            workspace_ids=frozenset({UUID(ws)}),
            token_expires_at=None,
        ),
        workplace_ids=[UUID(machine.workplace_id)],
        free_slots=1,
    )
    assert queued not in [g.run_id for g in granted]
