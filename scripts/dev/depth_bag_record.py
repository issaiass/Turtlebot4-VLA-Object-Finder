#!/usr/bin/env python3
"""Plan 10.5: record a rosbag of the (simulated) OAK-D with known distances. Runs in the simulation container.

A 6 m wide panel is put at known distances in front of the camera with Gazebo `set_pose` (the same geometry as
depth_accuracy.py) while `ros2 bag record` writes an MCAP file. `truth.json` beside the bag lists, for each case, the
true distance, the panel angle, and the window of camera header stamps (ns) in which the frames belong to it; a first
case without the panel is the reference for the camera check. `depth_bag_replay.py` reads both back and measures the
error from the bag alone, with no simulator.

  python3 depth_bag_record.py OUT_DIR [X Y YAW_DEG]      # then copy OUT_DIR out of the container
For a real camera there is no simulator: put a flat target at measured distances, one `ros2 bag record` per distance,
and give the distance to the replay (docs/rosbag.md).
The robot is put back at its spawn pose at the end (-3.0, -1.0, yaw 0), and the tag board back where it was.
"""
import json
import math
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from depth_accuracy import MOUNT_FORWARD_M, POSE, THICKNESS_M, make_panel  # noqa: E402
from synth_occlusion import SPAWN, gz, set_pose  # noqa: E402

TOPICS = ["/camera/color/image_raw", "/camera/aligned_depth/image_raw", "/camera/color/camera_info", "/tf",
          "/tf_static"]
# the AprilTag board 2.2 m ahead of the default pose (config/tags.yaml): name, x, y, yaw
TAG = ("tag36h11_0", -0.8, -1.0, math.pi)
DISTANCES_M = (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0)
ANGLES_DEG = (0, 30)
SETTLE_S = 1.5  # the scene changed: frames before this are not counted
COLLECT_S = 2.5  # frames of one case
REFERENCE_S = 3.0
RECORDER_START_S = 3.0
STOP_SECONDS = 30.0


class Stamps(Node):
    """The header stamp (ns) of every depth frame, with the wall time it arrived."""

    def __init__(self):
        super().__init__("depth_bag_record")
        self.lock = threading.Lock()
        self.frames = []
        self.create_subscription(Image, "/camera/aligned_depth/image_raw", self.on_depth, qos_profile_sensor_data)

    def on_depth(self, msg):
        with self.lock:
            self.frames.append((time.time(), msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec))

    def window(self, since_wall):
        with self.lock:
            stamps = [ns for wall, ns in self.frames if wall >= since_wall]
        return (min(stamps), max(stamps), len(stamps)) if stamps else (None, None, 0)


def main():
    out = Path(sys.argv[1])
    x, y, yaw_deg = (float(v) for v in sys.argv[2:5]) if len(sys.argv) >= 5 else (POSE[0], POSE[1], POSE[2])
    out.mkdir(parents=True, exist_ok=True)
    bag = out / "bag"
    yaw = math.radians(yaw_deg)
    heading = (math.cos(yaw), math.sin(yaw))
    rclpy.init()
    node = Stamps()
    threading.Thread(target=rclpy.spin, args=(node,), daemon=True).start()
    make_panel()
    set_pose(TAG[0], x=60.0, y=60.0, z=0.0, yaw=TAG[3])  # it would stand in front of the panel beyond 2.2 m
    set_pose("depth_panel", x=50.0, y=50.0, z=1.25, yaw=0.0)
    set_pose("turtlebot4", x=x, y=y, z=0.02, yaw=yaw)
    recorder = subprocess.Popen(["ros2", "bag", "record", "--storage", "mcap", "--storage-preset-profile", "zstd_fast",
                                 "-o", str(bag), *TOPICS], start_new_session=True)
    time.sleep(RECORDER_START_S)
    cases = []
    time.sleep(SETTLE_S)
    began = time.time()
    time.sleep(REFERENCE_S)
    t0, t1, count = node.window(began)
    reference = {"t0_ns": t0, "t1_ns": t1, "frames": count}
    print("reference", reference, flush=True)
    origin = (x + MOUNT_FORWARD_M * heading[0], y + MOUNT_FORWARD_M * heading[1])
    for angle in ANGLES_DEG:
        for distance in DISTANCES_M:
            reach = distance + THICKNESS_M / 2
            set_pose("depth_panel", x=origin[0] + reach * heading[0], y=origin[1] + reach * heading[1], z=1.25,
                     yaw=yaw + math.radians(angle))
            time.sleep(SETTLE_S)
            began = time.time()
            time.sleep(COLLECT_S)
            t0, t1, count = node.window(began)
            cases.append({"distance_m": distance, "angle_deg": angle, "t0_ns": t0, "t1_ns": t1, "frames": count})
            print(angle, distance, count, flush=True)
    gz("remove", "gz.msgs.Entity", 'name: "depth_panel" type: MODEL')
    set_pose(TAG[0], x=TAG[1], y=TAG[2], z=0.0, yaw=TAG[3])
    set_pose("turtlebot4", x=SPAWN[0], y=SPAWN[1], z=0.02, yaw=SPAWN[2])
    recorder.send_signal(signal.SIGINT)
    try:
        recorder.wait(timeout=STOP_SECONDS)
    except subprocess.TimeoutExpired:
        recorder.kill()
    truth = {"pose": [x, y, yaw_deg], "mount_forward_m": MOUNT_FORWARD_M, "topics": TOPICS, "reference": reference,
             "cases": cases, "note": "simulation: distance is from the camera origin to the panel's front face"}
    (out / "truth.json").write_text(json.dumps(truth, indent=1) + "\n")
    rclpy.shutdown()


if __name__ == "__main__":
    main()
