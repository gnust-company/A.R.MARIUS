"""The daemon on a real machine of the CI runner's OS, end to end (spec 004 T040, quickstart W0).

Starts the backend (SQLite) on this runner, links a machine the way the desktop app does
(`POST /v1/machines/self-link`, then `armarius-daemon login -token-stdin`), starts the daemon,
reads `status -json`, and stops it. Fails loudly, with the daemon's and the backend's logs, at
the first thing that is not as it should be.

    python .github/scripts/daemon_smoke.py <dir with armarius-daemon(.exe) and armarius(.exe)>

A stand-in `claude` that only prints a version is put on the daemon's PATH, so there is an agent
CLI to register a workplace for; no real agent CLI runs here.

`EXPECT_SYMLINK_CAPABLE=false` turns the symlink check around, to show that the job goes red at
exactly that step (T040's own check).
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ".exe" if os.name == "nt" else ""
PORT = 8765
SERVER = f"http://127.0.0.1:{PORT}"


def step(title: str) -> None:
    print(f"\n== {title}", flush=True)


def call(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(SERVER + path, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read().decode()
            return response.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        return error.code, (json.loads(raw) if raw else {})


def main() -> int:
    bin_dir = Path(sys.argv[1]).resolve()
    daemon = bin_dir / f"armarius-daemon{EXE}"
    work = Path(tempfile.mkdtemp(prefix="armarius-smoke-"))
    config = work / "daemon" / "daemon.json"
    config.parent.mkdir(parents=True)
    backend_log = work / "backend.log"
    expect_symlinks = os.environ.get("EXPECT_SYMLINK_CAPABLE", "true").lower() != "false"

    # The stand-in agent CLI: prints a version for any question.
    fake = work / "fake-cli"
    fake.mkdir()
    if os.name == "nt":
        (fake / "claude.cmd").write_text("@echo 2.1.0 (Claude Code)\r\n")
    else:
        script = fake / "claude"
        script.write_text("#!/bin/sh\necho '2.1.0 (Claude Code)'\n")
        script.chmod(0o755)
    daemon_env = dict(os.environ)
    daemon_env["PATH"] = str(fake) + os.pathsep + os.environ.get("PATH", "")
    daemon_env.pop("SHELL", None)

    def run(*args: str, stdin: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(daemon), *args], input=stdin, capture_output=True, text=True, env=daemon_env, timeout=timeout
        )

    def show_logs() -> None:
        for title, path in (("daemon.log", config.parent / "daemon.log"), ("backend.log", backend_log)):
            print(f"\n----- {title}")
            print(path.read_text(errors="replace")[-6000:] if path.exists() else "(none)")

    step("backend: migrate and start (SQLite)")
    backend_env = dict(os.environ, DATABASE_URL=f"sqlite+aiosqlite:///{(work / 'armarius.db').as_posix()}")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", env=backend_env, check=True
    )
    log = open(backend_log, "w")  # noqa: SIM115 - closed in finally
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "armarius.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=ROOT / "backend",
        env=backend_env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        for _ in range(60):
            try:
                if call("GET", "/v1/meta")[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            show_logs()
            raise SystemExit("backend did not come up")

        step("an account, and a machine linked for it the way the desktop app does")
        email = f"smoke-{secrets.token_hex(4)}@armarius.dev"
        status, body = call(
            "POST", "/auth/register", {"email": email, "full_name": "Smoke", "password": secrets.token_urlsafe(16)}
        )
        assert status == 201, (status, body)
        jwt = body["tokens"]["access_token"]
        status, linked = call(
            "POST",
            "/v1/machines/self-link",
            {"machine_id": None, "display_name": "ci-runner", "platform": "ci", "linked_by": "desktop"},
            token=jwt,
        )
        assert status == 201, (status, linked)

        login = run(
            "login", "-token-stdin", "-server", SERVER, "-machine", linked["machine_id"], "-config", str(config),
            stdin=linked["token"],
        )
        assert login.returncode == 0, login.stderr
        assert linked["token"] not in login.stdout + login.stderr, "login printed the token"

        step("start, then wait for the first report")
        started = run("start", "-config", str(config))
        if started.returncode != 0:
            print(started.stdout, started.stderr)
            show_logs()
            raise SystemExit("start failed")
        status_json: dict = {}
        for _ in range(90):
            answer = run("status", "-json", "-config", str(config), timeout=60)
            if answer.returncode == 0:
                status_json = json.loads(answer.stdout)
                if status_json.get("running") and status_json.get("workplaces"):
                    break
            time.sleep(1)
        print(json.dumps({k: v for k, v in status_json.items() if k != "clis"}, indent=2))

        step(f"symlinks: expected {'possible' if expect_symlinks else 'impossible (a deliberate red run)'}")
        if status_json.get("symlink_capable") is not expect_symlinks:
            show_logs()
            raise SystemExit(f"symlink_capable is {status_json.get('symlink_capable')}, expected {expect_symlinks}")

        step("the stand-in CLI is registered as a workplace")
        kinds = [w.get("cli_kind") for w in status_json.get("workplaces", [])]
        if "claude_code" not in kinds:
            show_logs()
            raise SystemExit(f"no claude_code workplace: {kinds}")

        step("stop, in order, within 60 seconds")
        began = time.monotonic()
        stopped = run("stop", "-config", str(config), timeout=90)
        took = time.monotonic() - began
        print(stopped.stdout.strip(), f"({took:.1f}s)")
        if stopped.returncode != 0 or took > 60:
            show_logs()
            raise SystemExit(f"stop: exit {stopped.returncode} after {took:.1f}s\n{stopped.stderr}")
        after = json.loads(run("status", "-json", "-config", str(config)).stdout)
        if after.get("running"):
            show_logs()
            raise SystemExit("the daemon still runs after stop")
        print("\nOK: linked, started, registered, symlinks as expected, stopped in order.")
        return 0
    finally:
        # A run that failed half way must not leave a daemon behind on the machine.
        if config.exists():
            run("stop", "-config", str(config), timeout=90)
        backend.terminate()
        try:
            backend.wait(timeout=20)
        except subprocess.TimeoutExpired:
            backend.kill()
        log.close()


if __name__ == "__main__":
    raise SystemExit(main())
