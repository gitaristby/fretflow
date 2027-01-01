#!/usr/bin/env python
"""Start the whole FretFlow hub with a single command.

Modes:
  default      build the SPA if it is missing, then serve API + SPA on one port;
  --dev        API on :8000 + `npm run dev` on :5173 (Vite proxies /api);
  --api-only   skip the frontend entirely and serve JSON API only.

Both serve modes restart the API when the backend sources change: code the
server imported (as opposed to what is on disk) silently produces stale
behaviour, so a plain start of the hub follows the source tree. Only `backend/`
is watched — the SPA is served from the built bundle in `backend/app/static`
and needs a rebuild, not a reload. Pass `--no-reload` for a single long-lived
server process.

The watcher lives here instead of using `uvicorn --reload`: uvicorn's reloader
restarts its child on Windows by sending `CTRL_C_EVENT` to the child's process
group id, which no process ever receives. It then blocks in `join()`, the old
server keeps serving stale code and this wrapper (and the batch file that
called it) never gets its command back.

Before starting, the script prepares what the hub needs: a `.env` file and an
up-to-date database schema. Every child
process runs from the repository root, so the relative paths in the settings
(`data/`, `sqlite:///./data/fretflow.db`) resolve as documented.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

IS_WINDOWS = os.name == "nt"

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
STATIC_INDEX = BACKEND / "app" / "static" / "index.html"
DEV_PORT = 5173
# Poll interval of the reloader and how long a child gets to shut down politely.
POLL_SECONDS = 0.5
SHUTDOWN_TIMEOUT = 5.0


def log(message: str) -> None:
    print(f"[fretflow] {message}", flush=True)


def fail(message: str, hint: str | None = None) -> None:
    log(message)
    if hint:
        log(f"hint: {hint}")
    raise SystemExit(1)


def run(cmd: Sequence[str], cwd: Path = ROOT) -> None:
    log("+ " + shlex.join(list(cmd)))
    subprocess.run(list(cmd), cwd=str(cwd), check=True)


def spawn(cmd: Sequence[str], cwd: Path = ROOT) -> subprocess.Popen:
    """Start a child in its own process group, so it can be stopped with its tree."""
    log("+ " + shlex.join(list(cmd)))
    if IS_WINDOWS:
        return subprocess.Popen(
            list(cmd),
            cwd=str(cwd),
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    return subprocess.Popen(list(cmd), cwd=str(cwd), start_new_session=True)


def kill_tree(child: subprocess.Popen) -> None:
    """Stop a child *with its descendants* (uvicorn and npm spawn some)."""
    if child.poll() is not None:
        return
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(child.pid)],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.killpg(os.getpgid(child.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        child.kill()


def interrupt(child: subprocess.Popen) -> None:
    """Ask a child to shut down without touching the console it shares with us.

    Children are spawned in their own process group, so a targeted
    `CTRL_BREAK_EVENT` (Windows) or `SIGTERM` (POSIX) reaches that group only;
    cmd.exe, which starts this script, keeps running and sees the exit code.
    """
    if child.poll() is not None:
        return
    if IS_WINDOWS:
        try:
            child.send_signal(signal.CTRL_BREAK_EVENT)
        except (OSError, ValueError):
            pass  # no console attached: the forceful stop below takes over
        return
    try:
        os.killpg(os.getpgid(child.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        child.terminate()


def ensure_interpreter() -> None:
    """The script must run in the environment that has the backend installed."""
    try:
        import fastapi  # noqa: F401, PLC0415 - probe the environment
    except ModuleNotFoundError:
        fail(
            f"backend dependencies are missing in {sys.executable}",
            'create a venv and run: pip install -e "./backend[dev]"',
        )


def ensure_env_file() -> None:
    env_path = ROOT / ".env"
    example = ROOT / ".env.example"
    if env_path.exists() or not example.is_file():
        return
    shutil.copyfile(example, env_path)
    log("created .env from .env.example (dev defaults)")


def hub_settings() -> Any:
    """Hub settings; `backend/` is on `sys.path` only here."""
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from app.core.config import get_settings  # noqa: PLC0415 - needs cwd = ROOT

    return get_settings()


def report_soundfonts() -> None:
    """Say which bank is configured and whether the library has it."""
    hub_settings()  # ensures `backend/` is importable, like the other probes
    from app.core.config import get_settings  # noqa: PLC0415 - needs cwd = ROOT
    from app.services import soundfonts  # noqa: PLC0415 - needs cwd = ROOT

    source = soundfonts.active_bank_path()
    if source is None:
        log(
            f"soundfont bank {get_settings().soundfont_bank!r} is not a file name "
            f"in {soundfonts.library_dir()} (no listening)"
        )
        log("hint: FRETFLOW_SOUNDFONT_BANK=<file in data/soundfonts/banks>")
        return
    if source.is_file():
        log(f"soundfont bank: {source} -> /soundfont/full-…")
        return
    log(f"soundfont bank {source.name!r} is missing in {soundfonts.library_dir()}")
    log("hint: python scripts/fetch_soundfonts.py  (see docs/soundfonts.md)")


def npm() -> str:
    executable = shutil.which("npm")
    if executable is None:
        fail(
            "npm was not found in PATH",
            "install Node.js 20+ and reopen the terminal",
        )
    return executable


def ensure_node_modules(install: bool) -> None:
    if (FRONTEND / "node_modules").is_dir():
        return
    if not install:
        fail(
            "frontend dependencies are missing (frontend/node_modules)",
            "cd frontend && npm install",
        )
    run([npm(), "install"], cwd=FRONTEND)


def build_frontend(install: bool) -> None:
    ensure_node_modules(install=install)
    run([npm(), "run", "build"], cwd=FRONTEND)


def migrate() -> None:
    run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(BACKEND / "alembic.ini"),
            "upgrade",
            "head",
        ]
    )


def uvicorn(host: str, port: int) -> list[str]:
    # No `--reload`: supervise() restarts this process itself (see module docstring).
    return [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--app-dir",
        str(BACKEND),
        "--host",
        host,
        "--port",
        str(port),
    ]


def install_signal_handlers() -> None:
    """Turn every polite stop signal into KeyboardInterrupt.

    Windows Ctrl+Break is delivered like Ctrl+C. On POSIX `SIGTERM` (what
    Playwright, process managers and `kill` send) would otherwise end the
    script on the spot, skipping the `finally` in `supervise()`: the uvicorn
    child lives in its own session, survives the group kill and keeps the
    inherited output pipes open, so the caller waits for a shutdown that never
    comes. Raising here routes every signal through the same stop path.
    """
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    if not IS_WINDOWS:
        signal.signal(signal.SIGTERM, signal.default_int_handler)


class Service:
    """A child process that can be restarted from the same command line."""

    def __init__(self, cmd: Sequence[str], cwd: Path = ROOT) -> None:
        self.cmd = list(cmd)
        self.cwd = cwd
        self.child: subprocess.Popen | None = None

    def start(self) -> None:
        self.child = spawn(self.cmd, self.cwd)

    def exit_code(self) -> int | None:
        return None if self.child is None else self.child.poll()

    def stop(self) -> None:
        """Stop politely, then fall back to killing the whole process tree."""
        if self.child is None:
            return
        interrupt(self.child)
        try:
            self.child.wait(timeout=SHUTDOWN_TIMEOUT)
            return
        except subprocess.TimeoutExpired:
            pass
        kill_tree(self.child)
        try:
            self.child.wait(timeout=SHUTDOWN_TIMEOUT)
        except subprocess.TimeoutExpired:
            self.child.kill()

    def restart(self) -> None:
        self.stop()
        self.start()


def snapshot(directory: Path) -> dict[str, tuple[int, int]]:
    """Fingerprint of the Python sources the API may have imported."""
    state: dict[str, tuple[int, int]] = {}
    for path in directory.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        try:
            info = path.stat()
        except OSError:  # vanished mid-scan
            continue
        state[str(path)] = (info.st_mtime_ns, info.st_size)
    return state


def changed(
    before: dict[str, tuple[int, int]],
    after: dict[str, tuple[int, int]],
) -> list[str]:
    """Paths whose fingerprint differs between the two snapshots."""
    paths = [
        path
        for path in before.keys() | after.keys()
        if before.get(path) != after.get(path)
    ]
    return sorted(paths)


def supervise(services: Sequence[Service], watch: Path | None = None) -> int:
    """Run the services until one exits or the user interrupts.

    `services[0]` is the API: when `watch` is set, it is restarted in place
    whenever the sources under that directory change.
    """
    state = snapshot(watch) if watch is not None else None
    try:
        while True:
            for service in services:
                finished = service.exit_code()
                if finished is None:
                    continue
                if finished != 0:
                    log(f"process exited with code {finished}")
                return finished
            if state is not None:
                fresh = snapshot(watch)
                if fresh != state:
                    names = ", ".join(
                        Path(path).relative_to(watch).as_posix()
                        for path in changed(state, fresh)
                    )
                    state = fresh
                    log(f"changed: {names} - restarting the API")
                    services[0].restart()
            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        log("stopping")
        return 0
    finally:
        for service in services:
            service.stop()


def serve(host: str, port: int, reload: bool) -> int:
    log(f"hub: http://{host}:{port}/   (API: /api, docs: /docs)")
    if reload:
        log(f"reload: watching {BACKEND}")
    api = Service(uvicorn(host, port))
    api.start()
    return supervise([api], watch=BACKEND if reload else None)


def serve_dev(host: str, port: int, reload: bool) -> int:
    log(f"api: http://{host}:{port}/api/health")
    log(f"spa: http://127.0.0.1:{DEV_PORT}/   (Vite proxies /api)")
    if reload:
        log(f"reload: watching {BACKEND}")
    services = [
        Service(uvicorn(host, port)),
        # `--strictPort` keeps the printed URL honest: no silent port hop.
        Service([npm(), "run", "dev", "--", "--strictPort"], cwd=FRONTEND),
    ]
    for service in services:
        service.start()
    return supervise(services, watch=BACKEND if reload else None)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Start the FretFlow hub (API and SPA).",
    )
    parser.add_argument(
        "--dev",
        action="store_true",
        help="run the API with autoreload together with the Vite dev server",
    )
    parser.add_argument(
        "--api-only",
        action="store_true",
        help="serve the JSON API without building or running the frontend",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="force a fresh frontend build before serving",
    )
    parser.add_argument("--host", default="127.0.0.1", help="bind address")
    parser.add_argument("--port", type=int, default=8000, help="API port")
    parser.add_argument(
        "--no-install",
        action="store_true",
        help="never install anything automatically",
    )
    parser.add_argument(
        "--no-migrate",
        action="store_true",
        help="skip `alembic upgrade head`",
    )
    parser.add_argument(
        "--no-reload",
        action="store_true",
        help="serve without autoreload (one long-lived process)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    # Relative settings (data/, sqlite URL, .env) are resolved from the
    # repository root, exactly like the documented commands.
    os.chdir(ROOT)

    install_signal_handlers()
    ensure_interpreter()
    ensure_env_file()
    report_soundfonts()
    (ROOT / "data").mkdir(exist_ok=True)

    if not args.no_migrate:
        migrate()

    reload = not args.no_reload

    if args.dev:
        ensure_node_modules(install=not args.no_install)
        return serve_dev(args.host, args.port, reload)

    if args.api_only:
        return serve(args.host, args.port, reload)

    if args.build or not STATIC_INDEX.is_file():
        build_frontend(install=not args.no_install)
    return serve(args.host, args.port, reload)


if __name__ == "__main__":
    raise SystemExit(main())
