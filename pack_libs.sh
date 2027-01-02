#!/usr/bin/env bash
# Build complete pip wheel + npm tarball into dist/.
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"
exec "$PY" "$DIR/tools/build_packages.py" --root "$DIR" "$@"
