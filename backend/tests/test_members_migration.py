"""Bản di trú `a5c1e9d3b7f2` chạy trên dữ liệu có sẵn (đặc tả 005 T003, FR-060, SC-006).

Mỗi workspace hôm qua có đúng một người: `workspaces.owner_user_id`. Sau khi nâng cấp, người ấy
phải là `owner` của workspace ấy trong bảng thành viên, nếu không thì sáng hôm sau họ mở app và
mọi cửa trả *không tìm thấy*. Bài này dựng dữ liệu như đêm trước khi nâng cấp, chạy chuỗi di trú
thật, rồi chạy ngược lại.

`users.id` lưu dạng 32 chữ hex trên SQLite và dạng UUID gốc trên Postgres, còn
`owner_user_id` là chuỗi có gạch nối: bản di trú khớp hai thứ ấy bằng Python, và bài này giữ
cho cách khớp ấy đúng.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BEFORE = "e7b3d1f9a2c4"
THIS = "a5c1e9d3b7f2"

ALICE = uuid.uuid4()
BOB = uuid.uuid4()
WS_ALICE = uuid.uuid4()
WS_BOB = uuid.uuid4()
WS_NOBODY = uuid.uuid4()  # owner_user_id names nobody — skipped, not invented
WS_GARBAGE = uuid.uuid4()  # owner_user_id is not even a UUID ("u1", as in old fixtures)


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
                        "role, is_active, is_verified) "
                        "VALUES (:i, :e, :u, :n, 'x', 'patron', 1, 0)"
                    ),
                    {"i": user_id.hex, "e": email, "u": email.split("@")[0], "n": email},
                )
            for ws_id, owner in (
                (WS_ALICE, str(ALICE)),
                (WS_BOB, str(BOB)),
                (WS_NOBODY, str(uuid.uuid4())),
                (WS_GARBAGE, "u1"),
            ):
                cx.execute(
                    text(
                        "INSERT INTO workspaces (id, name, slug, owner_user_id, created_at) "
                        "VALUES (:i, 'WS', 'ws', :o, '2026-11-01 08:00:00')"
                    ),
                    {"i": ws_id.hex, "o": owner},
                )
    finally:
        engine.dispose()


def _members(db_file: Path) -> set[tuple[str, str, str]]:
    engine = create_engine(f"sqlite:///{db_file}")
    try:
        with engine.connect() as cx:
            rows = cx.execute(text("SELECT workspace_id, user_id, role FROM workspace_members"))
            return {(r[0], r[1], r[2]) for r in rows}
    finally:
        engine.dispose()


def test_each_old_owner_becomes_the_owner_member_and_nobody_is_invented(tmp_path: Path):
    db = tmp_path / "before.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)

    assert _members(db) == {
        (WS_ALICE.hex, ALICE.hex, "owner"),
        (WS_BOB.hex, BOB.hex, "owner"),
    }


def test_it_runs_back_down_cleanly(tmp_path: Path):
    db = tmp_path / "roundtrip.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)
    _alembic(db, "downgrade", BEFORE)
    engine = create_engine(f"sqlite:///{db}")
    try:
        tables = set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
    assert "workspace_members" not in tables and "workspace_invitations" not in tables
    assert "workspaces" in tables
    # And up again, which is what a rolled-back deploy does next.
    _alembic(db, "upgrade", THIS)
    assert len(_members(db)) == 2
