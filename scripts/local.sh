#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export SCENE_ACCESS_MODE="${SCENE_ACCESS_MODE:-account}"
exec .venv/bin/python -m uvicorn runtime.drama.app:app --host 127.0.0.1 --port 8088
