#!/usr/bin/env bash
# Shuangji OCR Studio - one-click launcher wrapper (macOS / Linux).
# Locates Python and delegates to start.py; falls back to the Node.js static
# frontend server when Python is unavailable.
set -u
cd "$(dirname "$0")" || exit 1

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done

if [ -n "$PY" ]; then
  exec "$PY" start.py "$@"
fi

if command -v node >/dev/null 2>&1; then
  echo "[shuangji] Python not found; starting frontend-only server with Node.js (backend/training unavailable)."
  exec node tools/serve_node.mjs "$@"
fi

echo "[shuangji] Neither Python 3 nor Node.js was found."
echo "[shuangji] Install Python 3.8+ (https://www.python.org/downloads/) and run this script again."
exit 1
