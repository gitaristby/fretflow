#!/usr/bin/env sh
# Run every check of the repository with the project venv. Extra arguments are
# passed through:
#   ./check.sh            lint + pytest + generator checks + constants + 3 builds/2 smokes
#   ./check.sh --fast     only lint, the Python checks and the SPA typecheck/tests
#   ./check.sh --install  npm ci in every npm project first
set -eu
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -x "$PY" ] || PY=.venv/Scripts/python.exe   # Git Bash / MSYS on Windows
[ -x "$PY" ] || PY=python3
exec "$PY" scripts/check.py "$@"
