#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q -r backend/requirements.txt

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8080}"
echo "软件版本管理系统启动中: http://0.0.0.0:${PORT}"
echo "局域网访问: http://$(hostname -I | awk '{print $1}'):${PORT}"
cd "$ROOT/backend"
exec python -m uvicorn app:app --host "$HOST" --port "$PORT"
