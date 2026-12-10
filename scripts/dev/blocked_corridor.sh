#!/usr/bin/env bash
# Plan 31-RP.1: put a wall across the robot's planned route in the simulator, measure the planner's answer, and remove it.
# Usage:  scripts/dev/blocked_corridor.sh place    (choose the spot, place the box, measure the route)
#         scripts/dev/blocked_corridor.sh remove   (take the box out of the world)
# The robot is not moved: only planning requests and a static box in the simulator are used.
set -euo pipefail
cd "$(dirname "$0")/../.."
COMPOSE=(docker compose -f compose.yaml)
WORLD=/world/warehouse
OUT="${BLOCKED_OUT:-/tmp/claude-1000/blocked_corridor}"
mkdir -p "$OUT"

case "${1:-}" in
  place)
    "${COMPOSE[@]}" cp scripts/dev/blocked_corridor.py application:/tmp/blocked_corridor.py >/dev/null
    WORLD_POSE="$(python3 scripts/dev/blocked_corridor_world_pose.py)"
    "${COMPOSE[@]}" exec -T application bash -lc "rm -f /tmp/blocker.json; source /opt/ros/jazzy/setup.bash; python3 /tmp/blocked_corridor.py choose --zone '${BLOCKED_ZONE:-central crossing}' --world-pose $WORLD_POSE --at ${BLOCKED_AT:-1.5} --length ${BLOCKED_LENGTH:-1.5} --out /tmp/blocker.json"
    "${COMPOSE[@]}" cp application:/tmp/blocker.json "$OUT/blocker.json" >/dev/null
    python3 - "$OUT/blocker.json" "$WORLD" > "$OUT/boxes.sh" <<'PY'
import json, shlex, sys
blocker = json.load(open(sys.argv[1]))
world = sys.argv[2]
for box in blocker["boxes"]:
    x, y = box["point"]
    sx, sy, sz = box["size"]
    size = f"{sx} {sy} {sz}"
    sdf = (f'<sdf version="1.9"><model name="{box["name"]}"><static>true</static>'
           f'<pose>{x} {y} 0.5 0 0 {box["yaw"]}</pose><link name="link">'
           f'<collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
           f'<visual name="v"><geometry><box><size>{size}</size></box></geometry>'
           f'<material><ambient>1 0.2 0 1</ambient></material></visual></link></model></sdf>')
    request = "sdf: " + json.dumps(sdf)
    command = (f"gz service -s {world}/create --reqtype gz.msgs.EntityFactory --reptype gz.msgs.Boolean "
               f"--timeout 5000 --req {shlex.quote(request)}")
    print(command)
PY
    while IFS= read -r command; do
      "${COMPOSE[@]}" exec -T simulation bash -lc "source /opt/ros/jazzy/setup.bash; $command" < /dev/null
    done < "$OUT/boxes.sh"
    echo "placed $(wc -l < "$OUT/boxes.sh") boxes"
    "${COMPOSE[@]}" cp "$OUT/blocker.json" application:/tmp/blocker.json >/dev/null
    "${COMPOSE[@]}" exec -T application bash -lc 'source /opt/ros/jazzy/setup.bash; python3 /tmp/blocked_corridor.py measure --blocker /tmp/blocker.json --out /tmp/blocked_result.json'
    "${COMPOSE[@]}" cp application:/tmp/blocked_result.json "$OUT/result.json" >/dev/null
    echo "saved in $OUT"
    ;;
  remove)
    for name in rp_wall_0 rp_wall_1 rp_barrier; do
      "${COMPOSE[@]}" exec -T simulation bash -lc "source /opt/ros/jazzy/setup.bash; gz service -s $WORLD/remove --reqtype gz.msgs.Entity --reptype gz.msgs.Boolean --timeout 5000 --req 'name: \"$name\" type: MODEL'"
    done
    ;;
  *)
    echo "usage: $0 place|remove" >&2
    exit 2
    ;;
esac
