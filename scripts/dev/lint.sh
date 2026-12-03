#!/usr/bin/env bash
# Lint gate: pyflakes (errors, unused names), pycodestyle (lines over 120 columns),
# and the call-style rule (name literal arguments in calls with two or more arguments).
set -uo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
py="${PYTHON:-.venv/bin/python}"  # CI sets PYTHON to its own interpreter
status=0
echo "== pyflakes"
$py -m pyflakes src/vlm_nav/vlm_nav src/vlm_nav/test scripts audio || status=1
echo "== pycodestyle (E501, max 120)"
$py -m pycodestyle --max-line-length=120 --select=E501 src/vlm_nav/vlm_nav src/vlm_nav/test scripts audio || status=1
echo "== call style"
$py scripts/dev/check_call_style.py || status=1
exit $status
