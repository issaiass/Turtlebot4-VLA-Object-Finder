#!/usr/bin/env bash
# Source the ROS underlay and the workspace overlay, then run the command.
# `set -u` is not used: the ROS setup scripts read variables that may be unset.
set -eo pipefail
source /opt/ros/jazzy/setup.bash
source /ws/install/setup.bash

if [[ "${SOFTWARE_RENDERING:-0}" == "1" ]]; then
    export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
    exec xvfb-run -a -s '-screen 0 640x480x24' "$@"
fi
exec "$@"
