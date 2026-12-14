#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
printf '\nInstalado. Ejecuta bash scripts/run_backend.sh y bash scripts/run_agent.sh en terminales separadas.\n'
