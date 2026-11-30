#!/usr/bin/env bash
# Local development helper (Linux/macOS/Cloud Shell). Uses a SYNTHETIC provider unless ACF_PROVIDERS is set.
# Usage: bash scripts/dev.sh setup|test|start|stop|restart|status|enroll|collect|backup|restore <file> <target>|health
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
export ACF_DB_PATH=${ACF_DB_PATH:-$root/.local/acf.db}
export ACF_BACKUP_DIR=${ACF_BACKUP_DIR:-$root/.local/backups}
export ACF_PROVIDERS=${ACF_PROVIDERS:-fixture}
export ACF_ALLOW_FIXTURE_PROVIDER=${ACF_ALLOW_FIXTURE_PROVIDER:-1}
export PYTHONPATH=$root/backend
PORT=${ACF_PORT:-8765}
PIDF=$root/.local/api.pid
WPIDF=$root/.local/worker.pid
mkdir -p "$root/.local"
py() { "$root/.venv/bin/python" "$@"; }
case "${1:-}" in
  setup)
    command -v uv >/dev/null || { echo "install uv: https://docs.astral.sh/uv/"; exit 1; }
    uv venv -q -p 3.12 "$root/.venv"
    VIRTUAL_ENV=$root/.venv uv pip sync -q "$root/backend/requirements.txt" "$root/backend/requirements-dev.txt"
    py -m acf.cli migrate ;;
  test) (cd "$root/backend" && py -m pytest -q) ;;
  start)
    nohup "$root/.venv/bin/uvicorn" --factory acf.api:app_factory --host 127.0.0.1 --port "$PORT" > "$root/.local/api.log" 2>&1 &
    echo $! > "$PIDF"
    nohup "$root/.venv/bin/python" -m acf.worker > "$root/.local/worker.log" 2>&1 &
    echo $! > "$WPIDF"
    echo "API http://127.0.0.1:$PORT/api/v1/docs (synthetic data unless ACF_PROVIDERS is set)" ;;
  stop) for f in "$PIDF" "$WPIDF"; do [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null; rm -f "$f"; done; echo stopped ;;
  restart) bash "$0" stop; bash "$0" start ;;
  status|enroll|collect|backup) py -m acf.cli "$1" ;;
  restore) py -m acf.cli restore "${2:?file}" "${3:?target}" ;;
  health) curl -fsS "http://127.0.0.1:$PORT/api/v1/health"; echo ;;
  *) echo "usage: $0 setup|test|start|stop|restart|status|enroll|collect|backup|restore <file> <target>|health"; exit 2 ;;
esac
