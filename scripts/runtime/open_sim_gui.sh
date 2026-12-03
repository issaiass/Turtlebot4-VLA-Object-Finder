#!/usr/bin/env bash
# Run a GUI-only container that uses the same baked assets as the simulation server.
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/../lib/common.sh"
cd "$ROOT"

require_desktop_session() {
    if [[ -z "${DISPLAY:-}" ]]; then
        die 'Run this script from a terminal in your Linux desktop session (DISPLAY is unset).'
    fi
    if [[ ! -f "$XAUTHORITY_FILE" ]]; then
        die 'Set XAUTHORITY to the readable X11 authorization file for this desktop session.'
    fi
}

# The Gazebo partition must match the server's, which depends on the server's user and host.
server_partition() {
    docker compose --profile simulation exec -T simulation sh -c \
        'printf "%s" "${GZ_PARTITION:-$(hostname):$(id -un)}"'
}

main() {
    XAUTHORITY_FILE="${XAUTHORITY:-$HOME/.Xauthority}"
    require_desktop_session

    local partition image
    partition="$(server_partition)"
    image="$(docker compose --profile simulation images -q simulation)"
    [[ -n "$image" ]] || die 'Start the Docker simulation first.'

    echo "Connecting Gazebo GUI to partition: $partition"
    # The GUI container sees the same mesh and texture paths as the server.
    # X11 authorization is mounted read-only; no xhost access relaxation is needed.
    exec docker run --rm --init --network host --name "$GUI_CONTAINER" \
        --memory 768m --memory-swap 768m \
        --env DISPLAY --env XAUTHORITY=/tmp/workshop.xauthority \
        --env "GZ_PARTITION=$partition" --env GZ_IP=127.0.0.1 \
        --env LIBGL_ALWAYS_SOFTWARE=1 --env GALLIUM_DRIVER=llvmpipe \
        --env QT_QPA_PLATFORM=xcb --env QT_XCB_GL_INTEGRATION=xcb_glx \
        --env __GLX_VENDOR_LIBRARY_NAME=mesa \
        --mount "type=bind,src=$ROOT/src/vlm_nav_sim/config/warehouse_gui.config,dst=/tmp/workshop-gui.config,readonly" \
        --mount type=bind,src=/tmp/.X11-unix,dst=/tmp/.X11-unix,readonly \
        --mount "type=bind,src=$XAUTHORITY_FILE,dst=/tmp/workshop.xauthority,readonly" \
        "$image" gz sim -g --render-engine-gui ogre --gui-config /tmp/workshop-gui.config "$@"
}

main "$@"
