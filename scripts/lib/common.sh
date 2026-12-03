# Shared helpers for the workshop scripts. Source this file; do not execute it.

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
readonly ROOT
readonly GUI_CONTAINER=vlm-workshop-gui

# Print a runtime error and exit 1.
die() {
    printf '%s\n' "$*" >&2
    exit 1
}

# Print a command-line usage error and exit 2.
usage_error() {
    printf '%s\n' "$*" >&2
    exit 2
}

# Exit 2 unless the argument is a supported inference device.
validate_device() {
    case "$1" in
        cpu | gpu) ;;
        *) usage_error 'Device must be cpu or gpu.' ;;
    esac
}

# Fail unless the NVIDIA driver is visible, then print the GPU it reports.
require_nvidia() {
    command -v nvidia-smi >/dev/null || die 'GPU mode requires NVIDIA drivers (nvidia-smi not found).'
    nvidia-smi --query-gpu=name,driver_version --format=csv,noheader
}

# Fill the global array COMPOSE with the Compose command for a device.
select_compose() {
    local device="$1"
    COMPOSE=(docker compose -f "$ROOT/compose.yaml")
    if [[ "$device" == gpu ]]; then
        require_nvidia
        COMPOSE+=(-f "$ROOT/compose.gpu.yaml")
    fi
}
