#!/bin/bash
# Cloud sessions start in a fresh container: install the pinned dev tools, then print where the plan stands.
set -euo pipefail
cd "$CLAUDE_PROJECT_DIR"

if [ "${CLAUDE_CODE_REMOTE:-}" = "true" ]; then
  command -v uv >/dev/null 2>&1 || python3 -m pip install -q --root-user-action=ignore uv
  uv sync --frozen --extra dev -q || echo 'uv sync failed: run it by hand before check.py'
fi

python3 scripts/dev/plan_state.py || true
echo 'Start the next step with /go (or /go S<n>), close it with /done.'
