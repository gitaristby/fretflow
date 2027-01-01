#!/usr/bin/env python
"""Run every check of the repository with a single command.

The repository holds the hub in the root (with the generator as part of the
backend); the checks used to be spread over several terminals. This script runs
them in order and stops at the first failure:

  1. `ruff check` + `ruff format --check` + `npm run lint` formatting and import
     boundaries;
  2. `pytest backend/tests`        hub API, DB, static serving, contracts and
                                   generator invariants (parallel: `-n auto`,
                                   see `--jobs`);
  3. `export_ui_constants --check` the form's generated TS constants are fresh;
  4. `npm run typecheck`           hub SPA types (vue-tsc, no output written);
  5. `npm run test`                hub SPA tests (vitest: form logic, stores,
                                   importer, prefill, hooks);
  6. `npm run build`               hub SPA bundle into `backend/app/static`.

Flags:
  --install   `npm ci` from the lockfiles first (root + frontend);
  --fast      only steps 1-5: skip the SPA build;
  --jobs N    pytest workers of the hub suite (`auto` by default, `1` is serial).
              Every worker builds its own sandbox, database and data directory
              (see `backend/tests/conftest.py`), so the run needs no shared
              state: on eight cores it is twice as fast as the serial one.

The SPA build is not a package: it writes the bundle the hub itself serves
(`backend/app/static`), and it has no smoke of its own, so only `vite build`
runs for it.

No silent skips: a missing `node_modules` is an error with a hint. Every step
runs from the directory it needs, so the script works from any cwd.
"""

from __future__ import annotations

import argparse
import importlib.util
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"

# Directories with a package-lock.json, in dependency-install order. The root
# installs only the lint tooling (eslint); the SPA keeps its own `node_modules`.
NPM_PROJECTS = (ROOT, FRONTEND)


def log(message: str) -> None:
    print(f"[check] {message}", flush=True)


def fail(message: str, hint: str | None = None) -> None:
    log(f"FAILED: {message}")
    if hint:
        log(f"hint: {hint}")
    raise SystemExit(1)


def run(cmd: Sequence[str], cwd: Path = ROOT) -> None:
    log("+ " + shlex.join(list(cmd)))
    subprocess.run(list(cmd), cwd=str(cwd), check=True)


def npm() -> str:
    executable = shutil.which("npm")
    if executable is None:
        fail("npm was not found in PATH", "install Node.js 20+ and reopen the terminal")
    return executable


def require_node_modules(project: Path) -> None:
    if not (project / "node_modules").is_dir():
        if project == ROOT:
            fail(
                "node_modules is missing in the repository root",
                "python scripts/check.py --install (or npm ci)",
            )
        relative = project.relative_to(ROOT).as_posix()
        fail(
            f"{relative}/node_modules is missing",
            f"python scripts/check.py --install (or cd {relative} && npm ci)",
        )


def install() -> None:
    for project in NPM_PROJECTS:
        run([npm(), "ci", "--no-audit", "--no-fund"], cwd=project)


def check_lint() -> None:
    """Import boundaries and formatting first: the cheapest checks of the run."""
    if importlib.util.find_spec("ruff") is None:
        fail("ruff is not installed", "pip install -e './backend[dev]'")
    run([sys.executable, "-m", "ruff", "check", "."])
    run([sys.executable, "-m", "ruff", "format", "--check", "."])
    require_node_modules(ROOT)
    run([npm(), "run", "lint"])


def check_python(jobs: str) -> None:
    if importlib.util.find_spec("hypothesis") is None:
        fail(
            "hypothesis is not installed",
            "pip install -e './backend[dev]'",
        )
    hub_tests = [sys.executable, "-m", "pytest", "backend/tests", "-q"]
    if jobs != "1":
        # xdist is what makes `-n` exist; a missing plugin would otherwise turn
        # into an "unrecognized argument" error with no hint.
        if importlib.util.find_spec("xdist") is None:
            fail(
                "pytest-xdist is not installed (needed for `--jobs`)",
                "pip install -e './backend[dev]' or python scripts/check.py --jobs 1",
            )
        hub_tests += ["-n", jobs]
    run(hub_tests)
    run([sys.executable, "scripts/export_ui_constants.py", "--check"])
    require_node_modules(FRONTEND)
    run([npm(), "run", "typecheck"], cwd=FRONTEND)
    run([npm(), "run", "test"], cwd=FRONTEND)


def check_build(project: Path, name: str) -> None:
    require_node_modules(project)
    run([npm(), "run", "build"], cwd=project)
    log(f"{name}: ok")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run every check: hub (with the generator).",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="run `npm ci` in every npm project before the checks",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="skip the SPA build",
    )
    parser.add_argument(
        "--jobs",
        default="auto",
        metavar="N",
        help="pytest workers of the hub suite: `auto` (default) or `1` (serial)",
    )
    args = parser.parse_args()

    if args.install:
        install()

    try:
        check_lint()
        check_python(args.jobs)
        if not args.fast:
            check_build(FRONTEND, "hub SPA")
    except subprocess.CalledProcessError as error:
        fail(f"command exited with {error.returncode}")

    log("all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
