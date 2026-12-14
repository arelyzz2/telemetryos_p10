#!/usr/bin/env bash
# Inicia el backend desde la carpeta principal del proyecto (Linux/macOS).
cd "$(dirname "$0")/.." || exit 1
[ -d .venv ] && source .venv/bin/activate
exec python -m uvicorn backend.main:app --host "${TELEMETRY_HOST:-127.0.0.1}" --port "${TELEMETRY_PORT:-8000}"
