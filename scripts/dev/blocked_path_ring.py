"""Plan 30-B.2: close a ring of boxes around a point of the simulator, so no path reaches it; or open the ring again.

Runs in the simulation container. World frame, metres.
Usage: blocked_path_ring.py create X Y YAW HALF    four boxes around X, Y, the inside HALF metres from the centre to
                                                   each wall, the ring turned by YAW
       blocked_path_ring.py remove
"""
import json
import math
import subprocess
import sys

WORLD = "/world/warehouse"
NAMES = ("bt_ring_n", "bt_ring_s", "bt_ring_e", "bt_ring_w")
THICK = 0.3


def gz(service, reqtype, request):
    return subprocess.run(
        ["gz", "service", "-s", f"{WORLD}/{service}", "--reqtype", reqtype, "--reptype", "gz.msgs.Boolean",
         "--timeout", "5000", "--req", request], capture_output=True, text=True).stdout.strip()


def create(x, y, yaw, half):
    reach = half + THICK / 2.0
    side = 2.0 * half + 2.0 * THICK
    # (name, offset along the ring's x, offset along its y, size x, size y)
    walls = (("bt_ring_n", 0.0, reach, side, THICK), ("bt_ring_s", 0.0, -reach, side, THICK),
             ("bt_ring_e", reach, 0.0, THICK, side), ("bt_ring_w", -reach, 0.0, THICK, side))
    for name, dx, dy, size_x, size_y in walls:
        wx = x + dx * math.cos(yaw) - dy * math.sin(yaw)
        wy = y + dx * math.sin(yaw) + dy * math.cos(yaw)
        size = f"{size_x} {size_y} 1.0"
        sdf = (f'<sdf version="1.9"><model name="{name}"><static>true</static><pose>{wx} {wy} 0.5 0 0 {yaw}</pose>'
               f'<link name="link"><collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
               f'<visual name="v"><geometry><box><size>{size}</size></box></geometry>'
               f'<material><ambient>1 0.2 0 1</ambient></material></visual></link></model></sdf>')
        print("create", name, gz("create", "gz.msgs.EntityFactory", "sdf: " + json.dumps(sdf)), flush=True)


def remove():
    for name in NAMES:
        print("remove", name, gz("remove", "gz.msgs.Entity", f'name: "{name}" type: MODEL'), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "create":
        create(*(float(v) for v in sys.argv[2:6]))
    else:
        remove()
