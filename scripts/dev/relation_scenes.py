#!/usr/bin/env python3
"""Plan 4.2: labelled simulator frames for relation accuracy. Runs in the simulation container.

Two objects, a red box and a blue cylinder, are put at random places 2 to 4.5 m in front of the robot (Gazebo
`create` and `set_pose`; the robot does not move). The truth is the placement, not a judgement of the picture:
`left_right` is which object has the larger lateral offset (positive is the robot's left), `nearer` is the one with
the smaller distance along the optical axis. A scene is kept only when the two objects differ by at least 0.5 m in the
question's axis (so the answer is not a matter of opinion) and both show at least 150 pixels of their own colour.

  python3 relation_scenes.py OUT_DIR [SCENES]     # then copy OUT_DIR out of the container
The robot is put back at its spawn pose at the end (-3.0, -1.0, yaw 0).
"""
import json
import math
import random
import sys
import threading
from pathlib import Path

import cv2
import numpy as np
import rclpy

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from depth_accuracy import MOUNT_FORWARD_M, POSE  # noqa: E402
from synth_occlusion import SPAWN, Camera, gz, set_pose  # noqa: E402

SEED = 11
SCENES = 60
FORWARD_M = (2.0, 4.5)
LATERAL_M = (-1.1, 1.1)
MIN_GAP_M = 0.5
MIN_PIXELS = 150
OBJECTS = {  # name: (sdf geometry, colour, height)
    "rel_red_box": ("<box><size>0.5 0.5 0.6</size></box>", "0.85 0.05 0.05 1", 0.6),
    "rel_blue_cylinder": ("<cylinder><radius>0.25</radius><length>0.9</length></cylinder>", "0.05 0.1 0.9 1", 0.9)}


def make(name):
    gz("remove", "gz.msgs.Entity", f'name: "{name}" type: MODEL')
    geometry, colour, height = OBJECTS[name]
    sdf = (f'<sdf version="1.9"><model name="{name}"><static>true</static><pose>50 50 {height / 2} 0 0 0</pose>'
           f'<link name="link"><collision name="c"><geometry>{geometry}</geometry></collision>'
           f"<visual name=\"v\"><geometry>{geometry}</geometry><material><ambient>{colour}</ambient>"
           f"<diffuse>{colour}</diffuse></material></visual></link></model></sdf>")
    gz("create", "gz.msgs.EntityFactory", "sdf: " + json.dumps(sdf))


def mask(bgr, name):
    b, g, r = (bgr[:, :, i].astype(np.int32) for i in range(3))
    if name == "rel_red_box":
        return (r > 90) & (g * 10 < r * 4) & (b * 10 < r * 4)
    return (b > 90) & (r * 10 < b * 4) & (g * 10 < b * 5)


def main():
    out = Path(sys.argv[1])
    scenes = int(sys.argv[2]) if len(sys.argv) > 2 else SCENES
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    rclpy.init()
    camera = Camera()
    threading.Thread(target=rclpy.spin, args=(camera,), daemon=True).start()
    for name in OBJECTS:
        make(name)
    rx, ry, yaw = POSE
    set_pose("turtlebot4", x=rx, y=ry, z=0.02, yaw=yaw)
    labels, tries = [], 0
    while len(labels) < scenes and tries < scenes * 20:
        tries += 1
        spots = {name: (rng.uniform(*FORWARD_M), rng.uniform(*LATERAL_M)) for name in OBJECTS}
        (fa, la), (fb, lb) = spots["rel_red_box"], spots["rel_blue_cylinder"]
        if abs(fa - fb) < MIN_GAP_M or abs(la - lb) < MIN_GAP_M:
            continue
        for name, (forward, lateral) in spots.items():
            x = rx + (forward + MOUNT_FORWARD_M) * math.cos(yaw) - lateral * math.sin(yaw)
            y = ry + (forward + MOUNT_FORWARD_M) * math.sin(yaw) + lateral * math.cos(yaw)
            set_pose(name, x=x, y=y, z=OBJECTS[name][2] / 2, yaw=0.0)
        color, depth = camera.grab()
        pixels = {name: int(mask(color, name).sum()) for name in OBJECTS}
        if min(pixels.values()) < MIN_PIXELS:
            continue
        index = len(labels) + 1
        cv2.imwrite(str(out / f"r{index:03d}.png"), color)
        np.save(out / f"r{index:03d}_depth.npy", depth)
        labels.append({"frame": f"r{index:03d}", "red_box": {"forward_m": round(fa, ndigits=2),
                                                             "lateral_m": round(la, ndigits=2)},
                       "blue_cylinder": {"forward_m": round(fb, ndigits=2), "lateral_m": round(lb, ndigits=2)},
                       "left_right": "red box" if la > lb else "blue cylinder",  # the one on the robot's left
                       "nearer": "red box" if fa < fb else "blue cylinder", "pixels": pixels})
        print(index, labels[-1]["left_right"], labels[-1]["nearer"], flush=True)
    for name in OBJECTS:
        gz("remove", "gz.msgs.Entity", f'name: "{name}" type: MODEL')
    set_pose("turtlebot4", x=SPAWN[0], y=SPAWN[1], z=0.02, yaw=SPAWN[2])
    (out / "labels.json").write_text(json.dumps(labels, indent=1) + "\n")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
