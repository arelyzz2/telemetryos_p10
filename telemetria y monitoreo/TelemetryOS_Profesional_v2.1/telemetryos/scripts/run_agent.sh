#!/usr/bin/env bash
# Uso: scripts/run_agent.sh http://IP_DEL_BACKEND:8000 [intervalo_segundos]
cd "$(dirname "$0")/.." || exit 1
[ -d .venv ] && source .venv/bin/activate
SERVER="${1:-${TELEMETRY_SERVER:-http://127.0.0.1:8000}}"
exec python agent/agent.py --server "$SERVER" --interval "${2:-${TELEMETRY_INTERVAL:-5}}"
