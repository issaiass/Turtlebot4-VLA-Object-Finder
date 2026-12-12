"""Plan 30-D.1: move a box across the floor of the simulator. Runs in the simulation container.

Creates the model, waits `delay` seconds, moves it in a straight line from START to END at `speed`, leaves it at the
end for `hold` seconds, and removes it. The position follows the wall clock, so a slow update only makes it jerkier.
World frame of the simulator, metres. Usage: moving_obstacle_mover.py SX SY EX EY SPEED DELAY HOLD
"""
import json
import math
import subprocess
import sys
import time

WORLD = "/world/warehouse"
NAME = "mo_person"
SIZE = (0.5, 0.5, 1.7)  # a person standing: the lidar plane at 0.2 m sees a 0.5 m wide column


def gz(service, reqtype, request):
    return subprocess.run(
        ["gz", "service", "-s", f"{WORLD}/{service}", "--reqtype", reqtype, "--reptype", "gz.msgs.Boolean",
         "--timeout", "3000", "--req", request], capture_output=True, text=True).stdout.strip()


def place(x, y):
    return gz("set_pose", "gz.msgs.Pose", f'name: "{NAME}" position {{x: {x:.3f} y: {y:.3f} z: {SIZE[2] / 2:.3f}}}')


def main():
    sx, sy, ex, ey, speed, delay, hold = (float(v) for v in sys.argv[1:8])
    size = " ".join(str(v) for v in SIZE)
    sdf = (f'<sdf version="1.9"><model name="{NAME}"><static>true</static><pose>{sx} {sy} {SIZE[2] / 2} 0 0 0</pose>'
           f'<link name="link"><collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
           f'<visual name="v"><geometry><box><size>{size}</size></box></geometry>'
           f'<material><ambient>0.9 0.1 0.6 1</ambient></material></visual></link></model></sdf>')
    print("create", gz("create", "gz.msgs.EntityFactory", "sdf: " + json.dumps(sdf)), flush=True)
    length = math.hypot(ex - sx, ey - sy)
    time.sleep(delay)
    begun = time.monotonic()
    updates = 0
    while True:
        travelled = min((time.monotonic() - begun) * speed, length)
        fraction = travelled / length
        place(sx + (ex - sx) * fraction, sy + (ey - sy) * fraction)
        updates += 1
        if travelled >= length:
            break
    print(f"moved {length:.2f} m in {time.monotonic() - begun:.1f} s, {updates} updates", flush=True)
    time.sleep(hold)
    print("remove", gz("remove", "gz.msgs.Entity", f'name: "{NAME}" type: MODEL'), flush=True)


if __name__ == "__main__":
    main()
