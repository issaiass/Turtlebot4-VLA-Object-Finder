#!/usr/bin/env python3
"""Plan 10.5: measure depth error from a recorded rosbag alone, and run the camera check on it. No simulator.

Reads the MCAP bag with rosbag2_py (it needs a ROS 2 Python, so run it in the ROS container or on the robot's PC), takes
the depth frames of each case, and reports for each: the median of a 21 x 21 pixel patch above the image centre row, and
the value the agent uses (perception.project_box on a box in the same place), against the true distance. The camera
check (docs/camera_check.md) is run on the reference frames, with the intrinsics from the bag's camera info and the
transform from its TF.

  python3 depth_bag_replay.py BAG_DIR TRUTH.json OUT.json                  # stamp windows (depth_bag_record.py)
  python3 depth_bag_replay.py BAG_DIR --distance 1.5 [--angle 0] OUT.json  # one distance, the whole bag (a real camera)
Add --expected camera.yaml to use another camera's expected values for the check.
"""
import argparse
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav import camera_check  # noqa: E402
from vlm_nav.perception import project_box  # noqa: E402

PATCH = 10  # half width, pixels; as depth_accuracy.py
DEPTH_TOPIC = "/camera/aligned_depth/image_raw"
INFO_TOPIC = "/camera/color/camera_info"
BASE_FRAME = "base_link"


def stamp_ns(msg):
    return msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec


def read_bag(path):
    """(depth frames as (stamp_ns, metres array), camera info, the TF buffer) from an MCAP bag."""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    from tf2_ros import Buffer

    reader = rosbag2_py.SequentialReader()
    reader.open(rosbag2_py.StorageOptions(uri=str(path), storage_id="mcap"),
                rosbag2_py.ConverterOptions(input_serialization_format="cdr", output_serialization_format="cdr"))
    types = {topic.name: topic.type for topic in reader.get_all_topics_and_types()}
    buffer = Buffer()
    frames, info = [], None
    while reader.has_next():
        topic, data, _ = reader.read_next()
        if topic not in types:
            continue
        msg = deserialize_message(data, get_message(types[topic]))
        if topic == DEPTH_TOPIC:
            dtype = np.float32 if msg.encoding == "32FC1" else np.uint16
            image = np.frombuffer(msg.data, dtype).reshape((msg.height, msg.width)).astype(np.float32)
            frames.append((stamp_ns(msg), image / (1000.0 if dtype is np.uint16 else 1.0), msg.header.frame_id))
        elif topic == INFO_TOPIC and info is None:
            info = msg
        elif topic in ("/tf", "/tf_static"):
            for transform in msg.transforms:
                (buffer.set_transform_static if topic == "/tf_static" else buffer.set_transform)(transform, "bag")
    return frames, info, buffer


def patch_median(depth):
    h, w = depth.shape
    block = depth[h // 2 - 2 * PATCH:h // 2 + 1, w // 2 - PATCH:w // 2 + PATCH + 1]
    good = block[np.isfinite(block) & (block > 0)]
    return float(np.median(good)) if good.size else None


def agent_value(depth, intrinsic):
    h, w = depth.shape
    try:
        return float(project_box((w // 2 - 3 * PATCH, h // 2 - 3 * PATCH, w // 2 + 3 * PATCH, h // 2), depth,
                                 intrinsic)[2])
    except Exception:  # noqa: BLE001 - a refusal is a missing value here
        return None


def error_mm(values, truth_m):
    got = [v for v in values if v is not None]
    return (statistics.median(got) - truth_m) * 1000.0 if got else None


def in_window(frames, t0, t1):
    return [image for stamp, image, _ in frames if t0 is None or (t0 <= stamp <= t1)]


def camera_result(frames, info, buffer, window, expected):
    """The camera check on the frames of the reference window; None when the bag lacks what it needs."""
    from rclpy.time import Time

    images = in_window(frames, *window)[:3]
    if not images or info is None:
        return None
    try:
        t = buffer.lookup_transform(BASE_FRAME, frames[0][2], Time()).transform
        matrix = camera_check.transform_matrix((t.translation.x, t.translation.y, t.translation.z),
                                               (t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w))
    except Exception:  # noqa: BLE001 - no transform in the bag: the check says so
        matrix = None
    depth = np.nanmedian(np.stack(images), axis=0)
    return camera_check.run_check(expected, k=list(info.k), width=info.width, height=info.height,
                                  base_to_camera=matrix, depth=depth, checked_at="replay")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("bag")
    parser.add_argument("truth", nargs="?", help="truth.json from depth_bag_record.py")
    parser.add_argument("out")
    parser.add_argument("--distance", type=float, help="one case: the true distance of the whole bag (metres)")
    parser.add_argument("--angle", type=float, default=0.0)
    parser.add_argument("--expected", default=str(ROOT / "src/vlm_nav_bringup/config/camera.yaml"))
    args = parser.parse_args()
    if args.distance is None and args.truth is None:
        parser.error("give truth.json, or --distance")
    if args.distance is not None and args.truth is not None:  # the optional TRUTH slot took the output path
        parser.error("with --distance give only BAG and OUT")
    frames, info, buffer = read_bag(args.bag)
    if not frames or info is None:
        raise SystemExit("the bag has no depth frames or no camera info")
    intrinsic = (info.k[0], info.k[4], info.k[2], info.k[5])
    if args.distance is not None:
        cases, reference = [{"distance_m": args.distance, "angle_deg": args.angle, "t0_ns": None, "t1_ns": None}], None
    else:
        truth = json.loads(Path(args.truth).read_text(encoding="utf-8"))
        cases, reference = truth["cases"], truth.get("reference")
    rows = []
    for case in cases:
        images = in_window(frames, case["t0_ns"], case["t1_ns"])
        patch = [patch_median(image) for image in images]
        agent = [agent_value(image, intrinsic) for image in images]
        rows.append({"distance_m": case["distance_m"], "angle_deg": case["angle_deg"], "frames": len(images),
                     "patch_error_mm": error_mm(patch, case["distance_m"]),
                     "agent_error_mm": error_mm(agent, case["distance_m"]),
                     "frame_spread_mm": (max(v for v in patch if v) - min(v for v in patch if v)) * 1000.0
                     if any(patch) else None})
    expected = camera_check.load_expected(args.expected)
    window = (reference["t0_ns"], reference["t1_ns"]) if reference else (None, None)
    checked = camera_result(frames, info, buffer, window, expected) if reference else None
    result = {"bag": str(args.bag), "depth_frames": len(frames), "rows": rows, "camera_check": checked}
    Path(args.out).write_text(json.dumps(result, indent=1, default=lambda v: None if (
        isinstance(v, float) and math.isnan(v)) else str(v)) + "\n", encoding="utf-8")
    for row in rows:
        print(row)
    print("camera check:", None if checked is None else {k: checked[k] for k in ("passed", "code", "floor_verified")})


if __name__ == "__main__":
    main()
