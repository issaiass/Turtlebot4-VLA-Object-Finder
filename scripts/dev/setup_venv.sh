#!/usr/bin/env bash
# Create the project virtualenv (.venv) and install the development requirements into it only.
# Nothing is installed into your system or user Python.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
if [[ ! -x .venv/bin/python ]]; then
    if python3 -m venv .venv 2>/dev/null; then
        echo "Created .venv with the standard venv module."
    else
        echo "The venv module is missing here; using virtualenv (installed only to create the venv)."
        python3 -m pip install --user --break-system-packages -q virtualenv
        python3 -m virtualenv .venv
    fi
fi
.venv/bin/python -m pip install -q -r scripts/dev/requirements-dev.txt
echo "Ready. Use .venv/bin/python for every project command."
