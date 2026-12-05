"""Bản di trú `c8e2f4a6b1d3` chạy trên dữ liệu có sẵn (đặc tả 005 R4, R5, FR-060, SC-006).

Hôm trước nâng cấp, mỗi thư có đúng một người nhận ở `inbox_items.recipient_user_id`, và dự án
chỉ biết ai tạo ra nó. Sau khi nâng cấp, người ấy phải vẫn thấy đúng thư của mình (qua
`inbox_recipients`), và mỗi dự án phải có người duyệt: người tạo nếu là thành viên, không thì
owner. Công tắc tự duyệt chỉ còn một cho mỗi dự án — của người duyệt.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
BEFORE = "a5c1e9d3b7f2"
THIS = "c8e2f4a6b1d3"

ALICE = uuid.uuid4()  # owner of the workspace
BOB = uuid.uuid4()  # member, made one project
WS = uuid.uuid4()
P_BY_BOB = uuid.uuid4()
P_BY_NOBODY = uuid.uuid4()
P_BY_STRANGER = uuid.uuid4()
LETTER_TO_BOB = uuid.uuid4()
LETTER_TO_GARBAGE = uuid.uuid4()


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
            for project_id, creator, key in (
                (P_BY_BOB, str(BOB), "PB"),
                (P_BY_NOBODY, None, "PN"),
                (P_BY_STRANGER, str(uuid.uuid4()), "PS"),
            ):
                cx.execute(
                    text(
                        "INSERT INTO projects (id, workspace_id, name, slug, key, status, "
                        "next_task_seq, created_by_user_id) "
                        "VALUES (:i, :w, 'P', :s, :k, 'operating', 1, :c)"
                    ),
                    {"i": project_id.hex, "w": WS.hex, "s": key.lower(), "k": key, "c": creator},
                )
            for letter, to in ((LETTER_TO_BOB, str(BOB)), (LETTER_TO_GARBAGE, "patron-1")):
                cx.execute(
                    text(
                        "INSERT INTO inbox_items (id, workspace_id, recipient_user_id, project_id, "
                        "kind, status, title, reminder_tier, attempt_dossier) "
                        "VALUES (:i, :w, :r, :p, 'question', 'pending', 'Hỏi', 0, '{}')"
                    ),
                    {"i": letter.hex, "w": WS.hex, "r": to, "p": P_BY_BOB.hex},
                )
            for who in (BOB, ALICE):
                cx.execute(
                    text(
                        "INSERT INTO project_auto_approvals (id, project_id, user_id, enabled) "
                        "VALUES (:i, :p, :u, 1)"
                    ),
                    {"i": uuid.uuid4().hex, "p": P_BY_BOB.hex, "u": str(who)},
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


def test_each_old_addressee_keeps_their_letters_and_each_project_gets_a_patron(tmp_path: Path):
    db = tmp_path / "before.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)

    assert _read(db, "SELECT item_id, user_id FROM inbox_recipients") == [
        (LETTER_TO_BOB.hex, BOB.hex)
    ]
    patrons = dict(_read(db, "SELECT id, patron_user_id FROM projects"))
    assert patrons == {
        P_BY_BOB.hex: BOB.hex,  # made it and is a member
        P_BY_NOBODY.hex: ALICE.hex,  # nobody made it: the owner
        P_BY_STRANGER.hex: ALICE.hex,  # made by someone not in the workspace: the owner
    }
    assert _read(db, "SELECT project_id, user_id FROM project_auto_approvals") == [
        (P_BY_BOB.hex, str(BOB))
    ]


def test_it_runs_back_down_and_up_again(tmp_path: Path):
    db = tmp_path / "roundtrip.db"
    _alembic(db, "upgrade", BEFORE)
    _seed(db)
    _alembic(db, "upgrade", THIS)
    _alembic(db, "downgrade", BEFORE)

    engine = create_engine(f"sqlite:///{db}")
    try:
        inspector = inspect(engine)
        assert "inbox_recipients" not in inspector.get_table_names()
        assert "patron_user_id" not in {c["name"] for c in inspector.get_columns("projects")}
    finally:
        engine.dispose()
    assert _read(
        db,
        "SELECT recipient_user_id FROM inbox_items WHERE id = :x".replace(
            ":x", f"'{LETTER_TO_BOB.hex}'"
        ),
    ) == [(str(BOB),)]

    _alembic(db, "upgrade", THIS)
    assert len(_read(db, "SELECT * FROM inbox_recipients")) == 1
