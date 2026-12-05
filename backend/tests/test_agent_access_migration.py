"""Bản di trú `d4f6a8c0e2b5` chạy trên dữ liệu có sẵn (đặc tả 005 FR-020, FR-021, FR-060).

Agent có từ trước phải chạy tiếp được cho mọi người đang dùng nó: mức *cả workspace*, và chủ là
owner của workspace khi nó chưa có chủ hay chủ không còn trong workspace.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BEFORE = "c8e2f4a6b1d3"
THIS = "d4f6a8c0e2b5"

ALICE, BOB = uuid.uuid4(), uuid.uuid4()
WS = uuid.uuid4()
BY_BOB, BY_NOBODY, BY_STRANGER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def _alembic(db_file: Path, verb: str, target: str) -> None:
    run = subprocess.run(  # noqa: S603 - fixed argv, test-only
        [sys.executable, "-m", "alembic", verb, target],
        cwd=BACKEND_ROOT,
        env=os.environ | {"DATABASE_URL": f"sqlite+aiosqlite:///{db_file}"},
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert run.returncode == 0, run.stderr or run.stdout


def _seed(db_file: Path) -> None:
    engine = create_engine(f"sqlite:///{db_file}")
    try:
        with engine.begin() as cx:
            for user_id, email in ((ALICE, "alice@armarius.dev"), (BOB, "bob@armarius.dev")):
                cx.execute(
                    text(
                        "INSERT INTO users (id, email, username, full_name, hashed_password, "
                        "role, is_active, is_verified) VALUES (:i, :e, :u, :n, 'x', 'patron', 1, 0)"
                    ),
                    {"i": user_id.hex, "e": email, "u": email.split("@")[0], "n": email},
                )
            cx.execute(
                text(
                    "INSERT INTO workspaces (id, name, slug, owner_user_id, created_at) "
                    "VALUES (:i, 'WS', 'ws', :o, '2026-11-01 08:00:00')"
                ),
                {"i": WS.hex, "o": str(ALICE)},
            )
            for user_id, role in ((ALICE, "owner"), (BOB, "member")):
                cx.execute(
                    text(
                        "INSERT INTO workspace_members (workspace_id, user_id, role, joined_at) "
                        "VALUES (:w, :u, :r, '2026-11-01 08:00:00')"
                    ),
                    {"w": WS.hex, "u": user_id.hex, "r": role},
                )
            for agent_id, owner, name in (
                (BY_BOB, str(BOB), "Bob1"),
                (BY_NOBODY, None, "Ai"),
                (BY_STRANGER, str(uuid.uuid4()), "La"),
            ):
                cx.execute(
                    text(
                        "INSERT INTO mariuses (id, workspace_id, name, role, instructions, "
                        "description, skills, adapter_type, adapter_config, skill_ids, "
                        "owner_user_id, liveness, probe_attempts, backoff_step) VALUES "
                        "(:i, :w, :n, '', '', '', '[]', '', '{}', '[]', :o, 'offline', 0, 0)"
                    ),
                    {"i": agent_id.hex, "w": WS.hex, "n": name, "o": owner},
                )
    finally:
        engine.dispose()


def _read(db_file: Path, sql: str) -> list[tuple]:
    engine = create_engine(f"sqlite:///{db_file}")
    try:
        with engine.connect() as cx:
            return [tuple(r) for r in cx.execute(text(sql))]
    finally:
        engine.dispose()


def test_old_agents_stay_open_and_get_an_owner(tmp_path: Path):
    db = tmp_path / "before.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)

    rows = {r[0]: (r[1], r[2]) for r in _read(db, "SELECT id, owner_user_id, access FROM mariuses")}
    assert rows == {
        BY_BOB.hex: (str(BOB), "workspace"),
        BY_NOBODY.hex: (str(ALICE), "workspace"),
        BY_STRANGER.hex: (str(ALICE), "workspace"),
    }


def test_it_runs_back_down_and_up_again(tmp_path: Path):
    db = tmp_path / "roundtrip.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)
    _alembic(db, "downgrade", BEFORE)
    engine = create_engine(f"sqlite:///{db}")
    try:
        inspector = inspect(engine)
        assert "marius_access_grants" not in inspector.get_table_names()
        assert "access" not in {c["name"] for c in inspector.get_columns("mariuses")}
    finally:
        engine.dispose()
    _alembic(db, "upgrade", THIS)
    assert len(_read(db, "SELECT * FROM mariuses")) == 3
