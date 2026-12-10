#!/usr/bin/env bash
# Start the stack only if the images match the signed manifest (plan task 27-U.2).
# Usage: scripts/runtime/start_verified.sh [docker compose arguments, default: up -d]
# Sign after a build:  PYTHONPATH=src/vlm_nav python3 -m vlm_nav.image_signing sign --key ~/.config/vlm-release/id_ed25519
set -euo pipefail
cd "$(dirname "$0")/../.."
PYTHONPATH=src/vlm_nav python3 -m vlm_nav.image_signing verify || {
  echo "Refusing to start: sign the images you trust first (see docs/update_path.md)." >&2
  exit 1
}
if [ "$#" -eq 0 ]; then set -- up -d; fi
exec docker compose -f compose.yaml -f compose.gpu.yaml --profile simulation --profile search "$@"
