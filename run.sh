#!/usr/bin/env sh
# Start the FretFlow hub with the project venv. Extra arguments are passed through:
#   ./run.sh              API + built SPA on :8000 (autoreload)
#   ./run.sh --dev        API on :8000 (autoreload) + Vite dev server on :5173
#   ./run.sh --api-only   JSON API only
#   ./run.sh --no-reload  single process, no autoreload
set -eu
cd "$(dirname "$0")"
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
exec "$PY" scripts/run.py "$@"
