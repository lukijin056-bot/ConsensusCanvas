#!/usr/bin/env bash
# 穩妥本地啟動：避免靜默占用 8000；建議用 uvicorn --reload
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8000}"
if command -v lsof >/dev/null 2>&1; then
  if lsof -i ":$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "錯誤: 端口 $PORT 已被佔用。請先結束舊進程，例如:"
    echo "  lsof -i :$PORT"
    echo "  kill <PID>"
    exit 1
  fi
fi
export PYTHONPATH="${PYTHONPATH:-}:$(pwd)"
if [[ -f venv/bin/activate ]]; then
  # shellcheck source=/dev/null
  source venv/bin/activate
elif [[ -f .venv/bin/activate ]]; then
  # shellcheck source=/dev/null
  source .venv/bin/activate
fi
exec uvicorn main:app --reload --host 0.0.0.0 --port "$PORT"
