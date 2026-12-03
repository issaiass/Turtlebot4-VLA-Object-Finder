#!/usr/bin/env bash
# Select the inference backend without resetting an existing simulation or localization.
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/../lib/common.sh"
cd "$ROOT"

usage() {
    cat <<'HELP'
Usage: bash scripts/runtime/run_demo.sh [--device cpu|gpu]
  --device cpu  CPU-only inference (default).
  --device gpu  NVIDIA CUDA inference; requires driver and Docker GPU access.
The ROS image and the Ollama model must already be prepared with
bash scripts/runtime/workshop.sh setup. Existing ROS services retain
their current image and robot pose. Stop all demo modes before switching from mock.
HELP
}

# Print the WEB_PORT that Compose resolves for the application service.
web_port() {
    "${COMPOSE[@]}" --profile simulation config --format json | python3 -c '
import json, sys
command = json.load(sys.stdin)["services"]["application"]["command"]
print(next(arg.split(":=", 1)[1] for arg in command if arg.startswith("web_port:=")))'
}

# Refuse to run while the mock or external owner of the ROS graph is running.
refuse_other_modes() {
    local service
    for service in mock external; do
        if [[ -n "$(docker compose -f "$ROOT/compose.yaml" --profile "$service" ps --status running -q "$service")" ]]; then
            die "Stop the running $service mode before starting simulation."
        fi
    done
}

# A backend switch must not interrupt a running request or robot motion.
ensure_application_idle() {
    local port state
    if [[ -z "$(docker compose -f "$ROOT/compose.yaml" --profile simulation ps --status running -q application)" ]]; then
        return 0
    fi
    port="$(web_port)"
    state="$(curl -fsS --max-time 5 "http://127.0.0.1:$port/status")" ||
        die 'Cannot confirm application idle; backend switch aborted.'
    python3 -c '
import json, sys
status = json.load(sys.stdin)
sys.exit(0 if not status.get("busy", True) and status.get("stationary", False) else 1)' <<<"$state" ||
        die 'A demo operation is active or the robot is moving. Cancel it and wait for confirmation, then retry.'
}

main() {
    local device=cpu
    while (($#)); do
        case "$1" in
            --device)
                (($# >= 2)) || { usage >&2; exit 2; }
                device="$2"
                shift 2
                ;;
            -h | --help)
                usage
                exit 0
                ;;
            *)
                printf 'Unknown argument: %s\n' "$1" >&2
                usage >&2
                exit 2
                ;;
        esac
    done

    validate_device "$device"
    select_compose "$device"
    refuse_other_modes
    ensure_application_idle

    "${COMPOSE[@]}" --profile simulation up -d --no-deps inference
    "${COMPOSE[@]}" --profile simulation up -d --no-recreate simulation application gateway audio
    echo "Started $device inference and the speech service. Open http://127.0.0.1:$(web_port) and wait for ready status."
    echo "Voice input needs the speech service healthy; the page still works without it (the mic button says unavailable)."
}

main "$@"
