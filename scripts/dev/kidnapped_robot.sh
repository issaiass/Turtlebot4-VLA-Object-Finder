#!/usr/bin/env bash
# The kidnapped-robot test (plan 37-K, docs/kidnapped_robot.md), in a throwaway container with no network: simulator and
# navigation stack together, isolated from the workshop stack and its robot. Every call boots a fresh stack.
# Usage:  scripts/dev/kidnapped_robot.sh OUT.jsonl SET...     sets: standing straight driving global tags
# Run the mission sets (standing straight driving) before global and tags, or in a call of their own: in the run of
# 2026-12-16, Nav2 aborted every goal that came after the relocalization sets. Trials are appended to OUT.jsonl.
# KIDNAP_CODE=src/vlm_nav runs the probe on the mission code in that directory instead of the code built into the image.
# PROBE=agent_arrival_probe.py runs that probe of this folder instead (sets: healthy standing driving, see its docstring).
# VLM_SCAN_CHECK=0 starts the probe's gateway without the lidar check: the baseline of the arrival checks.
# EXTRA_FILES="moving_obstacle_mover.py" copies those files of scripts/dev next to the probe in the container.
# NAV_OVERLAY=src puts the vlm_nav package and the launch and config files of vlm_nav_bringup from that source tree over
# the ones built into the image, BEFORE the stack starts (KIDNAP_CODE only reaches the probe). NAV_ARGS="nav_pose:=ekf"
# is added to the navigation launch command (plan 37-F).
set -euo pipefail
if [ $# -lt 2 ]; then
  echo "usage: $0 OUT.jsonl SET..." >&2
  exit 2
fi
out="$1"; shift
here="$(cd "$(dirname "$0")" && pwd)"
image="${KIDNAP_IMAGE:-vlm-workshop-ros:local}"
name="vlm-kidnapped-robot-$$"
docker run -d --name "$name" --network none --memory 4g --shm-size 256m --init \
  -e ROS_DOMAIN_ID=77 -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp -e FASTRTPS_DEFAULT_PROFILES_FILE=/etc/fastdds_local.xml \
  -e ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT -e GZ_IP=127.0.0.1 -e SOFTWARE_RENDERING=1 \
  -e AGENT_TOKEN=throwaway -e AGENT_PORT=8091 --entrypoint sleep "$image" infinity >/dev/null
trap 'docker rm -f "$name" >/dev/null' EXIT
if [ -n "${NAV_OVERLAY:-}" ]; then
  site="/ws/install/vlm_nav/lib/python3.12/site-packages"
  share="/ws/install/vlm_nav_bringup/share/vlm_nav_bringup"
  docker cp "$NAV_OVERLAY/vlm_nav/vlm_nav/." "$name:$site/vlm_nav/"
  docker cp "$NAV_OVERLAY/vlm_nav_bringup/launch/." "$name:$share/launch/"
  docker cp "$NAV_OVERLAY/vlm_nav_bringup/config/." "$name:$share/config/"
fi
docker exec -d "$name" /entrypoint.sh bash -c 'ros2 launch vlm_nav_sim sim.launch.py > /tmp/sim.log 2>&1'
sleep 50
docker exec -d "$name" /entrypoint.sh bash -c "ros2 launch vlm_nav_bringup navigation.launch.py ${NAV_ARGS:-} > /tmp/nav.log 2>&1"
sleep 70
probe="${PROBE:-kidnapped_robot.py}"
docker cp "$here/kidnapped_robot.py" "$name:/tmp/kidnapped_robot.py"
if [ "$probe" != kidnapped_robot.py ]; then
  docker cp "$here/$probe" "$name:/tmp/$probe"
fi
for extra in ${EXTRA_FILES:-}; do  # more files of this folder for the probe, copied to /tmp (plan 32-C: the box mover)
  docker cp "$here/$extra" "$name:/tmp/$extra"
done
docker exec "$name" mkdir /tmp/code
if [ -n "${KIDNAP_CODE:-}" ]; then
  docker cp "$KIDNAP_CODE/vlm_nav" "$name:/tmp/code/vlm_nav"
fi
status=0
docker exec -e CONTROLLER="${CONTROLLER:-rpp}" -e REPEATS="${REPEATS:-1}" -e ONLY_MOVES="${ONLY_MOVES:-}" -e VLM_SCAN_CHECK="${VLM_SCAN_CHECK:-1}" \
  -e PROBE_FILE="$probe" "$name" /entrypoint.sh \
  bash -c 'PYTHONPATH=/tmp/code:$PYTHONPATH exec python3 -u "/tmp/$PROBE_FILE" run /tmp/trials.jsonl "$@"' \
  probe "$@" || status=$?
docker cp "$name:/tmp/nav.log" "$out.nav.log" 2>/dev/null || true  # the stack's own log, for a run that went wrong
docker cp "$name:/tmp/trials.jsonl" "$out.part"
cat "$out.part" >> "$out"
rm "$out.part"
# The probe can abort while ROS shuts down, after the last trial is written; the trial count is what matters.
echo "probe exit status $status; $(wc -l < "$out") trials in $out"
