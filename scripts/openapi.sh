#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -f .venv/bin/activate ]; then . .venv/bin/activate; fi
BUDDY_PUBLIC_DEMO=1 python3 -B - <<'PY'
import json
from pathlib import Path
from backend.app import app
Path("docs/openapi.json").write_text(json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n")
PY
