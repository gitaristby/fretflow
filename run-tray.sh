#!/usr/bin/env sh
# Start the FretFlow hub as a system tray icon (no console window). Extra
# arguments are passed through to scripts/run.py:
#   ./run-tray.sh              API + built SPA on :8000 (logs window in the tray)
#   ./run-tray.sh --port 8001  alternate API port
#   ./run-tray.sh --dev        API on :8000 + Vite dev server on :5173
set -eu
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
exec "$PY" scripts/tray.py "$@"
