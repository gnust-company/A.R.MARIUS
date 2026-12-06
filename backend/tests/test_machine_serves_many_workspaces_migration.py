"""Migration `b6e1d3f8a4c2`: a machine belongs to a person, serving many workspaces (T004).

data-model.md §1: `machine_workspaces` replaces `machines.workspace_id`; every existing machine
keeps serving exactly the one workspace it served before — the migration does **not** open an
old machine to its owner's other workspaces, because the person linked it to one on purpose.

Runs on SQLite here; on a real Postgres too when `ARMARIUS_TEST_POSTGRES_URL` is set.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BEFORE = "d4f6a8c0e2b5"
THIS = "b6e1d3f8a4c2"
PG_BASE = os.getenv("ARMARIUS_TEST_POSTGRES_URL", "").rstrip("/")

ALICE = uuid.uuid4()
WS_ONE, WS_TWO = uuid.uuid4(), uuid.uuid4()
OLD_BOX, OTHER_BOX = uuid.uuid4(), uuid.uuid4()
WORKPLACE = uuid.uuid4()
# Linked by someone who owned no workspace: it serves nobody, yet its link code points at it.
ORPHAN, ORPHAN_CODE, ORPHAN_PLACE = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _alembic(url: str, verb: str, target: str) -> None:
    run = subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", verb, target],
        cwd=BACKEND_ROOT,
        env=os.environ | {"DATABASE_URL": url},
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert run.returncode == 0, run.stderr or run.stdout


def _uid(value: uuid.UUID, dialect: str) -> str:
    # SQLite stores `Uuid` as 32-char hex; Postgres takes the canonical form.
    return value.hex if dialect == "sqlite" else str(value)


def _seed(sync_url: str) -> None:
    engine = create_engine(sync_url)
    dialect = engine.dialect.name
    u = lambda v: _uid(v, dialect)  # noqa: E731
    try:
        with engine.begin() as cx:
            cx.execute(
                text(
                    "INSERT INTO users (id, email, username, full_name, hashed_password, "
                    "role, is_active, is_verified) VALUES "
                    "(:i, 'alice@armarius.dev', 'alice', 'Alice', 'x', 'patron', true, false)"
                ),
                {"i": u(ALICE)},
            )
            for ws, slug in ((WS_ONE, "one"), (WS_TWO, "two")):
                cx.execute(
                    text(
                        "INSERT INTO workspaces (id, name, slug, owner_user_id, created_at) "
                        "VALUES (:i, :s, :s, :o, '2026-11-01 08:00:00')"
                    ),
                    {"i": u(ws), "s": slug, "o": str(ALICE)},
                )
                cx.execute(
                    text(
                        "INSERT INTO workspace_members (workspace_id, user_id, role, joined_at) "
                        "VALUES (:w, :u, 'owner', '2026-11-01 08:00:00')"
                    ),
                    {"w": u(ws), "u": u(ALICE)},
                )
            for box, ws in ((OLD_BOX, WS_ONE), (OTHER_BOX, WS_TWO)):
                cx.execute(
                    text(
                        "INSERT INTO machines (id, workspace_id, owner_user_id, display_name, "
                        "token_hash, daemon_version, platform, symlink_capable, max_concurrent, "
                        "created_at) VALUES (:i, :w, :o, 'box', :t, '', '', false, 1, "
                        "'2026-11-01 08:00:00')"
                    ),
                    {"i": u(box), "w": u(ws), "o": u(ALICE), "t": uuid.uuid4().hex},
                )
            cx.execute(
                text(
                    "INSERT INTO workplaces (id, workspace_id, machine_id, cli_kind, "
                    "cli_version, protocol_family, capabilities, ready) VALUES "
                    "(:i, :w, :m, 'claude_code', '', '', '{}', true)"
                ),
                {"i": u(WORKPLACE), "w": u(WS_ONE), "m": u(OLD_BOX)},
            )
    finally:
        engine.dispose()


def _rows(sync_url: str, sql: str) -> list[tuple]:
    engine = create_engine(sync_url)
    try:
        with engine.connect() as cx:
            return [tuple(r) for r in cx.execute(text(sql))]
    finally:
        engine.dispose()


def _check_round_trip(async_url: str, sync_url: str) -> None:
    dialect = create_engine(sync_url).dialect.name
    u = lambda v: _uid(v, dialect)  # noqa: E731

    _alembic(async_url, "upgrade", BEFORE)
    _seed(sync_url)
    _alembic(async_url, "upgrade", THIS)

    engine = create_engine(sync_url)
    try:
        insp = inspect(engine)
        assert "workspace_id" not in {c["name"] for c in insp.get_columns("machines")}
        assert "linked_by" in {c["name"] for c in insp.get_columns("machines")}
        uniques = {c["name"] for c in insp.get_unique_constraints("workplaces")}
        assert "uq_workplace_machine_ws_cli" in uniques, uniques
        assert "uq_workplace_machine_cli" not in uniques, uniques
    finally:
        engine.dispose()

    # Each old machine serves exactly the one workspace it served — no fan-out to the
    # owner's other workspace, even though Alice owns both.
    served = {
        (str(r[0]).replace("-", ""), str(r[1]).replace("-", ""))
        for r in _rows(sync_url, "SELECT machine_id, workspace_id FROM machine_workspaces")
    }
    assert served == {(OLD_BOX.hex, WS_ONE.hex), (OTHER_BOX.hex, WS_TWO.hex)}
    assert {r[0] for r in _rows(sync_url, "SELECT linked_by FROM machines")} == {"manual"}

    # The new constraint lets the same machine hold the same CLI in a second workspace.
    engine = create_engine(sync_url)
    try:
        with engine.begin() as cx:
            cx.execute(
                text(
                    "INSERT INTO workplaces (id, workspace_id, machine_id, cli_kind, "
                    "cli_version, protocol_family, capabilities, ready) VALUES "
                    "(:i, :w, :m, 'claude_code', '', '', '{}', false)"
                ),
                {"i": u(uuid.uuid4()), "w": u(WS_TWO), "m": u(OLD_BOX)},
            )
            cx.execute(
                text(
                    "INSERT INTO machine_workspaces (machine_id, workspace_id, created_at) "
                    "VALUES (:m, :w, '2026-12-06 08:00:00')"
                ),
                {"m": u(OLD_BOX), "w": u(WS_TWO)},
            )
            # A machine serving no workspace — what approving a link code yields when the
            # approver owns none. Its consumed link code still points at it, and a workplace
            # left behind in a workspace it no longer serves must not stop the way down.
            cx.execute(
                text(
                    "INSERT INTO machines (id, owner_user_id, display_name, token_hash, "
                    "daemon_version, platform, symlink_capable, max_concurrent, created_at, "
                    "linked_by) VALUES (:i, :o, 'orphan', :t, '', '', false, 1, "
                    "'2026-12-06 08:00:00', 'manual')"
                ),
                {"i": u(ORPHAN), "o": u(ALICE), "t": uuid.uuid4().hex},
            )
            cx.execute(
                text(
                    "INSERT INTO daemon_link_codes (id, code, approved_by_user_id, machine_id, "
                    "reported_platform, reported_daemon_version, reported_hostname, "
                    "consumed_at, created_at) VALUES (:i, 'ORPH-AN01', :a, :m, '', '', '', "
                    "'2026-12-06 08:00:00', '2026-12-06 08:00:00')"
                ),
                {"i": u(ORPHAN_CODE), "a": u(ALICE), "m": u(ORPHAN)},
            )
            cx.execute(
                text(
                    "INSERT INTO workplaces (id, workspace_id, machine_id, cli_kind, "
                    "cli_version, protocol_family, capabilities, ready) VALUES "
                    "(:i, :w, :m, 'claude_code', '', '', '{}', false)"
                ),
                {"i": u(ORPHAN_PLACE), "w": u(WS_ONE), "m": u(ORPHAN)},
            )
    finally:
        engine.dispose()

    # Down: the column comes back filled from each machine's oldest serving row; a machine
    # serving nobody goes, together with what pointed at it.
    _alembic(async_url, "downgrade", BEFORE)
    back = {
        str(r[0]).replace("-", ""): str(r[1]).replace("-", "")
        for r in _rows(sync_url, "SELECT id, workspace_id FROM machines")
    }
    assert back == {OLD_BOX.hex: WS_ONE.hex, OTHER_BOX.hex: WS_TWO.hex}
    assert _rows(sync_url, "SELECT id FROM daemon_link_codes WHERE code = 'ORPH-AN01'") == []
    places = {str(r[0]).replace("-", "") for r in _rows(sync_url, "SELECT id FROM workplaces")}
    assert places == {WORKPLACE.hex}, places
    engine = create_engine(sync_url)
    try:
        assert "machine_workspaces" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_old_machines_keep_their_one_workspace_and_the_chain_round_trips(tmp_path: Path):
    # Rows a second workspace added on the way up would break the old unique constraint on
    # the way down; downgrade drops the workplaces of a machine outside its kept workspace.
    db = tmp_path / "machines.db"
    _check_round_trip(f"sqlite+aiosqlite:///{db}", f"sqlite:///{db}")
    _alembic(f"sqlite+aiosqlite:///{db}", "upgrade", THIS)


@pytest.mark.skipif(not PG_BASE, reason="đặt ARMARIUS_TEST_POSTGRES_URL để chạy bài này")
def test_the_same_on_postgres():
    name = f"mig_machines_{uuid.uuid4().hex[:10]}"
    admin = create_engine(PG_BASE + "/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        _check_round_trip(f"{PG_BASE}/{name}", f"{PG_BASE}/{name}")
    finally:
        with admin.connect() as conn:
            conn.execute(
                text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :n"),
                {"n": name},
            )
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        admin.dispose()
