#!/usr/bin/env bash
# Entry point for the workshop demo: set up the images and model, start, or stop.
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/../lib/common.sh"
cd "$ROOT"

usage() {
    cat <<'HELP'
Usage:
  bash scripts/runtime/workshop.sh setup [cpu|gpu]
  bash scripts/runtime/workshop.sh start [cpu|gpu]
  bash scripts/runtime/workshop.sh stop

setup builds the ROS image and pulls the VLM named by VLM_MODEL in .env (default qwen3-vl:4b-instruct) into the Ollama server.
start launches the real warehouse demo with the selected inference device (CPU default).
stop shuts down workshop modes and the optional Gazebo GUI container.
GPU mode requires NVIDIA drivers and Docker GPU support.
HELP
}

stop_demo() {
    docker compose -f "$ROOT/compose.yaml" --profile mock --profile simulation --profile external --profile search down
    if docker container inspect "$GUI_CONTAINER" >/dev/null 2>&1; then
        docker stop "$GUI_CONTAINER" >/dev/null
    fi
    echo 'Workshop demo stopped.'
}

setup_workshop() {
    local device="$1"
    local tool
    for tool in docker curl python3; do
        command -v "$tool" >/dev/null || die "Missing prerequisite: $tool"
    done
    docker compose version >/dev/null

    select_compose "$device"
    if [[ ! -f .env ]]; then
        cp .env.example .env
        echo 'Created .env from .env.example.'
    fi
    "${COMPOSE[@]}" --profile simulation config -q
    "${COMPOSE[@]}" --profile simulation build simulation
    local model
    model="$(grep -E '^VLM_MODEL=' .env | cut -d= -f2- || true)"
    model="${model:-qwen3-vl:4b-instruct}"
    if docker compose -f "$ROOT/compose.yaml" --profile simulation ps -q inference >/dev/null 2>&1 \
        && docker exec "$(docker compose -f "$ROOT/compose.yaml" --profile simulation ps -q inference 2>/dev/null)" \
            ollama list 2>/dev/null | awk '{print $1}' | grep -qxF "$model"; then
        echo "Model $model is already in the vlm-workshop-ollama volume: no download."
    else
        echo "Model $model is not in the volume yet: the first start downloads it (about 3 GB). Progress: docker compose logs -f inference"
    fi
    "${COMPOSE[@]}" --profile simulation up -d --wait --no-deps inference
    echo "Setup complete for $device mode. Start it with: bash scripts/runtime/workshop.sh start $device"
}

main() {
    local command="${1:-}"
    local device="${2:-cpu}"

    case "$command" in
        '' | -h | --help)
            usage
            exit 0
            ;;
        stop)
            (($# <= 1)) || usage_error 'stop takes no device argument.'
            stop_demo
            exit 0
            ;;
        setup | start) ;;
        *)
            printf 'Unknown command: %s\n' "$command" >&2
            usage >&2
            exit 2
            ;;
    esac

    if (($# > 2)); then
        printf 'Too many arguments.\n' >&2
        usage >&2
        exit 2
    fi
    validate_device "$device"

    if [[ "$command" == start ]]; then
        exec bash "$ROOT/scripts/runtime/run_demo.sh" --device "$device"
    fi
    setup_workshop "$device"
}

main "$@"
