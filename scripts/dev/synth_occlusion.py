#!/usr/bin/env python3
"""Plan 34-SD.1: labelled simulator frames of a partly hidden red chair. Runs in the simulation container.

The robot is placed (Gazebo set_pose, no driving) at viewpoints around the red chair, facing it, and a box is put
between them at several sideways offsets. At each viewpoint one frame is taken without the box (the reference) and
one per box position. The label is measured, not drawn by eye: the share of the reference chair pixels (red) that are
still red with the box in place. Colour and aligned depth are saved with the label.

  python3 synth_occlusion.py OUT_DIR [BEARING_DEG ...]   # then copy OUT_DIR out of the container; bearings: a trial run
The robot is put back at its spawn pose at the end (-3.0, -1.0, yaw 0).
"""
import json
import math
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

WORLD = "/world/warehouse"
CHAIR = (-1.0, 4.5)  # objects.yaml: demo_red_chair
SPAWN = (-3.0, -1.0, 0.0)
BEARINGS_DEG = (-150, -120, -90, -60, -30)  # chair to robot, measured from +x: the open floor south of the chair
DISTANCES_M = (2.0, 2.5, 3.0, 3.5)
YAW_JITTER = (-0.12, 0.12)
LATERAL_M = (-0.4, -0.25, -0.1, 0.0, 0.1, 0.25, 0.4)
OCCLUDERS = {"low_box": (0.62, 0.48, 0.6, "0.95 0.75 0.02 1"), "tall_panel": (0.5, 0.5, 1.3, "0.45 0.45 0.5 1")}
OCCLUDER_FROM_CHAIR_M = 0.8  # the box stands this far in front of the chair
SETTLE_S = 0.9
MIN_REFERENCE_PIXELS = 300  # the chair must be clearly in the reference frame


def gz(service, reqtype, request):
    out = subprocess.run(["gz", "service", "-s", f"{WORLD}/{service}", "--reqtype", reqtype, "--reptype",
                          "gz.msgs.Boolean", "--timeout", "3000", "--req", request], capture_output=True, text=True)
    return "true" in out.stdout


def set_pose(name, x, y, z, yaw):
    return gz("set_pose", "gz.msgs.Pose", f'name: "{name}" position {{x: {x:.3f} y: {y:.3f} z: {z:.3f}}} '
              f"orientation {{z: {math.sin(yaw / 2):.5f} w: {math.cos(yaw / 2):.5f}}}")


def make_occluder(kind):
    gz("remove", "gz.msgs.Entity", 'name: "synth_occ" type: MODEL')
    w, d, h, colour = OCCLUDERS[kind]
    size = f"{w} {d} {h}"
    sdf = (f'<sdf version="1.9"><model name="synth_occ"><static>true</static><pose>50 50 {h / 2} 0 0 0</pose>'
           f'<link name="link"><collision name="c"><geometry><box><size>{size}</size></box></geometry></collision>'
           f'<visual name="v"><geometry><box><size>{size}</size></box></geometry>'
           f"<material><ambient>{colour}</ambient><diffuse>{colour}</diffuse></material></visual></link></model></sdf>")
    gz("create", "gz.msgs.EntityFactory", "sdf: " + json.dumps(sdf))
    return h


class Camera(Node):
    def __init__(self):
        super().__init__("synth_occlusion")
        self.lock = threading.Lock()
        self.color = self.depth = None
        self.create_subscription(Image, "/camera/color/image_raw", self.on_color, qos_profile_sensor_data)
        self.create_subscription(Image, "/camera/aligned_depth/image_raw", self.on_depth, qos_profile_sensor_data)

    def on_color(self, msg):
        data = np.frombuffer(msg.data, np.uint8).reshape((msg.height, msg.width, -1))[:, :, :3]
        with self.lock:
            self.color = data[:, :, ::-1].copy() if msg.encoding.startswith("rgb") else data.copy()  # BGR

    def on_depth(self, msg):
        dtype = np.float32 if msg.encoding == "32FC1" else np.uint16
        depth = np.frombuffer(msg.data, dtype).reshape((msg.height, msg.width)).astype(np.float32)
        with self.lock:
            self.depth = depth / (1000.0 if dtype is np.uint16 else 1.0)

    def grab(self):
        """A frame taken after the scene settled: forget what arrived, wait, take the next pair."""
        with self.lock:
            self.color = self.depth = None
        end = time.time() + 10.0
        time.sleep(SETTLE_S)
        while time.time() < end:
            with self.lock:
                if self.color is not None and self.depth is not None:
                    return self.color.copy(), self.depth.copy()
            time.sleep(0.05)
        raise RuntimeError("no camera frame")


def red_mask(bgr):
    b, g, r = (bgr[:, :, i].astype(np.int32) for i in range(3))
    return (r > 90) & (g * 10 < r * 4) & (b * 10 < r * 4)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    rclpy.init()
    camera = Camera()
    threading.Thread(target=rclpy.spin, args=(camera,), daemon=True).start()
    labels = []
    count = 0
    bearings = tuple(int(v) for v in sys.argv[2:]) or BEARINGS_DEG
    for kind in OCCLUDERS:
        height = make_occluder(kind)
        for bearing in bearings:
            for distance in DISTANCES_M:
                for jitter in YAW_JITTER:
                    angle = math.radians(bearing)
                    rx, ry = CHAIR[0] + distance * math.cos(angle), CHAIR[1] + distance * math.sin(angle)
                    yaw = math.atan2(CHAIR[1] - ry, CHAIR[0] - rx) + jitter
                    set_pose("synth_occ", x=50.0, y=50.0, z=height / 2, yaw=0.0)
                    set_pose("turtlebot4", x=rx, y=ry, z=0.02, yaw=yaw)
                    reference, _ = camera.grab()
                    chair = red_mask(reference)
                    if chair.sum() < MIN_REFERENCE_PIXELS:
                        continue
                    ys, xs = np.nonzero(chair)
                    box = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
                    toward = (math.cos(angle), math.sin(angle))  # chair to robot
                    for lateral in LATERAL_M:
                        ox = CHAIR[0] + OCCLUDER_FROM_CHAIR_M * toward[0] - lateral * toward[1]
                        oy = CHAIR[1] + OCCLUDER_FROM_CHAIR_M * toward[1] + lateral * toward[0]
                        set_pose("synth_occ", x=ox, y=oy, z=height / 2, yaw=yaw)
                        color, depth = camera.grab()
                        visible = float(red_mask(color)[chair].mean())  # share of the reference chair still red
                        count += 1
                        name = f"s{count:04d}"
                        cv2.imwrite(str(out / f"{name}.png"), color)
                        np.save(out / f"{name}_depth.npy", depth)
                        robot = [round(rx, ndigits=3), round(ry, ndigits=3), round(yaw, ndigits=3)]
                        labels.append({"frame": name, "occluder": kind, "robot": robot, "distance_m": distance,
                                       "lateral_m": lateral, "reference_pixels": int(chair.sum()), "chair_box": box,
                                       "visible_share": round(visible, ndigits=3)})
                        print(name, kind, bearing, distance, lateral, round(visible, ndigits=2), flush=True)
    gz("remove", "gz.msgs.Entity", 'name: "synth_occ" type: MODEL')
    set_pose("turtlebot4", x=SPAWN[0], y=SPAWN[1], z=0.02, yaw=SPAWN[2])
    (out / "labels.json").write_text(json.dumps(labels, indent=1) + "\n")
    print("frames", count)
    rclpy.shutdown()


if __name__ == "__main__":
    main()
