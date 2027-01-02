#!/usr/bin/env bash
# Shuangji OCR Studio - pip library installer wrapper.
# Examples: ./install_pip.sh            (pip install . full wheel)
#           ./install_pip.sh --python-mode editable
#           ./install_pip.sh --python-mode wheel --out dist
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python3}"
exec "$PY" "$DIR/install_lib.py" python "$@"
