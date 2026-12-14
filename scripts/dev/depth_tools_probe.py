#!/usr/bin/env python3
"""Plan 10.4: the three depth tools against the simulator, with the true distances known. Runs on the host.

The robot and a panel (or a low box) are placed with `gz service` inside the simulation container (no driving), then the
agent bridge is asked for `/depth/distance`, `/depth/clearance` and `/depth/objects`. The truth is the panel's front
face along the optical axis (camera origin: robot origin plus x -0.060 m); in the base frame it is `distance - 0.060`.

  python3 scripts/dev/depth_tools_probe.py OUT.json
The robot is put back at its spawn pose at the end (-3.0, -1.0, yaw 0).
"""
import json
import math
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = "http://127.0.0.1:8091"
POSE = (-3.0, -1.0, 90.0)  # a clear line of sight of 9 m facing +y (docs/depth_accuracy.md)
MOUNT_FORWARD_M = -0.060
SETTLE_S = 1.5  # a depth frame taken after the scene changed
DISTANCES_M = (0.6, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0)
LOW_BOX = (0.4, 0.4, 0.25)  # width, depth, height: below the camera (0.244 m) and above the floor band (0.08 m)
EXEC = ["docker", "compose", "exec", "-T", "simulation", "bash", "-lc"]


def token():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("AGENT_TOKEN="):
            return line.split("=", maxsplit=1)[1].strip()
    raise SystemExit("AGENT_TOKEN is not in .env")


def get(path, query=None):
    url = BRIDGE + path + ("?" + urllib.parse.urlencode(query) if query else "")
    request = urllib.request.Request(url, headers={"X-Agent-Token": token()})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.loads(reply.read())


def sim(script):
    return subprocess.run(EXEC + ["source /opt/ros/jazzy/setup.bash; " + script], capture_output=True, text=True,
                          cwd=ROOT, check=False).stdout


def gz_pose(name, *, x, y, z, yaw):
    sim(f'gz service -s /world/warehouse/set_pose --reqtype gz.msgs.Pose --reptype gz.msgs.Boolean '
        f'--timeout 3000 --req '
        f"'name: \"{name}\" position {{x: {x:.3f} y: {y:.3f} z: {z:.3f}}} "
        f"orientation {{z: {math.sin(yaw / 2):.5f} w: {math.cos(yaw / 2):.5f}}}'")


def make(name, *, width, depth, height):
    sim(f"gz service -s /world/warehouse/remove --reqtype gz.msgs.Entity --reptype gz.msgs.Boolean --timeout 3000 "
        f"--req 'name: \"{name}\" type: MODEL'")
    size = f"{depth} {width} {height}"
    sdf = (f'<sdf version="1.9"><model name="{name}"><static>true</static><pose>50 50 {height / 2} 0 0 0</pose>'
           f'<link name="link"><collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
           f'<visual name="v"><geometry><box><size>{size}</size></box></geometry></visual></link></model></sdf>')
    sim("gz service -s /world/warehouse/create --reqtype gz.msgs.EntityFactory --reptype gz.msgs.Boolean "
        f"--timeout 3000 --req {json.dumps('sdf: ' + json.dumps(sdf))}")


def main():
    out = Path(sys.argv[1])
    x, y, yaw_deg = POSE
    yaw = math.radians(yaw_deg)
    heading = (math.cos(yaw), math.sin(yaw))
    make("probe_panel", width=6.0, depth=0.05, height=2.5)
    make("probe_box", width=LOW_BOX[0], depth=LOW_BOX[1], height=LOW_BOX[2])
    gz_pose("turtlebot4", x=x, y=y, z=0.02, yaw=yaw)
    rows = []
    for kind, height in (("panel", 1.25), ("low box", LOW_BOX[2] / 2)):
        for distance in DISTANCES_M:
            depth_m = 0.025 if kind == "panel" else LOW_BOX[1] / 2
            reach = distance + MOUNT_FORWARD_M + depth_m
            gz_pose("probe_box" if kind == "low box" else "probe_panel", x=x + reach * heading[0],
                    y=y + reach * heading[1], z=height, yaw=yaw)
            gz_pose("probe_panel" if kind == "low box" else "probe_box", x=50.0, y=50.0, z=1.0, yaw=0.0)
            time.sleep(SETTLE_S)
            ahead = get("/depth/distance")["distance_m"]
            base_forward = distance + MOUNT_FORWARD_M
            checks = {}
            for reach_m in (0.5, 1.0, 2.0, 3.0):
                answer = get("/depth/clearance", {"meters": reach_m})
                checks[str(reach_m)] = {"clear": answer["clear"], "nearest_m": answer["nearest_m"],
                                        "expected_clear": base_forward > reach_m}
            rows.append({"object": kind, "camera_distance_m": distance,
                         "base_forward_m": round(base_forward, ndigits=3), "measure_distance_m": ahead,
                         "clearance": checks})
            print(kind, distance, ahead, {k: v["clear"] for k, v in checks.items()}, flush=True)
    sim("gz service -s /world/warehouse/remove --reqtype gz.msgs.Entity --reptype gz.msgs.Boolean --timeout 3000 "
        "--req 'name: \"probe_panel\" type: MODEL'")
    sim("gz service -s /world/warehouse/remove --reqtype gz.msgs.Entity --reptype gz.msgs.Boolean --timeout 3000 "
        "--req 'name: \"probe_box\" type: MODEL'")
    gz_pose("turtlebot4", x=-3.0, y=-1.0, z=0.02, yaw=0.0)
    out.write_text(json.dumps({"pose": list(POSE), "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
