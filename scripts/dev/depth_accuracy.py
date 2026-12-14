#!/usr/bin/env python3
"""Plan 10.3: depth error against known distances in the simulator. Runs in the simulation container.

A flat panel (6 m wide, 2.5 m high) is put in front of the camera at a known distance and angle. The distance is
exact: the robot is placed with Gazebo set_pose (no driving, so no localization error), the camera origin is the robot
origin plus the mount (base_link to the optical frame: x -0.060 m), and the panel's front face is `distance` metres from
that origin along the optical axis. Per distance and panel angle, several frames are read at the image centre
(median of a 21 x 21 pixel patch just above the image centre row) and through `perception.project_box` (the value the
agent uses), and compared with the truth. A frame without the panel first checks that nothing else is in the way.

  python3 depth_accuracy.py OUT.json [X Y YAW_DEG]   # default pose below; then copy OUT.json out of the container
The robot is put back at its spawn pose at the end (-3.0, -1.0, yaw 0).
"""
import json
import math
import sys
import threading
from pathlib import Path

import numpy as np
import rclpy

sys.path[:0] = [str(Path(__file__).resolve().parent), "/ws/src/vlm_nav"]
from synth_occlusion import SPAWN, Camera, gz, set_pose  # noqa: E402

POSE = (-3.0, -1.0, 0.0)  # robot x, y, yaw (rad): a clear line of sight of 8 m or more is checked per run
MOUNT_FORWARD_M = -0.060  # base_link to the optical frame, forward component (tf2_echo, 2026-12-13)
DISTANCES_M = (0.3, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0)
ANGLES_DEG = (0, 30, 60)  # panel turned about the vertical axis; the optical axis meets it at the same distance
FRAMES = 5
PATCH = 10  # half width of the centre patch, pixels
INTRINSIC = (221.765, 221.765, 160.0, 120.0)  # fx, fy, cx, cy of the 320 x 240 simulated camera
THICKNESS_M = 0.05


def make_panel():
    gz("remove", "gz.msgs.Entity", 'name: "depth_panel" type: MODEL')
    size = f"{THICKNESS_M} 6.0 2.5"
    sdf = ('<sdf version="1.9"><model name="depth_panel"><static>true</static><pose>50 50 1.25 0 0 0</pose>'
           f'<link name="link"><collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
           f'<visual name="v"><geometry><box><size>{size}</size></box></geometry>'
           '<material><ambient>0.6 0.6 0.6 1</ambient><diffuse>0.6 0.6 0.6 1</diffuse></material></visual>'
           "</link></model></sdf>")
    gz("create", "gz.msgs.EntityFactory", "sdf: " + json.dumps(sdf))


def patch_median(depth):
    h, w = depth.shape
    block = depth[h // 2 - 2 * PATCH:h // 2 + 1, w // 2 - PATCH:w // 2 + PATCH + 1]  # above the horizon: no floor
    good = block[np.isfinite(block) & (block > 0)]
    return (float(np.median(good)) if good.size else None), good.size / block.size


def project(depth):
    from vlm_nav.perception import project_box
    h, w = depth.shape
    try:
        # a box on the panel above the horizon: below it the floor, nearer than the panel, is in the box and the
        # depth rule rightly refuses it (the first run, 4 m and beyond, with a centred box)
        value = float(project_box((w // 2 - 3 * PATCH, h // 2 - 3 * PATCH, w // 2 + 3 * PATCH, h // 2), depth,
                                  INTRINSIC)[2])
        return value, ""
    except Exception as error:  # noqa: BLE001 - recorded with its reason
        return None, f"{type(error).__name__}: {error}"


def main():
    out = Path(sys.argv[1])
    x, y, yaw_deg = (float(v) for v in sys.argv[2:5]) if len(sys.argv) >= 5 else (POSE[0], POSE[1], 0.0)
    yaw = math.radians(yaw_deg)
    heading = (math.cos(yaw), math.sin(yaw))
    rclpy.init()
    camera = Camera()
    threading.Thread(target=rclpy.spin, args=(camera,), daemon=True).start()
    make_panel()
    set_pose("depth_panel", x=50.0, y=50.0, z=1.25, yaw=0.0)
    set_pose("turtlebot4", x=x, y=y, z=0.02, yaw=yaw)
    _, empty = camera.grab()
    clear_m, _ = patch_median(empty)
    print("line of sight without the panel:", clear_m, flush=True)
    origin = (x + MOUNT_FORWARD_M * heading[0], y + MOUNT_FORWARD_M * heading[1])
    rows = []
    for angle in ANGLES_DEG:
        for distance in DISTANCES_M:
            centre = (origin[0] + (distance + THICKNESS_M / 2) * heading[0],
                      origin[1] + (distance + THICKNESS_M / 2) * heading[1])
            set_pose("depth_panel", x=centre[0], y=centre[1], z=1.25, yaw=yaw + math.radians(angle))
            patch, project_values, reasons, valid = [], [], [], []
            for _ in range(FRAMES):
                _, depth = camera.grab()
                value, share = patch_median(depth)
                patch.append(value)
                valid.append(share)
                value, reason = project(depth)
                project_values.append(value)
                reasons.append(reason)
            rows.append({"distance_m": distance, "angle_deg": angle, "patch_m": patch,
                         "project_box_m": project_values, "project_box_reason": sorted(set(reasons) - {""}),
                         "valid_share": [round(v, ndigits=3) for v in valid]})
            print(angle, distance, patch, flush=True)
    gz("remove", "gz.msgs.Entity", 'name: "depth_panel" type: MODEL')
    set_pose("turtlebot4", x=SPAWN[0], y=SPAWN[1], z=0.02, yaw=SPAWN[2])
    out.write_text(json.dumps({"pose": [x, y, yaw_deg], "line_of_sight_m": clear_m, "rows": rows}, indent=1) + "\n")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
