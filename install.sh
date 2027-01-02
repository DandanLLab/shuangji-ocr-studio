#!/usr/bin/env bash
# Shuangji OCR Studio - install wrapper (Linux / macOS).
# Delegates to install.py; pass flags through unchanged.
set -u
cd "$(dirname "$0")" || exit 1

PY=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    PY="$candidate"
    break
  fi
done

if [ -z "$PY" ]; then
  echo "[shuangji] Python 3 was not found. Install Python 3.8+ and run this script again."
  exit 1
fi
exec "$PY" install.py "$@"
