#!/usr/bin/env bash
# Shuangji OCR Studio - npm/JS library installer wrapper.
# Examples: ./install_npm.sh                     (npm install -g .)
#           ./install_npm.sh --js-mode local --project-dir /path/to/app
#           ./install_npm.sh --js-mode tarball --project-dir /path/to/app
#           ./install_npm.sh --js-mode github|yarn|pnpm|pack|publish
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"
exec "$PY" "$DIR/install_lib.py" js "$@"
